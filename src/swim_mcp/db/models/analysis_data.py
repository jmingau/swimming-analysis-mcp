"""
Analysis data schema models
Contains analytical and summary tables for the analysis_data schema
"""
from sqlalchemy import (
    Column, String, Integer, Float, Date, DateTime, JSON,
    UniqueConstraint, Enum as SQLEnum, CHAR
)
from sqlalchemy.sql import func
from .base import AnalysisData
from ..enums import PoolLengthEnum


class AnaMonthlySummary(AnalysisData):
    """Monthly summary analysis"""
    __tablename__ = 'ana_monthly_summary'
    
    month_id = Column(Integer, primary_key=True, autoincrement=True, comment='月份ID')
    month_date = Column(Date, nullable=False, unique=True, comment='月份日期（存储每月1号），格式：YYYY-MM-01')
    total_sessions = Column(Integer, nullable=False, default=0, comment='训练次数')
    training_days = Column(Integer, nullable=False, default=0, comment='本月实际训练天数（有游泳记录的天数）')
    total_distance = Column(Integer, nullable=False, default=0, comment='训练距离,单位米')
    total_duration = Column(Float, nullable=False, comment='训练时长,单位秒')
    total_moving_duration = Column(Float, nullable=False, comment='总移动时间,单位秒（不包含休息时间）')
    total_calories = Column(Integer, comment='消耗卡路里,单位千卡')
    avg_heart_rate = Column(Integer, comment='平均心率(加权),单位BPM')
    avg_training_frequency_per_week = Column(Float, comment='平均每周训练频率（次/周）')
    max_interval_days = Column(Integer, comment='最长间隔天数（两次训练之间）')
    training_day_distribution = Column(JSON, comment='训练日分布')
    stroke_summary = Column(JSON, comment="泳姿分布 {泳姿: 距离或次数}")
    distance_sessions_distribution = Column(JSON, 
                                            comment='不同单次距离上的训练次数分布，格式 [{"distance_meters": 1000, "sessions": 2}, ...]，按距离降序')
    pace_trend_analysis = Column(String(250), comment='历史分析摘要：由大模型基于当月数据生成的配速趋势分析。此为历史快照，可能已过时。')
    progress_highlights = Column(String(250), comment='历史分析摘要：由大模型基于当月数据生成的进步亮点。此为历史快照，可能已过时。')
    existing_issues = Column(String(250), comment='历史分析摘要：由大模型基于当月数据生成的存在问题。此为历史快照，可能已过时。')
    analysis_generated_at = Column(DateTime, default=func.current_timestamp(), comment='分析生成时间')
    analysis_model_version = Column(String(50), comment='分析模型版本')
    updated_at = Column(DateTime, default=func.current_timestamp(), comment='更新时间')


class AnaWeeklySummary(AnalysisData):
    """Weekly summary analysis"""
    __tablename__ = 'ana_weekly_summary'
    __table_args__ = (
        UniqueConstraint('start_date', 'end_date', name='weekly_summary_start_date_end_date_key'),
    )
    
    week_id = Column(Integer, primary_key=True, autoincrement=True, comment='周ID')
    start_date = Column(Date, nullable=False, comment='开始日期，格式：YYYY-MM-DD')
    end_date = Column(Date, nullable=False, comment='结束日期，格式：YYYY-MM-DD')
    total_sessions = Column(Integer, nullable=False, default=0, comment='训练次数')
    total_distance = Column(Integer, nullable=False, default=0, comment='训练距离,单位米')
    total_duration = Column(Float, nullable=False, comment='总训练时长,单位秒')
    total_moving_duration = Column(Float, nullable=False, comment='总移动时间,单位秒（不包含休息时间）')
    avg_pace_sec_per_100m = Column(Float, comment='平均每百米配速（秒）=总移动时间 / (训练距离 / 100)')
    avg_heart_rate = Column(Float, comment='平均心率,单位BPM')
    training_days = Column(Integer, nullable=False, default=0, comment='本周有训练的天数（按实际周训练日数计算）')
    stroke_summary = Column(JSON, comment="泳姿分布 {泳姿: 距离或次数}")
    distance_sessions_distribution = Column(JSON, 
                                            comment='不同单次距离上的训练次数分布，格式 [{"distance_meters": 1000, "sessions": 2}, ...]，按距离降序')
    total_calories = Column(Integer, comment='消耗卡路里,单位千卡')
    updated_at = Column(DateTime, default=func.current_timestamp(), comment='更新时间')


class AnaPersonalBaselineMetrics(AnalysisData):
    """个人基准指标表 (Personal Best)
    仅统计 activity_category = '持续游' 的训练记录。
    混合泳仅统计 combination_name = '标准' 或者 is_official_medley = TRUE 的组合。
    """
    __tablename__ = 'ana_personal_baseline_metrics'
    __table_args__ = (
        UniqueConstraint('stroke', 'distance', 'pool_length', name='unique_measure'),
    )

    metric_id = Column(Integer, primary_key=True, autoincrement=True, comment='主键')
    stroke = Column(String(10), nullable=False, comment='泳姿名称')
    distance = Column(Integer, nullable=False, comment='基准距离(米)')
    pool_length = Column(
        # 保持与旧表一致的枚举定义，兼容已有数据库
        SQLEnum(PoolLengthEnum, native_enum=True,
                values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        comment=f"泳池长度,可选：{[e.value for e in PoolLengthEnum]}"
    )
    best_time_seconds = Column(Float, nullable=False, comment='最佳总用时（秒），含转身')
    best_time_date = Column(Date, nullable=False, comment='最佳用时日期')
    best_time_session_id = Column(CHAR(14), nullable=False, comment='最佳用时对应训练记录ID')
    best_pace_sec_per_100m = Column(Float, comment='该次最佳用时的平均配速(秒/100米)')
    best_swolf = Column(Integer, comment='该次最佳用时的SWOLF')
    best_time_training_type = Column(String(50), nullable=True,
                                     comment='创造最佳总用时的那次训练的类型名称，如"自由泳技术间歇（阈值）"')
    best_moving_time_seconds = Column(Float, nullable=False, comment='全局最佳移动时间（秒），可能与最佳总用时来源不同')
    best_moving_time_date = Column(Date, nullable=False, comment='创造最佳移动时间的日期')
    best_moving_time_session_id = Column(CHAR(14), nullable=False, comment='最佳移动对应的训练记录ID')
    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')
    updated_at = Column(DateTime, default=func.current_timestamp(), onupdate=func.current_timestamp(), comment='更新时间')


__all__ = [
    'AnaMonthlySummary',
    'AnaWeeklySummary',
    'AnaPersonalBaselineMetrics',
]