"""
scripts/process_auto_sessions.py

Process auto-parsed raw sessions (raw_data_swim_session / raw_data_swim_segment /
raw_data_heart_rate_zone) into the processed_data dimensional model.

定时模式：
  - 不依赖缓存，实时查询「已确认」（或 force 下「已确认 + 已完成」）的会话
  - 处理完成后写入 process_raw_sessions.json 共享缓存，供下游任务（周报/月报/PB）使用
手动模式：
  - 指定 --start / --end 日期范围
"""
from dotenv import load_dotenv

load_dotenv()

from swim_mcp.services.elt_service import AutoELTService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.utils.elt import to_datetime
from swim_mcp.db import get_db_manager
from swim_mcp.utils.cache import JsonFileCache
from datetime import datetime
from pathlib import Path
from enums import Environment
import click, os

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
@click.option("-f", "--force", is_flag=True,
              help="强制模式：对「已确认」和「已完成」的会话都执行 ELT")
def main(start, end, env, cron, tables, batch_size, force):
    """Process auto-parsed raw sessions into processed_data model."""
    if cron:
        logger.info("Running in cron mode — 实时查询已确认/已完成会话，无缓存依赖")
        if start or end:
            raise click.UsageError("定时模式不需要指定 --start / --end，自动处理所有受审会话")
        start_date = None
        end_date = None
    else:
        logger.info("Running in manual mode")
        if start is None and end is None:
            raise click.UsageError("请指定开始或者结束日期！")
        if start and end and start > end:
            raise click.UsageError(f"开始日期不能大于结束日期！{start} > {end}")
        start_date = start.strftime("%Y-%m-%d") if start else None
        end_date = (end.strftime("%Y-%m-%d") if end
                    else datetime.now().strftime("%Y-%m-%d"))
    
    config_path = os.getenv("DB_CONFIG_FILE")
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    logger.info(f"Using database config file: {config_path} and environment: {environment}")
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )

    elt_service = AutoELTService(db_manager=db_manager)
    result = elt_service.process_auto_sessions(
        start_date, end_date, batch_size, list(tables), force=force
    )

    if result.success:
        logger.info("Processing completed successfully.")
        logger.info(result.message)
        if cron and result.last_processed_record_date:
            # 写入共享缓存，供下游任务（周报/月报/PB）使用
            cache_path = Path(os.getenv("TEMP_DIR"))
            shared_cache = JsonFileCache(cache_path / "process_raw_sessions.json")
            existing_latest = shared_cache.get("latest_swim_record_date")
            should_update = (
                not existing_latest
                or to_datetime(result.last_processed_record_date)
                > to_datetime(existing_latest)
            )
            if should_update:
                shared_cache.set("latest_swim_record_date", result.last_processed_record_date)
                shared_cache.set("processed_datetime", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                shared_cache.set("source", "auto")
                shared_cache.flush()
                logger.info(
                    "Updated shared cache: latest_swim_record_date=%s",
                    result.last_processed_record_date
                )
            else:
                logger.info("Skipped cache update: %s <= %s",
                            result.last_processed_record_date, existing_latest)
    else:
        logger.error(result.message)


if __name__ == "__main__":
    main()
