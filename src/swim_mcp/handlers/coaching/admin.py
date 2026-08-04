"""
handlers/coaching/admin.py

管理维度表信息的MCP组件：工具、资源和提示词。
数据操作逻辑都在AdminService完成
"""

from fastmcp.tools import tool
from fastmcp import Context
from swim_mcp.services.admin_service import get_dim_service, TrainingScheduleService
from swim_mcp.utils.elt import to_datetime
from swim_mcp.utils.logger import setup_logger, safe_error
from . import CoachingResponse

logger = setup_logger(__name__, use_stderr=True)


@tool(tags={"admin", "write"})
async def add_swim_medley_style(
    ctx: Context,
    name: str,
    description: str = ""
) -> CoachingResponse:
    """
    添加混合泳组合数据（如“自蛙”、“蝶仰”等）
    
    Args:
        name: 组合名称 (e.g., '自蛙(100+50)')
        description: 组合介绍内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_combinations"
    data = [
        {
            "combination_name": name,
            "description": description
        }
    ]
    try:
        logger.info("add_swim_medley_style: name=%s", name)
        dim_service = get_dim_service(db_manager, dimension_table)
        exist = dim_service.read([("combination_name", "=", name)])
        if exist:
            response.success = False
            response.data = f"该组合 '{name}' 已存在"
            response.message = "操作失败！"
            return response
        dim_service.create(data)
        response.data = f"成功添加混合泳组合 '{name}'"
        logger.info("add_swim_medley_style succeeded: name=%s", name)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "add_swim_medley_style failed", "操作失败") 
    
    return response


@tool(tags={"admin", "write"})
async def update_swim_medley_style(
    ctx: Context,
    name: str,
    description: str
) -> CoachingResponse:
    """
    根据组合名称更新游泳组合维度数据

    Args:
        name: 查询的组合名称 (e.g., '自蛙(100+50)')
        description: 组合介绍内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_combinations"
    try:
        logger.info("update_swim_medley_style: name=%s", name)
        filters = {"combination_name": name}
        dim_service = get_dim_service(db_manager, dimension_table)
        result = dim_service.update({"description": description}, filters)
        if result == 0:
            response.success = False
            response.message = "没有匹配的记录"
            logger.warning("update_swim_medley_style: no record found for %s", name)
            return response
        response.message = f"成功更新 '{name}' 的内容"
        logger.info("update_swim_medley_style succeeded: name=%s", name)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "update_swim_medley_style failed", "更新失败")

    return response


@tool(tags={"admin", "read"})
async def get_swim_medley_styles(
    ctx: Context,
    names: list[str] = None,
    keyword: str = None
) -> CoachingResponse:
    """
    读取游泳混合泳组合数据

    Args:
        names: 混合泳组合名称列表, 精确匹配，优先级高于 keyword
        keyword: 混合泳组合名称关键字（模糊匹配，当 names 为空时生效）
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_combinations"
    try:
        logger.info("get_swim_medley_styles: names=%s, keyword=%s", names, keyword)
        dim_service = get_dim_service(db_manager, dimension_table)
        filters = []
        if names:
            filters.append(("combination_name", "in", names))
        elif keyword:
            filters.append(("combination_name", "like", f"%{keyword}%"))
        response.data = dim_service.read(filters)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_swim_medley_styles failed", "查询失败")
    
    return response


@tool(tags={"admin", "write"})
async def add_training_type(
    ctx: Context,
    name: str,
    category: str,
    purpose: str,
    intensity: str,
    target_hr_zone: str = "", 
    distance_range: str = "",
    rest_range_seconds: str = "",
    description: str = ""
) -> CoachingResponse:
    """
    添加训练类型维度数据
    
    Args:
        name: 训练类型名称 (e.g., '自由泳技术')
        category: 活动大类（热身、持续游、练习、放松、其他）
        purpose: 训练目的（热身激活、技术打磨、耐力巩固、阈值提升、速度冲刺、积极恢复、测试评估、综合训练）
        intensity: 训练强度（R1-轻松恢复、R2-有氧耐力、R3-阈值发展、R4-最大摄氧、R5-速度爆发）
        target_hr_zone: 目标心率区间
        distance_range: 训练距离范围
        rest_range_seconds: 休息时间范围
        description: 介绍内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_type"
    data = [{
        "training_type_name": name,
        "activity_category": category,
        "training_purpose": purpose,
        "intensity_level": intensity,
        "target_heart_rate_range": target_hr_zone,
        "typical_distance_range": distance_range,
        "standard_rest_time": rest_range_seconds,
        "description": description,
    }]
    try:
        logger.info("add_training_type: name=%s, category=%s, purpose=%s, intensity=%s", name, category, purpose, intensity)
        dim_service = get_dim_service(db_manager, dimension_table)
        exist = dim_service.read([("training_type_name", "=", name)])
        if exist:
            response.success = False
            response.message = f"该训练类型 '{name}' 已存在" 
            logger.warning("add_training_type: duplicate name=%s", name)
            return response
        dim_service.create(data)
        response.data = f"成功添加训练类型 '{name}'"
        logger.info("add_training_type succeeded: name=%s, category=%s, purpose=%s", name, category, purpose)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "add_training_type failed", "操作失败") 
    
    return response


