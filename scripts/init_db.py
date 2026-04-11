#!/usr/bin/env python
"""Initialize database tables"""
from swim_mcp.db import get_db_manager
from swim_mcp.utils.logger import setup_logger
from dotenv import load_dotenv
from enums import Environment
import sys, os, click


load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.option(
    '--env',
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
def main(env):
    """Initialize database"""
    
    try:
        logger.info("Initializing database...")
        environment = env.value if env else os.getenv("DB_ENVIRONMENT")
        config_path = os.getenv("DB_CONFIG_FILE")
        logger.info(f"Using database config file: {config_path} and environment: {environment}")
        # Get database manager
        db_manager = get_db_manager(
            config_path=config_path,
            environment=environment
        )
        
        # Create all tables
        db_manager.create_all_tables()
        
        logger.info("Database initialized successfully!")
        
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()