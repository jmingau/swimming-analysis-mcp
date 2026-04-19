"""
scripts/process_raw_sessions.py

Process raw sessions from raw_data into processed_data model.
"""

from swim_mcp.services.elt_service import ELTService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from swim_mcp.utils.cache import JsonFileCache
from dotenv import load_dotenv
from datetime import datetime
from pathlib import Path
from enums import Environment
import pandas as pd
import click, os

load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.option(
    "--start",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Start date, inclusive (YYYY-MM-DD).",
)
@click.option(
    "--end",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="End date, inclusive (YYYY-MM-DD).",
)
@click.option(
    '--env', 
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
@click.option("-c", "--cron", is_flag=True, help="If is cron job")
@click.option(
    "-t","--tables",
    type=click.Choice(["swim_training", "swim_segment", "swim_heart_rate_zone"]),
    help="Which tables to process, default is all tables",
    multiple=True
)
def main(start, end, env, cron, tables):
    cache_path = Path(os.getenv("TEMP_DIR"))
    cache = JsonFileCache(cache_path / "process_raw_sessions.json")
    if start is None and end is None:
        start_date = cache.get("next_processing_date")
        if start_date is None:
            raise click.UsageError("首次数据上传，请指定开始日期参数")
        start_date = pd.to_datetime(start_date).date()
        end_date = datetime.now().date()
    elif end is None:
        start_date = start.date()
        end_date = datetime.now().date()
    elif start is None:
        raise click.UsageError("指定了结束日期参数，请指定开始日期参数")
    else:
        start_date = start.date()
        end_date = end.date()

    if start_date > end_date:
        raise click.UsageError("开始日期不能大于结束日期")
    
    config_path = os.getenv("DB_CONFIG_FILE")
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    logger.info(f"Using database config file: {config_path} and environment: {environment}")
    # Get database manager
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )

    elt_service = ELTService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False)),
                            llm_batch_size=int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10))
    )
    result = elt_service.process_raw_sessions(start_date, end_date, 
                                              batch_size=1000, choices=tables)
    if cron and result.last_processed_record_date:
        last_record_date = result.last_processed_record_date
        cache.set("last_processed_date", last_record_date)
        cache.set("next_processing_date", 
                    (pd.to_datetime(last_record_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
                    )
    logger.info(f"Processed sessions from {start_date} to {end_date}, processed {result.processed} rows, skipped {result.skipped} rows.")


if __name__ == "__main__":
    main()