"""
handlers/coaching/analysis.py

游泳数据分析处理模块
"""
from fastmcp import Context
from fastmcp.tools import tool
from swim_mcp.services.coaching_service import CoachingService
from swim_mcp.utils.elt import to_datetime
from datetime import timedelta
from typing import List, Tuple, Optional, Any, Literal
from . import CoachingResponse

PerformanceType = Literal["stroke", "training_type", "training_plan"]


@tool
async def query_performance(
    ctx: Context,
    performance_type: PerformanceType,
    name: str,
    start_date: str = None,
    end_date: str = None,
) -> CoachingResponse:
    """
    查询游泳训练表现数据的统一入口。

    支持三种类型的性能查询：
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
        - stroke: 泳姿表现（距离、时长、心率、划频、划距、SWOLF等）
        - training_type: 训练类型表现（含各泳姿细分数据）
        - training_plan: 训练计划表现（含各训练类型细分数据）
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")

    if performance_type in ("stroke", "training_type"):
        if not start_date or not end_date:
            response.success = False
            response.message = "查询失败！stroke 和 training_type 类型必须指定 start_date 和 end_date"
            return response

    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            if performance_type == "stroke":
                response.data = service.get_stroke_performance(name, start_date, end_date)
            elif performance_type == "training_type":
                response.data = service.get_training_type_performance(name, start_date, end_date)
            elif performance_type == "training_plan":
                response.data = service.get_training_plan_performance(name, start_date, end_date)
            else:
                response.success = False
                response.message = f"查询失败！不支持的类型：{performance_type}"
        except ValueError as e:
            response.success = False
            response.message = "查询失败！" + str(e)
        except Exception:
            response.success = False
            response.message = "查询失败！系统错误"

    return response


# ============ 其他工具 ============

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
    response = CoachingResponse(success=True, data=None, message="查询成功")
    start = to_datetime(start_date)
    if end_date is None:
        if summary_type == "weekly_summary":
            end_date = (start + timedelta(days=6)).strftime("%Y-%m-%d")
        else:
            end_date = start_date
    end = to_datetime(end_date)
    if start > end:
        response.success = False
        response.message = f"查询失败！查询的开始时间不能大于结束日期：{start_date} > {end_date}"
        return response
    if summary_type == "weekly_summary":
        if start.weekday() != 0:
            response.success = False
            response.message = f"查询失败！周度查询的开始时间必须是周一：{start_date}"
            return response
        if end.weekday() != 6:
            response.success = False
            response.message = f"查询失败！周度查询的结束时间必须是周日：{end_date}"
            return response
    else:
        if start.day != 1:
            response.success = False
            response.message = f"查询失败！月度查询的开始时间必须是月份第一天：{start_date}"
            return response
    
    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            response.data = {summary_type: service.query_swimming_summary(
                summary_type,
                start_date,
                end_date
            )}
        except ValueError as e:
            response.success = False
            response.message = "查询失败！" + str(e)
        except Exception:
            response.success = False
            response.message = "查询失败！"

    return response


@tool
async def get_swim_records(
    ctx: Context,
    start_date: str,
    end_date: str,
    stroke: str = None,
    filter_expr: Optional[List[Tuple[str, str, Any]]] = None,
    limit: int = 30
) -> CoachingResponse:
    """
    获取游泳原始记录明细（每条训练的具体数据）
    
    适用场景：
    - 查看某段时间内的具体训练记录
    - 按距离、训练类型、训练计划、泳池长度等条件筛选
    - 获取最近N次训练用于详细分析
    
    参数说明：
    - start_date: 开始日期 YYYY-MM-DD
    - end_date: 结束日期 YYYY-MM-DD
    - stroke: 泳姿（自由泳/蛙泳/仰泳/蝶泳/混合泳），可选
    - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]，可选
        支持的字段名：distance, training_type, training_plan, pool_length
        支持的运算符：=, <, <=, >, >=
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
    - limit: 最大返回记录数，默认30，最大50
    
    注意：如需泳姿或训练计划的整体汇总表现（总距离、平均心率等），请使用 query_performance。
    """
    response = CoachingResponse(success=True, data=None, message="查询成功")
    if limit > 50:
        limit = 50

    db_manager = ctx.lifespan_context.db
    with db_manager.read_session() as session:
        service = CoachingService(session)
        try:
            response.data = service.get_swimming_records(
                start_date,
                end_date,
                strokes=[stroke] if stroke else None,
                filter_expr=filter_expr,
                limit=limit
            )
        except ValueError as e:
            response.success = False
            response.message = "查询失败！" + str(e)
        except Exception:
            response.success = False
            response.message = "查询失败！"

    return response
