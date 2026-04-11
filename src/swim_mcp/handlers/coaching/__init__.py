from dataclasses import dataclass
from typing import Any


@dataclass
class CoachingResponse:
    """
    Coaching response
    """
    success: bool
    data: Any
    message: str