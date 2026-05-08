from dataclasses import dataclass
from typing import Any


@dataclass
class CoachingResponse:
    """
    Coaching response

    Attributes:
        success: 操作是否成功。
        data: 返回的数据。
        message: 操作结果消息。
        error_id: 系统错误时的错误 ID，用于排查追踪（仅错误时存在）。
    """
    success: bool
    data: Any
    message: str
    error_id: str | None = None