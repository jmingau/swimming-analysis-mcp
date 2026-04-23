"""
services/coaching_service.py

Thick query layer — returns coaching-shaped answers, not raw DB rows.
The agent should be able to speak directly from these results
without any further tool calls or reasoning over raw data.
"""
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
from typing import List, Tuple, Optional, Any
from ..db.models import (
    DimDate,
    DimSwimStyles,
    DimTrainingTypes,
    DimTrainingPlans,
    DimSwimCombinations,
    FactSwimTraining,
    FactSwimSegment,
    FactHeartRateZone,
    AnaMonthlySummary,
    AnaWeeklySummary
)
import pandas as pd


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def _pace_trend(paces: list[float]) -> str:
    """Simple linear trend over a list of pace values (lower = faster = better)"""
    if len(paces) < 2:
        return "stable"
    delta = paces[-1] - paces[0]
    if delta < -3:
        return "improving"
    if delta > 3:
        return "declining"
    return "stable"


def _swolf_trend(swolfs: list[int]) -> str:
    if len(swolfs) < 2:
        return "stable"
    delta = swolfs[-1] - swolfs[0]
    if delta < -1:
        return "improving"
    if delta > 1:
        return "declining"
    return "stable"


def _to_datetime(datetime_str: str) -> datetime:
    """
    Convert datetime string to datetime.
    
    Args:
        datetime_str: datetime string
    Returns:
        datetime
    """

    try:
        return pd.to_datetime(datetime_str)
    except Exception as e:
        raise ValueError(f"Cannot parse datetime: {datetime_str}")


def _normalize_date(date: str) -> str:
    """
    Normalize date string to YYYY-MM-DD.
    """
    return _to_datetime(date).strftime("%Y-%m-%d")


def _calculate_query_period_days(period_start: str, period_end: str) -> tuple[str,str,int]:
    """
    计算查询期间的总天数
    
    参数:
        period_start: 查询开始日期
        period_end: 查询结束日期
    
    返回:
        开始日期(YYYY-MM-DD), 结束日期(YYYY-MM-DD), 总天数
    """
    start_date = _to_datetime(period_start).date()
    end_date = _to_datetime(period_end).date()
    
    # 计算天数差（包含结束日）
    delta = (end_date - start_date).days + 1
    
    return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"), delta

# ---------------------------------------------------------------------------
# Coaching Service
# ---------------------------------------------------------------------------
@dataclass
class PoolPerformance:
    pool_length: str
    sessions_count: int
    total_distance_meters: int
    distance_sessions_count: dict[str, int]
    total_duration_seconds: float
    total_moving_duration: float
    avg_pace_seconds: float
    best_pace_seconds: float
    avg_stroke_rate: int
    avg_stroke_distance_cm: int
    best_stroke_distance_cm: int
    avg_swolf: int
    best_swolf: int
    swolf_trend: str
    pace_trend: str


@dataclass
class StrokePerformance:
    stroke: str
    period_start: str
    period_end: str
    sessions_count: int
    medley_sessions_count: dict[str, int]
    total_distance_meters: int
    distance_sessions_count: dict[str, int]
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int
    avg_calories: int
    avg_heart_rate: int
    max_heart_rate: int
    heart_rate_zone: dict[str, float]
    pool_performance: dict[str, PoolPerformance]


@dataclass
class TrainingTypePerformance:
    training_type: str
    training_purpose: str
    training_category: str
    period_start: str
    period_end: str
    sessions_count: int
    total_distance_meters: int
    distance_sessions_count: dict[str, int]
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int
    stroke_performances: list[StrokePerformance]


SUMMARY_TYPE_MAP = {
    "monthly_summary": AnaMonthlySummary,
    "weekly_summary": AnaWeeklySummary
}


