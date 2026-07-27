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
from swim_mcp.services.elt_service import ELTService
from swim_mcp.services.file_confirm_service import FileConfirmService
from swim_mcp.utils.logger import setup_logger, safe_error
from swim_mcp.utils.pagination import create_page_token, validate_and_extract_page_token
from . import CoachingResponse

logger = setup_logger(__name__, use_stderr=True)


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
    anomaly_flags: list[str] | None


@tool
async def record_swim_session(
    ctx: Context,
    swim_sessions: list[SwimSession]
) -> CoachingResponse:
    """
    Record new swim sessions into raw_data. Does NOT process it yet.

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
            remark: str 备注信息,
            anomaly_flags: list[str], 异常标签，如：["休息时间异常"]

    Returns:
        CoachingResponse({ success: bool, message: str, data: any })
    """
    response = CoachingResponse(success=True, data=None, message="登记成功")
    logger.info("record_swim_session called: %d sessions", len(swim_sessions))
    try:
        elt_service = ELTService(
            db_manager=ctx.lifespan_context.db,
            llm_api_key=ctx.lifespan_context.config.llm_api_key,
            llm_base_url=ctx.lifespan_context.config.llm_base_url,
            llm_model_name=ctx.lifespan_context.config.llm_model_name,
            llm_streaming=ctx.lifespan_context.config.llm_streaming,
            llm_batch_size=ctx.lifespan_context.config.llm_batch_size
        )

        elt_result = elt_service.upload_raw_sessions(swim_sessions, chunk_size=1000)
        response.success = elt_result.success
        response.message = elt_result.message
        logger.info("record_swim_session result: %s", elt_result.message)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "record_swim_session failed", "登记失败")
    
    return response


@tool
async def get_pending_drafts(
    ctx: Context,
    start_date: str = None,
    end_date: str = None,
    page_size: int = 10,
    page_token: str = None,
) -> CoachingResponse:
    """
    获取待确认的游泳记录列表（新数据流程解析后待用户确认的记录）。
    
    Args:
        start_date: 起始日期，格式 "YYYY-MM-DD"，默认不限制
        end_date: 结束日期，格式 "YYYY-MM-DD"，默认不限制
        page_size: 每页返回数量，默认10，最大10
        page_token: 分页令牌，首次不传

    Returns:
        CoachingResponse.data:
        - drafts: 草稿列表，每条包含：
           - "session_id": 20260506183700,  #草稿ID
           - "source_type": ["FIT","JSON"],  # 数据来自文件类型
           - "record_date": "2026-05-06 18:37:00",
           - "swim_style": "仰泳",          # 泳姿
           - "distance_meters": 100,
           - "duration_seconds": 248.0, # 运动时长
           - "moving_time": 248.0,  # 移动时间
           - "rest_time": 0.0,
           - "pool_length": "50m",  # 泳池长度
           - "stroke_count": 88,  # 划水次数
           - "training_flag": 放松,  # 展示解析程序识别的训练标签，供大模型分析去匹配训练类型
           - "anomaly_flags": None,  # 展示解析程序识别的异常标签，供大模型分析去修正数据
           - "anomaly_fixed_status": None, # 数据异常标签的修正状态，提示给大模型或者人工去修正
           - "tss": 7,  # TSS,训练压力分数，有可能为空需要人手补充
           - "personal_feeling": 良好, # 有可能需要大模型或者人工补充
           - "medley_style": None,  # 需要补充的
           - "training_type": None,   # 待大模型填充
           - "training_plan": None,   # 待大模型填充
           - "remark": "习惯性仰泳，重点划手",  # 备注信息
        - has_more: 是否有更多
        - next_page_token: 下一页令牌
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "get_swim_records: start=%s, end=%s, page_size=%d, page_token=%s",
        start_date, end_date, page_size, page_token,
    )
    
    # 每页大小限制
    if page_size > 10:
        page_size = 10
    elif page_size < 1:
        page_size = 10

    query_params = {
        "start_date": start_date,
        "end_date": end_date
    }

    offset = 0
    try:
        if page_token:
            is_valid, extracted_offset, _ = validate_and_extract_page_token(
                page_token, query_params
            )
            if not is_valid:
                response.success = False
                response.message = "分页令牌无效或已过期，请重新查询"
                logger.warning("get_pending_drafts: invalid page_token")
                return response
            offset = extracted_offset

        confirm_service = FileConfirmService(ctx.lifespan_context.db)
        drafts, has_more = confirm_service.get_pending_draft_sessions(
            start_date=start_date,
            end_date=end_date,
            limit=page_size,
            offset=offset
        )

        result = {
            "drafts": drafts,
            "has_more": has_more
        }
        if has_more:
            result["next_page_token"] = create_page_token(
                query_params,
                offset + page_size,
                page_size
            )

        response.data = result
        logger.info(
            "get_pending_drafts succeeded: drafts=%d, has_more=%s",
            len(drafts), has_more,
        )
    except ValueError as e:
        response.success = False
        response.message = str(e)
        logger.warning("get_pending_drafts: invalid date parameter: %s", e)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_pending_drafts failed", "查询失败")

    return response


@tool
async def get_draft_detail(
    ctx: Context,
    session_id: int
) -> CoachingResponse:
    """
    获取单条待确认草稿的完整信息，包括分段数据、心率区间、描述内容。
    
    Args:
        session_id: 草稿ID（从 get_pending_drafts 获取）
    
    Returns:
        CoachingResponse.data:
        - session: 完整的汇总数据（同 get_pending_drafts 但更详细）
        - segments: 分段数据列表（如有）
        - events: 事件数据列表（如有）
        - description: 手表APP的描述内容（如有，从 FIT 文件中提取）
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info("get_draft_detail: session_id=%s", session_id)

    try:
        confirm_service = FileConfirmService(ctx.lifespan_context.db)
        detail = confirm_service.get_pending_draft_detail(str(session_id))
        if detail is None:
            response.success = False
            response.message = f"草稿 {session_id} 不存在或已确认"
            logger.warning("get_draft_detail: draft not found or not pending: %s", session_id)
            return response

        response.data = {k: detail.get(k) for k in ["session", "segments", "events", "description"] if k in detail}
        logger.info(
            "get_draft_detail succeeded: session_id=%s segments=%d events=%d",
            session_id,
            len(detail["segments"]),
            len(detail["events"])
        )
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_draft_detail failed", "查询失败")

    return response


