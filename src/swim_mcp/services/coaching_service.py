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
    AnaWeeklySummary,
    AnaPersonalBaselineMetrics
)
from ..db.enums import HeartZoneEnum, SegmentTypeEnum
from ..utils.metric_calculate import (
    compute_avg_pace_from_records,
    compute_avg_stroke_rate_from_records,
    compute_avg_stroke_distance_from_records,
    compute_avg_swolf_from_records,
    compute_best_pace_with_info,
    compute_best_stroke_distance_with_info,
    compute_best_swolf_with_info,
    compute_distance_distribution_from_records,
    compute_avg_heart_rate_from_records,
    compute_heart_rate_zone_pct,
    get_trend_with_confidence,
    get_hr_recovery_trend
)
from ..db.utils import get_extra_filters
from ..handlers.coaching import CoachingResponse
import pandas as pd


# ---------------------------------------------------------------------------
#  helpers
# ---------------------------------------------------------------------------
def _pace_trend(paces: pd.Series) -> str:
    """Simple linear trend over a list of pace values (lower = faster = better)"""
    _list = paces[paces>0].tolist()
    return get_trend_with_confidence(_list, metric_name="pace")["trend"]


def _swolf_trend(swolfs: pd.Series) -> str:
    """Simple linear trend over a list of swolf values (lower = better)"""
    _list = swolfs[swolfs>0].tolist()
    return get_trend_with_confidence(_list, metric_name="swolf")["trend"]


def _stroke_distance_trend(stroke_distances: pd.Series) -> str:
    """Simple linear trend over a list of stroke distance values (higher = better)"""
    _list = stroke_distances[stroke_distances>0].tolist()
    return get_trend_with_confidence(_list, metric_name="stroke_distance")["trend"]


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
        raise ValueError(f"输入的日期格式不支持: {datetime_str}！建议: YYYY-MM-DD")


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
    if start_date > end_date:
        raise ValueError(f"开始日期不能大于结束日期！{start_date} > {end_date}")
    
    # 计算天数差（包含结束日）
    delta = (end_date - start_date).days + 1
    
    return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"), delta


def _check_normalize_date_range(start_date: str, end_date: str) -> tuple[str, str]:
    start = _to_datetime(start_date).date()
    end = _to_datetime(end_date).date()
    if start > end:
        raise ValueError(f"开始日期不能大于结束日期！{start} > {end}")
    
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
# 池长技术指标（内嵌于泳姿表现）
@dataclass
class PoolTechMetrics:
    pool_length: str
    sessions_count: int
    total_distance_meters: int

    # --- 配速 ---
    avg_pace_sec_per_100m: Optional[float]   # 总时长/总距离×100
    best_pace_sec_per_100m: Optional[float]
    best_pace_date: Optional[str]
    best_pace_session_id: Optional[str]
    pace_trend: Optional[str]     # 如 "improving (-3.2s/100m)"

    # --- 划水效率 ---
    avg_stroke_rate: Optional[float]    # 总划次/总分钟
    avg_stroke_distance_cm: Optional[float]
    best_stroke_distance_cm: Optional[float]
    best_stroke_distance_date: Optional[str]
    best_stroke_distance_session_id: Optional[str]
    stroke_distance_trend: Optional[str]          # 新增，如 "improving (+5cm)"

    # --- SWOLF ---
    avg_swolf: Optional[int]   # 平均SWOLF值（先用简单取均值，后续可改为加权或分段平均）
    best_swolf: Optional[int]
    best_swolf_date: Optional[str]
    best_swolf_session_id: Optional[str]
    swolf_trend: Optional[str]   # 如 "improving (-2 points)"


# 泳姿表现数据
@dataclass
class StrokePerformance:
    query_period_start: str
    query_period_end: str
    stroke: str                            # 自由泳、蛙泳、蝶泳、仰泳、混合泳
    sessions_count: int
    total_distance_meters: int
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int

    # 该泳姿在不同单次距离上的训练次数分布
    distance_sessions_distribution: list[dict]
    # 格式：[{"distance_meters": 1000, "sessions": 2}, {"distance_meters": 400, "sessions": 1}]
    # 按 distance_meters 降序排列
    
    # 按池长拆分的技术指标
    by_pool: list[PoolTechMetrics]
    
    # 混合泳组成（仅 stroke="混合泳" 时非空）
    medley_compositions: Optional[list[dict]]
    # 每个元素：
    # {
    #   "combination_name": "自蛙 (125+25)",
    #   "description": "125米自由泳、25米蛙泳",
    #   "sessions_count": 4,
    #   "total_distance_meters": 4950
    # }


