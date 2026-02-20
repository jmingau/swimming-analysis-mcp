#!/usr/bin/env python
"""Seed database with initial data"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import load_all_fixtures
from swim_mcp.utils.logger import setup_logger

logger = setup_logger(__name__)


def main():
    """Seed database with fixtures"""
    try:
        logger.info("Seeding database with initial data...")
        
        db_manager = get_db_manager(
            config_path="conf/db.yaml",
            environment="development"
        )
        
        with db_manager.get_session() as session:
            results = load_all_fixtures(session, clear_existing=True)
        
        logger.info("Database seeded successfully!")
        for fixture, count in results.items():
            logger.info(f"  {fixture}: {count} records")
        
    except Exception as e:
        logger.error(f"Failed to seed database: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()