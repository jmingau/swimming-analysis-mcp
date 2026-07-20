"""
services/config.py

Service Configuration
"""
import os


# -- Environment Variables --
class EnvRestTimeConfig:
    # 尾空闲 stroke 数量阈值，默认为3
    TAIL_IDLE_STROKE_LIMIT = int(os.getenv('REST_TIME_TAIL_IDLE_STROKE_LIMIT', '3'))

    # 中间空闲分段选择相邻左右基本分段，选择左合并时，除了它要小，同时它们时差要大于该阈值，默认 1秒
    MIDDLE_IDLE_BASIC_DIFF_LIMIT = abs(int(os.getenv('REST_TIME_MIDDLE_IDLE_BASIC_DIFF_LIMIT', 1)))