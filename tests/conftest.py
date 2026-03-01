"""Pytest configuration and fixtures"""
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
import pytest
import os


def pytest_addoption(parser):
    """Add options to pytest"""
    parser.addoption("--env", 
                     action="store", 
                     default="testing",
                     choices=["testing", "ci", "staging"],
                     help="测试环境：testing(default), ci, staging"
                     )
    

def pytest_configure(config):
    """Configure pytest"""
    env = config.getoption("--env")
    env_files = {
        "testing": ".env.testing",
        "ci": ".env.ci",
        "staging": ".env.staging"
    }

    env_file = env_files.get(env)
    if env_file and os.path.exists(env_file):
        load_dotenv(env_file)
        print(f"✅ 使用环境: {env}, 加载环境变量文件: {env_file}")
    else:
        raise ValueError(f"缺失环境变量文件: {env_file}")


@pytest.fixture(scope="session")
def db_manager():
    """Create database manager for testing"""
    config_path = os.getenv("DB_CONFIG_FILE")
    if not config_path:
        raise ValueError("DB_CONFIG_FILE环境变量未设置")
    
    print(f"📁 使用配置文件: {config_path}")
    
    manager = get_db_manager(
        config_path=config_path,
        environment=os.getenv("APP_ENV", "testing")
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