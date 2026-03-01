"""
Processed data schema models
Contains dimension and fact tables for the processed_data schema
"""
from sqlalchemy import (
    Column, String, Integer, Float, Date, DateTime, Boolean, 
    SmallInteger, Interval, CheckConstraint, UniqueConstraint, 
    Index, Enum as SQLEnum, CHAR
)
from sqlalchemy.sql import func
from . import ProcessedData
from ..enums import (
    SeasonEnum, DifficultyEnum, PoolLengthEnum, SegmentTypeEnum,
    HeartZoneEnum, IntensityEnum, PurposeEnum
)
from datetime import date


# ============================================
# Dimension Tables
# ============================================

class DimDate(ProcessedData):
    """Date dimension table"""
    __tablename__ = 'dim_date'
    __table_args__ = ProcessedData._get_table_args(
        UniqueConstraint('full_date', name='dim_date_full_date_key'),
        CheckConstraint('week_of_year >= 1 AND week_of_year <= 53', name='dim_date_week_of_year_check'),
        CheckConstraint('quarter >= 1 AND quarter <= 4', name='dim_date_quarter_check'),
        CheckConstraint('day_of_week >= 1 AND day_of_week <= 7', name='dim_date_day_of_week_check'),
        CheckConstraint('day_of_month >= 1 AND day_of_month <= 31', name='dim_date_day_of_month_check'),
        CheckConstraint('month >= 1 AND month <= 12', name='dim_date_month_check'),
    )
    
    date_id = Column(Integer, primary_key=True, autoincrement=True)
    full_date = Column(Date, nullable=False)
    year = Column(SmallInteger, nullable=False)
    quarter = Column(SmallInteger, nullable=False)
    month = Column(SmallInteger, nullable=False)
    month_name = Column(String(10), nullable=False)
    week_of_year = Column(SmallInteger, nullable=False)
    day_of_month = Column(SmallInteger, nullable=False)
    day_of_week = Column(SmallInteger, nullable=False)
    weekday_name = Column(String(10), nullable=False)
    is_weekend = Column(Boolean, nullable=False)
    season = Column(SQLEnum(SeasonEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]))
    training_phase = Column(String(20))
    created_at = Column(DateTime, default=func.current_timestamp())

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
        week_day = full_date.isoweekday()
        month = full_date.month
        return {
            'full_date': full_date,
            'year': full_date.year,
            'quarter': (month - 1) // 3 + 1,
            'month': month,
            'month_name': full_date.strftime('%B'),
            'week_of_year': full_date.isocalendar()[1],
            'day_of_month': full_date.day,
            'day_of_week': week_day,
            'weekday_name': _WEEKDAY_NAMES_ZH[week_day],
            'is_weekend': week_day in [6, 7],
            'season': _SEASON_NAMES_ZH[month]
        }


class DimPools(ProcessedData):
    """Pool dimension table"""
    __tablename__ = 'dim_pools'
    __table_args__ = ProcessedData._get_table_args(
        CheckConstraint('pool_length IN (25, 50)', name='dim_pools_pool_length_check'),
    )
    
    pool_id = Column(Integer, primary_key=True, autoincrement=True)
    pool_name = Column(String(100), nullable=False)
    pool_length = Column(SmallInteger, nullable=False)
    swolf_conversion_factor = Column(Float, default=1.0)
    typical_water_temp_min = Column(SmallInteger)
    typical_water_temp_max = Column(SmallInteger)
    created_at = Column(DateTime, default=func.current_timestamp())


class DimSwimCombinations(ProcessedData):
    """Swim combinations dimension table"""
    __tablename__ = 'dim_swim_combinations'
    __table_args__ = ProcessedData._get_table_args()
    
    combination_id = Column(Integer, primary_key=True, autoincrement=True)
    combination_name = Column(String(50), nullable=False)
    description = Column(String(200))
    created_at = Column(DateTime, default=func.current_timestamp())


class DimSwimStyles(ProcessedData):
    """Swim styles dimension table"""
    __tablename__ = 'dim_swim_styles'
    __table_args__ = ProcessedData._get_table_args(
        UniqueConstraint('style_name', name='dim_swim_styles_style_name_key'),
    )
    
    style_id = Column(String(20), primary_key=True)
    style_name = Column(String(20), nullable=False)
    standard_stroke_distance = Column(SmallInteger)
    min_standard_stroke_rate = Column(SmallInteger)
    max_standard_stroke_rate = Column(SmallInteger)
    min_standard_heart_rate = Column(SmallInteger)
    max_standard_heart_rate = Column(SmallInteger)
    technical_description = Column(String(250))
    difficulty_level = Column(SQLEnum(DifficultyEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]))
    created_at = Column(DateTime, default=func.current_timestamp())


class DimTrainingTypes(ProcessedData):
    """Training types dimension table"""
    __tablename__ = 'dim_training_types'
    __table_args__ = ProcessedData._get_table_args(
        UniqueConstraint('training_type_name', name='dim_training_types_training_type_name_key'),
    )
    
    training_type_id = Column(Integer, primary_key=True, autoincrement=True)
    training_type_name = Column(String(50), nullable=False)
    training_purpose = Column(SQLEnum(PurposeEnum, native_enum=True,
                                      values_callable=lambda e: [m.value for m in e]))
    standard_rest_time = Column(Interval)
    intensity_level = Column(SQLEnum(IntensityEnum, native_enum=True,
                                     values_callable=lambda e: [m.value for m in e]))
    target_heart_rate_range = Column(String(100))
    typical_distance_range = Column(String(100))
    description = Column(String(250))
    created_at = Column(DateTime, default=func.current_timestamp())


