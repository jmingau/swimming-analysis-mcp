"""
Raw data schema models
Contains models for the raw_data schema
"""
from sqlalchemy import Column, String, Integer, DateTime, SmallInteger, CHAR, TIMESTAMP, Float
from sqlalchemy.sql import func
from . import RawData


class RawPersonalSwimmingData(RawData):
    """
    Raw data from personal swimming data.
    """
    __tablename__ = 'raw_personal_swimming_data'
    __table_args__ = RawData._get_table_args()
    
    record_date = Column(TIMESTAMP(6), primary_key=True, nullable=False)
    swimming_style = Column(String(20), nullable=False)
    duration = Column(String(12), nullable=False)
    distance = Column(SmallInteger)
    average_pace = Column(String(12))
    stroke_rate = Column(SmallInteger)
    stroke_distance = Column(SmallInteger)
    stroke_count = Column(SmallInteger)
    calorie_burnt = Column(SmallInteger)
    average_heart_rate = Column(SmallInteger)
    max_heart_rate = Column(SmallInteger)
    min_heart_rate = Column(SmallInteger)
    pool_length = Column(CHAR(3))
    swolf = Column(SmallInteger)
    heart_rate_zone_distribution = Column(String(100))
    moving_time = Column(String(12))
    rest_time = Column(String(12))
    tss = Column(SmallInteger)
    epoc = Column(SmallInteger)
    pte = Column(Float)
    temperature = Column(SmallInteger)
    personal_feeling = Column(String(200))
    remark = Column(String(1000))
    created_at = Column(TIMESTAMP(6), default=func.current_timestamp())


__all__ = [
    'RawPersonalSwimmingData',
]