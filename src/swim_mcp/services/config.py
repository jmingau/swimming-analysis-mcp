"""
services/config.py

Service Configuration
"""
import os


# -- Environment Variables --
class EnvRestTimeConfig:
    """
    休息时间错误相关处理的配置
    """
    # 首空闲 stroke 数量阈值，默认为1
    HEAD_IDLE_STROKE_LIMIT = int(os.getenv('REST_TIME_HEAD_IDLE_STROKE_LIMIT', '1'))
    # 拆分后的首空闲分段时长阈值，默认为7秒
    HEAD_IDLE_DURATION_THRESHOLD = abs(int(os.getenv('REST_TIME_HEAD_IDLE_DURATION_THRESHOLD', '7')))
    
    # 尾空闲 stroke 数量阈值，默认为3
    TAIL_IDLE_STROKE_LIMIT = int(os.getenv('REST_TIME_TAIL_IDLE_STROKE_LIMIT', '3'))

    # 中间空闲分段选择相邻左右基本分段，选择左合并时，需要比较的基本分段的字段，默认为时长
    MIDDLE_IDLE_BASIC_DIFF_FIELD = os.getenv('REST_TIME_MIDDLE_IDLE_BASIC_DIFF_FIELD', 'duration_seconds')
    # 中间空闲分段选择相邻左右基本分段，选择左合并时，除了它要小，同时它们比较字段值差要大于该阈值，默认 1秒
    MIDDLE_IDLE_BASIC_DIFF_THRESHOLD = abs(int(os.getenv('REST_TIME_MIDDLE_IDLE_BASIC_DIFF_THRESHOLD', 1)))