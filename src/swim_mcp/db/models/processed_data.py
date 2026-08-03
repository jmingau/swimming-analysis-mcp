"""
Processed data schema models
Contains dimension and fact tables for the processed_data schema
"""
from sqlalchemy import (
    Column, String, Integer, Float, Date, DateTime, Boolean, 
    SmallInteger, CheckConstraint, UniqueConstraint, JSON,
    Index, Enum as SQLEnum, CHAR, BigInteger
)
from .base import ProcessedData
from ..enums import (
    SeasonEnum, DifficultyEnum, PoolLengthEnum, SegmentTypeEnum,
    HeartZoneEnum, IntensityEnum, PurposeEnum, ActivityCategoryEnum,
    TrainPlanStatuEnum, RawDataSourceEnum, ScheduleStatusEnum
)
from datetime import date, datetime


# ============================================
# Dimension Tables
# ============================================

class DimDate(ProcessedData):
    """Date dimension table"""
    __tablename__ = 'dim_date'
    __table_args__ = (
        UniqueConstraint('full_date', name='dim_date_full_date_key'),
        CheckConstraint('week_of_year >= 1 AND week_of_year <= 53', name='dim_date_week_of_year_check'),
        CheckConstraint('quarter >= 1 AND quarter <= 4', name='dim_date_quarter_check'),
        CheckConstraint('day_of_week >= 1 AND day_of_week <= 7', name='dim_date_day_of_week_check'),
        CheckConstraint('day_of_month >= 1 AND day_of_month <= 31', name='dim_date_day_of_month_check'),
        CheckConstraint('month >= 1 AND month <= 12', name='dim_date_month_check'),
    )
    
    date_id = Column(Integer, primary_key=True, autoincrement=True, comment='日期ID')
    full_date = Column(Date, nullable=False, comment='日期,格式：YYYY-MM-DD')
    year = Column(SmallInteger, nullable=False, comment='年')
    quarter = Column(SmallInteger, nullable=False, comment='季度')
    month = Column(SmallInteger, nullable=False, comment='月份')
    month_name = Column(String(10), nullable=False, comment='月份名称')
    week_of_year = Column(SmallInteger, nullable=False, comment='于年的周数')
    day_of_month = Column(SmallInteger, nullable=False, comment='日期的月份中的第几天')
    day_of_week = Column(SmallInteger, nullable=False, comment='星期几,1-7')
    weekday_name = Column(String(10), nullable=False, comment='星期名称')
    is_weekend = Column(Boolean, nullable=False, comment='是否周末')
    season = Column(SQLEnum(SeasonEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"季节,可选：{[e.value for e in SeasonEnum]}")
    training_phase = Column(String(20), comment='训练阶段')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')

    @classmethod
    def create_raw_data(cls, full_date: date) -> dict:
        """Create date raw data by full date"""
        _WEEKDAY_NAMES_ZH = {
            1: "星期一", 2: "星期二", 3: "星期三",
            4: "星期四", 5: "星期五", 6: "星期六", 7: "星期日",
        }
        _SEASON_NAMES_ZH = {
            1: SeasonEnum.WINTER, 2: SeasonEnum.WINTER, 12: SeasonEnum.WINTER, 
            3: SeasonEnum.SPRING, 4: SeasonEnum.SPRING, 5: SeasonEnum.SPRING,
            6: SeasonEnum.SUMMER, 7: SeasonEnum.SUMMER, 8: SeasonEnum.SUMMER,
            9: SeasonEnum.AUTUMN, 10: SeasonEnum.AUTUMN, 11: SeasonEnum.AUTUMN,
        }
        _, week, week_day = full_date.isocalendar()
        month = full_date.month
        return {
            'full_date': full_date,
            'year': full_date.year,
            'quarter': (month - 1) // 3 + 1,
            'month': month,
            'month_name': full_date.strftime('%B'),
            'week_of_year': week,
            'day_of_month': full_date.day,
            'day_of_week': week_day,
            'weekday_name': _WEEKDAY_NAMES_ZH[week_day],
            'is_weekend': week_day in [6, 7],
            'season': _SEASON_NAMES_ZH[month]
        }


class DimSwimCombinations(ProcessedData):
    """Swim combinations dimension table"""
    __tablename__ = 'dim_swim_combinations'
    __table_args__ = (
        UniqueConstraint('combination_name', name='dim_swim_combinations_combination_name_key'),
    )
    
    combination_id = Column(Integer, primary_key=True, autoincrement=True, comment='组合ID')
    combination_name = Column(String(50), nullable=False, comment='组合名称')
    is_official_medley = Column(Boolean, nullable=False, default=False,
                                comment='是否为标准混合泳组合，TRUE 表示标准，FALSE 表示自定义练习组合')
    description = Column(String(200), comment='描述')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class DimSwimStyles(ProcessedData):
    """Swim styles dimension table"""
    __tablename__ = 'dim_swim_styles'
    __table_args__ = (
        UniqueConstraint('style_name', name='dim_swim_styles_style_name_key'),
    )
    
    style_id = Column(String(24), primary_key=True, comment='泳姿ID')
    style_name = Column(String(20), nullable=False, comment='泳姿名称')
    standard_stroke_distance = Column(SmallInteger, comment='标准泳姿距离,单位米')
    min_standard_stroke_rate = Column(SmallInteger, comment='标准泳姿最小心率,单位BPM')
    max_standard_stroke_rate = Column(SmallInteger, comment='标准泳姿最高心率,单位BPM')
    min_standard_heart_rate = Column(SmallInteger, comment='标准泳姿最心 HR,单位BPM')
    max_standard_heart_rate = Column(SmallInteger, comment='标准泳姿最高 HR,单位BPM')
    technical_description = Column(String(250), comment='技术描述')
    difficulty_level = Column(SQLEnum(DifficultyEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]),
                            comment=f"难度等级,可选：{[e.value for e in DifficultyEnum]}")
    created_at = Column(DateTime, default=datetime.now)


