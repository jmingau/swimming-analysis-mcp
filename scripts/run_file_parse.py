"""
scripts/run_file_parse.py

Script to execute the File Parse Service.
Usage:
    python -m scripts.run_file_parse --env dev --start_date 2023-10-01 --end_date 2023-10-31
"""
import click
import os
import sys
from pathlib import Path

# Add the project root to the path to allow imports from src
# Assuming the script is run from the project root or src is in PYTHONPATH
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.swim_mcp.services.file_parse_service import FileParseService, FileParseServiceConfig
from src.swim_mcp.db.engine import DatabaseManager
from src.swim_mcp.utils.logger import setup_logger

logger = setup_logger(__name__)


def get_db_manager(env: str) -> DatabaseManager:
    """
    Initialize DatabaseManager based on the environment.
    Note: Adjust this logic according to your actual configuration management.
    """
    # Example: Load config based on env. 
    # In a real scenario, you might load from a config file or environment variables.
    if env == 'dev':
        db_url = os.getenv('DEV_DATABASE_URL', 'sqlite:///./dev.db') # Placeholder
    elif env == 'prod':
        db_url = os.getenv('PROD_DATABASE_URL', 'postgresql://user:pass@localhost/db') # Placeholder
    else:
        raise ValueError(f"Unsupported environment: {env}")
    
    return DatabaseManager(db_url=db_url)


@click.command()
@click.option('--env', required=True, help='Environment (e.g., dev, prod)')
@click.option('--start_date', required=False, default=None, help='Start date (YYYY-MM-DD)')
@click.option('--end_date', required=False, default=None, help='End date (YYYY-MM-DD)')
@click.option('--raw-file-layer-dir', required=False, default=None, help='Path to raw file layer directory')
@click.option('--need-agent', is_flag=True, default=False, help='Enable AI agent correction')
def main(env: str, start_date: str, end_date: str, raw_file_layer_dir: str, need_agent: bool):
    """
    Execute the File Parse Service to process pending swim data files.
    """
    try:
        logger.info(f"Starting File Parse Service for env: {env}")
        
        # 1. Initialize Database Manager
        db_manager = get_db_manager(env)
        
        # 2. Determine Raw File Layer Directory
        if not raw_file_layer_dir:
            # Default path relative to project root or config
            raw_file_layer_dir = os.getenv('RAW_FILE_LAYER_DIR', str(project_root / 'data' / 'raw'))
            
        # 3. Configure Service
        config = FileParseServiceConfig(
            raw_file_layer_dir=raw_file_layer_dir,
            db_manager=db_manager,
            need_parse_agent=need_agent
            # parse_agent can be added here if needed
        )
        
        service = FileParseService(config=config)
        
        # 4. Execute Process
        logger.info(f"Processing files from {start_date} to {end_date}")
        service.process(start_date=start_date, end_date=end_date)
        
        logger.info("File Parse Service completed successfully.")

    except Exception as e:
        logger.error(f"Error during file parsing: {str(e)}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()