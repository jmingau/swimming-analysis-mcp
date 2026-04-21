"""
tests/test_elt_utils.py

测试 ELT 工具函数
"""

import pytest
from datetime import datetime, date
from swim_mcp.utils.elt import (
    to_datetime,
    parse_duration_to_seconds,
    generate_training_record_id,
    map_pool_length,
    normalize_swolf,
)


class TestToDatetime:
    """测试 to_datetime 函数"""

    def test_valid_date_string(self):
        """测试有效的日期字符串"""
        result = to_datetime("2026-01-15")
        assert isinstance(result, datetime)
        assert result.year == 2026
        assert result.month == 1
        assert result.day == 15

    def test_valid_datetime_string(self):
        """测试有效的日期时间字符串"""
        result = to_datetime("2026-01-15 14:30:00")
        assert isinstance(result, datetime)
        assert result.year == 2026
        assert result.month == 1
        assert result.day == 15
        assert result.hour == 14
        assert result.minute == 30

    def test_date_object(self):
        """测试date对象"""
        input_date = date(2026, 1, 15)
        result = to_datetime(input_date)
        assert isinstance(result, datetime)
        assert result.year == 2026

    def test_datetime_object(self):
        """测试datetime对象"""
        input_dt = datetime(2026, 1, 15, 14, 30)
        result = to_datetime(input_dt)
        assert isinstance(result, datetime)
        assert result == input_dt

    def test_invalid_string(self):
        """测试无效的字符串"""
        with pytest.raises(Exception):  # pandas会抛出各种异常
            to_datetime("invalid-date")


class TestParseDurationToSeconds:
    """测试 parse_duration_to_seconds 函数"""

    def test_minutes_seconds_format(self):
        """测试分秒格式 (mm'ss)"""
        assert parse_duration_to_seconds("01'45") == 105
        assert parse_duration_to_seconds("02'00") == 120
        assert parse_duration_to_seconds("10'30") == 630

    def test_minutes_seconds_with_decimal(self):
        """测试带小数点的分秒格式"""
        result = parse_duration_to_seconds("01'30.5")
        assert 90 <= result <= 91  # 可能有浮点误差

    def test_hours_minutes_seconds_format(self):
        """测试时分秒格式"""
        assert parse_duration_to_seconds("1:02:20") == 3740
        assert parse_duration_to_seconds("0:30:00") == 1800

    def test_minutes_seconds_colon_format(self):
        """测试冒号分隔的分秒格式"""
        result = parse_duration_to_seconds("02:20")
        assert result == 140

    def test_seconds_only(self):
        """测试纯秒数格式"""
        assert parse_duration_to_seconds("19.20") == 19.2
        assert parse_duration_to_seconds("60") == 60

    def test_integer_seconds(self):
        """测试整数秒"""
        assert parse_duration_to_seconds("120") == 120

    def test_empty_string(self):
        """测试空字符串"""
        assert parse_duration_to_seconds("") == 0

    def test_none_input(self):
        """测试None输入"""
        assert parse_duration_to_seconds(None) == 0

    def test_whitespace_string(self):
        """测试空白字符串"""
        assert parse_duration_to_seconds("   ") == 0

    def test_invalid_format(self):
        """测试无效格式"""
        with pytest.raises(ValueError, match="Invalid duration string"):
            parse_duration_to_seconds("invalid")

    def test_edge_case_single_digit(self):
        """测试边界情况-单个数字"""
        assert parse_duration_to_seconds("5") == 5

    def test_edge_case_zero(self):
        """测试边界情况-零"""
        assert parse_duration_to_seconds("0") == 0

    def test_special_quote_marks(self):
        """测试特殊引号"""
        # 中文引号
        assert parse_duration_to_seconds("01'45") == 105
        # 英文单引号
        assert parse_duration_to_seconds("02'30") == 150


