"""
handlers/coaching/admin.py

管理维度表信息的MCP组件：工具、资源和提示词。
数据操作逻辑都在AdminService完成
"""

from fastmcp.tools import tool
from fastmcp.resources import resource
from fastmcp import Context
from ...services.admin_service import get_dim_service


@tool(tags={"admin", "write"})
async def add_dimension_data(
    ctx: Context,
    dimension_table: str,
    data: list[dict]
):
    """
    添加游泳维度数据
    
    支持的维度表包括：
    - swim_combinations: 游泳组合维度表
    - swim_train_type: 游泳训练类型维度表
    - swim_train_plan: 游泳训练计划维度表
    
    Args:
        dimension_table: 目标维度表名称 (e.g., 'swim_combinations')
        data: 待插入的数据列表，每项为包含字段值的字典
    """
    db_manager = ctx.lifespan_context.db
    dim_service = get_dim_service(db_manager, dimension_table)
    result = dim_service.create(data)
    return f"插入{result}条维度数据到维度表{dimension_table}"


@tool(tags={"admin", "write"})
async def update_dimension_data(
    ctx: Context,
    dimension_table: str,
    data: dict,
    filters: dict
):
    """
    更新游泳维度数据

    支持的维度表包括：
    - swim_combinations: 游泳组合维度表
    - swim_train_type: 游泳训练类型维度表
    - swim_train_plan: 游泳训练计划维度表
    """
    db_manager = ctx.lifespan_context.db
    dim_service = get_dim_service(db_manager, dimension_table)
    result = dim_service.update(data, filters)
    return f"更新{result}条维度表{dimension_table}的数据"


@tool(tags={"admin", "read"})
async def read_dimension_data(
    ctx: Context,
    dimension_table: str,
    filters: dict = {}
) -> list[dict]:
    """
    读取游泳维度数据

    支持的维度表包括：
    - swim_combinations: 游泳组合维度表
    - swim_train_type: 游泳训练类型维度表
    - swim_train_plan: 游泳训练计划维度表
    """
    db_manager = ctx.lifespan_context.db
    dim_service = get_dim_service(db_manager, dimension_table)
    result = dim_service.read(filters or {})
    return result


@resource(
        uri="meta://table/{table_name}",
        tags={"admin", "read", "meta"}
        )
async def get_table_meta(ctx: Context, table_name: str) -> dict:
    """
    获取维度表的表元信息

    支持的维度表包括：
    - swim_combinations: 游泳组合维度表
    - swim_train_type: 游泳训练类型维度表
    - swim_train_plan: 游泳训练计划维度表
    """
    db_manager = ctx.lifespan_context.db
    dim_service = get_dim_service(db_manager, table_name)
    return dim_service.get_table_meta()
