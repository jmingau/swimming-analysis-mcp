# test configuration
from swim_mcp.utils.config import get_config
import os


def test_config():
    config_path = os.getenv("DB_CONFIG_FILE")
    print(f"📁 使用配置文件: {config_path}")
    config_data = get_config(config_path)
    assert config_data is not None