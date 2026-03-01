"""
Analysis data schema models
Contains analytical and summary tables for the analysis_data schema
"""
from sqlalchemy import (
    Column, String, Integer, Float, Date, DateTime, JSON,
    Numeric, UniqueConstraint, Enum as SQLEnum
)
from sqlalchemy.sql import func
from . import AnalysisData
from ..enums import PoolLengthEnum, FeelingType, ProgressTrendType


class AnaMonthlySummary(AnalysisData):
    """Monthly summary analysis"""
    __tablename__ = 'ana_monthly_summary'
    
    month_id = Column(Integer, primary_key=True, autoincrement=True)
    month_date = Column(Date, nullable=False, unique=True)
    total_sessions = Column(Integer, nullable=False, default=0)
    total_distance = Column(Integer, nullable=False, default=0)
    total_duration = Column(Float, nullable=False)
    stroke_distance_distribution = Column(JSON)
    stroke_sessions_distribution = Column(JSON)
    main_stroke_avg_pace = Column(JSON)
    pace_trend_analysis = Column(String(250))
    avg_training_frequency = Column(Numeric(5, 2))
    max_interval_days = Column(Integer)
    training_day_distribution = Column(JSON)
    main_stroke_technical_indicators = Column(JSON)
    progress_highlights = Column(String(250))
    existing_issues = Column(String(250))
    updated_at = Column(DateTime, default=func.current_timestamp())


class AnaWeeklySummary(AnalysisData):
    """Weekly summary analysis"""
    __tablename__ = 'ana_weekly_summary'
    __table_args__ = AnalysisData._get_table_args(
        UniqueConstraint('start_date', 'end_date', name='weekly_summary_start_date_end_date_key'),
    )
    
    week_id = Column(Integer, primary_key=True, autoincrement=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    total_sessions = Column(Integer, nullable=False, default=0)
    total_distance = Column(Integer, nullable=False, default=0)
    total_duration = Column(Float, nullable=False)
    avg_pace = Column(Float)
    avg_heart_rate = Column(Float)
    training_frequency = Column(Integer, nullable=False, default=0)
    main_stroke_distribution = Column(JSON)
    total_calories = Column(Integer)


class AnaPersonalBaselineMetrics(AnalysisData):
    """Personal baseline metrics"""
    __tablename__ = 'ana_personal_baseline_metrics'
    __table_args__ = AnalysisData._get_table_args(
        UniqueConstraint('stroke', 'distance', 'pool_length', name='unique_measure'),
    )
    
    metric_id = Column(Integer, primary_key=True, autoincrement=True)
    stroke = Column(String(20), nullable=False)
    distance = Column(Integer, nullable=False)
    pool_length = Column(SQLEnum(PoolLengthEnum, native_enum=True,
                                 values_callable=lambda e: [m.value for m in e]),
                                nullable=False)
    best_time_seconds = Column(Float)
    best_time_date = Column(Date)
    best_swolf_value = Column(Integer)
    best_heart_rate_efficiency = Column(Float)
    recent_performance_time = Column(Float)
    recent_performance_date = Column(Date)
    recent_performance_feeling = Column(SQLEnum(FeelingType, native_enum=True,
                                                values_callable=lambda e: [m.value for m in e]))
    progress_trend = Column(SQLEnum(ProgressTrendType, native_enum=True,
                                    values_callable=lambda e: [m.value for m in e]))
    next_target_seconds = Column(Float)
    next_target_type = Column(String(20))
    target_set_date = Column(Date)
    total_training_sessions = Column(Integer, default=0)
    updated_at = Column(DateTime, default=func.current_timestamp())


__all__ = [
    'AnaMonthlySummary',
    'AnaWeeklySummary',
    'AnaPersonalBaselineMetrics',
]