@tool
async def confirm_drafts_batch(
    ctx: Context,
    confirmations: list[dict]
) -> CoachingResponse:
    """
    批量确认草稿记录。确认后草稿状态变为 'confirmed'，等待 ETL 同步到事实表。
    
    Args:
    confirmations: 确认列表，每条包含：
        - session_id: int    # 草稿ID（必填，从 get_pending_drafts 获取）
        - training_type: str|None  # 训练类型名称
        - training_plan: str|None  # 训练计划名称
        - medley_style: str|None   # 混合泳类型（仅当 swim_style 为"混合泳"时需提供）
        - swim_style: str|None     # 修正后的泳姿
        - personal_feeling: str|None  # 补充主观感受
        - tss: int|None            # 补充训练压力分数
        - distance_meters: int|None  # 修正距离（单位：米）
        - moving_time: float|None  # 修正移动时间（单位：秒，如 150.5，禁止使用 "分'秒" 格式）
        - stroke_count: int|None   # 修正划水次数
        - pool_length: str|None    # 修正泳池长度（必须为 "25m" 或 "50m"）
        - training_flag: str|None  # 修正训练标记（如"持续游"、"无划臂练习"等）
        - segment_corrections: dict|None  # 分段修正项
            - merge: 合并分段，动作信息 = [[id1,id2], [id3,id4]]
            - update: 更新分段，动作信息 = {id: {field: value}}
            - add: 新增分段，动作信息 = [{field: value,...},]
            - delete: 删除分段，动作信息 = [id1, id2] 或 [] # 注意：`[]` 表示删除所有分段
        - anomaly_corrections: dict|None  # 异常修正项
            - remove: 移除异常，动作信息 = ["异常类型1", "异常类型2"]
            - add: 添加异常，动作信息 = ["异常类型1", "异常类型2"]
        - action: str  # 必须为 "delete"（删除）、"update"（仅更新）或 "confirm"（确认并写入）
    
    Returns:
        CoachingResponse.data:
        - confirmed: 成功确认的数量
        - updated: 成功更新的数量
        - deleted: 成功删除的数量
        - failed: 失败的数量及原因
    """
    response = CoachingResponse(success=True, data=None, message="操作完成")
    logger.info("confirm_drafts_batch: confirmations=%d", len(confirmations or []))

    try:
        confirm_service = FileConfirmService(ctx.lifespan_context.db)
        result = confirm_service.batch_confirm_drafts(confirmations)
        response.data = result
        logger.info(
            "confirm_drafts_batch succeeded: confirmed=%d updated=%d deleted=%d failed=%d",
            result.get("confirmed", 0),
            result.get("updated", 0),
            result.get("deleted", 0),
            len(result.get("failed", [])),
        )
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "confirm_drafts_batch failed", "批量确认失败")

    return response