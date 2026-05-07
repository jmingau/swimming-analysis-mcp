"""
Raw data schema models
Contains models for the raw_data schema
"""
from sqlalchemy import Column, String, Integer, SmallInteger, CHAR, TIMESTAMP, Float, UniqueConstraint
from sqlalchemy.sql import func
from .base import RawData


class RawPersonalSwimmingData(RawData):
    """
    Raw data from personal swimming data.
    """
    __tablename__ = 'raw_personal_swimming_data'
    __table_args__ = (
        UniqueConstraint('record_date', name='raw_personal_swimming_data_record_date_key'),
    )
    
    id = Column(Integer, primary_key=True, autoincrement=True, comment='表ID,主键')
    record_date = Column(TIMESTAMP(6), nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')
    swimming_style = Column(String(20), nullable=False, comment='泳姿名称')
    medley_style = Column(String(50), comment='混合泳姿名称')
    training_type = Column(String(50), comment='训练项目名称')
    training_plan = Column(String(50), comment='训练计划名称')
    duration = Column(String(12), nullable=False, comment="泳姿时长,格式：MM'SS.S")
    distance = Column(SmallInteger, comment="泳姿距离,单位米")
    average_pace = Column(String(12), comment="泳姿配速,单位/100米,格式：MM'SS")
    stroke_rate = Column(SmallInteger, comment="泳姿频率,单位/分")
    stroke_distance = Column(SmallInteger, comment="泳姿距离,单位里米")
    stroke_count = Column(SmallInteger, comment="泳姿次数")
    calorie_burnt = Column(SmallInteger, comment="消耗卡路里,单位千卡")
    average_heart_rate = Column(SmallInteger, comment="平均心率,单位BPM")
    max_heart_rate = Column(SmallInteger, comment="最大心率,单位BPM")
    min_heart_rate = Column(SmallInteger, comment="最小心率,单位BPM")
    pool_length = Column(CHAR(3), comment="泳池长度,可选：25m,50m")
    swolf = Column(SmallInteger, comment="SWOLF值")
    heart_rate_zone_distribution = Column(String(200), comment="心率区间分布")
    moving_time = Column(String(12), comment="运动时间,格式：MM'SS.S")
    rest_time = Column(String(12), comment="休息时间,格式：MM'SS.S")
    tss = Column(SmallInteger, comment="TSS,训练压力分数")
    epoc = Column(SmallInteger, comment="EPOC,运动后过量氧耗")
    pte = Column(Float, comment="PTE,泳池训练效果/表现")
    temperature = Column(SmallInteger, comment="水温,单位摄氏度")
    personal_feeling = Column(String(200), comment="个人感觉")
    remark = Column(String(2000), comment="其他信息")
    created_at = Column(TIMESTAMP(6), default=func.current_timestamp(), comment='创建时间')


__all__ = [
    'RawPersonalSwimmingData',
]