"""Pytest configuration and fixtures"""
import pytest
from pathlib import Path
import sys

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from swim_mcp.db import get_db_manager, Base


@pytest.fixture(scope="session")
def db_manager():
    """Create database manager for testing"""
    manager = get_db_manager(
        config_path="conf/db.yaml",
        environment="testing"
    )
    
    # Create all tables
    manager.create_all_tables()
    
    yield manager
    
    # Cleanup
    manager.drop_all_tables()


@pytest.fixture
def db_session(db_manager):
    """Create a database session for a test"""
    with db_manager.get_session() as session:
        yield session
        session.rollback()