# scripts/export_fixtures.py
#!/usr/bin/env python
"""Export current database data to fixture CSV files"""
import os
from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import export_all_fixtures
from swim_mcp.utils.logger import setup_logger
from enums import Environment
from dotenv import load_dotenv
import click
import os

load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.option(
    '--env',
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
@click.option('--path', 'data_path', help='Path to data directory')
def main(env, data_path):
    """Export all fixtures"""
    try:
        environment = env.value if env else os.getenv("DB_ENVIRONMENT")
        config_path = os.getenv("DB_CONFIG_FILE")
        logger.info(f"Using database config file: {config_path} and environment: {environment}")
        db_manager = get_db_manager(
            config_path=config_path,
            environment=environment
        )
    
        logger.info("Exporting fixtures from database...")
    
        with db_manager.get_session() as session:
            total = export_all_fixtures(session, data_path)
    
        logger.info(f"✓ Exported {total} total records")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")


if __name__ == '__main__':
    main()