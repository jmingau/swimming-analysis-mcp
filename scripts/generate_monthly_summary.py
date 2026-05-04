"""
scripts/generate_monthly_summary.py

Calculate monthly summary from processed sessions.
如何指定开始或者结束参数，就执行手动更新，否则取上一个月数据（检查是否满足条件）
"""

from swim_mcp.services.agg_service import MonthlyAggService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
from datetime import date, timedelta, datetime
from calendar import monthrange
from enums import Environment
from swim_mcp.utils.cache import JsonFileCache
from pathlib import Path
import click, os

load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.option(
    "--start",
    type=click.DateTime(formats=["%Y-%m"]),
    help="Start month, inclusive (YYYY-MM).",
)
@click.option(
    "--end",
    type=click.DateTime(formats=["%Y-%m"]),
    help="End month, inclusive (YYYY-MM).",
)
@click.option(
    '--env', 
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
def main(start, end, env):
    crontab = False
    if start is None and end is None:
        # 没有日期参数，默认计算上一个统计月（从统计日志中提取）并判断是否满足条件
        cache_path = Path(os.getenv("TEMP_DIR"))
        process_raw_cache = JsonFileCache(cache_path / "process_raw_sessions.json")
        cache = JsonFileCache(cache_path / "generate_monthly_summary.json")
        latest_record_date = process_raw_cache.get("latest_swim_record_date")
        next_calculating_date = cache.get("next_calculating_date")
        _first_crontab = next_calculating_date is None
        if latest_record_date is None:
            raise click.UsageError("没有检测到ELT 处理数据定时任务结果！") 
        latest_record_day = datetime.strptime(latest_record_date, "%Y-%m-%d %H:%M:%S").date()
        _latest_first_day = date(latest_record_day.year, latest_record_day.month, 1)
        if _first_crontab:
            # 第一次处理，则取最新记录的上一个月的首天为开始日期
            _last_day = _latest_first_day - timedelta(days=1)
            start_date = date(_last_day.year, _last_day.month, 1)
        else:
            start_date = datetime.strptime(next_calculating_date, "%Y-%m-%d").date()
        if start_date > _latest_first_day:
            raise click.UsageError(f"开始月份的首日不能大于当前处理最新记录当月首日！{start_date} > {_latest_first_day}")
        _, days_in_month = monthrange(latest_record_day.year, latest_record_day.month)
        end_date = date(latest_record_day.year, latest_record_day.month, days_in_month) # 当前处理最新记录的当月最后一天
        if start_date == _latest_first_day:
            if latest_record_day < end_date:
                raise click.UsageError(f"当前处理最新记录的日期不能早于当前处理最新记录的当月最后一天！{latest_record_day} < {end_date}")
        else:
            if latest_record_day != end_date:
                # 最新记录日期非最后一天，则取上一个月
                end_date = _latest_first_day - timedelta(days=1)
        crontab = True
    elif end is None:
        start_date = start.date()
        _, days_in_month = monthrange(start_date.year, start_date.month)
        end_date = date(start_date.year, start_date.month, days_in_month)
    elif start is None:
        raise click.UsageError("指定了结束月份参数，请指定开始月份参数")
    else:
        start_date = start.date()
        _, days_in_month = monthrange(end.year, end.month)
        end_date = date(end.year, end.month, days_in_month)

    if start_date > end_date:
        raise click.UsageError(f"开始月份的首日不能大于结束月份的最后一天！{start_date} > {end_date}")

    config_path = os.getenv("DB_CONFIG_FILE")
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    logger.info(f"Using database config file: {config_path} and environment: {environment}")
    # Get database manager
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )

    agg_service = MonthlyAggService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False))
                            )
    result = agg_service.generate_monthly_summary(start_date, end_date)
    if result.success:
        logger.info(result.message)
        if crontab:
            cache.set("last_calculated_date", start_date.strftime("%Y-%m-%d") if not _first_crontab else None) # 上次计算开始日期(=上次的next_calculating_date)
            cache.set("latest_swim_record_date", latest_record_date)  # 最新泳记录日期
            cache.set("next_calculating_date", (end_date + timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次计算开始月份首天，因为end_date为最后一天，所以+1
            cache.set("calculated_datetime", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))  #处理时间
            cache.flush()
    else:
        logger.error(result.message)


if __name__ == "__main__":
    main()