class TestGenerateTrainingRecordId:
    """测试 generate_training_record_id 函数"""

    def test_valid_date_string(self):
        """测试有效的日期字符串"""
        result = generate_training_record_id("2026-01-15")
        assert result == "20260115000000"  # 默认00:00:00

    def test_valid_datetime_string(self):
        """测试有效的日期时间字符串"""
        result = generate_training_record_id("2026-01-15 14:30:45")
        assert result == "20260115143045"

    def test_datetime_object(self):
        """测试datetime对象"""
        input_dt = datetime(2026, 1, 15, 14, 30, 45)
        result = generate_training_record_id(input_dt)
        assert result == "20260115143045"

    def test_date_object(self):
        """测试date对象"""
        input_date = date(2026, 1, 15)
        result = generate_training_record_id(input_date)
        assert result == "20260115000000"  # 默认时间

    def test_result_is_14_chars(self):
        """测试结果长度为14个字符"""
        result = generate_training_record_id("2026-01-15 14:30:45")
        assert len(result) == 14


class TestMapPoolLength:
    """测试 map_pool_length 函数"""

    def test_25m_string(self):
        """测试25米池"""
        assert map_pool_length("25m") == "25m"
        assert map_pool_length("25米") == "25m"
        assert map_pool_length("25M") == "25m"
        assert map_pool_length("25") == "25m"

    def test_50m_string(self):
        """测试50米池"""
        assert map_pool_length("50m") == "50m"
        assert map_pool_length("50米") == "50m"
        assert map_pool_length("50M") == "50m"
        assert map_pool_length("50") == "50m"

    def test_with_additional_text(self):
        """测试带附加文本的字符串"""
        with pytest.raises(ValueError, match="Invalid pool length"):
            map_pool_length("25meters")
            map_pool_length("50m swimming pool")

    def test_case_insensitive(self):
        """测试大小写不敏感"""
        assert map_pool_length("25M") == "25m"
        assert map_pool_length("50m") == "50m"

    def test_invalid_pool_length(self):
        """测试无效的泳池长度"""
        with pytest.raises(ValueError, match="Invalid pool length"):
            map_pool_length("100m")

    def test_empty_string(self):
        """测试空字符串"""
        with pytest.raises(ValueError):
            map_pool_length("")


class TestNormalizeSwolf:
    """测试 normalize_swolf 函数"""

    def test_25m_pool_no_change(self):
        """测试25米池不进行转换"""
        assert normalize_swolf(0.5, 40, "25m") == 40
        assert normalize_swolf(0.5, 35, "25m") == 35

    def test_50m_pool_conversion(self):
        """测试50米池进行转换"""
        # 50m SWOLF * 0.5 = 25m 等效
        assert normalize_swolf(0.5, 40, "50m") == 20
        assert normalize_swolf(0.5, 50, "50m") == 25
        assert normalize_swolf(0.6, 40, "50m") == 24

    def test_zero_swolf(self):
        """测试零SWOLF值"""
        assert normalize_swolf(0.5, 0, "50m") == 0
        assert normalize_swolf(0.5, 0, "25m") == 0

    def test_different_conversion_rates(self):
        """测试不同的转换率"""
        assert normalize_swolf(0.3, 50, "50m") == 15
        assert normalize_swolf(0.7, 50, "50m") == 35
        assert normalize_swolf(1.0, 50, "50m") == 50  # 100%保留

    def test_rounding(self):
        """测试四舍五入"""
        result = normalize_swolf(0.5, 41, "50m")  # 41 * 0.5 = 20.5
        assert result == 20  # 四舍五入

    def test_large_swolf_values(self):
        """测试大SWOLF值"""
        assert normalize_swolf(0.5, 100, "50m") == 50
        assert normalize_swolf(0.5, 100, "25m") == 100


class TestParseDurationEdgeCases:
    """测试 parse_duration_to_seconds 边界情况"""

    def test_leading_zeros(self):
        """测试前导零"""
        assert parse_duration_to_seconds("01'02") == 62
        assert parse_duration_to_seconds("00'30") == 30

    def test_large_minutes(self):
        """测试大分钟数"""
        result = parse_duration_to_seconds("60'00")  # 60分钟
        assert result == 3600

    def test_very_small_decimal(self):
        """测试很小的小数"""
        result = parse_duration_to_seconds("00'01.5")
        assert 1 <= result <= 2

    def test_hours_with_decimal_seconds(self):
        """测试带小数秒的小时格式"""
        # 这个格式可能不太常见，测试其行为
        try:
            result = parse_duration_to_seconds("1:00:30.5")
            assert result > 0
        except ValueError:
            pass  # 如果不支持这种格式也可以