# 训练类型表现数据
@dataclass
class TrainingTypePerformance:
    query_period_start: str
    query_period_end: str
    training_type: str
    purpose: str
    category: str                          # 热身、练习、放松等
    sessions_count: int
    total_distance_meters: int
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int
    
    # 心率（整个训练类型的生理反应）
    avg_heart_rate: Optional[int]
    max_heart_rate: Optional[int]
    heart_rate_zone_pct: Optional[dict[str, float]]  # 各区百分比
    
    # 泳姿摘要（不嵌套完整 StrokePerformance）
    strokes_summary: list[dict]
    # 每个元素：
    # {
    #   "stroke": "仰泳",
    #   "sessions": 12,
    #   "distance": 1950,
    #   "avg_stroke_distance_cm": 175
    # }


# 训练计划表现数据
@dataclass
class TrainingPlanPerformance:
    training_plan: str
    plan_status: str
    plan_weeks: int
    
    # 查询上下文
    query_period_start: str
    query_period_end: str
    query_period_days: int
    training_weeks: int
    training_days: int
    
    # 总量摘要
    sessions_count: int
    total_distance_meters: int
    total_duration_seconds: float
    total_moving_duration: float
    total_calories: int
    
    # 训练类型摘要（不嵌套完整 TrainingTypePerformance）
    training_types: list[dict]
    # 每个元素：
    # {
    #   "type": "活动后放松",
    #   "purpose": "积极恢复",
    #   "category": "放松",
    #   "sessions": 14,
    #   "distance": 2150,
    #   "duration_seconds": 4838.2
    # }


SUMMARY_TYPE_MAP = {
    "monthly_summary": AnaMonthlySummary,
    "weekly_summary": AnaWeeklySummary
}


