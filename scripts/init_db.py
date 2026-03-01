#!/usr/bin/env python
"""Initialize database tables"""
from swim_mcp.db import get_db_manager
from swim_mcp.utils.logger import setup_logger
from dotenv import load_dotenv
import sys, os

load_dotenv()

logger = setup_logger(__name__)


def main():
    """Initialize database"""
    try:
        logger.info("Initializing database...")
        config_path = os.getenv("DB_CONFIG_FILE")
        # Get database manager
        db_manager = get_db_manager(
            config_path=config_path,
            environment=os.getenv("APP_ENV", "development")
        )
        
        # Create all tables
        db_manager.create_all_tables()
        
        logger.info("Database initialized successfully!")
        
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()