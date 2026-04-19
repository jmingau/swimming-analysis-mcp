"""Pytest configuration and fixtures"""
from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import load_all_fixtures
from swim_mcp.db.utils import populate_date_dimension
from pathlib import Path
from datetime import date
from dotenv import load_dotenv
import pytest
import os
    

load_dotenv()


@pytest.fixture(scope="session")
def db_manager():
    """Create database manager for testing"""
    config_path = os.getenv("DB_CONFIG_FILE")
    if not config_path:
        raise ValueError("DB_CONFIG_FILE环境变量未设置")
    
    manager = get_db_manager(
        config_path=config_path,
        environment="testing"
    )
    
    # Create all tables
    manager.create_all_tables()
    # seed_fixtures
    with manager.write_session() as session:
        populate_date_dimension(session, date(2026,1,1), date(2026,3,1))
        load_all_fixtures(session, False, Path(__file__).parent / "data")
    
    yield manager
    
    # Cleanup
    manager.drop_all_tables()


@pytest.fixture
def db_session(db_manager):
    """Create a database session for a test"""
    with db_manager.get_session() as session:
        yield session
        session.rollback()