#!/usr/bin/env python
"""Initialize database tables"""
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from swim_mcp.db import get_db_manager
from swim_mcp.utils.logger import setup_logger

logger = setup_logger(__name__)


def main():
    """Initialize database"""
    try:
        logger.info("Initializing database...")
        
        # Get database manager
        db_manager = get_db_manager(
            config_path="conf/db.yaml",
            environment="development"
        )
        
        # Create all tables
        db_manager.create_all_tables()
        
        logger.info("Database initialized successfully!")
        
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()