from sqlalchemy import create_engine, Engine, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from contextlib import contextmanager
from typing import Optional, Dict, Any, Generator
import logging
from .config import load_config, EngineConfig
from .models.registry import model_registry


logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manage multiple database engine connections and sessions"""

    def __init__(self, config_path: str = "db.yaml", environment: str = "development"):
        self.config = load_config(config_path, environment)
        self._engines: Dict[str, Engine] = {}
        self._session_factories: Dict[str, sessionmaker] = {}
        self._initialize_engines()
        self._schemas_bound = False
        self._bind_schemas_to_models()

    # -------------------------------------------------------------------------
    # Initialization
    # -------------------------------------------------------------------------

    def _initialize_engines(self) -> None:
        for name, engine_cfg in self.config.engines.items():
            try:
                engine = self._make_engine(engine_cfg)
                self._engines[name] = engine
                self._session_factories[name] = sessionmaker(
                    autocommit=False,
                    autoflush=False,
                    bind=engine,
                )
                logger.info(
                    "Initialized engine '%s' (role=%s, driver=%s)",
                    name, engine_cfg.role, self.config.driver,
                )
            except Exception as e:
                raise RuntimeError(
                    f"Failed to initialize engine '{name}': {e}"
                ) from e
            
    def _bind_schemas_to_models(self) -> None:
        if self._schemas_bound:
            return
        writer_cfg = self.config.get_writer()
        schema_map = writer_cfg.schemas or {}
        for model_cls in model_registry.get_all_models():
            schema_type = getattr(model_cls, '_schema_type', None)
            if schema_type and schema_type in schema_map:
                model_cls.__table__.schema = schema_map[schema_type]
        self._schemas_bound = True

    def _make_engine(self, engine_cfg: EngineConfig) -> Engine:
        connect_args = engine_cfg.get_connect_args(self.config.driver)

        kwargs: Dict[str, Any] = {
            "echo": engine_cfg.echo,
            "pool_pre_ping": engine_cfg.pool_pre_ping,
        }

        if connect_args:
            kwargs["connect_args"] = connect_args

        if engine_cfg.uri == "sqlite:///:memory:":
            kwargs["poolclass"] = StaticPool
            kwargs.setdefault("connect_args", {}).update({"check_same_thread": False})
        elif "sqlite" not in engine_cfg.uri:
            kwargs["pool_size"] = engine_cfg.pool_size
            kwargs["max_overflow"] = engine_cfg.max_overflow

        return create_engine(engine_cfg.uri, **kwargs)

    # -------------------------------------------------------------------------
    # Engine access
    # -------------------------------------------------------------------------

    def get_engine(self, name: str) -> Engine:
        """Get a specific engine by name"""
        if name not in self._engines:
            raise KeyError(
                f"Engine '{name}' not found. Available: {list(self._engines)}"
            )
        return self._engines[name]

    @property
    def writer_engine(self) -> Engine:
        """The write engine (use for DDL and write operations)"""
        return self._engines[self.config.get_writer().name]

    @property
    def reader_engine(self) -> Engine:
        """The read engine (falls back to writer if no dedicated reader)"""
        return self._engines[self.config.get_reader().name]

    # -------------------------------------------------------------------------
    # Session context managers
    # -------------------------------------------------------------------------

    @contextmanager
    def get_session(self, engine_name: str='default') -> Generator[Session, None, None]:
        """Get a session for a specific named engine"""
        if engine_name not in self._session_factories:
            raise KeyError(
                f"Engine '{engine_name}' not found. Available: {list(self._session_factories)}"
            )
        session: Session = self._session_factories[engine_name]()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @contextmanager
    def write_session(self) -> Generator[Session, None, None]:
        """Session on the write engine — for inserts, updates, deletes"""
        writer_name = self.config.get_writer().name
        with self.get_session(writer_name) as session:
            yield session

    @contextmanager
    def read_session(self) -> Generator[Session, None, None]:
        """Session on the read engine — for queries only"""
        reader_name = self.config.get_reader().name
        with self.get_session(reader_name) as session:
            yield session

    # -------------------------------------------------------------------------
    # DDL helpers
    # -------------------------------------------------------------------------

    def create_all_tables(self) -> None:
        """Create all tables on the write engine"""
        from .models import Base

        logger.info("Creating all tables on writer engine")
        self._bind_schemas_to_models()
        self._ensure_schemas_exist()
        Base.metadata.create_all(bind=self.writer_engine)

    def drop_all_tables(self) -> None:
        """Drop all tables on the write engine (use with caution!)"""
        from .models import Base

        logger.warning("Dropping all tables on writer engine")
        self._bind_schemas_to_models()
        Base.metadata.drop_all(bind=self.writer_engine)

    def _ensure_schemas_exist(self) -> None:
        """
        Create PostgreSQL schemas if they don't exist yet.
        No-op for SQLite (schemas not supported).
        """
        if "sqlite" in self.config.driver:
            return

        writer_cfg = self.config.get_writer()
        if not writer_cfg.schemas:
            return

        schema_names = set(writer_cfg.schemas.values())
        with self.writer_engine.connect() as conn:
            for schema in schema_names:
                conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
                logger.info("Ensured schema exists: %s", schema)
            conn.commit()

    # -------------------------------------------------------------------------
    # Health checks
    # -------------------------------------------------------------------------

    def check_connection(self, engine_name: str) -> bool:
        """Verify a named engine can reach the database"""
        try:
            with self._engines[engine_name].connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as e:
            logger.error("Connection check failed for '%s': %s", engine_name, e)
            return False

    def check_all_connections(self) -> Dict[str, bool]:
        """Check connectivity for every configured engine"""
        return {name: self.check_connection(name) for name in self._engines}

    # -------------------------------------------------------------------------
    # Lifecycle
    # -------------------------------------------------------------------------

    def dispose(self) -> None:
        """Dispose all engine connection pools (call on app shutdown)"""
        for name, engine in self._engines.items():
            engine.dispose()
            logger.info("Disposed engine '%s'", name)
        self._engines.clear()
        self._session_factories.clear()

    def __repr__(self) -> str:
        engines_info = {
            name: self.config.engines[name].role
            for name in self._engines
        }
        return f"DatabaseManager(environment={self.config.driver!r}, engines={engines_info})"


# -------------------------------------------------------------------------
# Module-level singleton
# -------------------------------------------------------------------------

_db_manager: Optional[DatabaseManager] = None


def get_db_manager(
    config_path: str = "db.yaml",
    environment: str = "development",
) -> DatabaseManager:
    """Get or create the global DatabaseManager instance"""
    global _db_manager
    if _db_manager is None:
        _db_manager = DatabaseManager(config_path, environment)
    return _db_manager


def reset_db_manager() -> None:
    """Dispose and reset the global instance (useful in tests)"""
    global _db_manager
    if _db_manager is not None:
        _db_manager.dispose()
        _db_manager = None