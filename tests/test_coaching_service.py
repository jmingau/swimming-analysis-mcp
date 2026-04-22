"""
tests/test_coaching_service.py

测试 CoachingService 的功能
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from swim_mcp.services.coaching_service import (
    CoachingService,
    _pace_trend,
    _swolf_trend,
    StrokePerformance,
    TrainingTypePerformance,
    TrainingPlanPerformance,
    PoolPerformance,
    SUMMARY_TYPE_MAP
)


class TestPaceTrend:
    """测试配速趋势计算"""

    def test_stable_trend(self):
        """测试稳定趋势"""
        # 相邻差值在3以内
        assert _pace_trend([100, 102, 101, 100]) == "stable"

    def test_improving_trend(self):
        """测试改善趋势（配速降低）"""
        # 最后值比初始值低3以上（配速降低=更快=改善）
        assert _pace_trend([100, 95, 90, 85]) == "improving"

    def test_declining_trend(self):
        """测试下降趋势（配速升高）"""
        # 最后值比初始值高3以上（配速升高=更慢=下降）
        assert _pace_trend([85, 90, 95, 100]) == "declining"

    def test_single_value(self):
        """测试单个值"""
        assert _pace_trend([100]) == "stable"

    def test_two_values_improving(self):
        """测试两个值-改善"""
        assert _pace_trend([100, 85]) == "improving"

    def test_two_values_declining(self):
        """测试两个值-下降"""
        assert _pace_trend([85, 100]) == "declining"

    def test_two_values_stable(self):
        """测试两个值-稳定"""
        assert _pace_trend([100, 100]) == "stable"

    def test_empty_list(self):
        """测试空列表"""
        assert _pace_trend([]) == "stable"

    def test_boundary_improving(self):
        """测试边界值-刚好改善"""
        assert _pace_trend([100, 96]) == "improving"

    def test_boundary_declining(self):
        """测试边界值-刚好下降"""
        assert _pace_trend([96, 100]) == "declining"


class TestSwolfTrend:
    """测试SWOLF趋势计算"""

    def test_stable_trend(self):
        """测试稳定趋势"""
        assert _swolf_trend([40, 41, 40, 41]) == "stable"

    def test_improving_trend(self):
        """测试改善趋势（SWOLF降低）"""
        assert _swolf_trend([40, 38, 35, 32]) == "improving"

    def test_declining_trend(self):
        """测试下降趋势（SWOLF升高）"""
        assert _swolf_trend([32, 35, 38, 40]) == "declining"

    def test_single_value(self):
        """测试单个值"""
        assert _swolf_trend([40]) == "stable"

    def test_two_values_improving(self):
        """测试两个值-改善"""
        assert _swolf_trend([40, 35]) == "improving"

    def test_two_values_declining(self):
        """测试两个值-下降"""
        assert _swolf_trend([35, 40]) == "declining"

    def test_empty_list(self):
        """测试空列表"""
        assert _swolf_trend([]) == "stable"

    def test_boundary_improving(self):
        """测试边界值-刚好改善"""
        assert _swolf_trend([40, 38]) == "improving"

    def test_boundary_declining(self):
        """测试边界值-刚好下降"""
        assert _swolf_trend([38, 40]) == "declining"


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


class TestPoolPerformance:
    """测试 PoolPerformance 数据类"""

    def test_pool_performance_creation(self):
        """测试创建PoolPerformance对象"""
        pool_perf = PoolPerformance(
            sessions_count=5,
            total_distance_meters=2500,
            total_duration_seconds=3600,
            total_moving_duration=3500,
            avg_pace_seconds=144,
            best_pace_seconds=135,
            avg_strote_rate=45,
            avg_stroke_distance_cm=75,
            best_stroke_distance_cm=80,
            avg_swolf=38,
            best_swolf=35,
            swolf_trend="improving",
            pace_trend="stable"
        )
        
        assert pool_perf.sessions_count == 5
        assert pool_perf.avg_pace_seconds == 144
        assert pool_perf.swolf_trend == "improving"


class TestStrokePerformance:
    """测试 StrokePerformance 数据类"""

    def test_stroke_performance_creation(self):
        """测试创建StrokePerformance对象"""
        stroke_perf = StrokePerformance(
            stroke="自由泳",
            period_start="2026-01-01",
            period_end="2026-01-31",
            sessions_count=10,
            total_distance_meters=5000,
            total_duration_seconds=7200,
            total_moving_duration=7000,
            total_calories=500,
            avg_calories=50,
            avg_heart_rate=140,
            max_heart_rate=165,
            heart_rate_zone={"Z2": 3000, "Z3": 2000},
            pool_performance={"25m": PoolPerformance(
                sessions_count=8,
                total_distance_meters=4000,
                total_duration_seconds=5760,
                total_moving_duration=5600,
                avg_pace_seconds=144,
                best_pace_seconds=140,
                avg_strote_rate=45,
                avg_stroke_distance_cm=75,
                best_stroke_distance_cm=80,
                avg_swolf=38,
                best_swolf=35,
                swolf_trend="stable",
                pace_trend="stable"
            )}
        )
        
        assert stroke_perf.stroke == "自由泳"
        assert stroke_perf.sessions_count == 10
        assert "25m" in stroke_perf.pool_performance


class TestTrainingTypePerformance:
    """测试 TrainingTypePerformance 数据类"""

    def test_training_type_performance_creation(self):
        """测试创建TrainingTypePerformance对象"""
        type_perf = TrainingTypePerformance(
            training_type="自由泳技术",
            training_purpose="技术打磨",
            training_category="练习",
            period_start="2026-01-01",
            period_end="2026-01-31",
            sessions_count=5,
            total_distance_meters=2500,
            total_duration_seconds=3600,
            total_moving_duration=3500,
            total_calories=250,
            stroke_performances=[]
        )
        
        assert type_perf.training_type == "自由泳技术"
        assert type_perf.training_purpose == "技术打磨"
        assert len(type_perf.stroke_performances) == 0


class TestTrainingPlanPerformance:
    """测试 TrainingPlanPerformance 数据类"""

    def test_training_plan_performance_creation(self):
        """测试创建TrainingPlanPerformance对象"""
        plan_perf = TrainingPlanPerformance(
            training_plan="2026年1月计划",
            plan_start_at="2026-01-01",
            plan_end_at="2026-01-31",
            plan_status="进行中",
            plan_weeks="4周",
            period_start="2026-01-01",
            period_end="2026-01-31",
            period_weeks=4,
            period_days=28,
            sessions_count=12,
            total_distance_meters=6000,
            total_duration_seconds=8640,
            total_moving_duration=8400,
            total_calories=600,
            training_type_performances=[]
        )
        
        assert plan_perf.training_plan == "2026年1月计划"
        assert plan_perf.period_weeks == 4
        assert plan_perf.sessions_count == 12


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