@tool(tags={"admin", "write"})
async def update_training_type(
    ctx: Context,
    name: str,
    category: str = None,
    purpose: str = None,
    intensity: str = None,
    target_hr_zone: str = None, 
    distance_range: str = None,
    rest_range_seconds: str = None,
    description: str = None
) -> CoachingResponse:
    """
    根据名称更新训练类型维度数据

    Args:
        name: 查询的训练类型名称
        category: 活动大类（热身、持续游、练习、放松、其他）,
        purpose: 训练目的（热身激活、技术打磨、耐力巩固、阈值提升、速度冲刺、积极恢复、测试评估、综合训练）,
        intensity: 训练强度（R1-轻松恢复、R2-有氧耐力、R3-阈值发展、R4-最大摄氧、R5-速度爆发）,
        target_hr_zone: 目标心率区间,
        distance_range: 训练距离范围,
        rest_range_seconds: 休息时间范围,
        description: 介绍内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_type"
    try:
        logger.info("update_training_type: name=%s", name)
        filters = {"training_type_name": name}
        data = {}
        field_map = {
            "activity_category": category,
            "training_purpose": purpose,
            "intensity_level": intensity,
            "target_heart_rate_range": target_hr_zone,
            "typical_distance_range": distance_range,
            "standard_rest_time": rest_range_seconds,
            "description": description,
        }
        data = {k: v for k, v in field_map.items() if v}
        if not data:
            response.success = False
            response.message = "操作失败！没有提供任何更新字段"
            logger.warning("update_training_type: no fields provided for %s", name)
            return response
        dim_service = get_dim_service(db_manager, dimension_table)
        result = dim_service.update(data, filters)
        if result == 0:
            response.success = False
            response.message = "操作失败！没有匹配的记录"
            logger.warning("update_training_type: no record found for %s", name)
            return response
        response.message = f"成功更新 '{name}' 的内容"
        logger.info("update_training_type succeeded: name=%s", name)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "update_training_type failed", "更新失败")

    return response


@tool(tags={"admin", "read"})
async def get_training_types(
    ctx: Context,
    names: list[str] = None,
    keyword: str = None
) -> CoachingResponse:
    """
    读取训练类型数据

    Args:
        names: 训练类型名称列表, 精确匹配，优先级高于 keyword
        keyword: 训练类型关键字（模糊匹配，当 names 为空时生效）
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_type"
    try:
        logger.info("get_training_types: names=%s, keyword=%s", names, keyword)
        dim_service = get_dim_service(db_manager, dimension_table)
        filters = []
        if names:
            filters.append(("training_type_name", "in", names))
        elif keyword:
            filters.append(("training_type_name", "like", f"%{keyword}%"))
        response.data = dim_service.read(filters)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_training_types failed", "查询失败")
    
    return response


