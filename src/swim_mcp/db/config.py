from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass, field
from ..utils.config import get_config
import warnings


# -------------------------------------------------------------------------
# SSL Configuration
# -------------------------------------------------------------------------

@dataclass
class SSLConfig:
    """SSL connection configuration"""
    enabled: bool = False
    ca_cert: Optional[str] = None       # Path to CA certificate (ca.pem)
    client_cert: Optional[str] = None   # Path to client certificate (client-cert.pem)
    client_key: Optional[str] = None    # Path to client key (client-key.pem)
    verify: bool = True                 # False = encrypted but skip cert verification

    def to_connect_args(self, driver: str) -> Dict[str, Any]:
        """Convert to SQLAlchemy connect_args for the given driver"""
        if not self.enabled:
            return {}

        if "postgresql" in driver or "psycopg2" in driver:
            return self._psycopg2_args()
        elif "mysql" in driver or "pymysql" in driver:
            return self._pymysql_args()
        else:
            return {}

    def _psycopg2_args(self) -> Dict[str, Any]:
        ssl_args: Dict[str, Any] = {}

        ssl_args["sslmode"] = "verify-full" if self.verify else "require"

        if self.ca_cert:
            ssl_args["sslrootcert"] = self.ca_cert
        if self.client_cert:
            ssl_args["sslcert"] = self.client_cert
        if self.client_key:
            ssl_args["sslkey"] = self.client_key

        return ssl_args

    def _pymysql_args(self) -> Dict[str, Any]:
        import ssl as ssl_module

        ctx = ssl_module.create_default_context()

        if self.ca_cert:
            ctx.load_verify_locations(self.ca_cert)
        if self.client_cert and self.client_key:
            ctx.load_cert_chain(self.client_cert, self.client_key)
        if not self.verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl_module.CERT_NONE

        return {"ssl": ctx}


# -------------------------------------------------------------------------
# Engine Configuration
# -------------------------------------------------------------------------

@dataclass
class EngineConfig:
    """Configuration for a single named database engine"""
    name: str
    uri: str
    role: str                                   # "read" or "write"
    schemas: Optional[Dict[str, str]] = None
    pool_size: int = 5
    max_overflow: int = 10
    pool_pre_ping: bool = True
    echo: bool = False
    ssl: Optional[SSLConfig] = None

    def get_schema(self, schema_type: str) -> Optional[str]:
        """Get schema name for a specific type"""
        if self.schemas is None:
            return None
        return self.schemas.get(schema_type)

    def use_schemas(self) -> bool:
        """Check if schemas should be used"""
        return bool(self.schemas)

    def get_connect_args(self, driver: str) -> Dict[str, Any]:
        """Get SQLAlchemy connect_args based on SSL config"""
        if self.ssl:
            return self.ssl.to_connect_args(driver)
        return {}


# -------------------------------------------------------------------------
# Database Configuration
# -------------------------------------------------------------------------

@dataclass
class DatabaseConfig:
    """Top-level environment database configuration"""
    driver: str
    schemas: Optional[Dict[str, str]] = None
    pool_size: int = 5
    max_overflow: int = 10
    pool_pre_ping: bool = True
    echo: bool = False
    engines: Dict[str, EngineConfig] = field(default_factory=dict)

    # Preserved for backwards compat (single-engine mode)
    uri: Optional[str] = None

    def get_engine(self, name: str) -> EngineConfig:
        """Get a specific engine by name"""
        if name not in self.engines:
            raise KeyError(
                f"Engine '{name}' not configured. "
                f"Available: {list(self.engines)}"
            )
        return self.engines[name]

    def get_writer(self) -> EngineConfig:
        """Return the first write-role engine"""
        for e in self.engines.values():
            if e.role == "write":
                return e
        # Backwards compat: single default engine is implicitly a writer
        if "default" in self.engines:
            return self.engines["default"]
        raise RuntimeError("No write engine configured")

    def get_reader(self) -> EngineConfig:
        """
        Return the first read-role engine.
        Falls back to writer if no dedicated reader exists.
        """
        for e in self.engines.values():
            if e.role == "read":
                return e
        return self.get_writer()

    def get_engines_by_role(self, role: str) -> Dict[str, EngineConfig]:
        """Get all engines matching a given role"""
        return {name: e for name, e in self.engines.items() if e.role == role}

    def get_schema(self, schema_type: str) -> Optional[str]:
        """
        Convenience passthrough to writer engine.
        Keeps SchemaBaseMixin in models unchanged.
        """
        try:
            return self.get_writer().get_schema(schema_type)
        except Exception:
            return None

    def use_schemas(self) -> bool:
        return bool(self.schemas)


# -------------------------------------------------------------------------
# Config Loader
# -------------------------------------------------------------------------