#---------------------------------------------------------------------------
# Coaching Service
#----------------------------------------------------------------------------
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
    ) -> CoachingResponse:
        """
        Returns a complete, pre-interpreted performance picture for one stroke
        over a given date range.

        Args:
            stroke: Swim style name
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
        Returns:
            CoachingResponse
        Raises:
            Exception
        """
        result = CoachingResponse(success=True, data=None, message=f"成功获取泳姿`{stroke}`的表现数据")
        swim_style = self._query_swim_style(stroke)
        if not swim_style:
            result.success = False
            result.message= f"没有可查询的泳姿: {stroke}"
            return result
        try:
            start_date, end_date = _check_normalize_date_range(start_date, end_date)
        except ValueError as e:
            result.success = False
            result.message = str(e)
            return result
        
        result.data = StrokePerformance(**{
            "query_period_start": start_date,
            "query_period_end": end_date,
            "stroke": stroke,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0.0,
            "total_moving_duration": 0.0,
            "total_calories": 0,
            "distance_sessions_distribution": [],
            "by_pool": [],
            "medley_compositions": None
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
            result.data = self._agg_stroke_performance(sessions,start_date,end_date)
        
        return result
    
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
    
    def _agg_stroke_performance(self, sessions: list[dict] | pd.DataFrame,
                                start_date: str, end_date: str) -> StrokePerformance:
        """
        Aggregate stroke performance

        Args:
            sessions: Sessions data
            start_date: Start date
            end_date: End date

        Returns:
            StrokePerformance
        """
        sessions_df = sessions if isinstance(sessions, pd.DataFrame) else pd.DataFrame(sessions)
        stroke = sessions_df["style_name"].iloc[0]
        total_distance, distance_counts = compute_distance_distribution_from_records(sessions_df)
        performance_dict = {
            "query_period_start": start_date,
            "query_period_end": end_date,
            "stroke": stroke,
            "sessions_count": len(sessions_df),
            "total_distance_meters": total_distance,
            "total_duration_seconds": round(float(sessions_df["total_duration_seconds"].sum()), 2),
            "total_moving_duration": round(float(sessions_df["moving_time_seconds"].sum()), 2),
            "total_calories": int(sessions_df["calories_burned"].sum()),
            "distance_sessions_distribution": distance_counts,
            "by_pool": self._agg_stroke_pool_metrics(sessions),
            "medley_compositions": None
        }
        if stroke == "混合泳":
            medley_compositions = []
            for combination, group in sessions_df.groupby("medley_style_name"):
                if not combination:
                    continue
                medley_compositions.append({
                    "combination_name": combination,
                    "description": group["medley_style_description"].iloc[0],
                    "sessions_count": len(group),
                    "total_distance_meters": int(group["distance_meters"].sum())
                })
            performance_dict["medley_compositions"] = medley_compositions
        
        return StrokePerformance(**performance_dict)
    
    def _agg_stroke_pool_metrics(self,
                               sessions: list[dict] | pd.DataFrame
                               ) -> list[PoolTechMetrics]:
        """
        Aggregate stroke pool metrics

        Args:
            sessions: Sessions data

        Returns:
            list[PoolTechMetrics]
        """
        sessions_df = sessions if isinstance(sessions, pd.DataFrame) else pd.DataFrame(sessions)
        results = []
        for pool_length, group in sessions_df.groupby("pool_length"):
            if group.empty:
                continue
            # 有效游泳记录过滤
            valid = group[(group["stroke_count"] > 0) | (group["swolf_raw"] > 0)]
            pool_metrics = {
                "pool_length": pool_length,
                "sessions_count": len(group),
                "total_distance_meters": int(group["distance_meters"].sum()),
                "avg_pace_sec_per_100m": compute_avg_pace_from_records(valid),
                "best_pace_sec_per_100m": None,
                "best_pace_date": None,
                "best_pace_session_id": None,
                "pace_trend": _pace_trend(valid["avg_pace_seconds_per_100m"]),
                "avg_stroke_rate": compute_avg_stroke_rate_from_records(valid),
                "avg_stroke_distance_cm": compute_avg_stroke_distance_from_records(valid),
                "best_stroke_distance_cm": None,
                "best_stroke_distance_date": None,
                "best_stroke_distance_session_id": None,
                "stroke_distance_trend": _stroke_distance_trend(valid["stroke_distance"]),
                "avg_swolf": compute_avg_swolf_from_records(valid, "swolf_raw"),
                "best_swolf": None,
                "best_swolf_date": None,
                "best_swolf_session_id": None,
                "swolf_trend": _swolf_trend(valid["swolf_raw"]),
            }
            best_pace = compute_best_pace_with_info(valid,
                                                         pace_col="avg_pace_seconds_per_100m",
                                                         id_col="training_record_id",
                                                         date_col="full_date")
            if best_pace:
                pool_metrics["best_pace_sec_per_100m"] = best_pace["value"]
                pool_metrics["best_pace_date"] = best_pace["date"]
                pool_metrics["best_pace_session_id"] = best_pace["session_id"]

            best_stroke_distance = compute_best_stroke_distance_with_info(valid,
                                                                     sd_col="stroke_distance",
                                                                     id_col="training_record_id",
                                                                     date_col="full_date")
            if best_stroke_distance:
                pool_metrics["best_stroke_distance_cm"] = best_stroke_distance["value"]
                pool_metrics["best_stroke_distance_date"] = best_stroke_distance["date"]
                pool_metrics["best_stroke_distance_session_id"] = best_stroke_distance["session_id"]

            best_swolf = compute_best_swolf_with_info(valid,
                                                         swolf_col="swolf_raw",
                                                         id_col="training_record_id",
                                                         date_col="full_date")
            if best_swolf:
                pool_metrics["best_swolf"] = best_swolf["value"]
                pool_metrics["best_swolf_date"] = best_swolf["date"]
                pool_metrics["best_swolf_session_id"] = best_swolf["session_id"]

            results.append(PoolTechMetrics(**pool_metrics))

        return results

    def get_training_type_performance(
        self,
        training_type_name: str,
        start_date: str,
        end_date: str
    ) -> CoachingResponse:
        """
        Returns a complete, pre-interpreted performance picture for a training
        type over a given date range.

        args:
            training_type_name: Training type name
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
        Returns:
            CoachingResponse
        Raises:
            Exception
        """
        result = CoachingResponse(success=True, data=None, message=f"成功获取训练类型`{training_type_name}`的表现数据")
        training_type = self._query_training_type(training_type_name)  
        if not training_type:
            result = CoachingResponse(success=False, data=None, message=f"无效的训练类型: {training_type_name}")
            return result
        try:
            start_date, end_date = _check_normalize_date_range(start_date, end_date)
        except ValueError as e:
            result = CoachingResponse(success=False, data=None, message=str(e))
            return result
        
        result.data = TrainingTypePerformance(**{
            "query_period_start": start_date,
            "query_period_end": end_date,
            "training_type": training_type_name,
            "purpose": training_type.training_purpose,
            "category": training_type.activity_category,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0.0,
            "total_moving_duration": 0.0,
            "total_calories": 0,
            "avg_heart_rate": None,
            "max_heart_rate": None,
            "heart_rate_zone_pct": None,
            "strokes_summary": []
        })
        conditions = [
            FactSwimTraining.training_type_id == training_type.training_type_id,
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        sessions = self._query_training_sessions(conditions)
        if sessions:
            dominant_zones = self._query_dominant_zone(start_date, end_date, conditions)
            result.data = self._agg_training_type_performance(sessions,dominant_zones,start_date,end_date)
        
        return result
    
    def _query_training_type(self, training_type_name: str) -> DimTrainingTypes | None:
        """Query training type"""
        stmt = select(DimTrainingTypes).where(DimTrainingTypes.training_type_name == training_type_name)
        return self._reader.scalar(stmt)
    
    def _agg_training_type_performance(self, sessions: list[dict] | pd.DataFrame, 
                                       dominant_zones: list[dict],
                                       start_date: str,
                                       end_date: str
                                      ) -> TrainingTypePerformance:
        """
        Aggregate training type performance
        """
        sessions_df = sessions if isinstance(sessions, pd.DataFrame) else pd.DataFrame(sessions)
        performance_dict = {
            "query_period_start": start_date,
            "query_period_end": end_date,
            "training_type": sessions_df["training_type_name"].iloc[0],
            "purpose": sessions_df["training_purpose"].iloc[0],
            "category": sessions_df["training_category"].iloc[0],
            "sessions_count": len(sessions),
            "total_distance_meters": int(sessions_df["distance_meters"].sum()),
            "total_duration_seconds": round(float(sessions_df["total_duration_seconds"].sum()), 2),
            "total_moving_duration": round(float(sessions_df["moving_time_seconds"].sum()), 2),
            "total_calories": int(sessions_df["calories_burned"].sum()),
            "avg_heart_rate": compute_avg_heart_rate_from_records(sessions_df),
            "max_heart_rate": int(sessions_df["max_heart_rate"].max()),
            "heart_rate_zone_pct": compute_heart_rate_zone_pct(dominant_zones),
            "strokes_summary": []
        }
        for stroke, group in sessions_df.groupby("style_name"):
            if group.empty:
                continue
            performance_dict["strokes_summary"].append(
                {
                    "stroke": stroke,
                    "sessions": len(group),
                    "distance": int(group["distance_meters"].sum()),
                    "avg_stroke_distance_cm": compute_avg_stroke_distance_from_records(group)
                }
            )
        
        return TrainingTypePerformance(**performance_dict)

    def get_training_plan_performance(
        self,
        training_plan_name: str,
        start_date: str | None = None,
        end_date: str | None = None
    ) -> CoachingResponse:
        """
        Returns a complete, pre-interpreted performance picture for a training
        plan over a given date range.

        Args:
            training_plan_name: Training plan name
            start_date: Start date (YYYY-MM-DD) or None for plan start date
            end_date: End date (YYYY-MM-DD) or None for plan end date or current date
        Returns:
            CoachingResponse
        Raises:
            Exception
        """
        result = CoachingResponse(success=True, data=None, message=f"成功获取训练计划`{training_plan_name}`的表现数据")
        training_plan = self._query_training_plan(training_plan_name)
        if not training_plan:
            result = CoachingResponse(success=False, data=None, message=f"无效的训练计划: {training_plan_name}")
            return result
        
        start_date = start_date or training_plan.start_date
        end_date = end_date or training_plan.end_date or datetime.now().strftime("%Y-%m-%d")
        try:
            start_date, end_date, days = _calculate_query_period_days(start_date, end_date)
        except ValueError as e:
            result = CoachingResponse(success=False, data=None, message=str(e))
            return result
        
        performance=TrainingPlanPerformance(**{
            "training_plan": training_plan_name,
            "plan_status": training_plan.plan_status,
            "plan_weeks": training_plan.weeks,
            "query_period_start": start_date,
            "query_period_end": end_date,
            "query_period_days": days,
            "training_weeks": 0,
            "training_days": 0,
            "sessions_count": 0,
            "total_distance_meters": 0,
            "total_duration_seconds": 0.0,
            "total_moving_duration": 0.0,
            "total_calories": 0,
            "training_types": []
        })
        conditions = [
            FactSwimTraining.training_plan_id == training_plan.training_plan_id,
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ]
        sessions = self._query_training_sessions(conditions)
        if sessions:
            sessions_df = pd.DataFrame(sessions)
            performance.training_weeks = sessions_df["week_of_year"].nunique()
            performance.training_days = sessions_df["full_date"].nunique()
            performance.sessions_count = len(sessions)
            performance.total_distance_meters = int(sessions_df["distance_meters"].sum())
            performance.total_duration_seconds = round(float(sessions_df["total_duration_seconds"].sum()), 2)
            performance.total_moving_duration = round(float(sessions_df["moving_time_seconds"].sum()), 2)
            performance.total_calories = int(sessions_df["calories_burned"].sum())
            for training_type, group in sessions_df.groupby("training_type_name"):
                if group.empty:
                    continue
                performance.training_types.append(
                    {
                        "type": training_type,
                        "purpose": group["training_purpose"].iloc[0],
                        "category": group["training_category"].iloc[0],
                        "sessions": len(group),
                        "distance": int(group["distance_meters"].sum()),
                        "duration_seconds": round(float(group["total_duration_seconds"].sum()), 2)
                    }
                )

        result.data = performance
        return result
    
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
            DimSwimCombinations.description.label("medley_style_description"),
            DimTrainingTypes.training_type_name,
            DimTrainingTypes.training_purpose,
            DimTrainingTypes.activity_category.label("training_category"),
            DimTrainingPlans.training_plan_name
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
        conditions: list = []
    ) -> dict[str, float]:
        """
        查询指定条件和日期范围内的心率区间汇总（秒数）。
        自动补全所有标准心率区间，缺失的区间返回 0.0
        """
        stmt = select(
            FactHeartRateZone.heart_rate_zone_type.label("zone_type"),
            func.sum(FactHeartRateZone.zone_cumulative_time_seconds).label("total_seconds")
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
            FactHeartRateZone.heart_rate_zone_type
        )

        # 用枚举定义初始化所有区间为 0.0，避免硬编码且名称始终保持一致
        result = {zone.value: 0.0 for zone in HeartZoneEnum}

        for row in self._reader.execute(stmt).mappings():
            zone_type = row["zone_type"]
            # str 基类 Enum 可以直接取 .value，也兼容已经返回字符串的情况
            zone_name = zone_type.value if isinstance(zone_type, HeartZoneEnum) else str(zone_type)
            total_sec = row["total_seconds"]
            if zone_name in result:
                result[zone_name] = round(float(total_sec or 0), 2)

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
            "weekly_summary": ["week_id"],
            "monthly_summary": ["month_id"]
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
        
        stmt = self._fetch_swim_records_query(conditions, [DimDate.full_date.asc()])
        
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
    
    def get_swim_records_by_ids(self, record_ids: list[str]) -> list[dict]:
        """
        根据记录编号列表精确查询游泳记录详情

        Args:
            record_ids: 训练记录编号列表，通常来自分页后的当前页 ID 子集（≤100）

        Returns:
            list[dict]: 记录列表，结构与 get_swimming_records 返回的单条记录一致
        """
        if not record_ids:
            return []

        CHUNK_SIZE = 100  # 与 page_size 上限一致，单次查询即可
        all_records = []

        for i in range(0, len(record_ids), CHUNK_SIZE):
            chunk_ids = record_ids[i:i + CHUNK_SIZE]
            conditions = [
                FactSwimTraining.training_record_id.in_(chunk_ids)
            ]
            stmt = self._fetch_swim_records_query(
                conditions,
                [FactSwimTraining.training_record_id.asc()]
            )

            rows = self._reader.execute(stmt).mappings()
            records = {}
            for row in rows:
                record_id = row["record_number"]
                records[record_id] = {
                    k: (v.value if isinstance(v, Enum) else v) for k, v in row.items()
                }

            # 获取心率区间分布
            if records:
                zone_distribution = self._query_heart_rate_zone_distribution(list(records.keys()))
                for rid, rec in records.items():
                    rec["heart_rate_zones"] = zone_distribution.get(rid, "")

            all_records.extend(records.values())

        return all_records
        
    def _fetch_swim_records_query(self, conditions: list, order_bys: list) -> select:
        """
        获取游泳原始记录查询语句

        Args:
            conditions: 查询条件列表
            order_bys: 排序字段列表

        Returns:
            select: 查询语句
        """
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
            FactSwimTraining.swolf_normalized_25m,
            FactSwimTraining.avg_heart_rate,
            FactSwimTraining.max_heart_rate,
            FactSwimTraining.calories_burned,
            FactSwimTraining.tss_seconds.label("TSS(s)"),
            FactSwimTraining.epoc.label("EPOC"),
            FactSwimTraining.pte.label("PTE"),
            FactSwimTraining.pool_length,
            FactSwimTraining.personal_feeling,
            FactSwimTraining.water_temperature.label("water_temperature_celsius"),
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
            *order_bys
        )
        return stmt
    
    def _get_extra_filter(self, filter_expr: List[Tuple[str, str, Any]]) -> list:
        """
        获取额外过滤条件
        参数说明：
        - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]
        支持的字段名：distance, training_type, training_plan, pool_length
        支持的运算符：=, <, <=, >, >=
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
        """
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
        # 去重，排序
        sorted_ids = sorted(set(record_ids))
        conditions = [
            FactSwimSegment.training_record_id.in_(sorted_ids),
            FactSwimSegment.segment_type != SegmentTypeEnum.IDLE.value
        ]
        select_columns = [
            FactSwimSegment.training_record_id.label("record_number"),
            FactSwimSegment.segment_start_time.label("start_time"),
            FactSwimSegment.segment_end_time.label("end_time"),
            FactSwimSegment.group_id.label("group_number"),
            FactSwimSegment.segment_number,
            FactSwimSegment.segment_type,
            FactSwimSegment.segment_distance_meters.label("segment_distance"),
            FactSwimSegment.segment_duration_seconds.label("segment_duration"),
            FactSwimSegment.segment_stroke.label("segment_swim_style"),
            FactSwimSegment.segment_swolf,
            FactSwimSegment.segment_stroke_count,
            FactSwimSegment.segment_stroke_rate,
            FactSwimSegment.segment_pace_seconds_per_100m.label("segment_avg_pace_per_100m"),
            FactSwimSegment.segment_stroke_distance_cm,
            FactSwimSegment.segment_avg_heart_rate.label("segment_heart_rate"),
            FactSwimSegment.segment_max_heart_rate.label("segment_max_heart_rate")
        ]
        stmt = self._fetch_swim_segments_query(select_columns, conditions)

        # 分页
        if offset:
            stmt = stmt.offset(offset)
        if limit:
            # 多查一条用于判断是否有更多数据
            stmt = stmt.limit(limit + 1)

        records = []
        for row in self._reader.execute(stmt).mappings():
            records.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        
        # 判断是否还有更多数据
        has_more = len(records) > limit
       
        return records[:limit], has_more
    
    def get_personal_baseline_metrics(
            self,
            strokes: list[str],
            pool_length: str = None,
            distance_expr: Tuple[str, Any] = None,
            limit: int=20,
            offset: int = 0) -> tuple[list[dict], bool, int]:
        """
        获取个人基线数据列表

        参数说明：
        - strokes: list 泳姿列表
        - pool_length: str 泳池长度
        - distance_expr: tuple 距离表达式，格式为 ("运算符", 值)，可选
            支持的运算符：=, <, <=, >, >=
            示例：(">=", 1500) or ("=", 200)
        - limit: int 每页返回记录数
        - offset: int 查询记录的偏移量
        """
        conditions = []
        # 分页
        if offset:
            conditions.append(AnaPersonalBaselineMetrics.metric_id >= offset)
        if strokes:
            conditions.append(AnaPersonalBaselineMetrics.stroke.in_(strokes))
        if pool_length:
            conditions.append(AnaPersonalBaselineMetrics.pool_length == pool_length)
        if distance_expr:
            op, val = distance_expr
            conditions += get_extra_filters([("distance",op,val)], AnaPersonalBaselineMetrics)

        stmt = select(AnaPersonalBaselineMetrics).where(
            *conditions
        ).order_by(
            AnaPersonalBaselineMetrics.metric_id.asc()
        )

        if limit:
            # 多查一条用于判断是否有更多数据
            stmt = stmt.limit(limit + 1)

        records = []
        next_offset = offset + 1
        for row in self._reader.scalars(stmt):
            records.append(row.to_dict(exclude=["metric_id", "created_at"]))
            next_offset = int(row.metric_id)
        
        # 判断是否还有更多数据
        has_more = len(records) > limit
       
        return records[:limit], has_more, next_offset
    
    def get_training_group_analysis(
        self, record_numbers: list[str], include_recovery: bool = True
    ) -> list[dict]:
        """训练分组分析：按 group_id 聚合分段数据并计算组间趋势。

        适用场景：
        - 间歇练习（有明确的分组和休息）
        - 持续游的分段表现
        - 无划臂练习中的分组

        Args:
            record_numbers: 训练记录编号列表
            include_recovery: 是否包含心率恢复数据
        """
        # ── 查询记录基本信息及分段数据 ──
        records = self._query_training_group_datas(record_numbers)

        results = []
        for record in records:
            training_type = record.get('training_type')
            training_intensity = record.get('training_intensity')
            swim_style = record.get('style_name')
            medley_style = record.get('medley_style')
            pool_length = record.get('pool_length')
            record_analysis = {
                            "record_number": record.get('record_number'),
                            "training_type": training_type,
                            "swim_style": swim_style,
                            "pool_length": pool_length
                        }
            if training_intensity:
                record_analysis['training_intensity'] = training_intensity
            if medley_style:
                record_analysis['medley_style'] = medley_style
                
            record_analysis.update(self._calculate_segment_group_analysis(record.get('swim_segments'), include_recovery))
            results.append(record_analysis)
            
        return results

    def _calculate_segment_group_analysis(self, segments: list[dict], include_recovery: bool = True) -> dict:
        """
        获取分段组分析数据
        :param segments: 分段数据
        :param include_recovery: 是否包含心率恢复
        :return: 分组分析数据
        """
        if not segments:
            return {'group_count': 0, 'groups': None, 'trends': None}
        
        segment_df = pd.DataFrame(segments)
        valid_group_mask = segment_df['group_number'] > 0
        valid_segments_df = segment_df[valid_group_mask]
        if valid_segments_df.empty:
            return {'group_count': 0, 'groups': None, 'trends': None}

        groups = []
        avg_swolfs = []
        avg_paces = []
        recovery_rates = []
        for group_no, group in valid_segments_df.groupby('group_number'):
            is_idle_group = group['segment_type'] == SegmentTypeEnum.IDLE.value
            idle_group = group[is_idle_group]
            exercise_group = group[~is_idle_group]
            exercise_max_hr = int(exercise_group['segment_max_heart_rate'].max())
            group_analysis = {
                "group_number": group_no,
                "distance_meters": int(exercise_group["segment_distance_meters"].sum()),
                "duration_seconds": round(float(exercise_group["segment_duration_seconds"].sum()), 1),
                "total_stroke_count": int(exercise_group["segment_stroke_count"].sum()),
                "avg_swolf": int(round(exercise_group["segment_swolf"].mean())),
                "avg_stroke_rate": compute_avg_stroke_rate_from_records(exercise_group, 'segment_stroke_count', 
                                                                        'segment_duration_seconds'),
                "avg_pace_sec_per_100m": compute_avg_pace_from_records(exercise_group, 'segment_distance_meters', 
                                                                       'segment_duration_seconds', 'segment_stroke_count'),
                "avg_stroke_distance_cm": compute_avg_stroke_distance_from_records(exercise_group, 'segment_distance_meters',
                                                                                   'segment_stroke_count'),
                "avg_heart_rate": compute_avg_heart_rate_from_records(exercise_group, 'segment_avg_heart_rate', 
                                                                      'segment_duration_seconds'),
                "max_heart_rate": exercise_max_hr,
                "min_heart_rate": int(exercise_group["segment_min_heart_rate"].min()),
            }
            if group_analysis["avg_swolf"]:
                avg_swolfs.append(group_analysis["avg_swolf"])
            if group_analysis["avg_pace_sec_per_100m"]:
                avg_paces.append(group_analysis["avg_pace_sec_per_100m"])

            if not include_recovery:
                groups.append(group_analysis)
                continue

            recovery = None
            if not idle_group.empty:
                # 使用计算恢复间歇的心率恢复率 = (rest_peak_hr - rest_min_hr)/rest_peak_hr
                rest_peak_hr = int(idle_group.iloc[0]['segment_max_heart_rate'])
                # Recovery HR: 空闲段的最低心率
                rest_min_hr = int(idle_group.iloc[0]['segment_min_heart_rate'])
                rest_duration = float(idle_group.iloc[0]['segment_duration_seconds'])
        
                # 计算恢复率
                recovery_rate = round(float((rest_peak_hr - rest_min_hr) / rest_peak_hr),4) if rest_peak_hr != 0 else 0.0
                recovery_bpm = int(rest_peak_hr - rest_min_hr) if rest_peak_hr != 0 else 0
                recovery = {
                    "recovery_window_seconds": round(rest_duration, 1),
                    "rest_peak_heart_rate": rest_peak_hr,
                    "rest_min_heart_rate": rest_min_hr,
                    "recovery_rate": recovery_rate,
                    'recovery_bpm': recovery_bpm,
                    "delayed_peak_detected": rest_peak_hr > exercise_max_hr,
                }
                recovery_rates.append(recovery_rate)
            group_analysis["recovery"] = recovery
            groups.append(group_analysis)

        # 趋势计算
        trends = {}
        if groups:
            if avg_paces:
                trends["pace"] = get_trend_with_confidence(avg_paces, metric_name="pace")["trend"]
            if avg_swolfs:
                trends["swolf"] = get_trend_with_confidence(avg_swolfs, metric_name="swolf")["trend"]
            if include_recovery:
                trends["recovery"] = get_hr_recovery_trend(recovery_rates)["trend"]

        return {
            "group_count": len(groups),
            "groups": groups,
            "trends": trends
        }

    def _fetch_swim_segments_query(self, select_columns: list, conditions: list) -> select:
        """
        获取查询语句
        :param select_columns: 查询字段
        :param conditions: 查询条件
        :return: select
        """
        stmt = select(
            *select_columns
        ).where(
            *conditions
        ).order_by(
            FactSwimSegment.training_record_id.asc(),
            FactSwimSegment.segment_number.asc()
        )

        return stmt

    def _query_training_group_datas(self, training_record_ids: list) -> list[dict]:
        """
        查询分组分析需要的数据（包括会话和分段数据）

        :param training_record_ids: 训练记录ID列表
        :return: 训练记录ID对应的数据，格式：{record_number: {data}}
        """
        # 去重
        record_numbers = list(set(training_record_ids))
        stmt = select(
                    FactSwimTraining.training_record_id.label("record_number"),
                    FactSwimTraining.pool_length,
                    DimSwimStyles.style_name,
                    DimSwimCombinations.combination_name.label("medley_style"),
                    DimTrainingTypes.training_type_name.label("training_type"),
                    DimTrainingTypes.training_purpose,
                    DimTrainingTypes.intensity_level.label("training_intensity")
                ).select_from(FactSwimTraining).join(
                    DimSwimStyles,
                    FactSwimTraining.style_id == DimSwimStyles.style_id
                ).outerjoin(
                    DimSwimCombinations,
                    FactSwimTraining.medley_style_id == DimSwimCombinations.combination_id
                ).outerjoin(
                    DimTrainingTypes,
                    FactSwimTraining.training_type_id == DimTrainingTypes.training_type_id
                ).where(
                    FactSwimTraining.training_record_id.in_(record_numbers)
                ).order_by(
                    FactSwimTraining.training_record_id.asc()
                )

        records = {}
        for row in self._reader.execute(stmt).mappings():
            record_id = row["record_number"]
            records[record_id] = {
                k: (v.value if isinstance(v, Enum) else v) for k, v in row.items()
            }
            records[record_id]["swim_segments"] = []

        if records:
            select_columns = [
                FactSwimSegment.training_record_id.label("record_number"),
                FactSwimSegment.segment_type,
                FactSwimSegment.group_id.label("group_number"),
                FactSwimSegment.segment_number,
                FactSwimSegment.segment_duration_seconds,
                FactSwimSegment.segment_distance_meters,
                FactSwimSegment.segment_stroke_count,
                FactSwimSegment.segment_swolf,
                FactSwimSegment.segment_avg_heart_rate,
                FactSwimSegment.segment_max_heart_rate,
                FactSwimSegment.segment_min_heart_rate
            ]
            conditions = [
                FactSwimSegment.training_record_id.in_(record_numbers)
            ]
            stmt = self._fetch_swim_segments_query(select_columns, conditions)
            for row in self._reader.execute(stmt).mappings():
                record_id = row["record_number"]
                records[record_id]["swim_segments"].append({
                    k: (v.value if isinstance(v, Enum) else v) for k, v in row.items()
                })

        return records.values()