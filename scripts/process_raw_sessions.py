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
@click.option("--batch-size", type=int, default=1000,
              help="Number of rows per Calculate batch, default 1000.")
def main(start, end, env, cron, tables, batch_size):
    """Process raw sessions from raw_data into processed_data model."""
    _params = []
    if cron:
        logger.info("Running in cron mode")
        cache_path = Path(os.getenv("TEMP_DIR"))
        cache = JsonFileCache(cache_path / "process_raw_sessions.json")
        start_date = cache.get("next_processing_date")
        if start_date is None and start is None and end is None:
            raise click.UsageError("首次定时处理数据，请首先使用手动模式，并指定开始/结束日期参数")
        is_first_cron_run = start_date is None
        if start_date:
            # 如果非首次定时处理，即直接使用原开始时间
            start = pd.to_datetime(start_date).date()
            end = end or datetime.now().date()
            if start > end:
                raise click.UsageError(f"输入的结束日期小于定时任务的下次处理开始日期！{start} > {end}")
            _params.append(start_date)
            _params.append(end.strftime("%Y-%m-%d"))
        else:
            # 首次定时处理，需要检查日期参数
            if start and end and start > end:
                raise click.UsageError(f"开始日期不能大于结束日期！{start} > {end}")
            end_date =  end or datetime.now().date()
            _params.append(start.strftime("%Y-%m-%d") if start else None)
            _params.append(end_date.strftime("%Y-%m-%d"))
    else:
        logger.info("Running in manual mode")
        if start is None and end is None:
            raise click.UsageError("请指定开始或者结束日期！")
        if start and end and start > end:
            raise click.UsageError(f"开始日期不能大于结束日期！{start} > {end}")
        end_date = end.strftime("%Y-%m-%d") if end else datetime.now().strftime("%Y-%m-%d")
        _params.append(start.strftime("%Y-%m-%d") if start else None)
        _params.append(end_date)
        
    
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
    _params.append(batch_size)
    _params.append(tables)
    result = elt_service.process_raw_sessions(*_params)
    if result.success:
        logger.info("Processing completed successfully.")
        logger.info(result.message)
        if cron:
            last_record_date = result.last_processed_record_date
            if last_record_date: 
                cache.set("last_processed_date", start_date) # 上次处理开始日期(=上次的next_processing_date)
                cache.set("latest_swim_record_date", last_record_date)  # 最新泳记录日期
                cache.set("next_processing_date",
                          (pd.to_datetime(last_record_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次处理开始日期
            else:
                if is_first_cron_run:
                    cache.set("last_processed_date", start_date) # 上次处理开始日期(=上次的next_processing_date)
                    cache.set("latest_swim_record_date", last_record_date)  # 最新泳记录日期
                    cache.set("next_processing_date", (end_date + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次处理开始日期
            cache.set("processed_datetime", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))  #处理时间
            cache.flush()
    else:
        logger.error(result.message)


if __name__ == "__main__":
    main()