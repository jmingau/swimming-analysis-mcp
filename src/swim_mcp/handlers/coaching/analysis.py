"""
handlers/coaching/analysis.py

游泳数据分析处理模块
"""
from fastmcp import Context
from fastmcp.tools import tool
from swim_mcp.services.coaching_service import CoachingService
from swim_mcp.utils.elt import to_datetime
from swim_mcp.utils.logger import setup_logger, safe_error, log_response
from datetime import timedelta
from typing import List, Tuple, Any, Literal
from swim_mcp.utils.pagination import create_page_token, validate_and_extract_page_token
from . import CoachingResponse

logger = setup_logger(__name__, use_stderr=True)

PerformanceType = Literal["stroke", "training_type", "training_plan"]


@tool
async def query_swimming_performance(
    ctx: Context,
    performance_type: PerformanceType,
    name: str,
    start_date: str = None,
    end_date: str = None,
) -> CoachingResponse:
    """
    查询游泳练习表现数据的统一入口。

    支持三种类型的表现查询：
    - stroke（泳姿）：查询某泳姿在时间范围内的表现
    - training_type（训练类型）：查询某训练类型在时间范围内的表现
    - training_plan（训练计划）：查询某训练计划在时间范围内的表现

    Args:
        performance_type: 查询类型 ("stroke" | "training_type" | "training_plan")
        name: 对应类型的名称
            - stroke: 泳姿名称（如：'自由泳'）
            - training_type: 训练类型名称（如：'自由泳技术'）
            - training_plan: 训练计划名称（如：'训练计划1'）
        start_date: 查询开始时间(YYYY-MM-DD)，可选
            - stroke/training_type: 必填
            - training_plan: 可选，不填则默认为计划开始时间
        end_date: 查询结束时间(YYYY-MM-DD)，可选
            - stroke/training_type: 必填
            - training_plan: 可选，不填则默认为计划结束时间或当前日期

    Returns:
        根据类型返回不同的表现数据：
        - stroke: 泳姿表现（距离、时长、划频、划距、SWOLF等技术指标）
        - training_type: 训练类型表现（距离、时长、心率占比和泳姿摘要等）
        - training_plan: 训练计划表现（距离、时长、以及训练类型摘要等）
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")

    logger.info(
        "query_swimming_performance: type=%s, name=%s, start=%s, end=%s",
        performance_type, name, start_date, end_date,
    )

    if performance_type in ("stroke", "training_type"):
        if not start_date or not end_date:
            response.success = False
            response.message = "查询失败！stroke 和 training_type 类型必须指定 start_date 和 end_date"
            logger.warning("query_swimming_performance: missing date params for %s", performance_type)
            return response

    db_manager = ctx.lifespan_context.db
    try:
        with db_manager.read_session() as session:
            service = CoachingService(session)
            if performance_type == "stroke":
                response = service.get_stroke_performance(name, start_date, end_date)
                log_response(logger, response.success, response.message)
            elif performance_type == "training_type":
                response = service.get_training_type_performance(name, start_date, end_date)
                log_response(logger, response.success, response.message)
            elif performance_type == "training_plan":
                response = service.get_training_plan_performance(name, start_date, end_date)
                log_response(logger, response.success, response.message)
            else:
                response.success = False
                response.message = f"查询失败！不支持的类型：{performance_type}"
                logger.warning(response.message)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "query_swimming_performance failed", "查询失败")

    return response


@tool
async def query_swimming_summary(
    ctx: Context,
    summary_type: str,
    start_date: str,
    end_date: str = None
) -> CoachingResponse:
    """
    查询游泳训练的周度或月度汇总数据。
    - 周表(weekly_summary)：start_date为周一日期(如'2026-03-02')，可选end_date(为周日的日期)，返回该范围内的所有周记录。
    - 月表(monthly_summary)：start_date为月份第一天(如'2026-03-01')，可选end_date(也为月份第一天)，返回该范围内的所有月记录。

    Args:
        summary_type: 汇总类型(weekly_summary/monthly_summary)
        start_date: 查询的开始时间(YYYY-MM-DD)
        end_date: 查询的结束时间(YYYY-MM-DD)，可选，不填则默认为start_date

    Return:
        返回查询的记录，包含如下数据
        {
            "summary_type": 汇总信息列表
        }
    """
    from swim_mcp.services.coaching_service import SUMMARY_TYPE_MAP

    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "query_swimming_summary: type=%s, start=%s, end=%s",
        summary_type, start_date, end_date,
    )
    if summary_type not in SUMMARY_TYPE_MAP:
        response.success = False
        response.message = f"查询失败！不支持的汇总类型：{summary_type}"
        logger.warning("query_swimming_summary: invalid summary_type (%s)", summary_type)
        return response
    try:
        start = to_datetime(start_date)
        if end_date is None:
            if summary_type == "weekly_summary":
                end_date = (start + timedelta(days=6)).strftime("%Y-%m-%d")
            else:
                end_date = start_date
        end = to_datetime(end_date)
    except ValueError:
        response.success = False
        response.message = "输入日期格式错误！建议使用 YYYY-MM-DD 格式"
        log_response(logger, response.success, response.message)
        return response
    if start > end:
        response.success = False
        response.message = f"查询失败！查询的开始时间不能大于结束日期：{start_date} > {end_date}"
        logger.warning("query_swimming_summary: start > end (%s > %s)", start_date, end_date)
        return response
    if summary_type == "weekly_summary":
        if start.weekday() != 0:
            response.success = False
            response.message = f"查询失败！周度查询的开始时间必须是周一：{start_date}"
            logger.warning("query_swimming_summary: weekly start not Monday: %s", start_date)
            return response
        if end.weekday() != 6:
            response.success = False
            response.message = f"查询失败！周度查询的结束时间必须是周日：{end_date}"
            logger.warning("query_swimming_summary: weekly end not Sunday: %s", end_date)
            return response
    else:
        if start.day != 1:
            response.success = False
            response.message = f"查询失败！月度查询的开始时间必须是月份第一天：{start_date}"
            logger.warning("query_swimming_summary: monthly start not 1st: %s", start_date)
            return response
    
    db_manager = ctx.lifespan_context.db
    try:
        with db_manager.read_session() as session:
            service = CoachingService(session)
            response.data = {summary_type: service.query_swimming_summary(
                summary_type,
                start_date,
                end_date
            )}
            logger.info("query_swimming_summary succeeded")
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "query_swimming_summary failed", "查询失败")

    return response


@tool
async def get_swim_records(
    ctx: Context,
    start_date: str,
    end_date: str,
    strokes: list[str] = None,
    filter_expr: List[Tuple[str, str, Any]] = None,
    page_size: int = 20,
    page_token: str = None
) -> CoachingResponse:
    """
    获取游泳原始记录明细（每条训练的具体数据）
    
    适用场景：
    - 查看某段时间内的具体训练记录
    - 按距离、训练类型、训练计划、泳池长度等条件筛选
    - 分页获取大量训练记录
    
    参数说明：
    - start_date: 开始日期 YYYY-MM-DD
    - end_date: 结束日期 YYYY-MM-DD
    - strokes: 泳姿列表（自由泳/蛙泳/仰泳/蝶泳/混合泳），可选
    - filter_expr: 额外过滤条件列表，格式为 [("字段名", "运算符", 值), ...]，可选
        支持的字段名：distance, training_type, training_plan, pool_length（'25m' or '50m'）
        支持的运算符：=, <, <=, >, >=
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
    - page_size: 每页记录数，默认20，最大50
    - page_token: 分页令牌，首次查询不传，后续分页时传入返回的 next_page_token
    
    返回说明：
    - records: 记录列表
    - has_more: 是否有更多数据
    - next_page_token: 下一页令牌（仅在 has_more=true 时存在）
    
    注意：如需泳姿或训练计划的整体汇总表现（总距离、平均心率等），请使用 query_swimming_performance。
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "get_swim_records: start=%s, end=%s, strokes=%s, page_size=%d, page_token=%s",
        start_date, end_date, strokes, page_size, page_token,
    )
    
    # 每页大小限制
    if page_size > 50:
        page_size = 50
    elif page_size < 1:
        page_size = 20
    
    # 构建查询参数（用于 token 验证）
    query_params = {
        "start_date": start_date,
        "end_date": end_date,
        "strokes": strokes,
        "filter_expr": filter_expr
    }
    
    # 解析分页 token
    offset = 0
    try:
        if page_token:
            is_valid, extracted_offset, _ = validate_and_extract_page_token(
                page_token, query_params
            )
            if not is_valid:
                response.success = False
                response.message = "分页令牌无效或已过期，请重新查询"
                logger.warning("get_swim_records: invalid page_token")
                return response
            offset = extracted_offset

        db_manager = ctx.lifespan_context.db
        with db_manager.read_session() as session:
            service = CoachingService(session)
            records, has_more = service.get_swimming_records(
                start_date,
                end_date,
                strokes=strokes or None,
                filter_expr=filter_expr,
                limit=page_size,
                offset=offset
            )
            
            result = {
                "records": records,
                "has_more": has_more
            }
            
            if has_more:
                result["next_page_token"] = create_page_token(
                    query_params,
                    offset + page_size,
                    page_size
                )
            
            response.data = result
            logger.info("get_swim_records succeeded: %d records, has_more=%s", len(records), has_more)
            
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_swim_records failed", "查询失败")

    return response


