"""
tests/test_pagination.py

分页工具单元测试
"""
import pytest
import time
from swim_mcp.utils.pagination import (
    create_page_token,
    decode_page_token,
    validate_and_extract_page_token,
    PaginatedResult
)


class TestPagination:
    """Unit tests for pagination utilities"""

    def test_create_page_token_basic(self):
        """Test basic token creation"""
        params = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        token = create_page_token(params, offset=0, limit=20)
        
        assert isinstance(token, str)
        assert len(token) > 0
        import base64
        try:
            base64.urlsafe_b64decode(token)
        except Exception:
            pytest.fail("Token is not valid base64")

    def test_decode_page_token_valid(self):
        """Test decoding a valid token"""
        params = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        token = create_page_token(params, offset=20, limit=10)
        decoded = decode_page_token(token)
        
        assert decoded is not None
        assert "o" in decoded
        assert "l" in decoded
        assert decoded["o"] == 20
        assert decoded["l"] == 10

    def test_decode_page_token_invalid(self):
        """Test decoding an invalid token returns None"""
        result = decode_page_token("not_a_valid_token")
        assert result is None

    def test_validate_and_extract_valid_token(self):
        """Test validation of a valid token"""
        params = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        token = create_page_token(params, offset=20, limit=10)
        
        is_valid, offset, limit = validate_and_extract_page_token(token, params)
        
        assert is_valid is True
        assert offset == 20
        assert limit == 10

    def test_validate_and_extract_token_mismatched_params(self):
        """Test token validation fails with different params"""
        params1 = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        params2 = {"start_date": "2026-02-01", "end_date": "2026-02-28"}
        
        token = create_page_token(params1, offset=0, limit=20)
        is_valid, _, _ = validate_and_extract_page_token(token, params2)
        
        assert is_valid is False

    def test_validate_and_extract_token_expired(self):
        """Test token validation fails for expired token"""
        params = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
        token = create_page_token(params, offset=0, limit=20, expiry_seconds=1)
        
        time.sleep(1.1)
        
        is_valid, _, _ = validate_and_extract_page_token(token, params)
        assert is_valid is False

    def test_validate_and_extract_invalid_token(self):
        """Test validation of an invalid token"""
        is_valid, offset, limit = validate_and_extract_page_token(
            "invalid_token", {"test": "params"}
        )
        
        assert is_valid is False
        assert offset == 0
        assert limit == 20

    def test_create_page_token_with_none_values(self):
        """Test token creation handles None values in params"""
        params = {"start_date": None, "end_date": None, "stroke": None}
        token = create_page_token(params, offset=0, limit=20)
        
        assert token is not None
        decoded = decode_page_token(token)
        assert decoded is not None

    def test_create_page_token_custom_expiry(self):
        """Test token creation with custom expiry"""
        params = {"start_date": "2026-01-01"}
        token = create_page_token(params, offset=0, limit=20, expiry_seconds=3600)
        
        decoded = decode_page_token(token)
        assert decoded["e"] == 3600

    def test_paginated_result_to_dict(self):
        """Test PaginatedResult.to_dict()"""
        data = [{"id": 1}, {"id": 2}]
        params = {"start_date": "2026-01-01"}
        
        result = PaginatedResult(data=data, offset=0, limit=10, params=params)
        result_dict = result.to_dict()
        
        assert result_dict["records"] == data
        assert result_dict["has_more"] is True
        assert "next_page_token" in result_dict

    def test_paginated_result_create_final_page(self):
        """Test PaginatedResult.create_final_page()"""
        data = [{"id": 1}]
        params = {"start_date": "2026-01-01"}
        
        result = PaginatedResult.create_final_page(
            data=data, offset=10, limit=10, params=params
        )
        
        assert result["records"] == data
        assert result["has_more"] is False
        assert "next_page_token" not in result

    def test_pagination_round_trip(self):
        """Test full pagination round trip"""
        params = {
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
            "stroke": "自由泳"
        }
        
        token1 = create_page_token(params, offset=0, limit=20)
        is_valid1, offset1, limit1 = validate_and_extract_page_token(token1, params)
        assert is_valid1 and offset1 == 0 and limit1 == 20
        
        token2 = create_page_token(params, offset=20, limit=20)
        is_valid2, offset2, limit2 = validate_and_extract_page_token(token2, params)
        assert is_valid2 and offset2 == 20 and limit2 == 20
        
        token3 = create_page_token(params, offset=40, limit=20)
        is_valid3, offset3, limit3 = validate_and_extract_page_token(token3, params)
        assert is_valid3 and offset3 == 40 and limit3 == 20