class DimTrainingTypes(ProcessedData):
    """Training types dimension table"""
    __tablename__ = 'dim_training_types'
    __table_args__ = (
        UniqueConstraint('training_type_name', name='dim_training_types_training_type_name_key'),
    )
    
    training_type_id = Column(Integer, primary_key=True, autoincrement=True, comment='训练类型ID')
    training_type_name = Column(String(50), nullable=False, comment='训练类型名称')
    activity_category = Column(SQLEnum(ActivityCategoryEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]),
                            comment=f"活动类别,可选：{[e.value for e in ActivityCategoryEnum]}")
    training_purpose = Column(SQLEnum(PurposeEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]),
                            comment=f"训练目的,可选：{[e.value for e in PurposeEnum]}")
    standard_rest_time = Column(String, comment="标准休息时间范围")
    intensity_level = Column(SQLEnum(IntensityEnum, native_enum=True,
                                     values_callable=lambda e: [m.value for m in e]),
                            comment=f"强度等级,可选：{[e.value for e in IntensityEnum]}",)
    target_heart_rate_range = Column(String(100), comment="目标心率范围,格式：最小心率-最大心率")
    typical_distance_range = Column(String(100), comment="标准距离范围,格式：最小距离-最大距离")
    description = Column(String(250), comment='描述')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class DimTrainingPlans(ProcessedData):
    """Training plans dimension table"""
    __tablename__ = 'dim_training_plans'
    __table_args__ = (
        UniqueConstraint('training_plan_name', name='dim_training_plans_training_plan_name_key'),
    )
    
    training_plan_id = Column(Integer, primary_key=True, autoincrement=True, comment='训练计划ID')
    training_plan_name = Column(String(50), nullable=False, comment='训练计划名称')
    plan_status = Column(SQLEnum(TrainPlanStatuEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]),
                            comment=f"计划状态,可选：{[e.value for e in TrainPlanStatuEnum]}")
    start_date = Column(Date, comment="计划开始日期")
    end_date = Column(Date, comment='计划结束日期')
    weeks = Column(String(10), comment="计划周数")
    description = Column(String(2500), comment='计划内容')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now, 
                        onupdate=datetime.now,comment='更新时间')


class DimHeartRateZones(ProcessedData):
    """Heart rate zones dimension table"""
    __tablename__ = 'dim_heart_rate_zones'
    
    zone_id = Column(Integer, primary_key=True, autoincrement=True, comment='心率区间ID')
    zone_name = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                               values_callable=lambda e: [m.value for m in e]), 
                               nullable=False,
                    comment=f"心率区间名称,可选：{[e.value for e in HeartZoneEnum]}")
    heart_rate_min = Column(SmallInteger, default=0, comment='心率区间最小值,单位BPM')
    heart_rate_max = Column(SmallInteger, default=999, comment="心率区间最大值,单位BPM")
    description = Column(String(100), comment="描述")
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


# ============================================
# Fact Tables
# ============================================