@tool(tags={"admin", "write"})
async def add_training_plan(
    ctx: Context,
    name: str,
    status: str,
    start_at: str,
    end_at: str = None,
    plan_week: str = "0（无设定）", 
    description: str = ""
) -> CoachingResponse:
    """
    添加训练计划维度数据
    
    Args:
        name: str(50) 训练计划名称
        status:	enum 计划状态（进行中、暂停、结束）
        start_at: 计划开始日期
        end_at:	计划结束日期
        plan_week: str 计划周数
        description: str(2500) 计划内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_plan"
    try:
        data = [{
            "training_plan_name": name,
            "plan_status": status,
            "start_date": to_datetime(start_at).date(),
            "end_date": to_datetime(end_at).date() if end_at else None,
            "weeks": plan_week,
            "description": description,
        }]
    except ValueError as e:
        response.success = False
        response.message = "输入日期格式错误！建议使用 YYYY-MM-DD 格式"
        logger.warning("add_training_plan: invalid date format: %s", e)
        return response
    try:
        logger.info("add_training_plan: name=%s, status=%s", name, status)
        dim_service = get_dim_service(db_manager, dimension_table)
        exist = dim_service.read([("training_plan_name", "=", name)])
        if exist:
            response.success = False
            response.message = f"该训练计划 '{name}' 已存在" 
            logger.warning("add_training_plan: duplicate name=%s", name)
            return response
        dim_service.create(data)
        response.message = f"成功添加训练计划 '{name}'"
        logger.info("add_training_plan succeeded: name=%s", name)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "add_training_plan failed", "操作失败")
    
    return response


@tool(tags={"admin", "write"})
async def update_training_plan(
    ctx: Context,
    name: str,
    status: str = None,
    start_at: str = None,
    end_at: str = None,
    plan_week: str = None,
    description: str = None
) -> CoachingResponse:
    """
    根据名称更新训练计划维度数据

    Args:
        name: 查询的计划名称
        status:	计划状态（进行中、暂停、结束）
        end_at:	计划结束日期
        plan_week: 训练计划周数
        description: str(2500) 计划内容
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_plan"
    try:
        logger.info("update_training_plan: name=%s", name)
        filters = {"training_plan_name": name}
        field_map = {
            "plan_status": status,
            "start_date": to_datetime(start_at).date() if start_at else None,
            "end_date": to_datetime(end_at).date() if end_at else None,
            "weeks": plan_week,
            "description": description,
        }
        data = {k: v for k, v in field_map.items() if v}
        if not data:
            response.success = False
            response.message = "没有提供任何更新字段"
            logger.warning("update_training_plan: no fields provided for %s", name)
            return response
        dim_service = get_dim_service(db_manager, dimension_table)
        result = dim_service.update(data, filters)
        if result == 0:
            response.success = False
            response.message = "没有匹配的记录"
            logger.warning("update_training_plan: no record found for %s", name)
            return response
        response.message = f"成功更新 '{name}' 的内容"
        logger.info("update_training_plan succeeded: name=%s", name)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "update_training_plan failed", "更新失败")

    return response


@tool(tags={"admin", "read"})
async def get_training_plans(
    ctx: Context,
    names: list[str] = None,
    status: str = None,
    start_at: str = None,
    end_at: str = None,
    keyword: str = None
) -> CoachingResponse:
    """
    读取训练计划数据

    Args:
        names: 训练计划名称列表, 精确匹配，优先级高于 keyword
        status: 计划状态（进行中、暂停、结束）
        start_at: 查询计划开始日期 >= 此日期（YYYY-MM-DD）
        end_at: 查询计划开始日期 <= 此日期（YYYY-MM-DD）
        keyword: 训练计划名称关键字（模糊匹配，当 names 为空时生效）
    """
    response = CoachingResponse(success=True, data=None, message="操作成功")
    db_manager = ctx.lifespan_context.db
    dimension_table = "swim_train_plan"
    start_date = to_datetime(start_at).date() if start_at else None
    end_date = to_datetime(end_at).date() if end_at else None
    if start_date and end_date and start_date > end_date:
            response.success = False
            response.message = "开始日期不能大于结束日期!"
            return response
    filters = []
    # 1. 处理精确名称列表（优先级最高）
    if names:
        filters.append(("training_plan_name", "in", names))
    # 2. 若无精确名称列表但有模糊关键字
    elif keyword:
        filters.append(("training_plan_name", "like", f"%{keyword}%"))

    # 3. 状态过滤
    if status:
        filters.append(("plan_status", "=", status))

    # 4. 开始日期过滤
    if start_date:
        filters.append(("start_date", ">=", start_date))
    if end_date:
        filters.append(("start_date", "<=", end_date))

    try:
        logger.info("get_training_plans: names=%s, status=%s, keyword=%s", names, status, keyword)
        dim_service = get_dim_service(db_manager, dimension_table)
        response.data = dim_service.read(filters)
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(logger, "get_training_plans failed", "查询失败") 
    
    return response