@tool
async def get_swim_records_by_ids(
    ctx: Context,
    record_numbers: list[str],
    page_size: int = 100,
    page_token: str = None
) -> CoachingResponse:
    """
    根据训练记录编号精确查询游泳记录详情

    适用场景：
    - 从最佳成绩、表现分析等返回的 session_id 反查完整记录
    - 批量核对已知记录

    Args:
        record_numbers: 训练记录编号列表，如 ["20260105165300", "20260112171100"]。上限 1000 个。
        page_size: 每页记录数，默认100，最大100
        page_token: 分页令牌，首次查询不传，后续分页时传入返回的 next_page_token

    Returns:
        CoachingResponse: data 中包含 records, has_more, next_page_token
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "get_swim_records_by_ids: count=%d, page_size=%d, page_token=%s",
        len(record_numbers) if record_numbers else 0, page_size, page_token,
    )

    # 参数校验
    if not record_numbers:
        response.success = False
        response.message = "record_numbers 不能为空"
        logger.warning("get_swim_records_by_ids: empty record_numbers")
        return response

    MAX_IDS = 1000
    if len(record_numbers) > MAX_IDS:
        response.success = False
        response.message = f"单次最多支持查询 {MAX_IDS} 条记录，当前传入 {len(record_numbers)} 条"
        logger.warning("get_swim_records_by_ids: too many ids: %d", len(record_numbers))
        return response

    try:
        page_size = max(1, min(page_size, 100))

        # ID 预处理：去重并排序（按 record_number 即时间顺序）
        sorted_ids = sorted(set(record_numbers))
        total_count = len(sorted_ids)

        # 解析分页偏移
        offset = 0
        if page_token:
            query_params = {"record_numbers": record_numbers}  # 用于 token 验证（可选）
            is_valid, extracted_offset, _ = validate_and_extract_page_token(
                page_token, query_params
            )
            if not is_valid:
                response.success = False
                response.message = "分页令牌无效或已过期，请重新查询"
                logger.warning("get_swim_records_by_ids: invalid page_token")
                return response
            offset = extracted_offset

        # 截取当前页需要的 ID 子集
        page_ids = sorted_ids[offset : offset + page_size]
        if not page_ids:
            response.data = {"records": [], "has_more": False}
            return response

        # 查询后端
        db_manager = ctx.lifespan_context.db
        with db_manager.read_session() as session:
            service = CoachingService(session)
       
            # 后端方法：查询指定 ID 列表的记录详情
            records = service.get_swim_records_by_ids(page_ids)

            # 判断是否有更多数据
            has_more = (offset + page_size) < total_count
            result_data = {
                "records": records,
                "has_more": has_more
            }
            if has_more:
                result_data["next_page_token"] = create_page_token(
                    {"record_numbers": record_numbers},
                    offset + page_size,
                    page_size
                )

            response.data = result_data
            logger.info("get_swim_records_by_ids succeeded: %d records, has_more=%s", len(records), has_more)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_swim_records_by_ids failed", "查询失败")

    return response


@tool
async def get_swim_records_segments(
    ctx: Context,
    record_numbers: list[str],
    page_size: int = 20,
    page_token: str = None
) -> CoachingResponse:
    """
    获取指定记录的游泳分段信息

    适用场景：
    - 查询了详细记录后，要再查看分析某条训练的分段详细数据

    Arg:
    - record_numbers: 训练记录编号列表
    - page_size: 每页记录数，默认20，最大50
    - page_token: 分页令牌，首次查询不传，后续分页时传入返回的 next_page_token
    
    Return:
    - records: 记录列表
    - has_more: 是否有更多数据
    - next_page_token: 下一页令牌（仅在 has_more=true 时存在）

    注意：如需查询记录的详细信息（含有记录编号），请使用 get_swim_records
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "get_swim_records_segments: count=%d, page_size=%d, page_token=%s",
        len(record_numbers) if record_numbers else 0, page_size, page_token,
    )
    
    # 每页大小限制
    if page_size > 50:
        page_size = 50
    elif page_size < 1:
        page_size = 20
    
    # 构建查询参数（用于 token 验证）
    query_params = {
        "record_numbers": record_numbers,
    }
    
    # 解析分页 token
    offset = 0
    try:
        if page_token:
            is_valid, extracted_offset, _ = validate_and_extract_page_token(
                page_token, query_params
            )
            if not is_valid:
                response.success = False
                response.message = "分页令牌无效或已过期，请重新查询"
                logger.warning("get_swim_records_segments: invalid page_token")
                return response
            offset = extracted_offset

        db_manager = ctx.lifespan_context.db
        with db_manager.read_session() as session:
            service = CoachingService(session)
            records, has_more = service.get_swimming_records_segments(
                record_ids=record_numbers,
                limit=page_size,
                offset=offset
            )
            
            result = {
                "records": records,
                "has_more": has_more
            }
            
            if has_more:
                result["next_page_token"] = create_page_token(
                    query_params,
                    offset + page_size,
                    page_size
                )
            
            response.data = result
            logger.info("get_swim_records_segments succeeded: %d records, has_more=%s", len(records), has_more)
            
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_swim_records_segments failed", "查询失败")

    return response


