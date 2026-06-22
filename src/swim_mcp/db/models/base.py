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
    
    def to_dict(self, exclude: list[str] = [], include: list[str] = None, time_format: str = '%Y-%m-%d %H:%M:%S'):
        """
        Convert model to dict, using Python attribute names as keys
        
        Args:
            exclude: 排除的属性名列表
            include: 只包含的属性名列表，如果为None则包含所有
            time_format: 将datetime转换为字符串的输出格式，None表示不转换
        
        Returns:
            Dict representation of model
        """
        from sqlalchemy import inspect
        from datetime import datetime
        
        # 获取映射器
        mapper = inspect(self.__class__)
        
        result = {}
        
        for column in mapper.columns:
            # 获取Python属性名
            attr_name = column.key
            
            # 处理排除列表
            if exclude and attr_name in exclude:
                continue
                
            # 处理包含列表
            if include is not None and attr_name not in include:
                continue
                
            # 获取属性值
            attr_value = getattr(self, attr_name)
            
            # 处理枚举类型
            if isinstance(attr_value, Enum):
                result[attr_name] = attr_value.value
            # 处理datetime类型
            elif isinstance(attr_value, datetime):
                result[attr_name] = attr_value.strftime(time_format) if time_format else attr_value
            else:
                result[attr_name] = attr_value
        
        return result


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