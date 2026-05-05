"""
scripts/calculate_personal_baseline.py

Calculate personal best metrics from processed sessions.
"""

from swim_mcp.services.agg_service import PersonalBaselineAggService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
from datetime import datetime, timedelta
from enums import Environment
from swim_mcp.utils.cache import JsonFileCache
from pathlib import Path
import click, os

load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.argument(
    "record-ids",
    type=str, 
    nargs=-1)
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
@click.option("--batch-size", type=int, default=1000,
              help="Number of rows per Calculate batch. Default 1000, and only work in period mode")
@click.option(
    '--env', 
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
@click.option("-c", "--cron", is_flag=True, help="If is cron job")
def main(start, end, record_ids, batch_size, env, cron):
    """Calculate personal best metrics from processed sessions."""
    _func_name = "period"  # default calculate by period
    _func_params =[]
    if record_ids:
        _func_name = "record"
        _func_params = [record_ids]
    else:
        if cron:
            # 定时处理主要针对时间传参数的形式，主要都是紧接着ELT 处理后的数据，所以要与处理的日志对比
            logger.info("Running in cron mode")
            cache_path = Path(os.getenv("TEMP_DIR"))
            process_raw_cache = JsonFileCache(cache_path / "process_raw_sessions.json")
            latest_swim_record_date = process_raw_cache.get("latest_swim_record_date")
            if not latest_swim_record_date:
                raise click.UsageError("没有检测到ELT 处理数据定时任务结果！")
            cache = JsonFileCache(cache_path / "calculate_personal_baseline.json")
            start_date = cache.get("next_calculating_date")
            if start_date is None and start is None and end is None:
                raise click.UsageError("首次定时处理数据，请首先使用手动模式，并指定开始/结束日期参数")
            _last_record_date = datetime.strptime(latest_swim_record_date,"%Y-%m-%d %H:%M:%S")
            is_first_cron_run = start_date is None
            if start_date:
                # 如果非首次定时处理，即直接使用原开始时间
                # 非首次定时任务，还需要与ELT处理数据的定时任务结果作对比，以决定是否有数据处理
                start = datetime.strptime(start_date, "%Y-%m-%d").date()
                end = end.date() if end else datetime.now().date()
                if start > end:
                    raise click.UsageError(f"输入的结束日期小于定时任务的下次计算开始日期！{start} > {end}")
                next_processing_date = datetime.strptime(process_raw_cache.get("next_processing_date"),
                                                          "%Y-%m-%d").date()
                if next_processing_date <= start:
                    logger.info(f"下次计算开始日期{start_date}要晚于或是ELT处理数据的下次日期{next_processing_date}！不需要再处理")
                    exit(0)
                end = next_processing_date if end>next_processing_date else end # 根据ELT处理数据定时任务结果，决定计算结束日期
                _func_params.append(start)
                _func_params.append(end)
            else:
                # 首次定时处理，需要检查日期参数
                if start and end and start > end:
                    raise click.UsageError(f"开始日期不能大于结束日期！{start} > {end}")
                _func_params.append(start.date() if start else None)
                if end is None:
                    end = _last_record_date.date()
                else:
                    if end > _last_record_date.date():
                        raise click.UsageError(f"输入的结束日期不能大于数据库中最新泳记录日期！{end} > {_last_record_date.date()}")
                    end = end.date()
                _func_params.append(end)
        else:
            logger.info("Running in manual mode")
            if start is None and end is None:
                raise click.UsageError("请指定开始或者结束日期！")
            if start and end and start > end:
                raise click.UsageError(f"开始日期不能大于结束日期！{start} > {end}")
            _func_params.append(start.date() if start else None)
            _func_params.append(end.date() if end else datetime.now().date())
        _func_params.append(batch_size)

    config_path = os.getenv("DB_CONFIG_FILE")
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    logger.info(f"Using database config file: {config_path} and environment: {environment}")
    # Get database manager
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )

    agg_service = PersonalBaselineAggService(db_manager=db_manager)
    _cal_funcs = {
        "period": agg_service.calculate_by_period,
        "record": agg_service.calculate_by_record_ids
    }
    result = _cal_funcs[_func_name](*_func_params)
    if result.success:
        logger.info(result.message)
        if cron and _func_name == "period":
            if is_first_cron_run:
                cache.set("next_calculating_date", (end + timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次计算开始日期
            else:
                cache.set("next_calculating_date",
                          (_last_record_date + timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次计算开始日期
                    
            cache.set("last_calculated_date", start_date) # 上次计算开始日期(=上次的next_calculating_date)
            cache.set("latest_swim_record_date", latest_swim_record_date)  # 最新泳记录日期
            cache.set("calculated_datetime", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))  #处理时间
            cache.flush()
    else:
        logger.error(f"Failed to calculate pb!")
        logger.error(result.message)


if __name__ == "__main__":
    main()