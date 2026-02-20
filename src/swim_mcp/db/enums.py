"""
Enum definitions for database models
All enums use native_enum=False for cross-database compatibility
"""
import enum


# ============================================
# Raw Data Schema Enums
# ============================================
# (Currently no enums for raw_data schema)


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


class HeartZoneEnum(str, enum.Enum):
    """Heart rate zone categories"""
    ACTIVE_RECOVERY = '主动恢复区'
    AEROBIC_ENDURANCE = '有氧耐力区'
    AEROBIC_POWER = '有氧动力区'
    ANAEROBIC_ENDURANCE = '无氧耐力区'
    EXTREME_ANAEROBIC = '极限无氧区'


class IntensityEnum(str, enum.Enum):
    """Training intensity levels"""
    LOW = '低'
    MEDIUM_LOW = '中低'
    MEDIUM = '中'
    MEDIUM_HIGH = '中高'
    HIGH = '高'


class PurposeEnum(str, enum.Enum):
    """Training purpose categories"""
    ENDURANCE = '耐力'
    SPEED = '速度'
    TECHNIQUE = '技术'
    RECOVERY = '恢复'
    STRENGTH = '力量'
    COMPREHENSIVE = '综合'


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