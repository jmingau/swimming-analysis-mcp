"""
tests/test_coaching_mcp.py

测试MCP服务"coaching"的接口
"""

from fastmcp.client import Client
from fastmcp import FastMCP
from fastmcp.client.transports import FastMCPTransport
from fastmcp.server.lifespan import lifespan
from fastmcp.server.providers import FileSystemProvider
from dataclasses import dataclass
from swim_mcp.db.engine import DatabaseManager
from swim_mcp.services.elt_service import ELTService
from swim_mcp.services.coaching_service import CoachingService
from pathlib import Path
import pytest
import os


current_dir = Path(__file__).parent


@pytest.fixture
async def main_mcp_client(db_manager):
    @dataclass
    class ConfigContext:
        """
        Application configuration.
        """
        llm_api_key: str
        llm_base_url: str
        llm_model_name: str
        llm_batch_size: int
        llm_streaming: bool = False


    @dataclass
    class AppContext:
        db: DatabaseManager
        config: ConfigContext
    
    @lifespan
    async def db_lifespan(server: FastMCP):
        """
        Initialize the database connection.
        """
        config = ConfigContext(
            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
            llm_batch_size=int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10)),
            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False))
        )
        yield AppContext(db=db_manager, config=config)

    swim_mcp_dir = current_dir.parent / "src/swim_mcp"
    coaching = FastMCP("coaching_test", lifespan=db_lifespan,
                       providers=[FileSystemProvider(swim_mcp_dir / "handlers/coaching")])
    async with Client(transport=FastMCPTransport(coaching)) as mcp_client:
        yield mcp_client


@pytest.fixture
def get_swim_raw_data():
    import pandas as pd

    mapping = {
        "日期": "record_date",
        "泳姿": "swimming_style",
        "运动时长": "duration",
        "距离(m)": "distance",
        "平均配速(/100m)": "average_pace",
        "划水速率(/min)": "stroke_rate",
        "划水距离(cm)": "stroke_distance",
        "划水次数": "stroke_count",
        "热量消耗(kcal)": "calorie_burnt",
        "平均心率(bpm)": "average_heart_rate",
        "最大心率(bpm)": "max_heart_rate",
        "最小心率(bpm)": "min_heart_rate",
        "泳池长度": "pool_length",
        "SWOLF": "swolf",
        "心率区间分布": "heart_rate_zone_distribution",
        "移动时间": "moving_time",
        "休息时间": "rest_time",
        "TSS(s)": "tss",
        "EPOC": "epoc",
        "PTE": "pte",
        "温度(℃)": "temperature",
        "个人感受": "personal_feeling",
        "备注": "remark",
        "混合类型": "medley_style",
        "练习项目": "training_type",
        "练习计划": "training_plan"
        }
    file_path = current_dir / "data/swimming_data_sample.csv"
    with open(file_path, "r") as f:
        df = pd.read_csv(f, usecols=mapping.keys(), parse_dates=["日期"])
        df.rename(columns=mapping, inplace=True)
        datas = df.to_dict(orient="records")
        start_date = (df["record_date"].min()).strftime("%Y-%m-%d")
        end_date = (df["record_date"].max()).strftime("%Y-%m-%d")

    return datas, start_date, end_date


async def test_list_tools(main_mcp_client: Client[FastMCPTransport]):
    list_tools = await main_mcp_client.list_tools()

    assert len(list_tools) > 0


async def test_upload_raw_sessions(main_mcp_client: Client[FastMCPTransport], get_swim_raw_data):
    """
    测试上传原始数据
    """
    data = get_swim_raw_data[0]
    result = await main_mcp_client.call_tool("record_swim_session",{"swim_sessions": data})

    assert result.is_error == False
    assert result.structured_content.get("success") == True


async def test_elt_service(db_manager, get_swim_raw_data):
    elt_service = ELTService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False)),
                            llm_batch_size=int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10))
    )
    processed = 0
    raw_data, start_date, end_date = get_swim_raw_data
    for rows in elt_service.load_raw_sessions(start_date=start_date, end_date=end_date, batch_size=0):
        sessions = elt_service.transform_raw_sessions(rows,["swim_training", "swim_heart_rate_zone"])
        _r = elt_service.insert_processed_sessions(sessions)
        processed += _r.processed

    assert len(raw_data) == processed



async def test_query_performance_stroke(main_mcp_client: Client[FastMCPTransport], get_swim_raw_data):
    start_date, end_date = get_swim_raw_data[1:]
    result = await main_mcp_client.call_tool("query_performance",
                                             {"performance_type": "stroke",
                                              "name": "自由泳",
                                              "start_date": start_date,
                                              "end_date": end_date},
                                             raise_on_error=False)
    assert result.is_error == False


async def test_elt_extract_duration():
    from swim_mcp.utils.elt import parse_duration_to_seconds

    assert parse_duration_to_seconds("01'45") == 105


