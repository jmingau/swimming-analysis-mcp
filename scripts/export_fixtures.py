# scripts/export_fixtures.py
#!/usr/bin/env python
"""Export current database data to fixture CSV files"""
import os
from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import export_all_fixtures
from dotenv import load_dotenv

load_dotenv()


def main():
    """Export all fixtures"""
    config_path = os.getenv("DB_CONFIG_FILE")
    db_manager = get_db_manager(
        config_path=config_path,
        environment=os.getenv("APP_ENV", "development")
    )
    
    print("Exporting fixtures from database...\n")
    
    with db_manager.get_session() as session:
        total = export_all_fixtures(session)
    
    print(f"\n✓ Exported {total} total records")


if __name__ == '__main__':
    main()