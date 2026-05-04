"""
scripts/generate_weekly_summary.py

Calculate weekly summary from preccessed sessions
"""

from swim_mcp.services.agg_service import WeeklyAggService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
from datetime import timedelta,date, datetime
from enums import Environment
from click_param_type import YearWeekParamType
from swim_mcp.utils.cache import JsonFileCache
from pathlib import Path
import click, os

load_dotenv()
logger = setup_logger(__name__)
YEAR_WEEK = YearWeekParamType()


@click.command()
@click.option(
    "--start", "start_week",
    type=YEAR_WEEK,
    help="输入开始的年份和周数，格式: YYYY-W (如: 2023-52)",
)
@click.option(
    "--end", "end_week",
    type=YEAR_WEEK,
    help="输入结束的年份和周数，格式: YYYY-W (如: 2023-52)",
)
@click.option(
    '--env', 
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
def main(start_week, end_week, env):
    crontab = False
    if start_week is None and end_week is None:
        # 没有指定周数，则应用于定时任务
        cache_path = Path(os.getenv("TEMP_DIR"))
        process_raw_cache = JsonFileCache(cache_path / "process_raw_sessions.json")
        cache = JsonFileCache(cache_path / "generate_weekly_summary.json")
        latest_record_date = process_raw_cache.get("latest_swim_record_date")
        next_calculating_date = cache.get("next_calculating_date")
        _first_crontab = next_calculating_date is None
        if latest_record_date is None:
            raise click.UsageError("没有检测到ELT 处理数据定时任务结果！") 
        _latest_record_day = datetime.strptime(latest_record_date, "%Y-%m-%d %H:%M:%S").date()
        if _first_crontab:
            # 第一次处理，则取最新记录的上一周的首天为开始日期
            _calendar = (_latest_record_day - timedelta(weeks=1)).isocalendar()
            start_date = date.fromisocalendar(_calendar[0], _calendar[1], 1)
            end_date = date.fromisocalendar(_calendar[0], _calendar[1], 7)
        else:
            _calendar = datetime.strptime(next_calculating_date, "%Y-%m-%d").isocalendar()
            start_date = date.fromisocalendar(_calendar[0], _calendar[1], 1)
            end_date = date.fromisocalendar(_calendar[0], _calendar[1], 7)
        if start_date > _latest_record_day:
            raise click.UsageError(f"计算的开始周一不能大于最新记录的日期!{start_date}>{_latest_record_day}")
        if end_date > _latest_record_day:
            raise click.UsageError(f"计算的最后周日不能大于最新记录的日期!{end_date}>{_latest_record_day}")
        elif end_date < _latest_record_day:
            # 如果记录最新日期大于计算结束日期，尝试查找更后的计算最后日期
            _calendar = _latest_record_day.isocalendar()
            _latest_weekend = date.fromisocalendar(_calendar[0], _calendar[1], 7)
            if _latest_weekend == _latest_record_day:
                end_date = _latest_record_day
        crontab = True
    elif start_week and end_week:
        start_date = date.fromisocalendar(start_week[0], start_week[1], 1)
        end_date = date.fromisocalendar(end_week[0], end_week[1], 7)
    elif start_week and end_week is None:
        start_date = date.fromisocalendar(start_week[0], start_week[1], 1)
        end_date = date.fromisocalendar(start_week[0], start_week[1], 7)
    else:
        raise click.UsageError("请指定开始周数")

    if start_date > end_date:
        raise click.UsageError(f"开始的周一不能大于结束的周日!{start_date} > {end_date}")
    
    config_path = os.getenv("DB_CONFIG_FILE")
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    logger.info(f"Using database config file: {config_path} and environment: {environment}")
    # Get database manager
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )

    agg_service = WeeklyAggService(db_manager=db_manager)
    result = agg_service.generate_weekly_summary(start_date, end_date)
    if result.success:
        logger.info(result.message)
        if crontab:
            cache.set("last_calculated_date", start_date.strftime("%Y-%m-%d") if not _first_crontab else None) # 上次计算开始日期(=上次的next_calculating_date)
            cache.set("latest_swim_record_date", latest_record_date)  # 最新泳记录日期
            cache.set("next_calculating_date", (end_date + timedelta(days=1)).strftime("%Y-%m-%d"))  # 下次计算的下周一，因为end_date为星期日，所以+1
            cache.set("calculated_datetime", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))  #处理时间
            cache.flush()
    else:
        logger.error(result.message)


if __name__ == "__main__":
    main()