class FactSwimTraining(ProcessedData):
    """Swim training fact table"""
    __tablename__ = 'fact_swim_training'
    __table_args__ = (
        CheckConstraint('distance_meters >= 0', name='chk_distance'),
        CheckConstraint('total_duration_seconds > 0', name='chk_duration'),
        CheckConstraint('min_heart_rate <= avg_heart_rate AND avg_heart_rate <= max_heart_rate AND min_heart_rate >= 40 AND max_heart_rate <= 220', name='chk_heart_rate'),
        CheckConstraint('water_temperature >= 10 AND water_temperature <= 40', name='chk_temperature'),
        Index('idx_date', 'date_id'),
    )
    
    training_record_id = Column(CHAR(14), primary_key=True, autoincrement=False, comment='训练记录ID')
    date_id = Column(Integer, nullable=False, default=0, comment='日期ID')
    training_type_id = Column(Integer, nullable=False, default=0, comment='训练类型ID')
    training_plan_id = Column(Integer, nullable=False, default=0, comment='训练计划ID')
    style_id = Column(String(24), nullable=False, comment='泳姿ID')
    medley_style_id = Column(Integer, nullable=False, default=0, comment='混合泳姿ID')
    distance_meters = Column(Integer, nullable=False, comment='距离,单位米')
    total_duration_seconds = Column(Float, nullable=False, comment='总时长,单位秒')
    avg_pace_seconds_per_100m = Column(Float, comment='平均配速,单位秒/100米')
    swolf_raw = Column(SmallInteger, comment='原始SWOLF值')
    swolf_normalized_25m = Column(SmallInteger, comment='25米标准SWOLF值')
    avg_heart_rate = Column(SmallInteger, comment='平均心率,单位BPM')
    max_heart_rate = Column(SmallInteger, comment='最大心率,单位BPM')
    min_heart_rate = Column(SmallInteger, comment='最小心率,单位BPM')
    stroke_count = Column(SmallInteger, comment='泳姿次数')
    stroke_rate = Column(SmallInteger, comment='泳姿频率,单位每秒')
    stroke_distance = Column(SmallInteger, comment='泳姿距离,单位米')
    calories_burned = Column(SmallInteger, comment='消耗卡路里,单位千卡')
    water_temperature = Column(SmallInteger, comment='水温,单位摄氏度')
    moving_time_seconds = Column(Float, comment='运动时间,单位秒')
    rest_time_seconds = Column(Float, comment='休息时间,单位秒')
    tss_seconds = Column(SmallInteger, comment='TSS,训练压力分数')
    epoc = Column(SmallInteger, comment='EPOC,运动后过量氧耗')
    pte = Column(Float, comment='PTE,泳池训练效果/表现')
    pool_length = Column(SQLEnum(PoolLengthEnum, native_enum=True,
                                 values_callable=lambda e: [m.value for m in e]), 
                                 nullable=False,
                                 comment=f"泳池长度,可选：{[e.value for e in PoolLengthEnum]}")
    personal_feeling = Column(String(200), comment="个人感觉")
    anomaly_flags = Column(JSON, default=list, comment='数据异常标签')
    source_from = Column(SQLEnum(RawDataSourceEnum, native_enum=True,
                                 values_callable=lambda e: [m.value for m in e]),
                                 default=RawDataSourceEnum.MANUAL,
                                 nullable=False,
                                 comment=f"原始数据来源（自动解析/手动上传）,可选：{[e.value for e in RawDataSourceEnum]}")
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now,
                        comment='更新时间')


