"""
scripts/generate_weekly_summary.py

Process raw sessions from raw_data into processed_data model.
"""

from swim_mcp.services.agg_service import AggService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
from datetime import timedelta,date
from enums import Environment
from click_param_type import YearWeekParamType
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
    if start_week is None and end_week is None:
        _calendar = (date.today() - timedelta(weeks=1)).isocalendar()
        start_date = date.fromisocalendar(_calendar[0], _calendar[1], 1)
        end_date = date.fromisocalendar(_calendar[0], _calendar[1], 7)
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

    agg_service = AggService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False))
                            )
    result = agg_service.generate_weekly_summary(start_date, end_date)
    logger.info(f"Processed sessions from {start_date} to {end_date}, processed {result.processed} rows, skipped {result.skipped} rows.")


if __name__ == "__main__":
    main()