"""
Enum definitions for database models
All enums use native_enum=False for cross-database compatibility
"""
import enum


# ============================================
# Raw Data Schema Enums
# ============================================
class RawDataSourceEnum(str, enum.Enum):
    """Raw data source categories"""
    AUTO = 'auto_parse'
    MANUAL = 'manual'

    def __str__(self):
        return self.value
    
    
class RawFileTypeEnum(str, enum.Enum):
    """Raw data file type categories"""
    FIT = 'FIT'
    JSON = 'JSON'

    def __str__(self):
        return self.value


class RawManualDataStatusEnum(str, enum.Enum):
    """人工录入的数据处理状态"""
    PENDING = '待处理'
    ERROR = '处理错误'
    FINISHED = '已完成'


class ParseStatusEnum(str, enum.Enum):
    """Parse status categories"""
    PENDING = '待解析'
    PARSED = '已解析'
    CONFIRMED = '已确认'
    FINISHED = '已完成'
    ERROR = '解析错误'


class ConfirmStatusEnum(str, enum.Enum):
    """Confirm status categories"""
    PENDING = '待确认'
    CONFIRMED = '已确认'
    REJECTED = '拒绝'
    FINISHED = '已完成'


class RawParseAnomalyFlags(str, enum.Enum):
    """Raw data anormal flags"""
    SPLIT_MERGE = '距离错误-多拆单圈'
    ERROR_DISTANCE = '距离错误-数值不对'
    STROKE_MISMATCH = '泳姿识别有误'
    POOL_LENGTH_WRONG = '池长设置错误'
    MISS_ACTIVE_LENGTH = '丢失池长单圏'
    REST_TIME_ERROR = '休息时间错误'
    NO_STROKE = '无划臂'
    DISTANCE_UNKNOWN = '距离错误-未知'
    DISTANCE_SPLIT_MERGE = '距离错误-多拆单圈'
    DISTANCE_VALUE_WRONG = '距离错误-数值不对'


class RawParseTrainingFlags(str, enum.Enum):
    """Raw data training flags"""
    WARM_UP = '热身活动'
    COOL_DOWN = '放松活动'
    CONTINUOUS = '持续游'
    NO_STROKE = '无划臂练习'
    SINGLE_STROKE = '单臂分解练习'
    REPETITION = '间歇练习'


class RawSegmentWindowTypeEnum(str, enum.Enum):
    """Segment window type categories"""
    POOL_LENGTH = 'PoolLength'
    LAP = 'Lap'
    ACTIVITY = 'Activity'
    AUTOLAP = 'Autolap'
    INTERVAL = 'Interval'


class RawEventNameEnum(str, enum.Enum):
    """原始文件游泳事件的名称"""
    SWIMMING = 'swimming'
    LAP = 'lap'
    PAUSE = 'pause'


class RawEventTypeEnum(str, enum.Enum):
    """原始文件游泳事件类型"""
    START = 'start'
    STROKE = 'stroke'
    TURN = 'turn'
    STYLE_CHANGE= 'stylechange'
    STOP = 'stop'


# ============================================
# Processed Data Schema Enums
# ============================================

class SeasonEnum(str, enum.Enum):
    """Season categories"""
    SPRING = '春季'
    SUMMER = '夏季'
    AUTUMN = '秋季'
    WINTER = '冬季'


class DifficultyEnum(str, enum.Enum):
    """Difficulty levels"""
    BEGINNER = '初级'
    INTERMEDIATE = '中级'
    ADVANCED = '高级'


class PoolLengthEnum(str, enum.Enum):
    """Pool length options"""
    POOL_25M = '25m'
    POOL_50M = '50m'


class SegmentTypeEnum(str, enum.Enum):
    """Segment type categories"""
    BASIC = '基本'
    AGGREGATE = '聚合'
    MANUAL = '手动'
    IDLE = '空闲'


class HeartZoneEnum(str, enum.Enum):
    """Heart rate zone categories"""
    ACTIVE_RECOVERY = '主动恢复区'
    AEROBIC_ENDURANCE = '有氧耐力区'
    AEROBIC_POWER = '有氧动力区'
    ANAEROBIC_ENDURANCE = '无氧耐力区'
    EXTREME_ANAEROBIC = '极限无氧区'


class IntensityEnum(str, enum.Enum):
    """Training intensity levels"""
    LOW = 'R1-轻松恢复'
    MEDIUM_LOW = 'R2-有氧耐力'
    MEDIUM = 'R3-阈值发展'
    MEDIUM_HIGH = 'R4-最大摄氧'
    HIGH = 'R5-速度爆发'


class PurposeEnum(str, enum.Enum):
    """训练目的类别 - Training purpose categories"""
    # 基础训练阶段
    WARMUP_ACTIVATION = '热身激活'          # 训练前准备
    ACTIVE_RECOVERY = '积极恢复'             # 训练后恢复
    TECHNIQUE_DRILL = '技术打磨'            # 技术训练
    ENDURANCE_TRAINING = '耐力巩固'         # 有氧耐力训练
    
    # 专项能力训练
    THRESHOLD_DEVELOPMENT = '阈值提升'      # 阈值/乳酸耐受
    SPEED_DEVELOPMENT = '速度冲刺'          # 无氧/爆发力
    TESTING_EVALUATION = '测试评估'         # 测试/评估表现
    
    # 综合性训练
    COMPREHENSIVE_TRAINING = '综合训练'    # 综合能力训练
    OPEN_WATER_SIMULATION = '开放水域模拟'  # 开放水域/长距离模拟


class ActivityCategoryEnum(str, enum.Enum):
    """活动大类 - Activity categories"""
    CONTINUOUS = '持续游'
    PRACTICE = '练习'
    WARMUP = '热身'
    COOLDOWN = '放松'
    OTHERS = '其他'


class TrainPlanStatuEnum(str, enum.Enum):
    """练习计划状态 - Training Plan Status"""
    DOING = '进行中'
    HOLD = '暂停'
    CLOSED = '结束'


class ScheduleStatusEnum(str, enum.Enum):
    """训练安排执行状态"""
    SCHEDULED = '已安排'
    COMPLETED = '已完成'
    CANCELLED = '已取消'


# ============================================
# Analysis Data Schema Enums
# ============================================

class FeelingType(str, enum.Enum):
    """Personal feeling categories"""
    EASY = '轻松'
    NORMAL = '正常'
    HARD = '费力'


class ProgressTrendType(str, enum.Enum):
    """Progress trend categories"""
    SIGNIFICANT_PROGRESS = '明显进步'
    SLIGHT_PROGRESS = '小幅进步'
    STABLE = '保持'
    REGRESS = '退步'