class FactSwimSegment(ProcessedData):
    """Swim segment fact table"""
    __tablename__ = 'fact_swim_segment'
    __table_args__ = (
        CheckConstraint('segment_distance_meters >= 0', name='chk_segment_distance'),
        CheckConstraint('segment_duration_seconds >= 0', name='chk_segment_duration'),
        CheckConstraint('segment_number > 0', name='chk_segment_number'),
    )
    
    segment_id = Column(Integer, primary_key=True, autoincrement=True, comment='泳段ID')
    training_record_id = Column(CHAR(14), nullable=False, comment='训练记录ID')
    segment_start_time = Column(DateTime, comment='分段开始日期,格式：YYYY-MM-DD HH:MM:SS')  # 新增
    segment_end_time = Column(DateTime, comment='分段结束日期,格式：YYYY-MM-DD HH:MM:SS')   # 新增
    group_id = Column(SmallInteger, comment='训练组编号')  # 训练组编号（新增）
    segment_number = Column(Integer, nullable=False, comment='泳段编号')
    segment_type = Column(SQLEnum(SegmentTypeEnum, native_enum=True,
                                  values_callable=lambda e: [m.value for m in e]),
                        comment=f"泳段类型（基本/手动）,可选：{[e.value for e in SegmentTypeEnum]}")
    segment_stroke = Column(String(50), comment='泳姿')
    segment_distance_meters = Column(SmallInteger, comment='泳段距离,单位米')
    segment_duration_seconds = Column(Float, comment='泳段时长,单位秒')
    segment_pace_seconds_per_100m = Column(Float, comment='泳段配速,单位秒/100米')
    segment_swolf = Column(SmallInteger, comment='泳段SWOLF值')
    segment_stroke_count = Column(SmallInteger, comment='泳段划水次数')  # 新增
    segment_stroke_rate = Column(SmallInteger, comment='泳段泳姿频率,单位每秒')
    segment_stroke_distance_cm = Column(SmallInteger, comment='泳段划水距离,单位厘米')   # 新增
    segment_avg_heart_rate = Column(SmallInteger, comment='泳段平均心率,单位BPM')
    segment_max_heart_rate = Column(SmallInteger, comment='泳段最大心率,单位BPM')
    segment_min_heart_rate = Column(SmallInteger, comment='泳段最小心率,单位BPM')  # 新增
    segment_calories_burned = Column(SmallInteger, comment='泳段消耗卡路里,单位千卡')  # 新增
    segment_water_temperature = Column(SmallInteger, comment='泳段水温,单位摄氏度')  # 新增
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class FactHeartRateZone(ProcessedData):
    """Heart rate zone fact table"""
    __tablename__ = 'fact_heart_rate_zone'
    __table_args__ = (
        CheckConstraint('zone_time_percentage >= 0 AND zone_time_percentage <= 100', name='chk_zone_percentage'),
        CheckConstraint('zone_cumulative_time_seconds >= 0', name='chk_zone_time'),
    )
    
    zone_record_id = Column(Integer, primary_key=True, autoincrement=True, comment='心率区ID')
    training_record_id = Column(CHAR(14), nullable=False, comment='训练记录ID')
    heart_rate_zone_type = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                                          values_callable=lambda e: [m.value for m in e]), 
                                          nullable=False,
                                          comment=f"心率区类型,可选：{[e.value for e in HeartZoneEnum]}")
    zone_time_percentage = Column(SmallInteger, nullable=False, comment="心率区时间百分比,单位百分比")
    zone_cumulative_time_seconds = Column(SmallInteger, nullable=False, comment="心率区累计时间,单位秒")
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class DimTrainingSchedule(ProcessedData):
    """训练安排维度表"""
    __tablename__ = 'dim_training_schedule'
    __table_args__ = (
        UniqueConstraint('plan_id', 'date_id', name='uq_schedule_plan_date'),
    )

    schedule_id = Column(Integer, primary_key=True, autoincrement=True, comment='安排ID')
    plan_id = Column(Integer, nullable=False, comment='关联训练计划维度表')
    date_id = Column(Integer, nullable=False, comment='关联日期维度表')
    plan_week = Column(Integer, comment='计划的第几周')
    content = Column(String(2500), comment='安排内容（自然语言描述）')
    status = Column(
        SQLEnum(ScheduleStatusEnum, native_enum=True,
                values_callable=lambda e: [m.value for m in e]),
        default=ScheduleStatusEnum.SCHEDULED,
        comment=f"执行状态,可选：{[e.value for e in ScheduleStatusEnum]}"
    )
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now,
                        onupdate=datetime.now, comment='更新时间')


class FactSwimSample(ProcessedData):
    # 原始文件的时间序列数据表(采样点数据)
    __tablename__ = 'fact_swim_sample'
    __table_args__ = (
        Index('fact_swim_sample_session_id', 'training_record_id'),
    )
    
    sample_id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True, comment='采样点ID')
    training_record_id = Column(CHAR(14), nullable=False, comment='训练记录ID')
    sample_timestamp = Column(DateTime, nullable=False, comment='采样时间点')
    heart_rate_bpm = Column(SmallInteger, comment="心率,单位BPM")
    avg_pace_seconds_per_100m = Column(Float, comment='采样点配速,单位秒/100米')
    water_temperature_c = Column(SmallInteger, comment="水温（摄氏度)")
    distance_meters = Column(SmallInteger, comment='采样点距离,单位米')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class FactSwimEvent(ProcessedData):
    # 原始文件的时间序列数据表(事件数据)
    __tablename__ = 'fact_swim_event'
    __table_args__ = (
        Index('fact_swim_event_session_id', 'training_record_id'),
    )
    
    event_id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True, comment='事件ID')
    training_record_id = Column(CHAR(14), nullable=False, comment='训练记录ID')
    event_timestamp = Column(DateTime, nullable=False, comment='采样时间点')
    event_name = Column(String(50), comment="事件名称: lap/swimming/pause")
    event_type = Column(String(50), comment='事件类型: start/turn/stroke/stop')
    prev_pool_length_duration_seconds = Column(Float, comment="上一个泳池长度的持续时间")
    prev_pool_length_style = Column(String(50), comment="上一个泳池长度的泳姿")
    total_lengths = Column(SmallInteger, comment='总泳圈数')
    distance_meters = Column(SmallInteger, comment='采样点距离,单位米')
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


__all__ = [
    # Dimension tables
    'DimDate',
    'DimSwimCombinations',
    'DimSwimStyles',
    'DimTrainingTypes',
    'DimTrainingPlans',
    'DimHeartRateZones',
    'DimTrainingSchedule',
    # Fact tables
    'FactSwimTraining',
    'FactSwimSegment',
    'FactHeartRateZone',
    'FactSwimSample',
    'FactSwimEvent',
]