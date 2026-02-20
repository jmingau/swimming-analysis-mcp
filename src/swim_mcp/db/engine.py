from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager
from typing import Optional
from .config import get_db_config, load_config


class DatabaseManager:
    """Manage database connections and sessions"""
    
    def __init__(self, config_path: str = "db.yaml", environment: str = "database"):
        # Load configuration
        self.config = load_config(config_path, environment)
        
        # Create engine
        self.engine = create_engine(
            self.config.uri,
            pool_size=self.config.pool_size,
            max_overflow=self.config.max_overflow,
            pool_pre_ping=self.config.pool_pre_ping,
            echo=False  # Set to True for SQL debugging
        )
        
        # Create session factory
        self.SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine
        )
    
    def create_all_tables(self):
        """Create all tables defined in models"""
        from .models import Base
        Base.metadata.create_all(bind=self.engine)
    
    def drop_all_tables(self):
        """Drop all tables (use with caution!)"""
        from .models import Base
        Base.metadata.drop_all(bind=self.engine)
    
    @contextmanager
    def get_session(self):
        """Get database session with context manager"""
        session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
    
    def get_db(self):
        """Get database session (for FastAPI dependency injection)"""
        db = self.SessionLocal()
        try:
            yield db
        finally:
            db.close()


# Global database manager instance
_db_manager: Optional[DatabaseManager] = None

def get_db_manager(config_path: str = "db.yaml", environment: str = "database") -> DatabaseManager:
    """Get or create database manager instance"""
    global _db_manager
    if _db_manager is None:
        _db_manager = DatabaseManager(config_path, environment)
    return _db_manager