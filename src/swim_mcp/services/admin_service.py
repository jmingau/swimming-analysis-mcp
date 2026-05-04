"""
services/admin_service.py

维度数据管理服务（CURD）
"""

from sqlalchemy import select, insert, update
from ..db.engine import DatabaseManager
from ..db.models.processed_data import (
    DimSwimCombinations,
    DimTrainingTypes,
    DimTrainingPlans
)
from ..db.models import ProcessedData
from ..db.utils import get_extra_filters
from typing import Any
from enum import Enum


class AdminService:
    """
    管理维度数据
    """
    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        self._db_model = self._get_db_model()

    def _get_db_model(self) -> ProcessedData:
        """
        获取数据库模型
        """
        pass

    def create(self, dim_data: list[dict]) -> int:
        """
        添加维度数据
        """
        with self._db_manager.write_session() as session:
            session.execute(insert(self._db_model), dim_data)

        return len(dim_data)

    def update(self, dim_data: dict, filters: dict) -> int:
        """
        更新维度数据
        """
        model = self._db_model
        stmt = update(model)
        condition = [(getattr(model, key) == val) \
                     for key, val in filters.items() \
                        if hasattr(model, key)]
        if not condition:
            return 0
        update_values = dict(filter(lambda x: x[0] in model.__table__.columns, dim_data.items()))
        with self._db_manager.write_session() as session:
            stmt = stmt.where(*condition).values(update_values)
            result = session.execute(stmt)
            return result.rowcount

    def read(self, filters: list[tuple[str, str, Any]]) -> list[dict]:
        """
        读取维度数据
        """
        model = self._db_model
        stmt = select(model)
        condition = self._get_filter(filters)
        with self._db_manager.read_session() as session:
            stmt = stmt.where(*condition)
            result = session.scalars(stmt)
            excluded = self._excluded_return_columns() or []
            return [row.to_dict(exclude=excluded) for row in result]
        
    def _get_filter(self, filter_expr: list[tuple[str, str, Any]]) -> list:
        """
        获取过滤条件
        参数说明：
        - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]
        支持的运算符：=, in, <, <=, >=, >
        示例：[("training_type_name", "=", "自由泳技术")]
        """
        return get_extra_filters(filter_expr, self._db_model)
        
    def _excluded_return_columns(self) -> list[str]:
        """
        获取不返回的列
        """
        pass

    def read_by_names(self, names: list[str]) -> list[dict]:
        """
        按名称读取维度数据
        """
        pass

    def get_table_meta(self) -> dict:
        """
        获取维度数据表元数据
        """
        model = self._db_model
        return {c.name: (c.type, c.comment) for c in model.__table__.columns}


class SwimCombinationsService(AdminService):
    """
    管理游泳组合数据
    """
    def _get_db_model(self) -> ProcessedData:
        return DimSwimCombinations
    
    def _excluded_return_columns(self) -> list[str]:
        return ["combination_id", "created_at"]
    
    def read_by_names(self, names: list[str]) -> list[dict]:
        stmt = select(
            DimSwimCombinations.combination_name.label("name"),
            DimSwimCombinations.description
        )
        result = []
        with self._db_manager.read_session() as session:
            if names:
                stmt = stmt.where(DimSwimCombinations.combination_name.in_(names))
            for row in session.execute(stmt).mappings():
                result.append(dict(row))

        return result
    
    def read(self, filters: list[tuple[str, str, Any]]) -> list[dict]:
        """
        读取维度数据
        """
        stmt = select(
            DimSwimCombinations.combination_name.label("name"),
            DimSwimCombinations.description
        )
        condition = self._get_filter(filters)
        result = []
        with self._db_manager.read_session() as session:
            stmt = stmt.where(*condition)
            for row in session.execute(stmt).mappings():
                result.append(dict(row))
        return result
    

class SwimTrainTypeService(AdminService):
    """
    管理游泳训练类型数据
    """
    def _get_db_model(self) -> ProcessedData:
        return DimTrainingTypes
    
    def _excluded_return_columns(self) -> list[str]:
        return ["training_type_id", "created_at"]
    
    def read_by_names(self, names):
        stmt = select(
            DimTrainingTypes.training_type_name.label("name"),
            DimTrainingTypes.activity_category.label("category"),
            DimTrainingTypes.training_purpose.label("purpose"),
            DimTrainingTypes.intensity_level.label("intensity"),
            DimTrainingTypes.target_heart_rate_range.label("target_hr_zone"),
            DimTrainingTypes.typical_distance_range.label("distance_range"),
            DimTrainingTypes.standard_rest_time.label("rest_range_seconds"),
            DimTrainingTypes.description
        )
        result = []
        with self._db_manager.read_session() as session:
            if names:
                stmt = stmt.where(DimTrainingTypes.training_type_name.in_(names))
            for row in session.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})

        return result
    
    def read(self, filters: list[tuple[str, str, Any]]) -> list[dict]:
        """
        读取维度数据
        """
        stmt = select(
            DimTrainingTypes.training_type_name.label("name"),
            DimTrainingTypes.activity_category.label("category"),
            DimTrainingTypes.training_purpose.label("purpose"),
            DimTrainingTypes.intensity_level.label("intensity"),
            DimTrainingTypes.target_heart_rate_range.label("target_hr_zone"),
            DimTrainingTypes.typical_distance_range.label("distance_range"),
            DimTrainingTypes.standard_rest_time.label("rest_range_seconds"),
            DimTrainingTypes.description
        )
        condition = self._get_filter(filters)
        result = []
        with self._db_manager.read_session() as session:
            stmt = stmt.where(*condition)
            for row in session.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result
    

class SwimTrainPlanService(AdminService):
    """
    管理训练计划数据
    """
    def _get_db_model(self) -> ProcessedData:
        return DimTrainingPlans
    
    def _excluded_return_columns(self) -> list[str]:
        return ["training_plan_id", "created_at", "updated_at"]
    
    def read_by_names(self, names: list[str]):
        stmt = select(
            DimTrainingPlans.training_plan_name.label("name"),
            DimTrainingPlans.plan_status.label("status"),
            DimTrainingPlans.start_date.label("start_at"),
            DimTrainingPlans.end_date.label("end_at"),
            DimTrainingPlans.weeks.label("plan_week"),
            DimTrainingPlans.description
        )
        result = []
        with self._db_manager.read_session() as session:
            if names:
                stmt = stmt.where(DimTrainingPlans.training_plan_name.in_(names))
            for row in session.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})

        return result
    
    def read(self, filters: list[tuple[str, str, Any]]) -> list[dict]:
        """
        读取维度数据
        """
        stmt = select(
            DimTrainingPlans.training_plan_name.label("name"),
            DimTrainingPlans.plan_status.label("status"),
            DimTrainingPlans.start_date.label("start_at"),
            DimTrainingPlans.end_date.label("end_at"),
            DimTrainingPlans.weeks.label("plan_week"),
            DimTrainingPlans.description
        )
        condition = self._get_filter(filters)
        result = []
        with self._db_manager.read_session() as session:
            stmt = stmt.where(*condition)
            for row in session.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result
    

def get_dim_service(db_manager: DatabaseManager, dim_table: str) -> AdminService:
    """
    获取维度数据服务
    """
    dim_table_mapping = {
        "swim_combinations": SwimCombinationsService,
        "swim_train_type": SwimTrainTypeService,
        "swim_train_plan": SwimTrainPlanService
    }
    if dim_table not in dim_table_mapping:
        raise ValueError(f"Invalid dimension table: {dim_table}")
    
    return dim_table_mapping[dim_table](db_manager)
