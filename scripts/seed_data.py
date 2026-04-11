#!/usr/bin/env python
"""Seed database with initial data"""
import sys, os, click
from dotenv import load_dotenv
from swim_mcp.db.fixtures import load_all_fixtures
from swim_mcp.db import get_db_manager
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db.utils import populate_date_dimension
from datetime import date
from enums import Environment

load_dotenv()
logger = setup_logger(__name__)
DATE_DIM_START = date.fromisoformat(os.getenv("DATE_DIM_START", "2023-01-01"))
DATE_DIM_END   = date.fromisoformat(os.getenv("DATE_DIM_END", date.today().strftime("%Y-12-31")))


@click.command()
@click.option(
    '--env',
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
def main(env):
    """Seed database with fixtures"""
    try:
        logger.info("Seeding database with initial data...")
        environment = env.value if env else os.getenv("DB_ENVIRONMENT")
        config_path = os.getenv("DB_CONFIG_FILE")
        db_manager = get_db_manager(
            config_path=config_path,
            environment=environment
        )
        
        with db_manager.write_session() as session:
            # fixtures
            results = load_all_fixtures(session, clear_existing=True)
            # date dimension
            inserted = populate_date_dimension(
                session=session,
                start_date=DATE_DIM_START,
                end_date=DATE_DIM_END,
            )
        
        logger.info("Fixtures loaded successfully!")
        for fixture, count in results.items():
            logger.info(f"  {fixture}: {count} records")
        logger.info(f"  dim_date: {inserted} records")
        logger.info("Database seeded successfully!")
        
    except Exception as e:
        logger.error(f"Failed to seed database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()