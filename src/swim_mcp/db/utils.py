from pathlib import Path
from datetime import date, timedelta
from typing import List, Dict, Any, Generator
from sqlalchemy.orm import Session
from .models.base import SchemaBaseMixin
from .models.processed_data import DimDate

def get_sql_schema(schema_name: str) -> str:
    """Read SQL schema file"""
    sql_dir = Path(__file__).parent / 'schema'
    sql_file = sql_dir / f'{schema_name}.sql'
    
    if not sql_file.exists():
        raise FileNotFoundError(f"SQL schema not found: {sql_file}")
    
    return sql_file.read_text()


def get_sql_dir() -> Path:
    """Get path to SQL directory"""
    return Path(__file__).parent / 'schema'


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


def get_upsert_stmt(session: Session, chunk: list[dict[str, Any]],
                     model: SchemaBaseMixin, conflict_columns: list[str]=[]):
    """
    Build a dialect-specific ORM-compatible upsert statement.

    Per the SQLAlchemy 2.0 docs (ORM "upsert" Statements), SQLAlchemy does
    not provide a backend-agnostic upsert construct.  Instead each supported
    dialect ships its own Insert class that adds .on_conflict_do_nothing() /
    .on_conflict_do_update().  These dialect Inserts are fully ORM-compatible:
    values() accepts ORM mapped attribute keys, not raw column names.

    Supported dialects and their import path:
      - postgresql : sqlalchemy.dialects.postgresql.insert
      - sqlite     : sqlalchemy.dialects.sqlite.insert
      - mysql      : sqlalchemy.dialects.mysql.insert  (ON DUPLICATE KEY UPDATE)

    The branching here is *only* in the import; the statement construction
    that follows is identical for every dialect.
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

    if conflict_columns:
        if dialect in ("mysql", "mariadb"):
            # MySQL has no ON CONFLICT; its equivalent is ON DUPLICATE KEY UPDATE.
            # To achieve a pure "skip on conflict" we update a column to itself.
            stmt = stmt.on_duplicate_key_update({col: stmt.inserted[col] for col in conflict_columns})
        else:
            # PostgreSQL and SQLite both support ON CONFLICT DO NOTHING.
            stmt = stmt.on_conflict_do_nothing(index_elements=conflict_columns)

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
