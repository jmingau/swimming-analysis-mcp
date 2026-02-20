import yaml
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass

@dataclass
class DatabaseConfig:
    """Database configuration data class"""
    driver: str
    uri: str
    schemas: Optional[Dict[str, str]] = None
    pool_size: int = 5
    max_overflow: int = 10
    pool_pre_ping: bool = True
    
    def get_schema(self, schema_type: str) -> Optional[str]:
        """Get schema name for a specific type"""
        if self.schemas is None:
            return None
        return self.schemas.get(schema_type)
    
    def use_schemas(self) -> bool:
        """Check if schemas should be used"""
        return self.schemas is not None and len(self.schemas) > 0


class ConfigLoader:
    """Load and manage database configuration"""
    
    def __init__(self, config_path: str = "db.yaml", environment: str = "database"):
        self.config_path = Path(config_path)
        self.environment = environment
        self._config: Optional[DatabaseConfig] = None
    
    def load(self) -> DatabaseConfig:
        """Load configuration from YAML file"""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")
        
        with open(self.config_path, 'r', encoding='utf-8') as f:
            config_data = yaml.safe_load(f)
        
        # Get environment-specific config
        env_config = config_data.get(self.environment, {})
        
        if not env_config:
            raise ValueError(f"Environment '{self.environment}' not found in config")
        
        # Create DatabaseConfig instance
        self._config = DatabaseConfig(
            driver=env_config['driver'],
            uri=env_config['uri'],
            schemas=env_config.get('schemas'),
            pool_size=env_config.get('pool_size', 5),
            max_overflow=env_config.get('max_overflow', 10),
            pool_pre_ping=env_config.get('pool_pre_ping', True)
        )
        
        return self._config
    
    @property
    def config(self) -> DatabaseConfig:
        """Get current configuration"""
        if self._config is None:
            self.load()
        return self._config


# Global config instance
_config_loader = ConfigLoader()

def get_db_config() -> DatabaseConfig:
    """Get database configuration"""
    return _config_loader.config

def load_config(config_path: str = "db.yaml", environment: str = "database") -> DatabaseConfig:
    """Load configuration with custom path and environment"""
    global _config_loader
    _config_loader = ConfigLoader(config_path, environment)
    return _config_loader.load()