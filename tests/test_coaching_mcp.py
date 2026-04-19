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



async def test_get_stroke_performance(main_mcp_client: Client[FastMCPTransport], get_swim_raw_data):
    start_date, end_date = get_swim_raw_data[1:]
    result = await main_mcp_client.call_tool("get_stroke_performance",
                                             {"stroke": "自由泳", 
                                              "start_date": start_date, 
                                              "end_date": end_date},
                                             raise_on_error=False)
    assert result.is_error == False


async def test_elt_extract_duration():
    from swim_mcp.utils.elt import parse_duration_to_seconds

    assert parse_duration_to_seconds("01‘45") == 105


async def test_get_training_plan_performance(main_mcp_client: Client[FastMCPTransport]):
    result = await main_mcp_client.call_tool("get_training_plan_performance",
                                             {
                                                 "training_plan_name": "2026年1月冬季游泳计划（12周/25米池/兼容蝶泳基础）"
                                            })
    
    assert result.is_error == False