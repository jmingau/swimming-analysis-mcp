"""
scripts/generate_monthly_summary.py

Process raw sessions from raw_data into processed_data model.
"""

from swim_mcp.services.agg_service import AggService
from swim_mcp.utils.logger import setup_logger
from swim_mcp.db import get_db_manager
from dotenv import load_dotenv
from datetime import date, timedelta
from calendar import monthrange
from enums import Environment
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
    if start is None and end is None:
        _today_first_day = date.today().replace(day=1)
        end_date = _today_first_day - timedelta(days=1)
        start_date = end_date.replace(day=1)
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

    agg_service = AggService(db_manager=db_manager,
                            llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
                            llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
                            llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
                            llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False))
                            )
    result = agg_service.generate_monthly_summary(start_date, end_date)
    logger.info(f"Processed sessions from {start_date} to {end_date}, processed {result.processed} rows, skipped {result.skipped} rows.")


if __name__ == "__main__":
    main()