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
        update_values = dict(filter(lambda x: x[0] in model.__table__.columns, dim_data.items()))
        with self._db_manager.write_session() as session:
            stmt = stmt.where(*condition).values(update_values)
            result = session.execute(stmt)
            return result.rowcount
        


    def read(self, filters: dict) -> list[dict]:
        """
        读取维度数据
        """
        model = self._db_model
        stmt = select(model)
        condition = [(getattr(model, key) == val) \
                     for key, val in filters.items() \
                        if hasattr(model, key)]
        with self._db_manager.read_session() as session:
            stmt = stmt.where(*condition)
            result = session.execute(stmt)
            return [row[0].to_dict() for row in result]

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
    

class SwimTrainTypeService(AdminService):
    """
    管理游泳训练类型数据
    """
    def _get_db_model(self) -> ProcessedData:
        return DimTrainingTypes
    

class SwimTrainPlanService(AdminService):
    """
    管理训练计划数据
    """
    def _get_db_model(self) -> ProcessedData:
        return DimTrainingPlans
    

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
