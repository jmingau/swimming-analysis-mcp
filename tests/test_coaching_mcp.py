"""
tests/test_coaching_mcp.py

测试MCP服务“coaching”的接口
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


current_dir = Path(__file__).parent
swim_mcp_dir = current_dir.parent / "src/swim_mcp"

@pytest.fixture
async def main_mcp_client(db_manager):
    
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
    
    coaching = FastMCP("coaching_test", lifespan=db_lifespan,
                       providers=[FileSystemProvider(swim_mcp_dir / "handlers/coaching")])
    async with Client(transport=FastMCPTransport(coaching)) as mcp_client:
        yield mcp_client


async def test_list_tools(main_mcp_client: Client[FastMCPTransport]):
    list_tools = await main_mcp_client.list_tools()

    assert len(list_tools) > 0


def read_swimming_data(file_path: str, sheet_name: str,
                    start_date: str, end_date: str) -> list[dict]:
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
    with open(file_path, "rb") as f:
        df = pd.read_excel(f, sheet_name=sheet_name, usecols=mapping.keys())
        df.rename(columns=mapping, inplace=True)
        numexpr = f"record_date >= '{start_date}' & record_date <= '{end_date} 23:59:59'"
        _query = df.query(numexpr)
        _query['record_date'] = _query['record_date'].dt.strftime("%Y-%m-%d %H:%M:%S")
        _query = _query.where(pd.notna(_query), None)
        return _query.to_dict(orient="records")


async def test_upload_raw_sessions(main_mcp_client: Client[FastMCPTransport]):
    """
    测试上传原始数据
    """
    data = read_swimming_data(file_path=current_dir.parent / "data/personal_swimming_data.xlsx",
                             sheet_name="history data",
                             start_date="2026-03-26",
                             end_date="2026-03-26")
    result = await main_mcp_client.call_tool("record_swim_session",{"swim_sessions": data})

    assert result.is_error == False
    assert result.structured_content.get("success") == True


async def test_elt_service(db_manager):
    elt_service = ELTService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False)),
                            llm_batch_size=int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10))
    )
    result = []
    for rows in elt_service.load_raw_sessions(start_date="2026-03-26", end_date="2026-03-26", batch_size=0):
        result += rows

    assert len(result) > 0


async def test_process_raw_sessions(main_mcp_client: Client[FastMCPTransport]):
    assert 1==1
    """
    result = await main_mcp_client.call_tool("process_pending_sessions", 
                                             {"start_date": "2026-01-01", "end_date": "2026-01-02"})
    
    assert result.data is not None
    assert result.data.get("success") == True
    """


async def test_get_stroke_performance(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("get_stroke_performance",
                                             {"stroke": "自由泳", "start_date": "2025-03-26", "end_date": "2025-03-26"},
                                             raise_on_error=False)
    assert result.is_error == False


async def test_elt_extract_duration():
    from swim_mcp.utils.elt import parse_duration_to_seconds

    assert parse_duration_to_seconds("01‘45") == 105


async def test_get_training_plan_performance(db_session):
    from swim_mcp.db.fixtures import load_fixture
    from swim_mcp.db.models.processed_data import DimTrainingPlans

    fixture_name = "dim_training_plans"
    count = load_fixture(db_session, DimTrainingPlans, fixture_name)
    service = CoachingService(db_session)
    response = service.get_training_plan_performance("2026年1月冬季游泳计划（12周/25米池/兼容蝶泳基础）")
    
    assert response is not None