"""
Base classes for database models
Provides schema-aware base classes with conditional schema support
"""
from sqlalchemy.orm import DeclarativeBase
from typing import Tuple, Dict, Any
import sys

# Import config at module level to avoid circular imports
if 'swim_mcp.db.config' in sys.modules:
    from swim_mcp.db.config import get_db_config
else:
    # Fallback for cases where config isn't loaded yet
    def get_db_config():
        class MockConfig:
            def get_schema(self, schema_type):
                return None
        return MockConfig()


class Base(DeclarativeBase):
    """Root base class for all models"""
    pass


class SchemaBaseMixin:
    """Mixin to handle schema configuration"""
    __abstract__ = True
    _schema_type: str = None  # Override in subclasses
    
    @classmethod
    def _get_table_args(cls, *constraints_and_indexes) -> Tuple | Dict:
        """
        Helper to build __table_args__ with conditional schema support
        
        Args:
            *constraints_and_indexes: Any constraints, indexes, or other table args
        
        Returns:
            Tuple or dict of table arguments
        """
        try:
            config = get_db_config()
            schema_name = config.get_schema(cls._schema_type) if cls._schema_type else None
        except:
            # Fallback if config not loaded
            schema_name = None
        
        # Build schema dict if schemas are enabled
        if schema_name:
            schema_dict = {'schema': schema_name}
        else:
            schema_dict = {}
        
        # Merge with constraints/indexes if provided
        if constraints_and_indexes:
            return (*constraints_and_indexes, schema_dict)
        return schema_dict


class RawData(Base, SchemaBaseMixin):
    """
    Base class for raw_data schema models
    """
    __abstract__ = True
    _schema_type = 'raw_data'


class ProcessedData(Base, SchemaBaseMixin):
    """
    Base class for processed_data schema models
    """
    __abstract__ = True
    _schema_type = 'processed_data'


class AnalysisData(Base, SchemaBaseMixin):
    """
    Base class for analysis_data schema models
    """
    __abstract__ = True
    _schema_type = 'analysis_data'


# Export base classes
__all__ = [
    'Base',
    'RawData',
    'ProcessedData',
    'AnalysisData',
]