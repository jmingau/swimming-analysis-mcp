from pathlib import Path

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