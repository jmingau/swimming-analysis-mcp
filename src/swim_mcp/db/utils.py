"""
src/swim_mcp/db/utils.py

数据库工具
"""
from datetime import date, timedelta
from typing import List, Dict, Any, Generator, Literal, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from .models.base import Base
from .models.processed_data import DimDate


def get_date_dimension_chunks(start_date: date, end_date: date, 
                             chunk_size: int=1000
                             ) -> Generator[List[Dict[str, Any]], None, None]:
    """Generate batch of date dimension records"""
    if chunk_size <= 0:
        raise ValueError("Chunk size must be greater than 0")
    
    if start_date > end_date:
        raise ValueError(f"start_date {start_date} must be <= end_date {end_date}")

    current_date = start_date
    current_chunk: list[dict[str, Any]] = []
    while current_date <= end_date:
        current_chunk.append(DimDate.create_raw_data(current_date))
        if len(current_chunk) == chunk_size:
            yield current_chunk
            current_chunk = []
        current_date += timedelta(days=1)

    if current_chunk:
        yield current_chunk


def get_upsert_stmt(
    session: Session,
    chunk: list[dict[str, Any]],
    model: Base,
    conflict_columns: list[str] = [],
    on_conflict: Literal["do_nothing", "do_update"] = "do_nothing",
    update_columns: Optional[list[str]] = None
):
    """
    Build a dialect-specific ORM-compatible upsert statement.
    
    Args:
        session: SQLAlchemy session
        chunk: List of data dictionaries
        model: SQLAlchemy model
        conflict_columns: Columns that define the unique constraint
        on_conflict: What to do on conflict - "do_nothing" or "do_update"
        update_columns: When on_conflict="do_update", specify which columns to update.
                        If None, updates all non-conflict columns.
    
    Returns:
        SQLAlchemy insert statement with conflict handling
    
    Per the SQLAlchemy 2.0 docs (ORM "upsert" Statements), SQLAlchemy does
    not provide a backend-agnostic upsert construct.  Instead each supported
    dialect ships its own Insert class that adds .on_conflict_do_nothing() /
    .on_conflict_do_update().  These dialect Inserts are fully ORM-compatible:
    values() accepts ORM mapped attribute keys, not raw column names.
    """
    dialect = session.get_bind().dialect.name  # type: ignore[union-attr]

    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif dialect in ("mysql", "mariadb"):
        from sqlalchemy.dialects.mysql import insert
    else:
        raise NotImplementedError(
            f"ORM upsert is not implemented for dialect '{dialect}'. "
            "Supported: postgresql, sqlite, mysql/mariadb."
        )

    # .values() accepts ORM mapped attribute keys (e.g. "full_date") --
    # not raw column names -- when executed via session.execute().
    stmt = insert(model).values(chunk)

    if not conflict_columns:
        return stmt
    
    # Determine which columns to update
    update_cols = update_columns
    if on_conflict == "do_update" and update_cols is None:
        # If no update columns specified, update all columns except conflict columns
        all_columns = [col.key for col in model.__table__.columns]
        update_cols = [col for col in all_columns if col not in conflict_columns]
    
    if on_conflict == "do_nothing":
        if dialect in ("mysql", "mariadb"):
            # MySQL: For "do nothing", we update conflict columns to themselves
            stmt = stmt.on_duplicate_key_update(
                {col: stmt.inserted[col] for col in conflict_columns}
            )
        else:
            # PostgreSQL and SQLite
            stmt = stmt.on_conflict_do_nothing(index_elements=conflict_columns)
    
    elif on_conflict == "do_update":
        if dialect in ("mysql", "mariadb"):
            # MySQL: Update specified columns
            update_dict = {col: stmt.inserted[col] for col in update_cols}
            stmt = stmt.on_duplicate_key_update(update_dict)
        else:
            # PostgreSQL and SQLite
            update_dict = {col: stmt.excluded[col] for col in update_cols}
            stmt = stmt.on_conflict_do_update(
                index_elements=conflict_columns,
                set_=update_dict
            )

    return stmt


def populate_date_dimension(
        session: Session,
        start_date: date,
        end_date: date,
        batch_size: int = 1000,
        ) -> int:
    """
    Insert date dimension rows for every day in [start_date, end_date].
    Skips dates that already exist.

    Returns the number of rows actually inserted.
    """
    chunks = get_date_dimension_chunks(start_date, end_date, chunk_size=batch_size)
    total_rows = 0
    for chunk in chunks:
        stmt = get_upsert_stmt(session, chunk, DimDate, conflict_columns=["full_date"])
        result = session.execute(stmt)
        # rowcount is reliable for single-statement upserts on psycopg2/sqlite3.
        # It may be -1 on some drivers; fall back to chunk length in that case.
        total_rows += result.rowcount if result.rowcount >= 0 else len(chunk)
    
    return total_rows


def get_latest_date_dimension_date(session: Session) -> date:
    """
    Return the latest date in the date dimension.
    """
    max_date = session.scalar(
                    select(func.max(DimDate.full_date))
                )
    return max_date


def get_extra_filters(filter_expr: list[tuple[str, str, Any]],
                      column_or_model: dict[str, Any] | Base) -> list:
    """
    获取额外过滤条件
    参数说明：
    - filter_expr: 额外过滤条件，格式为 [("字段名", "运算符", 值), ...]
        字段名：数据库字段名，通过它在模型列表映射字典中查找对应的模型列对象
        支持的运算符：=, <, <=, >, >=, in
        示例：[("distance", ">=", 1500), ("training_type", "=", "自由泳技术")]
    - column_or_model: 模型对象或者模型列表映射字典
        模型列表映射字典的格式为 {"字段名": 模型的列对象}
        如指定模型对象，则使用模型对象中的列进行过滤
    """
    from sqlalchemy.sql.operators import in_op, eq, gt, lt, ge, le, like_op

    conditions = []
    op_map = {
            "in": in_op,
            "=": eq,
            "<": lt,
            ">": gt,
            "<=": le,
            ">=": ge,
            "like": like_op,
        }
    from sqlalchemy.sql.elements import ColumnElement
    from sqlalchemy.orm.attributes import InstrumentedAttribute
    
    if isinstance(column_or_model, dict):
        def col_func(field):
            col = column_or_model.get(field)
            if col is None:
                raise ValueError(f"Unknown field: {field}")
            # 字典情况需要检查列类型
            if not isinstance(col, (ColumnElement, InstrumentedAttribute)):
                raise TypeError(f"Field '{field}' must be a valid SQLAlchemy column")
            return col
    # 动态检测 SQLAlchemy 模型
    elif hasattr(column_or_model, '__table__') and hasattr(column_or_model, '__mapper__'):
        # ORM 模型实例，getattr 返回的已是 InstrumentedAttribute，不需要检查类型
        def col_func(field):
            col = getattr(column_or_model, field, None)
            if col is None:
                raise ValueError(f"Unknown field: {field}")
            return col
    else:
        raise TypeError(f"column_or_model must be a dict or a model object!")
    
    for field, op, value in filter_expr:
        col = col_func(field)
        
        compare_func = op_map.get(op)
        if compare_func is None:
            raise ValueError(f"Unknown operator: {op}")
        # 构建比较表达式，例如 col >= value
        conditions.append(compare_func(col, value))

    return conditions