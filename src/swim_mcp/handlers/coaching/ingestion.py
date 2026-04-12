"""
handlers/coaching/ingestion.py

MCP tools for data ingestion and ETL pipeline.
These are thin wrappers — all logic lives in ETLService.

Tools:
    process_pending_sessions  ← main ETL trigger
    record_swim_session       ← manual single-session insert into raw_data
"""

from fastmcp import Context
from fastmcp.tools import tool
from typing_extensions import TypedDict
from datetime import datetime
from ...services.elt_service import ELTService
from . import CoachingResponse


class SwimSession(TypedDict):
    record_date: datetime
    swimming_style: str
    medley_style: str | None
    training_type: str | None
    training_plan: str | None
    duration: str
    distance: int
    pool_length: str
    average_pace: str
    stroke_rate: int | None
    stroke_distance: int | None
    stroke_count: int | None
    calorie_burnt: int
    average_heart_rate: int
    max_heart_rate: int
    min_heart_rate: int
    swolf: int | None
    heart_rate_zone_distribution: str
    moving_time: str | None
    rest_time: str | None
    tss: int
    epoc: int
    pte: float
    temperature: int
    personal_feeling: str | None
    remark: str | None


@tool
async def process_pending_sessions(
    ctx: Context,
    start_date: str = None,
    end_date: str = None
) -> CoachingResponse:
    """
    Run the ETL pipeline: transforms raw swim sessions into the analytical model.

    Picks up sessions from raw_data that haven't been processed yet,
    then populates fact_swim_training, fact_heart_rate_zone, and dim_date.

    Use this after recording new sessions, or to do a full historical sync.
    Do NOT use for querying or analysis — use coaching tools for that.

    Args:
        start_date:      ISO date "YYYY-MM-DD". Defaults to all-time if omitted.
        end_date:        ISO date "YYYY-MM-DD". Defaults to today if omitted.

    Returns:
        CoachingResponse{
            success: bool,
            data: ETLResult,  ← result of sessions processed
            message: str      ← human-readable summary
        }
    """
    response = CoachingResponse(success=True, data=None, message="数据处理成功")
    elt_service = ELTService(
        db_manager=ctx.lifespan_context.db,
        llm_api_key=ctx.lifespan_context.config.llm_api_key,
        llm_base_url=ctx.lifespan_context.config.llm_base_url,
        llm_model_name=ctx.lifespan_context.config.llm_model_name,
        llm_streaming=ctx.lifespan_context.config.llm_streaming,
        llm_batch_size=ctx.lifespan_context.config.llm_batch_size
    )
    
    try:
        response.data = elt_service.process_raw_sessions(start_date, end_date, batch_size=1000)
    except Exception as e:
        response.success = False
        response.message = "数据处理失败！" + str(e)

    return response


@tool
async def record_swim_session(
    ctx: Context,
    swim_sessions: list[SwimSession]
) -> CoachingResponse:
    """
    Record new swim sessions into raw_data. Does NOT process it yet.
    Call process_pending_sessions afterwards to push it into the analytical model.

    Args:
        swim_sessions: list[SwimSession], SwimSession is a object with the following fields:
            record_date: str 日期, 格式: "YYYY-MM-DD HH:MM:SS"
            swimming_style: str 泳姿，可选：自由泳、蛙泳、仰泳、蝶泳、混合泳、反蛙泳
            medley_style: str 混合类型，如：自蛙 (150+25)
            training_type: str 训练项目，如：自由泳技术
            training_plan: str 训练计划，如：基础训练计划
            duration: str 运动时长，格式：mm'ss[.ss] e.g. 45'30
            distance: int 距离(m) 如：2000
            pool_length: str 泳池长度，可选："25m" or "50m"
            average_pace: str 平均配速(/100m)，格式：mm'ss e.g. "2'05"
            stroke_rate: int 划频(/min) e.g. 24
            stroke_distance: int 划水距离(cm) e.g. 150
            stroke_count: int 划水次数 e.g. 100
            calorie_burnt: int 热量消耗(kcal) e.g. 200
            average_heart_rate: int 平均心率(bpm) e.g. 120
            max_heart_rate: int 最大心率(bpm) e.g. 145
            min_heart_rate: int 最小心率(bpm) e.g. 70
            swolf: int SWOLF e.g. 100
            heart_rate_zone_distribution: str 心率区间分布，如："141 - 150 : 0%, 00.0\n132 - 141 : 10%, 41.6"
            moving_time: str 移动时间，格式：mm'ss[.ss] e.g. "30'00"
            rest_time: str 休息时间，格式：mm'ss[.ss] e.g. "05'00"
            tss: int 训练压力分数 e.g. 100
            epoc: int 运动后过量氧耗 e.g. 100
            pte: int 泳池训练效果/表现 e.g. 0.5
            temperature: int 池水温度 e.g. 25
            personal_feeling: str 个人感觉
            remark: str 备注信息

    Returns:
        CoachingResponse({ success: bool, message: str, data: any })
    """
    response = CoachingResponse(success=True, data=None, message="登记成功")
    elt_service = ELTService(
        db_manager=ctx.lifespan_context.db,
        llm_api_key=ctx.lifespan_context.config.llm_api_key,
        llm_base_url=ctx.lifespan_context.config.llm_base_url,
        llm_model_name=ctx.lifespan_context.config.llm_model_name,
        llm_streaming=ctx.lifespan_context.config.llm_streaming,
        llm_batch_size=ctx.lifespan_context.config.llm_batch_size
    )

    try:
        response.data = elt_service.upload_raw_sessions(swim_sessions, chunk_size=1000)
    except Exception as e:
        response.success = False
        response.message = "登记失败！" + str(e)
    
    return response