# ---------------------------------------------------------------------------
# 训练安排管理
# ---------------------------------------------------------------------------

@tool
async def get_training_schedule(
    ctx: Context,
    plan_name: str = "",
    date: str = "",
    plan_week: int = 0,
) -> CoachingResponse:
    """
    查询训练计划安排。

    Args:
        plan_name: 计划名称（精确匹配），与 date 至少有一个必填
        date: 日期，格式 YYYY-MM-DD 或日期范围 YYYY-MM-DD~YYYY-MM-DD
        plan_week: 计划的第几周（可选）

    Returns:
        CoachingResponse.data: list[dict]，每条包含 schedule_number / plan_name / schedule_date /
                               schedule_week / schedule_content / schedule_status
    """
    response = CoachingResponse(success=True, data=None, message="")

    filters = []
    if plan_name:
        filters.append(("training_plan_name", "=", plan_name))
    if date:
        if '~' in date:
            start_date, end_date = date.split('~')
            #start_date = to_datetime(start_date).date()
            #end_date = to_datetime(end_date).date()
            filters.append(("full_date", ">=", start_date))
            filters.append(("full_date", "<=", end_date))
        else:
            #date = to_datetime(date).date()
            filters.append(("full_date", "=", date))
    if not filters:
        response.success = False
        response.message = "plan_name 和 date 至少有一个必填"
        return response
    
    if plan_week > 0:
        filters.append(("plan_week", "=", plan_week))

    try:
        dim_service = get_dim_service(ctx.lifespan_context.db, "training_schedule")
        response.data = dim_service.read(filters)
        response.message = f"共查询到 {len(response.data)} 条安排"
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(
            logger, "get_training_schedule", "查询失败")
    return response


@tool(tags={"admin", "write"})
async def add_training_schedules(
    ctx: Context,
    plan_name: str,
    schedules: list[dict],
) -> CoachingResponse:
    """
    批量添加训练计划安排（支持同一天或不同日期）。

    Args:
        plan_name: 计划名称（必须已存在）
        schedules: 安排列表，每条包含：
            - date: 日期，格式 YYYY-MM-DD
            - plan_week: 该日期属于计划的第几周
            - content: 安排内容（自然语言描述）
            - status: 状态（可选：已安排 / 已完成 / 已取消），默认为已安排

    Returns:
        success: bool
        message: 成功/失败信息
        data: 新增记录数
    """
    response = CoachingResponse(success=True, data=None, message="")
    try:
        dim_service: TrainingScheduleService = get_dim_service(ctx.lifespan_context.db, "training_schedule")
        add_list, msg = dim_service.get_add_list(plan_name, schedules)
        if add_list:
            response.data = dim_service.create(add_list)
        else:
            response.success = False
        response.message = msg or '操作成功'
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(
            logger, "add_training_schedule", "操作失败")
    return response


@tool(tags={"admin", "write"})
async def update_training_schedule(
    ctx: Context,
    plan_name: str,
    date: str,
    content: str = "",
    status: str = "",
) -> CoachingResponse:
    """
    更新已有训练计划安排。

    Args:
        plan_name: 计划名称
        date: 日期，格式 YYYY-MM-DD
        content: 新的安排内容（为空则不更新）
        status: 新的状态（为空则不更新），可选：已安排 / 已完成 / 已取消
    """
    response = CoachingResponse(success=True, data=None, message="")
    try:
        dim_service = get_dim_service(ctx.lifespan_context.db, "training_schedule")
        ok, msg = dim_service.update_schedule(plan_name, date, content, status)
        response.success = ok
        response.message = msg
    except Exception:
        response.success = False
        response.message, response.error_id = safe_error(
            logger, "update_training_schedule", "操作失败")
    return response