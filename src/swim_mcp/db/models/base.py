"""
Base classes for database models
Provides schema-aware base classes with conditional schema support
"""
from sqlalchemy.orm import DeclarativeBase
from enum import Enum
from .registry import model_registry


class Base(DeclarativeBase):
    """Root base class for all models"""
    pass


class SchemaBaseMixin:
    """为模型提供 schema 类型标记，并在子类化时自动注册"""
    __abstract__ = True
    _schema_type: str = None  # Override in subclasses
    
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # 只注册非抽象的具体模型（即不是 SchemaBaseMixin 的直接子类）
        if hasattr(cls, '__tablename__') and cls.__tablename__:
            model_registry.register(cls)
    
    def to_dict(self, exclude: list[str] = [], include: list[str] = []):
        """
        Convert model to dict
        
        Returns:
            Dict representation of model
        """
        _dict = {c.name: getattr(self, c.key) for c in self.__table__.columns if c.name not in exclude}
        if include:
            _dict = {k: (v.value if isinstance(v, Enum) else v) for k, v in _dict.items() if k in include}
        else:
            _dict = {k: (v.value if isinstance(v, Enum) else v) for k, v in _dict.items()}
            
        return _dict


class RawData(SchemaBaseMixin, Base):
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
    'SchemaBaseMixin',
    'RawData',
    'ProcessedData',
    'AnalysisData',
]