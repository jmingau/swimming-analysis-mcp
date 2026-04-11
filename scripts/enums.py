from enum import Enum


class Environment(Enum):
    """
    环境枚举
    """
    development = 'development'
    production = 'production'
    test = 'testing'
    staging = 'staging'
    ci = 'ci'