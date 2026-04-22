"""
utils/pagination.py

可复用的分页工具
"""
import json
import base64
import hashlib
import time
from typing import Any, Optional


# Token 默认有效期（秒）- 30分钟
DEFAULT_TOKEN_EXPIRY_SECONDS = 1800


def create_page_token(
    params: dict,
    offset: int,
    limit: int,
    expiry_seconds: int = DEFAULT_TOKEN_EXPIRY_SECONDS
) -> str:
    """
    创建分页 token
    
    Args:
        params: 查询参数字典（用于验证 token 匹配）
        offset: 当前偏移量
        limit: 每页大小
        expiry_seconds: token 有效期，默认30分钟
    
    Returns:
        base64 编码的 token 字符串
    """
    data = {
        "p": hashlib.md5(
            json.dumps(params, sort_keys=True, default=str).encode()
        ).hexdigest()[:16],  # 参数哈希前16位
        "o": offset,
        "l": limit,
        "t": int(time.time()),  # 创建时间戳
        "e": expiry_seconds
    }
    return base64.urlsafe_b64encode(
        json.dumps(data, separators=(',', ':')).encode()
    ).decode()


def decode_page_token(token: str) -> Optional[dict]:
    """
    解码 token（不验证参数匹配）
    
    Returns:
        解码后的数据字典，或 None（token 格式错误）
    """
    try:
        return json.loads(base64.urlsafe_b64decode(token))
    except Exception:
        return None


def validate_and_extract_page_token(
    token: str,
    params: dict
) -> tuple[bool, int, int]:
    """
    验证 token 并提取分页信息
    
    Args:
        token: 分页 token
        params: 当前查询参数（用于验证 token 匹配）
    
    Returns:
        (是否有效, 偏移量, 每页大小)
        - 如果 token 无效或过期，返回 (False, 0, 默认值)
    """
    data = decode_page_token(token)
    if data is None:
        return False, 0, 20
    
    # 检查过期
    if time.time() - data["t"] > data["e"]:
        return False, 0, data["l"]
    
    # 验证参数哈希
    current_hash = hashlib.md5(
        json.dumps(params, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]
    if data["p"] != current_hash:
        return False, 0, data["l"]
    
    return True, data["o"], data["l"]


class PaginatedResult:
    """分页结果包装器（轻量模式：无 total 统计）"""
    
    def __init__(
        self,
        data: list,
        offset: int,
        limit: int,
        params: dict
    ):
        self.data = data
        self.offset = offset
        self.limit = limit
        self.params = params
    
    def to_dict(self) -> dict:
        """
        转换为字典格式
        - records: 记录列表
        - has_more: 是否有更多数据
        - next_page_token: 下一页令牌（仅在 has_more=true 时存在）
        """
        # 假设有下一页（返回 token）
        # 如果是最后一页，token 会被验证时发现数据为空或不足
        result = {
            "records": self.data,
            "has_more": True,
            "next_page_token": create_page_token(
                self.params,
                self.offset + self.limit,
                self.limit
            )
        }
        return result
    
    @staticmethod
    def create_final_page(data: list, offset: int, limit: int, params: dict) -> dict:
        """创建最后一页结果（无更多数据）"""
        return {
            "records": data,
            "has_more": False
        }