async def test_query_performance_training_plan(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("query_performance",
                                             {
                                                 "performance_type": "training_plan",
                                                 "name": "2026年1月冬季游泳计划（12周/25米池/兼容蝶泳基础）"
                                            })

    assert result.is_error == False


async def test_add_training_plan(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("add_training_plan",
                                             {
                                                 "name": "测试训练计划",
                                                 "status": "进行中",
                                                 "start_at": "2026-01-01",
                                                 "description": "测试内容"
                                            })
    
    assert result.is_error == False
    assert result.structured_content.get("success") == True


async def test_update_training_plan(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("update_training_plan",
                                             {
                                                 "name": "测试训练计划",
                                                 "status": "结束",
                                                 "end_at": "2026-01-02",
                                                 "description": "测试结束"
                                            })
    
    assert result.is_error == False
    assert result.structured_content.get("success") == True


async def test_get_training_plan(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("get_training_plans",
                                             {
                                                 "names": ["测试训练计划",
                                                           "2026年1月冬季游泳计划（12周/25米池/兼容蝶泳基础）"],
                                                 "status": "进行中"   
                                            })
    
    assert result.is_error == False
    assert result.structured_content.get("success") == True


# ========== Tests for add_swim_medley_style ==========

from unittest.mock import MagicMock, AsyncMock, patch
from swim_mcp.handlers.coaching.admin import add_swim_medley_style


class MockLifespanContext:
    """Mock lifespan context with db manager"""
    def __init__(self, db):
        self.db = db


class MockContext:
    """Mock FastMCP Context"""
    def __init__(self, db_manager):
        self.lifespan_context = MockLifespanContext(db_manager)


class TestAddSwimMedleyStyle:
    """Unit tests for add_swim_medley_style function"""

    @pytest.mark.asyncio
    async def test_add_medley_style_success(self):
        """
        Test successful addition of a new medley style
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = []  # No existing record
        mock_dim_service.create.return_value = 1  # Success

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service', 
                   return_value=mock_dim_service) as mock_get_service:
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="自蛙(100+50)",
                description="自游泳100米+蛙泳50米组合"
            )

            assert response.success is True
            assert response.data == "成功添加混合泳组合 '自蛙(100+50)'"
            assert response.message == "操作成功"
            mock_get_service.assert_called_once_with(mock_db_manager, "swim_combinations")
            mock_dim_service.read.assert_called_once_with([("combination_name", "=", "自蛙(100+50)")])
            mock_dim_service.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_add_medley_style_duplicate(self):
        """
        Test adding a medley style that already exists
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = [{"combination_name": "自蛙(100+50)"}]  # Existing record

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service) as mock_get_service:
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="自蛙(100+50)",
                description="自游泳100米+蛙泳50米组合"
            )

            assert response.success is False
            assert response.data == "该组合 '自蛙(100+50)' 已存在"
            assert response.message == "操作失败！"
            mock_get_service.assert_called_once_with(mock_db_manager, "swim_combinations")
            mock_dim_service.read.assert_called_once()
            mock_dim_service.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_add_medley_style_value_error(self):
        """
        Test handling of ValueError during read operation
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.side_effect = ValueError("Invalid filter expression")

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service):
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="蝶仰(50+50)",
                description="蝶泳50米+仰泳50米"
            )

            assert response.success is False
            assert "操作失败！" in response.message
            assert "Invalid filter expression" in response.message

    @pytest.mark.asyncio
    async def test_add_medley_style_type_error(self):
        """
        Test handling of TypeError during read operation
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.side_effect = TypeError("Unsupported operand type")

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service):
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="蛙自(100+100)",
                description="蛙泳100米+自由泳100米"
            )

            assert response.success is False
            assert "失败！" in response.message
            assert "Unsupported operand type" in response.message

    @pytest.mark.asyncio
    async def test_add_medley_style_general_exception(self):
        """
        Test handling of unexpected exception during create operation
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = []  # No existing record
        mock_dim_service.create.side_effect = Exception("Database connection lost")

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service):
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="混合泳(200)",
                description="200米混合泳"
            )

            assert response.success is False
            assert response.message == "操作失败！系统错误"

    @pytest.mark.asyncio
    async def test_add_medley_style_empty_description(self):
        """
        Test adding medley style with empty description (default parameter)
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = []
        mock_dim_service.create.return_value = 1

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service) as mock_get_service:
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="仰泳(100)"
            )

            assert response.success is True
            assert response.data == "成功添加混合泳组合 '仰泳(100)'"
            # Verify create was called with empty description
            call_args = mock_dim_service.create.call_args[0][0]
            assert call_args[0]["combination_name"] == "仰泳(100)"
            assert call_args[0]["description"] == ""

    @pytest.mark.asyncio
    async def test_add_medley_style_special_characters_in_name(self):
        """
        Test adding medley style with special characters in name
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = []
        mock_dim_service.create.return_value = 1

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service):
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="自-蛙(100+50m)",
                description="测试特殊字符"
            )

            assert response.success is True
            assert response.data == "成功添加混合泳组合 '自-蛙(100+50m)'"

    @pytest.mark.asyncio
    async def test_add_medley_style_chinese_name(self):
        """
        Test adding medley style with Chinese name
        """
        mock_db_manager = MagicMock()
        mock_dim_service = MagicMock()
        mock_dim_service.read.return_value = []
        mock_dim_service.create.return_value = 1

        with patch('swim_mcp.handlers.coaching.admin.get_dim_service',
                   return_value=mock_dim_service):
            ctx = MockContext(mock_db_manager)
            response = await add_swim_medley_style(
                ctx=ctx,
                name="蝶泳+仰泳+背泳+自由泳",
                description="完整混合泳组合"
            )

            assert response.success is True
            assert response.message == "操作成功"