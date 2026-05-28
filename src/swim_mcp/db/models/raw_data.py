"""
Raw data schema models
Contains models for the raw_data schema
"""
from sqlalchemy import (Column, String, Integer, SmallInteger, BigInteger, Enum as SQLEnum,
                        CHAR, DateTime, Float, UniqueConstraint)
from sqlalchemy.sql import func
from .base import RawData
from ..enums import (RawFileTypeEnum, ParseStatusEnum, RawDataSourceEnum,
                     PoolLengthEnum, ConfirmStatusEnum, SegmentTypeEnum,
                     HeartZoneEnum)


class RawPersonalSwimmingData(RawData):
    """
    Raw data from personal swimming data.
    """
    __tablename__ = 'raw_personal_swimming_data'
    __table_args__ = (
        UniqueConstraint('record_date', name='raw_personal_swimming_data_record_date_key'),
    )
    
    id = Column(Integer, primary_key=True, autoincrement=True, comment='表ID,主键')
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')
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
    data_source = Column(SQLEnum(RawDataSourceEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                        default=RawDataSourceEnum.MANUAL,
                    comment=f"数据来源：{[e.value for e in RawDataSourceEnum]}")
    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')


class RawDataFileMetadata(RawData):
    """原始数据文件元数据表 — 记录上传到 raw_file_layer 的每个文件"""
    __tablename__ = 'raw_data_file_metadata'

    file_id = Column(Integer, primary_key=True, autoincrement=True, comment='文件ID')
    file_name = Column(String(50), nullable=False, comment='文件名（raw_file_layer 中的名称）')
    file_path = Column(String(100), nullable=False, comment='文件路径，相对 raw_file_layer 根目录')
    file_type = Column(SQLEnum(RawFileTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"文件类型：{[e.value for e in RawFileTypeEnum]}")
    file_hash = Column(CHAR(64), nullable=False, comment='SHA256 哈希，用于去重')
    file_size = Column(Integer, nullable=False, comment='文件大小（字节）')
    file_owner = Column(String(50), comment='文件上传者')
    original_file_name = Column(String(50), comment='原始文件名（上传前）')

    device_name = Column(String(50), comment='设备名称，json 中 device.name')
    device_serial_number = Column(String(50), comment='设备序列号，json 中 device.serial_number')
    device_manufacturer = Column(String(50), comment='设备制造商，fit 中 device.manufacturer')
    device_product_name = Column(String(50), comment='设备产品名，fit 中 device.product_name')
    device_product = Column(String(50), comment='设备产品编号，fit 中 device.product')

    swim_record_date = Column(DateTime, comment='从文件中提取的游泳开始时间')
    parse_status = Column(SQLEnum(ParseStatusEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                            default=ParseStatusEnum.PENDING,
                    comment=f"文件状态：{[e.value for e in ParseStatusEnum]}")
    parse_error_message = Column(String(1000), comment='解析错误信息')

    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')
    updated_at = Column(DateTime, default=func.current_timestamp(), onupdate=func.current_timestamp(), comment='更新时间')

"""
class RawDataSwimSession(RawData):
    #
    # 原始文件的游泳记录宏观数据表
    #
    __tablename__ = 'raw_data_swim_session'
    
    session_id = Column(Integer, primary_key=True, autoincrement=True, comment='表ID,主键')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')
    source_type = Column(SQLEnum(RawFileTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"原始数据文件类型：{[e.value for e in RawFileTypeEnum]}")
    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    # 基本训练数据
    swimming_style = Column(String(20), nullable=False, comment='泳姿名称')
    duration = Column('duration_time', String(12), nullable=False, comment="泳姿时长,格式：MM'SS.S")
    moving_time = Column(String(12), comment="运动时间,格式：MM'SS.S")
    rest_time = Column(String(12), comment="休息时间,格式：MM'SS.S")
    distance = Column('distance_meter', SmallInteger, comment="泳姿距离,单位米")
    pool_length = Column(SQLEnum(PoolLengthEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"泳池长度,可选：{[e.value for e in PoolLengthEnum]}")
    
    # 配速与划水
    average_pace = Column('avg_pace_per_100m', String(12), comment="泳姿配速,单位/100米,格式：MM'SS")
    stroke_rate = Column(SmallInteger, comment="泳姿频率,单位/分")
    stroke_distance = Column('stroke_distance_cm', SmallInteger, comment="泳姿距离,单位里米")
    stroke_count = Column(SmallInteger, comment="泳姿次数")
    swolf = Column(SmallInteger, comment="SWOLF值")

    # 心率
    average_heart_rate = Column(SmallInteger, comment="平均心率,单位BPM")
    max_heart_rate = Column(SmallInteger, comment="最大心率,单位BPM")
    min_heart_rate = Column(SmallInteger, comment="最小心率,单位BPM")

    # 体能指标
    calorie_burnt = Column(SmallInteger, comment="消耗卡路里,单位千卡")
    tss = Column(SmallInteger, comment="TSS,训练压力分数")
    epoc = Column(SmallInteger, comment="EPOC,运动后过量氧耗")
    pte = Column(Float, comment="PTE,泳池训练效果/表现")

    # 环境信息
    temperature = Column('water_temperature', SmallInteger, comment="水温,单位摄氏度")

    # 设备
    device_name = Column(String(50), comment='设备名称，json 中 device.name')
    device_serial_number = Column(String(50), comment='设备序列号，json 中 device.serial_number')
    device_manufacturer = Column(String(50), comment='设备制造商，fit 中 device_info.manufacturer')
    device_product_name = Column(String(50), comment='设备产品名，fit 中 device_info.product_name')
    device_product = Column(String(50), comment='设备产品编号，fit 中 device_info.product')

    # 需要手动补充
    medley_style = Column(String(50), comment='混合泳姿名称')
    training_type = Column(String(50), comment='训练项目名称')
    training_plan = Column(String(50), comment='训练计划名称')
    personal_feeling = Column(String(200), comment="个人感觉")
    remark = Column(String(2000), comment="其他信息")

    confirm_status = Column(SQLEnum(ConfirmStatusEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                            default=ConfirmStatusEnum.PENDING,
                    comment=f"确认状态：{[e.value for e in ConfirmStatusEnum]}")
    confirmed_at = Column(DateTime, comment='确认时间')

    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')
    updated_at = Column(DateTime, default=func.current_timestamp(), onupdate=func.current_timestamp(), comment='更新时间')


class RawDataSwimSegment(RawData):
    # 原始文件的游泳分段数据表
    __tablename__ = 'raw_data_swim_segment'
    
    segment_id = Column(Integer, primary_key=True, autoincrement=True, comment='泳段ID')
    session_id = Column(Integer, nullable=False, comment='泳段所属泳会ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')

    segment_number = Column(SmallInteger, nullable=False, comment='泳段编号')
    segment_type = Column(SQLEnum(SegmentTypeEnum, native_enum=True,
                                  values_callable=lambda e: [m.value for m in e]),
                        comment=f"泳段类型,可选：{[e.value for e in SegmentTypeEnum]}")
    segment_stroke = Column(String(50), nullable=False, comment='泳姿')
    segment_distance_meters = Column(SmallInteger, nullable=False, comment='泳段距离,单位米')
    segment_duration_seconds = Column(Float, nullable=False, comment='泳段时长,单位秒')
    segment_pace_seconds_per_100m = Column(Float, comment='泳段配速,单位秒/100米')
    segment_swolf = Column(SmallInteger, comment='泳段SWOLF值')
    segment_avg_heart_rate = Column(SmallInteger, comment='泳段平均心率,单位BPM')
    segment_max_heart_rate = Column(SmallInteger, comment='泳段最大心率,单位BPM')
    segment_stroke_rate = Column(SmallInteger, comment='泳段泳姿频率,单位每秒')
    segment_stroke_count = Column(SmallInteger, comment='分段划水次数')

    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')


class RawDataHeartRateZone(RawData):
    # 原始文件心率区数据表
    __tablename__ = 'raw_data_heart_rate_zone'
    
    zone_id = Column(Integer, primary_key=True, autoincrement=True, comment='心率区ID')
    session_id = Column(Integer, nullable=False, comment='泳段所属泳会ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')

    zone_number = Column(SmallInteger, nullable=False, comment='心率区编号')
    zone_name = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                                          values_callable=lambda e: [m.value for m in e]), 
                                          nullable=False,
                                          comment=f"心率区类型,可选：{[e.value for e in HeartZoneEnum]}")
    zone_percentage = Column(SmallInteger, nullable=False, comment="心率区时间百分比,单位百分比")
    zone_seconds = Column(SmallInteger, nullable=False, comment="心率区累计时间,单位秒")

    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')


class RawDataSwimSample(RawData):
    # 原始文件的时间序列数据表(采样点数据)
    __tablename__ = 'raw_data_swim_sample'
    
    sample_id = Column(BigInteger, primary_key=True, autoincrement=True, comment='采样点ID')
    session_id = Column(Integer, nullable=False, comment='泳段所属泳会ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')

    sample_timestamp = Column(DateTime, nullable=False, comment='采样时间点')
    sample_heart_rate = Column(SmallInteger, comment="心率,单位BPM")
    sample_speed = Column(Float, comment="速度（m/s）")
    sample_temperature = Column(SmallInteger, nullable=False, comment="水温（摄氏度)")
    sample_event_type = Column(String(50), comment="事件类型（Stroke/Turn/Pause等")

    created_at = Column(DateTime, default=func.current_timestamp(), comment='创建时间')
"""

__all__ = [
    'RawPersonalSwimmingData',
    'RawDataFileMetadata', 
    # 'RawDataSwimSession',
    # 'RawDataSwimSegment',
    # 'RawDataHeartRateZone',
    # 'RawDataSwimSample',
]