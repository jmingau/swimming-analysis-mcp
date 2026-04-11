"""
handlers/coaching/analysis.py

游泳数据分析处理模块
"""
from fastmcp import Context
from fastmcp.tools import tool
from ...services.coaching_service import CoachingService
from . import CoachingResponse


@tool
async def get_stroke_performance(
    ctx: Context,
    stroke: str,
    start_date: str,
    end_date: str,
) -> CoachingResponse:
    """
    获取某泳姿在某时间范围内的表现

    Args:
        stroke: 泳姿名称(如：'自由泳')
        start_date: 查询开始时间(YYYY-MM-DD)
        end_date: 查询开始时间(YYYY-MM-DD)

    return:
        泳姿表现，包括如下数据
        {
            "stroke": 查询的泳姿名称,
            "period_start": 查询的开始时间,
            "period_end": 查询的结束时间,
            "sessions_count": 时间内的游泳次数,
            "total_distance_meters": 总游泳的距离（米）,
            "total_duration_seconds": 总游泳的时长（秒）,
            "total_calories": 总消耗的卡路里,
            "avg_calories": 平均消耗的卡路里,
            "avg_heart_rate": 平均心率,
            "max_heart_rate": 最大心率,
            "heart_rate_zone": 心率区间分布情况,
            "pool_performance": 在长短泳池长度下的表现（次数，距离，时长，配速，划频，划距和SWOLF）
        }
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            response.data = service.get_stroke_performance(
                stroke,
                start_date,
                end_date,
            )
        except Exception as e:
            response.success = False
            response.message = "查询失败！" + str(e)

    return response


@tool
async def get_training_type_performance(
    ctx: Context,
    training_type_name: str,
    start_date: str,
    end_date: str,
) -> CoachingResponse:
    """
    获取某训练类型在某时间范围内的表现

    Args:
        training_type_name: 训练类型名称(如：'训练计划')
        start_date: 查询开始时间(YYYY-MM-DD)
        end_date: 查询开始时间(YYYY-MM-DD)

    Return:
        训练类型表现，包括如下数据
        {
            training_type: 训练类型名称,
            training_purpose: 训练目的,
            training_category: 训练类别,
            period_start: 查询的开始时间,
            period_end: 查询的结束时间,
            sessions_count: 记录的游泳次数,
            total_distance_meters: 总游泳的距离（米）,
            total_duration_seconds: 总游泳的时长（秒）,
            total_calories: 总消耗的卡路里,
            stroke_performances: 涉及泳姿的表现
        }
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            response.data = service.get_training_type_performance(
                training_type_name,
                start_date,
                end_date,
            )
        except Exception as e:
            response.success = False
            response.message = "查询失败！" + str(e)

    return response


@tool
async def get_training_plan_performance(
    ctx: Context,
    training_plan_name: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> CoachingResponse:
    """
    获取某训练计划在某时间范围内的表现

    Args:
        training_plan_name: 训练计划名称(如：'训练计划1')
        start_date: 查询的开始时间(YYYY-MM-DD)，可选，不填则默认为计划开始时间
        end_date: 查询的结束时间(YYYY-MM-DD)，可选，不填则默认为计划结束时间或者当前日期

    Return:
        训练计划表现，包括如下数据
        {
            training_plan: 训练计划名称,
            plan_start_at: 计划开始时间,
            plan_end_at: 计划结束时间,
            plan_status: 查询当时训练计划状态,
            plan_weeks: 计划周数,
            period_start: 查询开始日期,
            period_end: 查询结束日期,
            period_weeks: 查询范围完成周数,
            period_days: 查询范围完成天数,
            sessions_count: 训练计划内记录的游泳次数,
            total_distance_meters: 总游泳的距离（米）,
            total_duration_seconds: 总游泳的时长（秒）,
            total_calories: 总消耗的卡路里,
            training_type_performances: 涉及训练类型的表现
        }
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            response.data = service.get_training_plan_performance(
                training_plan_name,
                start_date,
                end_date,
            )
        except Exception as e:
            response.success = False
            response.message = "查询失败！" + str(e)

    return response