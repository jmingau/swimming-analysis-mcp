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
from ..db.models.processed_data import (
    DimDate,
    DimSwimStyles,
    DimTrainingTypes,
    DimTrainingPlans,
    DimSwimCombinations,
    FactSwimTraining,
    FactHeartRateZone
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


# ---------------------------------------------------------------------------
# Coaching Service
# ---------------------------------------------------------------------------
@dataclass
class PoolPerformance:
    sessions_count: int
    total_distance_meters: int
    total_duration_seconds: float
    avg_pace_seconds: float
    best_pace_seconds: float
    avg_strote_rate: int
    avg_stroke_distance: int
    best_stroke_distance: int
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
    total_distance_meters: int
    total_duration_seconds: float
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
    total_duration_seconds: float
    total_calories: int
    stroke_performances: list[StrokePerformance]


@dataclass
class TrainingPlanPerformance:
    training_plan: str
    plan_start_at: str  #计划开始时间
    plan_end_at: str  #计划结束时间
    plan_status: str
    plan_weeks: str  #计划周数
    period_start: str  #查询开始日期
    period_end: str  #查询结束日期
    period_weeks: int  #查询阶段周数
    period_days: int  #查询阶段天数
    sessions_count: int
    total_distance_meters: int
    total_duration_seconds: float
    total_calories: int
    training_type_performances: list[TrainingTypePerformance]


class CoachingService:
    """
    CoachingService provides a thin wrapper around the underlying database.
    """
    def __init__(self, reader: Session):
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
        
        performance = StrokePerformance(**{
            "stroke": stroke,
            "period_start": start_date,
            "period_end": end_date,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0,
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
        """
        stmt = select(DimSwimStyles).where(DimSwimStyles.style_name == stroke)
        return self._reader.scalar(stmt)
    
    def _agg_stroke_performance(self, sessions: list[dict] | pd.DataFrame,
                                dominant_zones: list[dict],
                                period_start: str,
                                period_end: str) -> StrokePerformance:
        """
        Aggregate stroke performance
        """
        sessions_df = pd.DataFrame(sessions)
        performance_dict = {
            "stroke": sessions_df["style_name"].iloc[0],
            "period_start": period_start,
            "period_end": period_end,
            "sessions_count": len(sessions),
            "total_distance_meters": sum(sessions_df["distance_meters"]),
            "total_duration_seconds": sum(sessions_df["total_duration_seconds"]),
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
            performance_dict["pool_performance"][pool_length] = PoolPerformance(**{
                "sessions_count": len(group),
                "total_distance_meters": sum(group["distance_meters"]),
                "total_duration_seconds": sum(group["total_duration_seconds"]),
                "avg_pace_seconds": round(group["avg_pace_seconds_per_100m"].mean(),1),
                "best_pace_seconds": min(group["avg_pace_seconds_per_100m"]),
                "avg_strote_rate": round(stroke_rate.mean()) if not stroke_rate.empty else 0,
                "avg_stroke_distance": round(stroke_distance.mean()) if not stroke_distance.empty else 0,
                "best_stroke_distance": max(group["stroke_distance"]),
                "avg_swolf": round(swolf_raw.mean()) if not swolf_raw.empty else 0,
                "best_swolf": min(swolf_raw) if not swolf_raw.empty else 0,
                "swolf_trend": _swolf_trend(swolf_raw.tolist()),
                "pace_trend": _pace_trend(group["avg_pace_seconds_per_100m"].tolist())
            })
        
        return StrokePerformance(**performance_dict)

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
        
        performance = TrainingTypePerformance(**{
            "training_type": training_type_name,
            "training_purpose": training_type.training_purpose,
            "training_category": training_type.activity_category,
            "period_start": start_date,
            "period_end": end_date,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0,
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
        performance_dict = {
            "training_type": sessions_df["training_type_name"].iloc[0],
            "training_purpose": sessions_df["training_purpose"].iloc[0],
            "training_category": sessions_df["training_category"].iloc[0],
            "period_start": period_start,
            "period_end": period_end,
            "sessions_count": len(sessions),
            "total_distance_meters": sum(sessions_df["distance_meters"]),
            "total_duration_seconds": sum(sessions_df["total_duration_seconds"]),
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
        
        performance=TrainingPlanPerformance(**{
            "training_plan": training_plan_name,
            "plan_start_at": training_plan.start_date,
            "plan_end_at": training_plan.end_date,
            "plan_status": training_plan.plan_status,
            "plan_weeks": training_plan.weeks,
            "period_start": start_date,
            "period_end": end_date,
            "period_weeks": 0,
            "period_days": 0,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0.0,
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
            group_by = [
                FactSwimTraining.style_id,
                FactSwimTraining.training_type_id
            ]
            dominant_zones = self._query_dominant_zone(start_date, end_date, conditions, group_by)
            performance.period_weeks = sessions_df["week_of_year"].nunique()
            performance.period_days = sessions_df["full_date"].nunique()
            performance.sessions_count = len(sessions)
            performance.total_distance_meters = sum(sessions_df["distance_meters"])
            performance.total_duration_seconds = sum(sessions_df["total_duration_seconds"])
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
            result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})

        return result