@tool
async def get_swim_best_records(
    ctx: Context,
    strokes: list[str] = None,
    pool_length: str = None,
    distance_expr: Tuple[str, Any] = None,
    page_size: int = 20,
    page_token: str = None
) -> CoachingResponse:
    """
    获取个人游泳的最佳记录（仅是“持续游”的训练记录）

    Arg:
    - strokes: 泳姿列表（自由泳/蛙泳/仰泳/蝶泳/混合泳），可选
    - pool_length: 泳池长度（'25m' or '50m'），可选
    - distance_expr: 距离表达式，格式为 ("运算符", 值)，可选
        支持的运算符：=, <, <=, >, >=
        示例：(">=", 1500) or ("=", 200)
    - page_size: 每页记录数，默认20，最大50
    - page_token: 分页令牌，首次查询不传，后续分页时传入返回的 next_page_token
    
    Return:
    - records: 记录列表
    - has_more: 是否有更多数据
    - next_page_token: 下一页令牌（仅在 has_more=true 时存在）

    注意：如需查询记录的详细信息（含有记录编号），请使用 get_swim_records
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    logger.info(
        "get_swim_best_records: strokes=%s, pool_length=%s, distance_expr=%s, page_size=%d, page_token=%s",
        strokes, pool_length, distance_expr, page_size, page_token,
    )
    
    # 每页大小限制
    if page_size > 50:
        page_size = 50
    elif page_size < 1:
        page_size = 20
    
    # 构建查询参数（用于 token 验证）
    query_params = {
        "strokes": strokes,
        "pool_length": pool_length,
        "distance_expr": distance_expr,   
    }
    
    # 解析分页 token
    offset = 0
    try:
        if page_token:
            is_valid, extracted_offset, _ = validate_and_extract_page_token(
                page_token, query_params
            )
            if not is_valid:
                response.success = False
                response.message = "分页令牌无效或已过期，请重新查询"
                logger.warning("get_swim_best_records: invalid page_token")
                return response
            offset = extracted_offset

        db_manager = ctx.lifespan_context.db
        with db_manager.read_session() as session:
            service = CoachingService(session)
            records, has_more, next_offset = service.get_personal_baseline_metrics(
                strokes=strokes,
                pool_length=pool_length,
                distance_expr=distance_expr,
                limit=page_size,
                offset=offset
            )
            
            result = {
                "records": records,
                "has_more": has_more
            }
            
            if has_more:
                result["next_page_token"] = create_page_token(
                    query_params,
                    next_offset,
                    page_size
                )
            
            response.data = result
            logger.info("get_swim_best_records succeeded: %d records, has_more=%s", len(records), has_more)
            
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_swim_best_records failed", "查询失败")

    return response


@tool
async def get_training_group_analysis(
    ctx: Context,
    record_numbers: list[str],
    include_recovery: bool = True
) -> CoachingResponse:
    """
    查询指定训练记录的分组训练表现情况，返回组级聚合数据和组间趋势。

    适用场景：
    - 间歇练习（有明确的分组和休息）
    - 持续游（如 1000m 自由泳有氧持续游的分段表现）
    - 无划臂练习中的分组（例如 8×50m 打腿）

    Args:
        record_numbers: 训练记录编号列表，如 ["20260105165300", "20260112171100"]。
                        上限 5 条。
        include_recovery: 是否包含心率恢复数据（默认 True）。

    Returns:
        CoachingResponse.data: list[dict]，每条记录对应一个分析对象：

        {
            "record_number": "20260105165300",
            "training_type": "间歇练习",
            "swim_style": "自由泳",
            "pool_length": "25m",
            "group_count": 3,
            "groups": [
                {
                    "group_number": 1,
                    "distance_meters": 100,
                    "duration_seconds": 134.9,
                    "avg_pace_sec_per_100m": 134.9,
                    "avg_heart_rate": 142,
                    "max_heart_rate": 152,
                    "min_heart_rate": 132,
                    "avg_swolf": 93,
                    "total_stroke_count": 26,
                    "avg_stroke_rate": 23,
                    "recovery": {
                        "recovery_window_seconds": 60.0,
                        "rest_peak_heart_rate": 152,
                        "rest_min_heart_rate": 138,
                        "recovery_rate": 0.0921,
                        "recovery_bpm": 14,
                        "delayed_peak_detected": false
                    }
                }
            ],
            "trends": {
                "pace": "improving (-2.5%)",
                "swolf": "stable",
                "recovery": "improving (+3.1pp)"
            }
        }

        group_id=0 的训练前空闲不参与分析；
        无空闲分段的分组不包含 recovery 字段。
    """
    response = CoachingResponse(success=True, data=None, message="查询成功！")
    # 去重
    records_input = list(set(record_numbers))
    len_records = len(records_input) 
    logger.info(
            "get_training_group_analysis: count=%d, include_recovery=%s",
            len_records, include_recovery,
        )

    # 限制查询ID数量
    MAX_RECORDS = 5
    if len_records > MAX_RECORDS:
        records_input = records_input[:MAX_RECORDS]
        response.message += f"最多支持查询 {MAX_RECORDS} 条记录，已截取前 {MAX_RECORDS} 条"
    
    try:
        db_manager = ctx.lifespan_context.db
        with db_manager.read_session() as session:
            service = CoachingService(session)
            result = service.get_training_group_analysis(records_input, include_recovery)
            response.data = result
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(
            logger, "get_training_group_analysis"
        )
    return response