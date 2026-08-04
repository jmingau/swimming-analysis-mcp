"""
services/admin_service.py

维度数据管理服务（CURD）
"""

from sqlalchemy import select, insert, update, and_
from ..db.engine import DatabaseManager
from ..db.models.processed_data import (
    DimSwimCombinations,
    DimTrainingTypes,
    DimTrainingPlans,
    DimTrainingSchedule,
    DimDate,
)
from ..db.enums import ScheduleStatusEnum
from ..db.models import ProcessedData
from ..db.utils import get_extra_filters
from typing import Any
from enum import Enum
from datetime import date as date_type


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
    

class TrainingScheduleService(AdminService):
    """管理训练安排数据"""
    def _get_db_model(self) -> ProcessedData:
        return DimTrainingSchedule

    def _excluded_return_columns(self) -> list[str]:
        return ["schedule_id", "created_at", "updated_at"]

    def read(self, filters: list[tuple[str, str, Any]]) -> list[dict]:
        """
        读取维度数据
        """
        conditions = self._get_filter(filters)
        stmt = (
            select(
                DimTrainingSchedule.schedule_id.label("schedule_number"),
                DimTrainingPlans.training_plan_name.label("plan_name"),
                DimDate.full_date.label("schedule_date"),
                DimTrainingSchedule.plan_week.label("schedule_week"),
                DimTrainingSchedule.content.label("schedule_content"),
                DimTrainingSchedule.status.label("schedule_status"),
            )
            .join(DimTrainingPlans,
                    DimTrainingSchedule.plan_id == DimTrainingPlans.training_plan_id)
            .join(DimDate,
                    DimTrainingSchedule.date_id == DimDate.date_id)
            .where(and_(*conditions) if conditions else True)
            .order_by(DimDate.full_date.asc())
        )
        result = []
        with self._db_manager.read_session() as session:
            for row in session.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result

    def _get_filter(self, filter_expr):
        """获取过滤条件"""
        filters = []
        mapping = {
            "training_plan_name": DimTrainingPlans,
            "full_date": DimDate,
            "plan_week": self._db_model,
        }
        for fd in filter_expr:
            if fd[0] in mapping:
                filters.append(
                    mapping[fd[0]].__table__.columns[fd[0]].op(fd[1])(fd[2])
                )
            
        return filters

    def get_add_list(self, plan_name: str, schedules: list[dict]) -> tuple[list[dict], str]:
        """
        获取添加列表，可直接调用create完成写入

        Args:
        plan_name: 计划名称（必须已存在）
        schedules: 安排列表，每条包含：
            - date: 日期，格式 YYYY-MM-DD
            - plan_week: 该日期属于计划的第几周
            - content: 安排内容（自然语言描述）
            - status: 状态（可选），默认为已安排
        """
        required_fields = {"date", "plan_week", "content"}
        msgs = []
        add_list = []
        normalized_schedules = {}
        valid_statuses = [e.value for e in ScheduleStatusEnum]
        with self._db_manager.write_session() as session:
            plan = session.scalar(
                select(DimTrainingPlans.training_plan_id)
                .where(DimTrainingPlans.training_plan_name == plan_name)
            )
            if not plan:
                return add_list, f"未找到计划: {plan_name}"

            schedule_dates = []
            for i, schedule in enumerate(schedules, start=1):
                keys = set(schedule.keys())
                diff = required_fields - keys
                if diff:
                    msgs.append(f"第{i}个安排缺少字段: {','.join(diff)}")
                else:
                    if 'status' in schedule and schedule['status'] not in valid_statuses:
                            msgs.append(f"第{i}个安排存在无效状态: {schedule['status']}，可选: {valid_statuses}")
                            continue
                    schedule["date"] = date_type.fromisoformat(schedule["date"])
                    normalized_schedules[schedule["date"]] = {k:v for k, v in schedule.items()
                                                               if k in ("plan_week", "content", "status")}
                    schedule_dates.append(schedule["date"])
    
            if not schedule_dates:
                return add_list, "；".join(msgs) if msgs else "没有任何可添加的安排"

            # 查询日期是否存在
            existing_dates = session.execute(
                select(DimDate.full_date, DimDate.date_id)
                .where(DimDate.full_date.in_(schedule_dates))
            )
            existing_date_items = {did: d for d, did in existing_dates}
            not_existing_dates = [d for d in schedule_dates if d not in existing_date_items.values()]
            if not_existing_dates:
                msgs.append(f"日期不存在: {','.join(not_existing_dates)}")

            # 查询存在日期的计划安排是否已存在
            existing_date_ids = set(existing_date_items.keys())
            existing_schedules = session.scalars(
                select(DimTrainingSchedule.date_id)
                .where(
                    DimTrainingSchedule.plan_id == plan,
                    DimTrainingSchedule.date_id.in_(existing_date_ids)
                )
            ).all()
            if existing_schedules:
                msgs.append(f"该日期已有安排: {plan_name} {','.join([str(existing_date_items[did]) 
                                                              for did in existing_schedules])}")
        
            not_existing_schedule_dates = set(existing_date_ids) - set(existing_schedules)
            if not_existing_schedule_dates:  
                for did in not_existing_schedule_dates:
                    schedule = normalized_schedules[existing_date_items[did]]
                    add_list.append({
                        'plan_id': plan,'date_id': did,
                        'plan_week': schedule["plan_week"],
                        'content': schedule["content"],
                        'status': schedule.get("status") or ScheduleStatusEnum.SCHEDULED.value
                    })
            else:
                msgs.append("没有任何可添加的安排")

        return add_list, "；".join(msgs) if msgs else ""

    def update_schedule(
        self, plan_name: str, date_str: str, content: str = "", status: str = ""
    ) -> tuple[bool, str]:
        """更新训练安排。返回 (success, message)。"""
        if not content and not status:
            return False, "content 和 status 至少有一个需要更新"

        with self._db_manager.write_session() as session:
            plan = session.scalar(
                select(DimTrainingPlans.training_plan_id)
                .where(DimTrainingPlans.training_plan_name == plan_name)
            )
            if not plan:
                return False, f"未找到计划: {plan_name}"

            d = date_type.fromisoformat(date_str)
            date_row = session.scalar(
                select(DimDate.date_id).where(DimDate.full_date == d)
            )
            if not date_row:
                return False, f"日期不存在: {date_str}"

            schedule = session.scalar(
                select(DimTrainingSchedule)
                .where(
                    DimTrainingSchedule.plan_id == plan,
                    DimTrainingSchedule.date_id == date_row,
                )
            )
            if not schedule:
                return False, f"未找到安排: {plan_name} {date_str}"

            values = {}
            if content:
                values["content"] = content
            if status:
                valid_statuses = [e.value for e in ScheduleStatusEnum]
                if status not in valid_statuses:
                    return False, f"无效状态: {status}，可选: {valid_statuses}"
                values["status"] = status

            session.execute(
                update(DimTrainingSchedule)
                .where(DimTrainingSchedule.schedule_id == schedule.schedule_id)
                .values(**values)
            )
            return True, f"已更新安排: {plan_name} {date_str}"


def get_dim_service(db_manager: DatabaseManager, dim_table: str) -> AdminService:
    """
    获取维度数据服务
    """
    dim_table_mapping = {
        "swim_combinations": SwimCombinationsService,
        "swim_train_type": SwimTrainTypeService,
        "swim_train_plan": SwimTrainPlanService,
        "training_schedule": TrainingScheduleService,
    }
    if dim_table not in dim_table_mapping:
        raise ValueError(f"Invalid dimension table: {dim_table}")
    
    return dim_table_mapping[dim_table](db_manager)