class ConfigLoader:
    """Load and parse database configuration from YAML"""

    def __init__(self, config_path: str = "db.yaml", environment: str = "development"):
        self.config_path = Path(config_path)
        self.environment = environment
        self._config: Optional[DatabaseConfig] = None

    def load(self) -> DatabaseConfig:
        config_data = get_config(self.config_path)
        self._config = self._parse(config_data.get(self.environment, {}))
        return self._config

    def _parse(self, env: Dict[str, Any]) -> DatabaseConfig:
        driver = env.get("driver")
        if not driver:
            raise ValueError("'driver' is required in database config")

        # Shared defaults — inherited by all engines unless overridden
        shared_defaults: Dict[str, Any] = {
            "schemas":        env.get("schemas"),
            "pool_size":      env.get("pool_size", 5),
            "max_overflow":   env.get("max_overflow", 10),
            "pool_pre_ping":  env.get("pool_pre_ping", True),
            "echo":           env.get("echo", False),
            "ssl":            env.get("ssl"),       # raw dict, parsed per engine
        }

        raw_engines = env.get("engines")

        if raw_engines:
            engines = self._parse_engines(raw_engines, shared_defaults)
        elif env.get("uri"):
            # Single-engine backwards-compat: wrap uri in a default engine
            engines = {
                "default": EngineConfig(
                    name="default",
                    uri=env["uri"],
                    role="write",
                    schemas=shared_defaults["schemas"],
                    pool_size=shared_defaults["pool_size"],
                    max_overflow=shared_defaults["max_overflow"],
                    pool_pre_ping=shared_defaults["pool_pre_ping"],
                    echo=shared_defaults["echo"],
                    ssl=self._parse_ssl(shared_defaults["ssl"]),
                )
            }
        else:
            raise ValueError(
                "Config must have either a top-level 'uri' (single engine) "
                "or an 'engines' block (multi-engine)"
            )

        self._validate_engines(engines)

        return DatabaseConfig(
            driver=driver,
            schemas=shared_defaults["schemas"],
            pool_size=shared_defaults["pool_size"],
            max_overflow=shared_defaults["max_overflow"],
            pool_pre_ping=shared_defaults["pool_pre_ping"],
            echo=shared_defaults["echo"],
            engines=engines,
            uri=env.get("uri"),
        )

    def _parse_engines(
        self,
        raw_engines: Dict[str, Any],
        shared_defaults: Dict[str, Any],
    ) -> Dict[str, EngineConfig]:
        engines: Dict[str, EngineConfig] = {}

        for name, raw in raw_engines.items():
            if not isinstance(raw, dict):
                raise ValueError(
                    f"Engine '{name}' config must be a mapping, got {type(raw).__name__}"
                )

            uri = raw.get("uri")
            if not uri:
                raise ValueError(f"Engine '{name}' is missing required field 'uri'")

            role = raw.get("role", "write").lower()
            if role not in ("read", "write"):
                raise ValueError(
                    f"Engine '{name}' has invalid role '{role}'. "
                    "Must be 'read' or 'write'"
                )

            # Schema merging: shared is the base, engine-level wins on conflict
            engine_schemas = raw.get("schemas")
            if engine_schemas and shared_defaults["schemas"]:
                schemas = {**shared_defaults["schemas"], **engine_schemas}
            else:
                schemas = engine_schemas or shared_defaults["schemas"]

            # SSL: engine-level block fully replaces shared (not merged)
            # because per-engine ssl usually means distinct client certs (mTLS)
            raw_ssl = raw.get("ssl", shared_defaults["ssl"])
            ssl = self._parse_ssl(raw_ssl)

            engines[name] = EngineConfig(
                name=name,
                uri=uri,
                role=role,
                schemas=schemas,
                pool_size=raw.get("pool_size",     shared_defaults["pool_size"]),
                max_overflow=raw.get("max_overflow", shared_defaults["max_overflow"]),
                pool_pre_ping=raw.get("pool_pre_ping", shared_defaults["pool_pre_ping"]),
                echo=raw.get("echo",               shared_defaults["echo"]),
                ssl=ssl,
            )

        return engines

    def _parse_ssl(self, raw_ssl: Optional[Dict[str, Any]]) -> Optional[SSLConfig]:
        """Parse an ssl: block. Returns None if absent or disabled."""
        if not raw_ssl:
            return None

        enabled = raw_ssl.get("enabled", True)  # presence of block implies enabled
        if not enabled:
            return None

        client_cert = raw_ssl.get("client_cert")
        client_key  = raw_ssl.get("client_key")

        if bool(client_cert) != bool(client_key):
            raise ValueError(
                "SSL config: 'client_cert' and 'client_key' must both be "
                "provided or both be omitted"
            )

        ca_cert = raw_ssl.get("ca_cert")
        verify  = raw_ssl.get("verify", True)

        # Warn early if cert files are missing
        for label, path in [
            ("ca_cert",     ca_cert),
            ("client_cert", client_cert),
            ("client_key",  client_key),
        ]:
            if path and not Path(path).exists():
                warnings.warn(
                    f"SSL '{label}' file not found: {path}",
                    stacklevel=4,
                )

        return SSLConfig(
            enabled=True,
            ca_cert=ca_cert,
            client_cert=client_cert,
            client_key=client_key,
            verify=verify,
        )

    def _validate_engines(self, engines: Dict[str, EngineConfig]) -> None:
        """Surface misconfigurations at load time rather than at runtime"""
        if not engines:
            raise ValueError("At least one engine must be configured")

        roles = [e.role for e in engines.values()]

        if "write" not in roles:
            raise ValueError(
                "At least one engine must have role 'write'. "
                "DDL and write operations require a write engine."
            )

        write_names = [n for n, e in engines.items() if e.role == "write"]
        if len(write_names) > 1:
            warnings.warn(
                f"Multiple write engines configured: {write_names}. "
                "Ensure this is intentional (e.g. sharding). "
                "get_writer() will return the first one.",
                stacklevel=4,
            )

    @property
    def config(self) -> DatabaseConfig:
        if self._config is None:
            self.load()
        return self._config


# -------------------------------------------------------------------------
# Module-level helpers
# -------------------------------------------------------------------------

_config_loader: Optional[ConfigLoader] = None


def get_db_config() -> DatabaseConfig:
    """Get the current global database configuration"""
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader()
    return _config_loader.config


def load_config(
    config_path: str = "db.yaml",
    environment: str = "development",
) -> DatabaseConfig:
    """Load configuration with a specific path and environment"""
    global _config_loader
    _config_loader = ConfigLoader(config_path, environment)
    return _config_loader.load()