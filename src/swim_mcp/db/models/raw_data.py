"""
Raw data schema models
Contains models for the raw_data schema
"""
from sqlalchemy import (Column, String, Integer, SmallInteger, BigInteger, Enum as SQLEnum,
                        CHAR, DateTime, Float, UniqueConstraint, JSON, Index)
from datetime import datetime
from .base import RawData
from ..enums import (RawFileTypeEnum, ParseStatusEnum, RawManualDataStatusEnum,
                     PoolLengthEnum, ConfirmStatusEnum, SegmentTypeEnum,
                     HeartZoneEnum, RawSegmentWindowTypeEnum)


class RawPersonalSwimmingData(RawData):
    """
    Raw data from personal swimming data. （人工录入的数据）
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
    anomaly_flags = Column(JSON, default=list, comment="异常标记")
    process_status = Column(SQLEnum(RawManualDataStatusEnum, native_enum=True, 
                                values_callable=lambda e: [m.value for m in e]),
                                default=RawManualDataStatusEnum.PENDING,
                        comment=f"数据处理状态：{[e.value for e in RawManualDataStatusEnum]}")
    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment='更新时间')


class RawDataFileMetadata(RawData):
    """原始数据文件元数据表 — 记录上传到 raw_file_layer 的每个文件"""
    __tablename__ = 'raw_data_file_metadata'
    __table_args__ = (
        Index('idx_parse_status', 'parse_status'),
        Index('idx_swim_record_date', 'swim_record_date')
    )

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

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment='更新时间')


class RawDataSwimSession(RawData):
    #
    # 原始文件的游泳记录宏观数据表
    #
    __tablename__ = 'raw_data_swim_session'
    __table_args__ = (
        UniqueConstraint('record_date', name='raw_data_swim_session_record_date_key'),
        Index('raw_data_swim_session_confirm_status', 'confirm_status')
    )
    
    session_id = Column(CHAR(14), primary_key=True, autoincrement=False, comment='原始训练记录ID')
    file_id = Column(JSON, default=list, nullable=False, comment='原始数据文件ID')
    source_type = Column(JSON, default=list, nullable=False,
                    comment=f"原始数据文件类型：{[e.value for e in RawFileTypeEnum]}")
    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    # 基本训练数据
    swim_style = Column(String(20), comment='泳姿名称')
    duration_seconds = Column(Float, nullable=False, comment="泳姿时长,单位秒")
    moving_time = Column(Float, comment="运动时间,单位秒")
    rest_time = Column(Float, comment="休息时间,单位秒")
    pause_time = Column(Float, comment="暂停时间,单位秒")
    recovery_time = Column(Float, comment="恢复时间,单位秒")
    distance_meters = Column(SmallInteger, comment="泳姿距离,单位米")
    pool_length = Column(SQLEnum(PoolLengthEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"泳池长度,可选：{[e.value for e in PoolLengthEnum]}")
    num_active_lengths = Column(SmallInteger, comment="基本池长单圏数量")
    
    # 配速与划水
    avg_pace_seconds_per_100m = Column(Float, comment="泳姿配速,单位秒")
    stroke_rate = Column(SmallInteger, comment="泳姿频率,单位/分")
    stroke_distance_cm = Column(SmallInteger, comment="泳姿距离,单位里米")
    stroke_count = Column(SmallInteger, comment="泳姿次数")
    avg_swolf = Column(SmallInteger, comment="SWOLF值")

    # 心率
    avg_heart_rate = Column(SmallInteger, comment="平均心率,单位BPM")
    max_heart_rate = Column(SmallInteger, comment="最大心率,单位BPM")
    min_heart_rate = Column(SmallInteger, comment="最小心率,单位BPM")

    # 体能指标
    calories_burned = Column(SmallInteger, comment="消耗卡路里,单位千卡")
    tss = Column(SmallInteger, comment="TSS,训练压力分数")
    epoc = Column(SmallInteger, comment="EPOC,运动后过量氧耗")
    pte = Column(Float, comment="PTE,泳池训练效果/表现")
    trainging_load_peak = Column(Float, comment="峰值训练负荷")

    # 环境信息
    water_temperature_c = Column(SmallInteger, comment="水温,单位摄氏度")

    # 标签
    training_flag = Column(String(50), comment='解析程序简单识别的训练标签')
    anomaly_flags = Column(JSON, default=list, comment='解析程序简单识别的数据异常标签')
    anomaly_fixed_status = Column(JSON, default=dict, comment='数据异常标签的修正状态，格式：{标签名: {session:True/False, segment:True/False}}')

    # 需要手动补充
    medley_style = Column(String(50), comment='混合泳姿名称')
    training_type = Column(String(50), comment='训练项目名称')
    training_plan = Column(String(50), comment='训练计划名称')
    personal_feeling = Column(String(200), comment="个人感觉")
    remark = Column(String(2000), comment="其他信息")

    # 大模型分析补充/纠正
    agent_repaire_at = Column(DateTime, comment='大模型处理时间')
    agent_model_version = Column(String(50), comment='大模型版本')

    confirm_status = Column(SQLEnum(ConfirmStatusEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                            default=ConfirmStatusEnum.PENDING,
                    comment=f"确认状态：{[e.value for e in ConfirmStatusEnum]}")
    confirmed_at = Column(DateTime, comment='确认时间')

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment='更新时间')


class RawDataSwimSegment(RawData):
    # 原始文件的游泳分段数据表
    __tablename__ = 'raw_data_swim_segment'
    __table_args__ = (
        Index('raw_data_swim_segment_session_id', 'session_id'),
        Index('raw_data_swim_segment_record_date', 'record_date')
    )
    
    segment_id = Column(Integer, primary_key=True, autoincrement=True, comment='泳段ID')
    session_id = Column(CHAR(14), nullable=False, comment='原始训练记录ID')
    file_id = Column(JSON, default=list, nullable=False, comment='原始数据文件ID')
    source_type = Column(JSON, default=list, nullable=False,
                    comment=f"原始数据文件类型：{[e.value for e in RawFileTypeEnum]}")
    window_type = Column(SQLEnum(RawSegmentWindowTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"文件类型：{[e.value for e in RawSegmentWindowTypeEnum]}")
    
    start_time = Column(DateTime, comment='开始日期,格式：YYYY-MM-DD HH:MM:SS')
    end_time = Column(DateTime, comment='结束日期,格式：YYYY-MM-DD HH:MM:SS')
    
    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    segment_number = Column(SmallInteger, nullable=False, comment='泳段编号')
    segment_type = Column(SQLEnum(SegmentTypeEnum, native_enum=True,
                                  values_callable=lambda e: [m.value for m in e]),
                        comment=f"泳段类型,可选：{[e.value for e in SegmentTypeEnum]}")
    swim_style = Column(String(50), comment='泳姿')
    distance_meters = Column(SmallInteger, comment='泳段距离,单位米')
    duration_seconds = Column(Float, nullable=False, comment='泳段时长,单位秒')
    avg_pace_seconds_per_100m = Column(Float, comment='泳段配速,单位秒/100米')
    avg_swolf = Column(SmallInteger, comment='泳段SWOLF值')
    avg_heart_rate = Column(SmallInteger, comment='泳段平均心率,单位BPM')
    max_heart_rate = Column(SmallInteger, comment='泳段最大心率,单位BPM')
    min_heart_rate = Column(SmallInteger, comment='泳段最小心率,单位BPM')
    calories_burned = Column(SmallInteger, comment='泳段卡路里消耗,单位卡路里')
    stroke_rate = Column(SmallInteger, comment='泳段泳姿频率,单位每秒')
    stroke_count = Column(SmallInteger, comment='分段划水次数')
    water_temperature_c = Column(SmallInteger, comment="水温,单位摄氏度")

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')

    @staticmethod
    def valid_confirm_update_fields() -> set:
        """
        获取确认操作中可更新的字段
        """
        return {
            'start_time',
            'end_time',
            'segment_number',
            'segment_type',
            'swim_style',
            'distance_meters',
            'duration_seconds',
            'avg_pace_seconds_per_100m',
            'avg_swolf',
            'avg_heart_rate',
            'max_heart_rate',
            'min_heart_rate',
            'calories_burned',
            'stroke_rate',
            'stroke_count',
            'water_temperature_c'
        }
    
    @staticmethod
    def valid_confirm_add_fields() -> set:
        """
        获取确认操作中可添加的字段
        """
        return {
            'session_id',
            'record_date',
            'segment_number',
            'window_type',
            'segment_type',
            'swim_style',
            'distance_meters',
            'duration_seconds',
            'avg_pace_seconds_per_100m',
            'avg_swolf',
            'avg_heart_rate',
            'max_heart_rate',
            'min_heart_rate',
            'stroke_rate',
            'stroke_count',
            'water_temperature_c'
        }


class RawDataHeartRateZone(RawData):
    # 原始文件心率区数据表
    __tablename__ = 'raw_data_heart_rate_zone'
    __table_args__ = (
        Index('raw_data_heart_rate_zone_session_id', 'session_id'),
        Index('raw_data_heart_rate_zone_record_date', 'record_date')
    )
    
    zone_id = Column(Integer, primary_key=True, autoincrement=True, comment='心率区ID')
    session_id = Column(CHAR(14), nullable=False, comment='原始训练记录ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')
    source_type = Column(SQLEnum(RawFileTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"文件类型：{[e.value for e in RawFileTypeEnum]}")

    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    zone_number = Column(SmallInteger, nullable=False, comment='心率区编号')
    zone_name = Column(SQLEnum(HeartZoneEnum, native_enum=True,
                                          values_callable=lambda e: [m.value for m in e]), 
                                          nullable=False,
                                          comment=f"心率区类型,可选：{[e.value for e in HeartZoneEnum]}")
    zone_percentage = Column(SmallInteger, nullable=False, comment="心率区时间百分比,单位百分比")
    zone_seconds = Column(SmallInteger, nullable=False, comment="心率区累计时间,单位秒")

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class RawDataSwimSample(RawData):
    # 原始文件的时间序列数据表(采样点数据)
    __tablename__ = 'raw_data_swim_sample'
    __table_args__ = (
        Index('raw_data_swim_sample_session_id', 'session_id'),
        Index('raw_data_swim_sample_record_date', 'record_date')
    )
    
    sample_id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True, comment='采样点ID')
    session_id = Column(CHAR(14), nullable=False, comment='原始训练记录ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')
    source_type = Column(SQLEnum(RawFileTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"文件类型：{[e.value for e in RawFileTypeEnum]}")

    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    sample_timestamp = Column(DateTime, nullable=False, comment='采样时间点')
    heart_rate_bpm = Column(SmallInteger, comment="心率,单位BPM")
    avg_pace_seconds_per_100m = Column(Float, comment='采样点配速,单位秒/100米')
    water_temperature_c = Column(SmallInteger, comment="水温（摄氏度)")
    distance_meters = Column(SmallInteger, comment='采样点距离,单位米')

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


class RawDataSwimEvent(RawData):
    # 原始文件的时间序列数据表(事件数据)
    __tablename__ = 'raw_data_swim_event'
    __table_args__ = (
        Index('raw_data_swim_event_session_id', 'session_id'),
        Index('raw_data_swim_event_record_date', 'record_date')
    )
    
    event_id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True, comment='事件ID')
    session_id = Column(CHAR(14), nullable=False, comment='原始训练记录ID')
    file_id = Column(Integer, nullable=False, comment='原始数据文件ID')
    source_type = Column(SQLEnum(RawFileTypeEnum, native_enum=True, 
                            values_callable=lambda e: [m.value for m in e]),
                    comment=f"文件类型：{[e.value for e in RawFileTypeEnum]}")

    # 游泳开始时间（精确到分钟）
    record_date = Column(DateTime, nullable=False, comment='记录日期,格式：YYYY-MM-DD HH:MM:SS')

    event_timestamp = Column(DateTime, nullable=False, comment='采样时间点')
    event_name = Column(String(50), comment="事件名称: lap/swimming/pause")
    event_type = Column(String(50), comment='事件类型: start/turn/stroke/stop')
    prev_pool_length_duration_seconds = Column(Float, comment="上一个泳池长度的持续时间")
    prev_pool_length_style = Column(String(50), comment="上一个泳池长度的泳姿")
    total_lengths = Column(SmallInteger, comment='总泳圈数')
    distance_meters = Column(SmallInteger, comment='采样点距离,单位米')

    created_at = Column(DateTime, default=datetime.now, comment='创建时间')


__all__ = [
    'RawPersonalSwimmingData',
    'RawDataFileMetadata', 
    'RawDataSwimSession',
    'RawDataSwimSegment',
    'RawDataHeartRateZone',
    'RawDataSwimSample',
    'RawDataSwimEvent'
]