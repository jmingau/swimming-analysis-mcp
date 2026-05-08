"""
tests/test_coaching_service.py

测试 CoachingService 的功能
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from swim_mcp.services.coaching_service import (
    CoachingService,
    StrokePerformance,
    SUMMARY_TYPE_MAP
)



class TestCoachingServiceUnit:
    """测试 CoachingService 单元测试（使用mock）"""

    @pytest.fixture
    def mock_session(self):
        """创建mock的数据库session"""
        session = MagicMock()
        return session

    @pytest.fixture
    def coaching_service(self, mock_session):
        """创建CoachingService实例"""
        return CoachingService(mock_session)

    def test_init(self, coaching_service, mock_session):
        """测试服务初始化"""
        assert coaching_service._reader == mock_session

    def test_get_stroke_performance_invalid_stroke(self, coaching_service, mock_session):
        """测试无效泳姿"""
        # Mock查询返回None
        mock_session.scalar.return_value = None
        
        with pytest.raises(ValueError, match="Invalid stroke"):
            coaching_service.get_stroke_performance("无效泳姿", "2026-01-01", "2026-01-31")

    def test_get_stroke_performance_no_sessions(self, coaching_service, mock_session):
        """测试泳姿存在但无训练记录"""
        # Mock泳姿存在
        mock_style = Mock()
        mock_style.style_id = 1
        mock_style.style_name = "自由泳"
        mock_session.scalar.return_value = mock_style
        
        # Mock训练记录为空
        mock_session.execute.return_value.mappings.return_value = []
        
        result = coaching_service.get_stroke_performance("自由泳", "2026-01-01", "2026-01-31")
        
        assert isinstance(result, StrokePerformance)
        assert result.sessions_count == 0
        assert result.total_distance_meters == 0

    def test_get_training_type_performance_invalid_type(self, coaching_service, mock_session):
        """测试无效训练类型"""
        mock_session.scalar.return_value = None
        
        with pytest.raises(ValueError, match="Invalid training type"):
            coaching_service.get_training_type_performance("无效类型", "2026-01-01", "2026-01-31")

    def test_get_training_plan_performance_invalid_plan(self, coaching_service, mock_session):
        """测试无效训练计划"""
        mock_session.scalar.return_value = None
        
        with pytest.raises(ValueError, match="Invalid training plan"):
            coaching_service.get_training_plan_performance("无效计划")

    def test_query_swimming_summary_invalid_type(self, coaching_service, mock_session):
        """测试无效汇总类型"""
        with pytest.raises(ValueError, match="Invalid summary type"):
            coaching_service.query_swimming_summary("invalid_type", "2026-01-01", "2026-01-07")

    def test_query_swimming_summary_weekly(self, coaching_service, mock_session):
        """测试周度汇总查询"""
        # Mock返回空结果
        mock_session.scalars.return_value = []
        
        result = coaching_service.query_swimming_summary(
            "weekly_summary", 
            "2026-01-06",  # 周一
            "2026-01-12"   # 周日
        )
        
        assert isinstance(result, list)

    def test_query_swimming_summary_monthly(self, coaching_service, mock_session):
        """测试月度汇总查询"""
        mock_session.scalars.return_value = []
        
        result = coaching_service.query_swimming_summary(
            "monthly_summary",
            "2026-01-01",  # 月初
            "2026-01-31"   # 月末
        )
        
        assert isinstance(result, list)

    def test_summary_type_map_keys(self):
        """测试SUMMARY_TYPE_MAP包含正确的键"""
        assert "weekly_summary" in SUMMARY_TYPE_MAP
        assert "monthly_summary" in SUMMARY_TYPE_MAP
        assert len(SUMMARY_TYPE_MAP) == 2

    def test_get_swimming_records_empty(self, coaching_service, mock_session):
        """测试获取空训练记录"""
        mock_session.execute.return_value.mappings.return_value = []
        
        records, has_more = coaching_service.get_swimming_records(
            "2026-01-01",
            "2026-01-31"
        )
        
        assert records == []
        assert has_more is False

    def test_get_swimming_records_with_strokes(self, coaching_service, mock_session):
        """测试按泳姿过滤获取记录"""
        mock_session.execute.return_value.mappings.return_value = []
        
        result, has_more = coaching_service.get_swimming_records(
            "2026-01-01",
            "2026-01-31",
            strokes=["自由泳"]
        )
        
        assert isinstance(result, list)

    def test_get_swimming_records_with_limit(self, coaching_service, mock_session):
        """测试带limit参数获取记录"""
        mock_session.execute.return_value.mappings.return_value = []
        
        result, has_more = coaching_service.get_swimming_records(
            "2026-01-01",
            "2026-01-31",
            limit=10
        )
        
        assert isinstance(result, list)


class TestCoachingServiceIntegration:
    """测试 CoachingService 集成测试（使用真实数据库）"""

    def test_get_stroke_performance_real(self, db_session):
        """测试真实的泳姿表现查询"""
        service = CoachingService(db_session)
        
        # 查询不存在的泳姿
        with pytest.raises(ValueError):
            service.get_stroke_performance("测试泳姿", "2026-01-01", "2026-01-31")

    def test_query_summary_with_invalid_dates(self, db_session):
        """测试无效日期的汇总查询"""
        service = CoachingService(db_session)
        
        # 无效的summary类型
        with pytest.raises(ValueError):
            service.query_swimming_summary("invalid", "2026-01-01", "2026-01-07")

    def test_get_training_type_performance_real(self, db_session):
        """测试真实的训练类型表现查询"""
        service = CoachingService(db_session)
        
        # 查询不存在的训练类型
        with pytest.raises(ValueError):
            service.get_training_type_performance("测试类型", "2026-01-01", "2026-01-31")

    def test_get_training_plan_performance_real(self, db_session):
        """测试真实的训练计划表现查询"""
        service = CoachingService(db_session)
        
        # 查询不存在的训练计划
        with pytest.raises(ValueError):
            service.get_training_plan_performance("测试计划")

    def test_get_swimming_records_real(self, db_session):
        """测试真实的游泳记录查询"""
        service = CoachingService(db_session)
        
        # 查询范围外的数据
        result, has_more = service.get_swimming_records(
            "2020-01-01",
            "2020-01-31"
        )
        
        assert isinstance(result, list)
        assert len(result) == 0
        assert has_more is False

    def test_get_swimming_records_with_filters(self, db_session):
        """测试带过滤条件的记录查询"""
        service = CoachingService(db_session)
        
        # 测试不同的过滤表达式
        result, has_more = service.get_swimming_records(
            "2020-01-01",
            "2020-01-31",
            filter_expr=[("distance", ">=", 1000)]
        )
        
        assert isinstance(result, list)

    def test_get_swimming_records_segments_real(self, db_session):
        """测试真实的游泳记录查询"""
        service = CoachingService(db_session)
        
        # 查询范围外的数据
        result, has_more = service.get_swimming_records_segments(
            ["2020-01-01",
            "2020-01-31"]
        )
        
        assert isinstance(result, list)
        assert len(result) == 0
        assert has_more is False
