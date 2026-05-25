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
from swim_mcp.utils.logger import setup_logger, safe_error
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
            remark: str 备注信息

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
    page_size: int = 10,
    page_token: str = None
) -> CoachingResponse:
    """
    获取待确认的游泳记录草稿列表（新数据流程解析后待用户确认的记录）。
    
    Args:
        page_size: 每页返回数量，默认10，最大20
        page_token: 分页令牌，首次不传
    
    Returns:
        CoachingResponse.data:
        - drafts: 草稿列表，每条包含：
           - "session_id": 42,
           - "record_date": "2026-05-06 18:37",
           - "swimming_style": "仰泳",          # 手表识别
           - "suggested_style": "仰泳",         # 解析服务根据分段数据推断的泳姿
           - "style_confidence": "high",        # high/medium/low
           - "distance_meters": 100,
           - "duration_seconds": 248.0,
           - "pool_length": "50m",
           - "avg_heart_rate": 138,
           - "swolf": 167,
           - "stroke_count": 88,
           - "has_segments": true,              # 是否有分段数据
           - "segment_strokes": ["Backstroke", "Backstroke"],  # 各分段的泳姿
           - "is_medley_candidate": false,      # 分段中出现多种泳姿 → 可能是混合泳
           - "is_no_stroke": false,             # stroke_count = 0 → 无划臂训练
           - "anomaly_flags": [],
           - "description": "习惯性仰泳，重点划手",  # 从 FIT 提取
           - "suggested_training_type": null,   # 待大模型填充
           - "suggested_training_plan": null,   # 待大模型填充
           - "created_at": "2026-05-06 19:30:00"
        - has_more: 是否有更多
        - next_page_token: 下一页令牌
    """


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
        - heart_rate_zones: 心率区间分布（如有）
        - description: 手表APP的描述内容（如有，从 FIT 文件中提取）
        - device_info: 设备信息
    """


@tool
async def confirm_draft(
    ctx: Context,
    session_id: int,
    training_type: str = None,
    training_plan: str = None,
    medley_style: str = None,
    swimming_style: str = None,      # 用于修正手表识别的泳姿
    personal_feeling: str = None,    # 用于补充更详细的感受
    remark: str = None,              # 用于补充备注
    skip: bool = False               # 是否跳过（删除这条草稿）
) -> CoachingResponse:
    """
    确认或修正一条游泳记录草稿。
    
    调用此工具前必须向用户确认所有要修正的字段。
    确认后草稿状态变为 'confirmed'，等待 ETL 同步到事实表。
    
    Args:
        session_id: 草稿ID
        training_type: 训练类型名称（如"自由泳技术间歇（阈值）"）
        training_plan: 训练计划名称
        medley_style: 混合泳类型名称（仅当 swimming_style 修正为"混合泳"时需要）
        swimming_style: 修正后的泳姿（如手表识别有误）
        personal_feeling: 补充或替换的个人感受
        remark: 补充备注信息
        skip: 是否跳过（true表示删除此草稿，不导入）
    
    Returns:
        CoachingResponse
    """


@tool
async def match_training_metadata(
    ctx: Context,
    swimming_style: str,
    description: str = None,
    record_date: str = None,
    stroke_count: int = None,
    segment_strokes: list[str] = None,
    is_no_stroke: bool = False,
    anomaly_flags: list[str] = None
) -> CoachingResponse:
    """
    根据草稿信息，智能匹配最可能的训练类型、训练计划和混合泳类型。
    
    匹配逻辑：
    1. 从 description 中提取关键词（如"技术"、"放松"、"热身"、"打腿"）
    2. 根据 record_date 查找当时活跃的训练计划
    3. 根据 swimming_style 和 stroke_count 推断训练性质
    4. 根据 segment_strokes 判断是否为混合泳
    5. 从维度表中查询匹配的训练类型名称
    
    Returns:
        CoachingResponse.data:
        - suggested_training_type: 建议的训练类型名称（含匹配依据）
        - suggested_training_plan: 建议的训练计划名称
        - suggested_medley_style: 建议的混合泳类型（如有）
        - matched_by: 匹配依据说明
    """


@tool
async def confirm_drafts_batch(
    ctx: Context,
    confirmations: list[dict]
) -> CoachingResponse:
    """
    批量确认草稿记录。
    
    Args:
        confirmations: 确认列表，每条包含：
            - session_id: 草稿ID（必填）
            - training_type: 训练类型名称
            - training_plan: 训练计划名称
            - medley_style: 混合泳类型（如需）
            - swimming_style: 修正后的泳姿（如需）
            - personal_feeling: 补充感受
            - remark: 补充备注
            - skip: 是否跳过（true=不导入此条）
    
    Returns:
        CoachingResponse.data:
        - confirmed: 成功确认的数量
        - skipped: 跳过的数量
        - failed: 失败的数量及原因
    """


@tool
async def generate_draft_template(
    ctx: Context,
    session_ids: list[int] = None,   # 指定草稿ID，默认所有待确认
    format: str = "csv"              # csv / json
) -> CoachingResponse:
    """
    生成待确认草稿的批量修正模板文件（CSV/JSON格式）。
    
    适用场景：
    - 草稿数量较多（>5条）
    - 用户希望离线修正后再上传确认
    - 存在异常标记需要仔细处理
    
    Returns:
        CoachingResponse.data:
        - template_content: 模板文件内容（CSV文本或JSON）
        - total_count: 草稿总数
        - anomaly_count: 含异常标记的草稿数
    """


@tool
async def upload_draft_corrections(
    ctx: Context,
    corrections: list[dict]          # 修正后的记录列表
) -> CoachingResponse:
    """
    上传修正后的草稿确认数据（批量模式）。
    
    Args:
        corrections: 修正后的确认列表，格式与 confirm_drafts_batch 相同
    
    Returns:
        CoachingResponse.data:
        - confirmed: 成功确认的数量
        - skipped: 跳过的数量
        - failed: 失败的数量及原因
    """