class DimHeartRateZones(ProcessedData):
    """Heart rate zones dimension table"""
    __tablename__ = 'dim_heart_rate_zones'
    __table_args__ = ProcessedData._get_table_args()
    
    zone_id = Column(Integer, primary_key=True, autoincrement=True)
    zone_name = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                               values_callable=lambda e: [m.value for m in e]), 
                               nullable=False)
    heart_rate_min = Column(SmallInteger, default=0)
    heart_rate_max = Column(SmallInteger, default=999)
    description = Column(String(100))
    created_at = Column(DateTime, default=func.current_timestamp())


# ============================================
# Fact Tables
# ============================================

class FactSwimTraining(ProcessedData):
    """Swim training fact table"""
    __tablename__ = 'fact_swim_training'
    __table_args__ = ProcessedData._get_table_args(
        CheckConstraint('distance_meters > 0', name='chk_distance'),
        CheckConstraint('total_duration_seconds > 0', name='chk_duration'),
        CheckConstraint('min_heart_rate <= avg_heart_rate AND avg_heart_rate <= max_heart_rate AND min_heart_rate >= 40 AND max_heart_rate <= 220', name='chk_heart_rate'),
        CheckConstraint('water_temperature >= 10 AND water_temperature <= 40', name='chk_temperature'),
        Index('idx_date', 'date_id'),
    )
    
    training_record_id = Column(CHAR(14), primary_key=True)
    date_id = Column(Integer, nullable=False, default=0)
    training_type_id = Column(Integer, nullable=False, default=0)
    style_id = Column(String(20), nullable=False, default='0')
    combination_style_id = Column(Integer, nullable=False, default=0)
    distance_meters = Column(Integer, nullable=False)
    total_duration_seconds = Column(Float, nullable=False)
    avg_pace_seconds_per_100m = Column(Float)
    swolf_raw = Column(SmallInteger)
    swolf_normalized_25m = Column(SmallInteger)
    avg_heart_rate = Column(SmallInteger)
    max_heart_rate = Column(SmallInteger)
    min_heart_rate = Column(SmallInteger)
    stroke_count = Column(SmallInteger)
    stroke_rate = Column(SmallInteger)
    stroke_distance = Column(SmallInteger)
    calories_burned = Column(SmallInteger)
    water_temperature = Column(SmallInteger)
    moving_time_seconds = Column(Float)
    rest_time_seconds = Column(Float)
    tss_seconds = Column(SmallInteger)
    epoc = Column(SmallInteger)
    pte = Column(Float)
    pool_length = Column(SQLEnum(PoolLengthEnum, native_enum=True,
                                 values_callable=lambda e: [m.value for m in e]), 
                                 nullable=False)
    created_at = Column(DateTime, default=func.current_timestamp())
    updated_at = Column(DateTime, default=func.current_timestamp(), onupdate=func.current_timestamp())


class FactSwimSegment(ProcessedData):
    """Swim segment fact table"""
    __tablename__ = 'fact_swim_segment'
    __table_args__ = ProcessedData._get_table_args(
        CheckConstraint('segment_distance_meters > 0', name='chk_segment_distance'),
        CheckConstraint('segment_duration_seconds > 0', name='chk_segment_duration'),
        CheckConstraint('segment_number > 0', name='chk_segment_number'),
    )
    
    segment_id = Column(Integer, primary_key=True, autoincrement=True)
    training_record_id = Column(CHAR(14), nullable=False)
    segment_number = Column(Integer, nullable=False)
    segment_type = Column(SQLEnum(SegmentTypeEnum, native_enum=True,
                                  values_callable=lambda e: [m.value for m in e]))
    segment_style_id = Column(String(20), nullable=False, default='0')
    segment_distance_meters = Column(SmallInteger, nullable=False)
    segment_duration_seconds = Column(Float, nullable=False)
    segment_pace_seconds_per_100m = Column(Float)
    segment_swolf = Column(SmallInteger)
    segment_avg_heart_rate = Column(SmallInteger)
    segment_max_heart_rate = Column(SmallInteger)
    segment_stroke_rate = Column(SmallInteger)
    created_at = Column(DateTime, default=func.current_timestamp())


class FactHeartRateZone(ProcessedData):
    """Heart rate zone fact table"""
    __tablename__ = 'fact_heart_rate_zone'
    __table_args__ = ProcessedData._get_table_args(
        CheckConstraint('zone_time_percentage >= 0 AND zone_time_percentage <= 100', name='chk_zone_percentage'),
        CheckConstraint('zone_cumulative_time_seconds >= 0', name='chk_zone_time'),
    )
    
    zone_record_id = Column(Integer, primary_key=True, autoincrement=True)
    training_record_id = Column(CHAR(14), nullable=False)
    heart_rate_zone_type = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                                          values_callable=lambda e: [m.value for m in e]), 
                                          nullable=False)
    zone_time_percentage = Column(SmallInteger, nullable=False)
    zone_cumulative_time_seconds = Column(SmallInteger, nullable=False)
    created_at = Column(DateTime, default=func.current_timestamp())


__all__ = [
    # Dimension tables
    'DimDate',
    'DimPools',
    'DimSwimCombinations',
    'DimSwimStyles',
    'DimTrainingTypes',
    'DimHeartRateZones',
    # Fact tables
    'FactSwimTraining',
    'FactSwimSegment',
    'FactHeartRateZone',
]