@dataclass
class TrainingPlanPerformance:
    training_plan: str
    plan_start_at: str  #计划开始时间
    plan_end_at: str  #计划结束时间
    plan_status: str
    plan_weeks: str  #计划周数
    period_start: str  #查询开始日期
    period_end: str  #查询结束日期
    query_period_days: int  # 从period_start到period_end包含的总天数
    training_weeks: int  #训练记录跨越的不同ISO周数
    training_days: int  #实际有训练的天数
    sessions_count: int
    total_distance_meters: int
    distance_sessions_count: dict[str, int]
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int
    training_type_performances: list[TrainingTypePerformance]


class CoachingService:
    """
    CoachingService provides a thin wrapper around the underlying database.
    """
    def __init__(self, reader: Session):
        """
        Args:
            reader: SQLAlchemy session
        """
        self._reader = reader

    def get_stroke_performance(
        self,
        stroke: str,
        start_date: str,
        end_date: str
    ) -> StrokePerformance:
        """
        Returns a complete, pre-interpreted performance picture for one stroke
        over a given date range.

        Args:
            stroke: Swim style name
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
        Returns:
                StrokePerformance
        Raises:
            ValueError: Invalid stroke
        """
        swim_style = self._query_swim_style(stroke)
        if not swim_style:
            raise ValueError(f"Invalid stroke: {stroke}")
        start_date = _normalize_date(start_date)
        end_date = _normalize_date(end_date)
        performance = StrokePerformance(**{
            "stroke": stroke,
            "period_start": start_date,
            "period_end": end_date,
            "sessions_count": 0,
            "medley_sessions_count": {},
            "total_distance_meters": 0,
            "distance_sessions_count": {},
            "total_duration_seconds": 0,
            "total_moving_duration": 0,
            "total_calories": 0,
            "avg_calories": 0,
            "avg_heart_rate": 0,
            "max_heart_rate": 0,
            "heart_rate_zone": {},
            "pool_performance": {}
        })
        conditions = [
            FactSwimTraining.style_id == swim_style.style_id,
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        sessions = self._query_training_sessions(conditions)
        if sessions:
            conditions = [
                FactSwimTraining.style_id == sessions[0]["style_id"]
            ]
            dominant_zones = self._query_dominant_zone(start_date, end_date, conditions)
            performance = self._agg_stroke_performance(sessions,dominant_zones,start_date,end_date)
        
        return performance
    
    def _query_swim_style(self, stroke: str) -> DimSwimStyles | None:
        """
        Query swim style
        
        Args:
            stroke: Swim style name
        
        Returns:
            DimSwimStyles | None
        """
        stmt = select(DimSwimStyles).where(DimSwimStyles.style_name == stroke)
        return self._reader.scalar(stmt)
    
    def _agg_stroke_performance(self,
                                sessions: list[dict] | pd.DataFrame,
                                dominant_zones: list[dict],
                                period_start: str,
                                period_end: str) -> StrokePerformance:
        """
        Aggregate stroke performance

        Args:
            sessions: Sessions data
            dominant_zones: Dominant zones data
            period_start: Period start date
            period_end: Period end date

        Returns:
            StrokePerformance
        """
        sessions_df = pd.DataFrame(sessions)
        stroke = sessions_df["style_name"].iloc[0]
        sessions_df = pd.DataFrame(sessions)
        total_distance, distance_counts = self._count_distance_meters(sessions_df['distance_meters'])
        performance_dict = {
            "stroke": stroke,
            "period_start": period_start,
            "period_end": period_end,
            "sessions_count": len(sessions),
            "medley_sessions_count": sessions_df["medley_style_name"].value_counts().to_dict(),
            "total_distance_meters": total_distance,
            "distance_sessions_count": distance_counts,
            "total_duration_seconds": sum(sessions_df["total_duration_seconds"]),
            "total_moving_duration": sum(sessions_df["moving_time_seconds"]),
            "total_calories": sum(sessions_df["calories_burned"]),
            "avg_calories": round(sessions_df["calories_burned"].mean()),
            "avg_heart_rate": round(sessions_df["avg_heart_rate"].mean()),
            "max_heart_rate": max(sessions_df["avg_heart_rate"]),
            "heart_rate_zone": {z["zone_type"]:z["total_seconds"] for z in dominant_zones},
            "pool_performance": {}
        }
        for pool_length, group in sessions_df.groupby("pool_length"):
            stroke_rate = group.loc[group["stroke_rate"]>0, "stroke_rate"]
            stroke_distance = group.loc[group["stroke_distance"]>0, "stroke_distance"]
            swolf_raw = group.loc[group["swolf_raw"]>0, "swolf_raw"]
            group_distance, group_distance_counts = self._count_distance_meters(group['distance_meters'])
            performance_dict["pool_performance"][pool_length] = PoolPerformance(**{
                "pool_length": pool_length,
                "sessions_count": len(group),
                "total_distance_meters": group_distance,
                "distance_sessions_count": group_distance_counts,
                "total_duration_seconds": sum(group["total_duration_seconds"]),
                "total_moving_duration": sum(group["moving_time_seconds"]),
                "avg_pace_seconds": round(group["avg_pace_seconds_per_100m"].mean(),1),
                "best_pace_seconds": min(group["avg_pace_seconds_per_100m"]),
                "avg_stroke_rate": round(stroke_rate.mean()) if not stroke_rate.empty else 0,
                "avg_stroke_distance_cm": round(stroke_distance.mean()) if not stroke_distance.empty else 0,
                "best_stroke_distance_cm": max(group["stroke_distance"]),
                "avg_swolf": round(swolf_raw.mean()) if not swolf_raw.empty else 0,
                "best_swolf": min(swolf_raw) if not swolf_raw.empty else 0,
                "swolf_trend": _swolf_trend(swolf_raw.tolist()),
                "pace_trend": _pace_trend(group["avg_pace_seconds_per_100m"].tolist())
            })
        
        return StrokePerformance(**performance_dict)     
    
    def _count_distance_meters(self, distance_series: pd.Series) -> tuple[int, dict[str, int]]:
        """
        Count distance meters and return a tuple of (total_distance_meters, distance_counts)
        
        Arg:
        distance_series: Series of distances

        Returns:
        total_distance_meters: Total distance meters
        distance_counts: Dictionary of distance counts
        """
        _copy = distance_series.dropna()
        total = sum(_copy)
        distance_counts = _copy.value_counts().to_dict()
        return total, distance_counts

    def get_training_type_performance(
        self,
        training_type_name: str,
        start_date: str,
        end_date: str
    ) -> TrainingTypePerformance:
        """
        Returns a complete, pre-interpreted performance picture for a training
        type over a given date range.

        args:
            training_type_name: Training type name
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
        Returns:
            TrainingTypePerformance
        Raises:
            ValueError: Invalid training type
        """
        training_type = self._query_training_type(training_type_name)  
        if not training_type:
            raise ValueError(f"Invalid training type: {training_type_name}")
        
        start_date = _normalize_date(start_date)
        end_date = _normalize_date(end_date)
        performance = TrainingTypePerformance(**{
            "training_type": training_type_name,
            "training_purpose": training_type.training_purpose,
            "training_category": training_type.activity_category,
            "period_start": start_date,
            "period_end": end_date,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "distance_sessions_count": {},
            "total_duration_seconds": 0,
            "total_moving_duration": 0,
            "total_calories": 0,
            "stroke_performances": []
        })
        conditions = [
            FactSwimTraining.training_type_id == training_type.training_type_id,
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        sessions = self._query_training_sessions(conditions)
        if sessions:
            group_by = [
                FactSwimTraining.style_id
            ]
            dominant_zones = self._query_dominant_zone(start_date, end_date, conditions, group_by)
            performance = self._agg_training_type_performance(sessions,dominant_zones,start_date,end_date)
        
        return performance
    
    def _query_training_type(self, training_type_name: str) -> DimTrainingTypes | None:
        """Query training type"""
        stmt = select(DimTrainingTypes).where(DimTrainingTypes.training_type_name == training_type_name)
        return self._reader.scalar(stmt)
    
    def _agg_training_type_performance(self, sessions: list[dict] | pd.DataFrame, 
                                       dominant_zones: list[dict],
                                       period_start: str,
                                       period_end: str) -> TrainingTypePerformance:
        """
        Aggregate training type performance
        """
        sessions_df = pd.DataFrame(sessions)
        total_distance_meters, distance_counts = self._count_distance_meters(sessions_df['distance_meters'])
        performance_dict = {
            "training_type": sessions_df["training_type_name"].iloc[0],
            "training_purpose": sessions_df["training_purpose"].iloc[0],
            "training_category": sessions_df["training_category"].iloc[0],
            "period_start": period_start,
            "period_end": period_end,
            "sessions_count": len(sessions),
            "total_distance_meters": total_distance_meters,
            "distance_sessions_count": distance_counts,
            "total_duration_seconds": sum(sessions_df["total_duration_seconds"]),
            "total_moving_duration": sum(sessions_df["moving_time_seconds"]),
            "total_calories": sum(sessions_df["calories_burned"]),
            "stroke_performances": []
        }
        for stroke, group in sessions_df.groupby("style_id"):
            stroke_zones = [z for z in dominant_zones if z["style_id"] == stroke]
            performance_dict["stroke_performances"].append(
                self._agg_stroke_performance(group, stroke_zones, 
                                             period_start, period_end)
            )
        
        return TrainingTypePerformance(**performance_dict)

    def get_training_plan_performance(
        self,
        training_plan_name: str,
        start_date: str | None = None,
        end_date: str | None = None
    ) -> TrainingPlanPerformance:
        """
        Returns a complete, pre-interpreted performance picture for a training
        plan over a given date range.

        Args:
            training_plan_name: Training plan name
            start_date: Start date (YYYY-MM-DD) or None for plan start date
            end_date: End date (YYYY-MM-DD) or None for plan end date or current date
        Returns:
            TrainingPlanPerformance
        Raises:
            ValueError: Invalid training plan
        """
        training_plan = self._query_training_plan(training_plan_name)
        if not training_plan:
            raise ValueError(f"Invalid training plan: {training_plan_name}")
        
        start_date = start_date or training_plan.start_date
        end_date = end_date or training_plan.end_date or datetime.now().strftime("%Y-%m-%d")
        start_date, end_date, days = _calculate_query_period_days(start_date, end_date)
        performance=TrainingPlanPerformance(**{
            "training_plan": training_plan_name,
            "plan_start_at": training_plan.start_date,
            "plan_end_at": training_plan.end_date,
            "plan_status": training_plan.plan_status,
            "plan_weeks": training_plan.weeks,
            "period_start": start_date,
            "period_end": end_date,
            "query_period_days": days,
            "training_weeks": 0,
            "training_days": 0,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "distance_sessions_count": {},
            "total_duration_seconds": 0.0,
            "total_moving_duration": 0.0,
            "total_calories": 0,
            "training_type_performances": []
        })
        conditions = [
            FactSwimTraining.training_plan_id == training_plan.training_plan_id,
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        sessions = self._query_training_sessions(conditions)
        if sessions:
            sessions_df = pd.DataFrame(sessions)
            total_distance_meters, distance_counts = self._count_distance_meters(sessions_df['distance_meters'])
            group_by = [
                FactSwimTraining.style_id,
                FactSwimTraining.training_type_id
            ]
            dominant_zones = self._query_dominant_zone(start_date, end_date, conditions, group_by)
            performance.training_weeks = sessions_df["week_of_year"].nunique()
            performance.training_days = sessions_df["full_date"].nunique()
            performance.sessions_count = len(sessions)
            performance.total_distance_meters = total_distance_meters
            performance.distance_sessions_count = distance_counts
            performance.total_duration_seconds = sum(sessions_df["total_duration_seconds"])
            performance.total_moving_duration = sum(sessions_df["moving_time_seconds"])
            performance.total_calories = sum(sessions_df["calories_burned"])
            for type_id, group in sessions_df.groupby("training_type_id"):
                type_zones = [z for z in dominant_zones if z["training_type_id"] == type_id]
                performance.training_type_performances.append(
                    self._agg_training_type_performance(group, type_zones, start_date, end_date)
                )

        return performance
    
    def _query_training_plan(self, training_plan_name: str) -> DimTrainingPlans | None:
        """Query training plan"""
        stmt = select(DimTrainingPlans).where(DimTrainingPlans.training_plan_name == training_plan_name)
        return self._reader.scalar(stmt)

    def _query_training_sessions(
        self,
        conditions: list = []
    ) -> list[dict]:
        """
        Returns a list of training sessions for a given conditions and date range.
        """
        stmt = select(
            FactSwimTraining.training_record_id,
            FactSwimTraining.style_id,
            FactSwimTraining.distance_meters,
            FactSwimTraining.total_duration_seconds,
            FactSwimTraining.moving_time_seconds,
            FactSwimTraining.avg_pace_seconds_per_100m,
            FactSwimTraining.stroke_count,
            FactSwimTraining.stroke_distance,
            FactSwimTraining.stroke_rate,
            FactSwimTraining.swolf_raw,
            FactSwimTraining.avg_heart_rate,
            FactSwimTraining.max_heart_rate,
            FactSwimTraining.calories_burned,
            FactSwimTraining.pool_length,
            DimDate.full_date,
            DimDate.week_of_year,
            DimSwimStyles.style_name,
            DimSwimCombinations.combination_name.label("medley_style_name"),
            DimTrainingTypes.training_type_id,
            DimTrainingTypes.training_type_name,
            DimTrainingTypes.training_purpose,
            DimTrainingTypes.activity_category.label("training_category"),
            DimTrainingPlans.training_plan_id,
            DimTrainingPlans.training_plan_name,
            DimTrainingPlans.start_date.label("plan_start_date"),
            DimTrainingPlans.end_date.label("plan_end_date"),
            DimTrainingPlans.plan_status,
            DimTrainingPlans.weeks.label("plan_weeks")
        ).select_from(FactSwimTraining).join(
            DimDate,
            FactSwimTraining.date_id == DimDate.date_id
        ).join(
            DimSwimStyles,
            FactSwimTraining.style_id == DimSwimStyles.style_id
        ).outerjoin(
            DimSwimCombinations,
            FactSwimTraining.medley_style_id == DimSwimCombinations.combination_id
        ).outerjoin(
            DimTrainingTypes,
            FactSwimTraining.training_type_id == DimTrainingTypes.training_type_id
        ).outerjoin(
            DimTrainingPlans,
            FactSwimTraining.training_plan_id == DimTrainingPlans.training_plan_id
        ).where(
            *conditions
        ).order_by(
            DimDate.full_date.asc()
        )
        result = []
        for row in self._reader.execute(stmt).mappings():
            result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result
    
    def _query_dominant_zone(
        self,
        start_date: str,
        end_date: str,
        conditions: list = [],
        group_by: list = []
    ) -> list[dict]:
        """
        Returns summary of heart rate zones for a given conditions and date range.
        """
        stmt = select(
            FactHeartRateZone.heart_rate_zone_type.label("zone_type"),
            func.sum(FactHeartRateZone.zone_cumulative_time_seconds).label("total_seconds"),
            *group_by
        ).select_from(FactHeartRateZone).join(
            FactSwimTraining,
            FactSwimTraining.training_record_id == FactHeartRateZone.training_record_id
        ).join(
            DimDate,
            FactSwimTraining.date_id == DimDate.date_id
        ).where(
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date,
            *conditions
        ).group_by(
            FactHeartRateZone.heart_rate_zone_type,
            *group_by
        )
        result = []
        for row in self._reader.execute(stmt).mappings():
            _r = {k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()}
            _r["total_seconds"] = round(_r["total_seconds"], 2)
            result.append(_r)

        return result
    
    def query_swimming_summary(
        self,
        summary_type: str, 
        start_date: str,
        end_date: str
    ) -> list[dict]:
        """
        查询游泳训练的周度或月度汇总数据。
        """
        if summary_type not in SUMMARY_TYPE_MAP:
            raise ValueError(f"Invalid summary type: {summary_type}! Valid options are: {', '.join(SUMMARY_TYPE_MAP.keys())}")
        
        conditions = {
            "weekly_summary": [
                AnaWeeklySummary.start_date >= start_date,
                AnaWeeklySummary.end_date <= end_date
            ],
            "monthly_summary": [
                AnaMonthlySummary.month_date >= start_date,
                AnaMonthlySummary.month_date <= end_date
            ]
        }
        excludes = {
            "weekly_summary": ["week_id","updated_at"],
            "monthly_summary": ["month_id","updated_at"]
        }
        model_class = SUMMARY_TYPE_MAP[summary_type]
        stmt = select(model_class).where(*conditions[summary_type])

        result = []
        for row in self._reader.scalars(stmt):
            result.append(row.to_dict(exclude=excludes[summary_type]))
        return result
    
    def get_swimming_records(self, start_date: str, end_date: str,
                             strokes: List[str] = None, 
                             filter_expr: Optional[List[Tuple[str, str, Any]]] = None,
                             limit: int = 0,
                             offset: int = 0
    ) -> tuple[list[dict], bool]:
        """
    获取游泳原始记录明细（每条训练的具体数据）
    
    参数说明：
    - start_date: 开始日期 YYYY-MM-DD
    - end_date: 结束日期 YYYY-MM-DD
    - stroke: 泳姿（自由泳/蛙泳/仰泳/蝶泳/混合泳），可多选
    - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]
        支持的字段名：distance, training_type, training_plan, pool_length
        支持的运算符：=, <, <=, >, >=
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
    - limit: 每页返回记录数，默认不限制
    - offset: 分页偏移量，默认0
    
    Returns:
        tuple[list[dict], bool]: (记录列表, 是否有更多数据)
        """
        conditions = [
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        if strokes:
            conditions.append(DimSwimStyles.style_name.in_(strokes))
        if filter_expr:
            conditions += self._get_extra_filter(filter_expr)
        
        stmt = select(
            DimDate.full_date.label("record_date"),
            FactSwimTraining.training_record_id.label("record_number"),
            FactSwimTraining.distance_meters,
            FactSwimTraining.total_duration_seconds.label("duration_seconds"),
            FactSwimTraining.moving_time_seconds,
            FactSwimTraining.rest_time_seconds,
            FactSwimTraining.avg_pace_seconds_per_100m,
            FactSwimTraining.stroke_count,
            FactSwimTraining.stroke_distance.label("stroke_distance_cm"),
            FactSwimTraining.stroke_rate,
            FactSwimTraining.swolf_raw.label("swolf"),
            FactSwimTraining.avg_heart_rate,
            FactSwimTraining.max_heart_rate,
            FactSwimTraining.calories_burned,
            FactSwimTraining.tss_seconds.label("TSS(s)"),
            FactSwimTraining.epoc.label("EPOC"),
            FactSwimTraining.pte.label("PTE"),
            FactSwimTraining.pool_length,
            FactSwimTraining.personal_feeling,
            DimSwimStyles.style_name,
            DimSwimCombinations.combination_name.label("medley_style"),
            DimTrainingTypes.training_type_name.label("training_type"),
            DimTrainingTypes.training_purpose,
            DimTrainingTypes.intensity_level.label("training_intensity"),
            DimTrainingPlans.training_plan_name.label("training_plan")
        ).select_from(FactSwimTraining).join(
            DimDate,
            FactSwimTraining.date_id == DimDate.date_id
        ).join(
            DimSwimStyles,
            FactSwimTraining.style_id == DimSwimStyles.style_id
        ).outerjoin(
            DimSwimCombinations,
            FactSwimTraining.medley_style_id == DimSwimCombinations.combination_id
        ).outerjoin(
            DimTrainingTypes,
            FactSwimTraining.training_type_id == DimTrainingTypes.training_type_id
        ).outerjoin(
            DimTrainingPlans,
            FactSwimTraining.training_plan_id == DimTrainingPlans.training_plan_id
        ).where(
            *conditions
        ).order_by(
            DimDate.full_date.asc()
        )
        
        # 分页
        if offset:
            stmt = stmt.offset(offset)
        if limit:
            # 多查一条用于判断是否有更多数据
            stmt = stmt.limit(limit + 1)

        result = []
        records = {}
        record_ids = []
        for row in self._reader.execute(stmt).mappings():
            _record_id = row.record_number
            record_ids.append(_record_id)
            records[_record_id] = {k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()}
        
        if not records:
            return [], False
        
        # 判断是否还有更多数据
        has_more = len(records) > limit
        if has_more:
            # 移除多查的那条
            for rid in list(records.keys())[limit:]:
                del records[rid]
            record_ids = record_ids[:limit]
        
        zone_distrubution = self._query_heart_rate_zone_distribution(record_ids)
        for id, row in records.items():
            row["heart_rate_zones"] = zone_distrubution.get(id, "")
            result.append(row)
        
        return result, has_more
    
    def _get_extra_filter(self, filter_expr: List[Tuple[str, str, Any]]) -> list:
        """
        获取额外过滤条件
        参数说明：
        - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]
        支持的字段名：distance, training_type, training_plan, pool_length
        支持的运算符：=, <, <=, >, >=
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
        """
        from ..db.utils import get_extra_filters

        column_map = {
            "distance": FactSwimTraining.distance_meters,
            "training_type": DimTrainingTypes.training_type_name,
            "training_plan": DimTrainingPlans.training_plan_name,
            "pool_length": FactSwimTraining.pool_length
        }
        return get_extra_filters(filter_expr, column_map)
    
    def _query_heart_rate_zone_distribution(self, training_record_ids: list[str]) -> dict[str,str]:
        """
        查询心率区间分布
        参数说明：
        - training_record_ids: 训练记录ID列表
        """
        stmt = select(FactHeartRateZone).where(
            FactHeartRateZone.training_record_id.in_(training_record_ids)
        )
        result = {}
        for row in self._reader.scalars(stmt):
            rid = row.training_record_id
            zone_type = row.heart_rate_zone_type.value \
                if isinstance(row.heart_rate_zone_type, Enum) \
                    else row.heart_rate_zone_type
            percentage = f"{row.zone_time_percentage}%"
            if rid not in result:
                result[rid] = f"{zone_type}:{percentage}"
            else:
                result[rid] += f",{zone_type}:{percentage}"
            
        return result
    
    def get_swimming_records_segments(self, record_ids: list[str],
                                      limit: int=20,
                                      offset: int = 0)-> tuple[list[dict], bool]:
        """
        根据游泳记录编号获取其详细分段信息记录

        Arg:
          - record_ids: list 游泳记录编号列表
          - limit: int 每次查询返回记录数
          - offset: int 查询记录的偏移量
        
        Returns:
          tuple[list[dict], bool]: (记录列表, 是否有更多数据)
        """
        stmt = select(FactSwimSegment).where(
            FactSwimSegment.training_record_id.in_(record_ids)
        ).order_by(
            FactSwimSegment.training_record_id.asc(),
            FactSwimSegment.segment_number.asc()
        )

        # 分页
        if offset:
            stmt = stmt.offset(offset)
        if limit:
            # 多查一条用于判断是否有更多数据
            stmt = stmt.limit(limit + 1)

        records = []
        for row in self._reader.scalars(stmt):
            records.append(row.to_dict(exclude=["segment_id", "created_at"]))
        
        # 判断是否还有更多数据
        has_more = len(records) > limit
       
        return records[:limit], has_more
        