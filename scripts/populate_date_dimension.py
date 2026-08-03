#!/usr/bin/env python
"""Populate the processed_data.dim_date dimension table for a given date range.

定时模式：
  - 查询 dim_date 中最大日期，自动补充未来一年（365 天）的日期维度数据
  - 建议按年执行一次（如每年 1 月 1 日），保证日期维度不枯竭
手动模式：
  - 指定 --start / --end 日期范围
"""

import os
import click
from datetime import timedelta
from dotenv import load_dotenv
from swim_mcp.db import get_db_manager
from swim_mcp.db.utils import get_date_dimension_chunks, populate_date_dimension, get_latest_date_dimension_date
from swim_mcp.utils.logger import setup_logger
from enums import Environment

load_dotenv()
logger = setup_logger(__name__)


@click.command()
@click.option(
    "--start",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Start date, inclusive (YYYY-MM-DD). 定时模式下自动推算，无需指定。",
)
@click.option(
    "--end",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="End date, inclusive (YYYY-MM-DD). 定时模式下自动推算为 max_date + 365 天。",
)
@click.option(
    "--batch-size",
    default=1000,
    show_default=True,
    type=click.IntRange(min=1),
    help="Number of rows per INSERT batch.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Print row/batch counts without touching the database.",
)
@click.option(
    '--env',
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
@click.option(
    "-c", "--cron",
    is_flag=True,
    help="定时模式：自动查询 dim_date 最大日期，补充未来一年。",
)
@click.option(
    "--forward-days",
    default=365,
    show_default=True,
    type=click.IntRange(min=1),
    help="定时模式下从最大日期向前补充的天数（默认 365）。",
)
def main(start, end, batch_size, dry_run, env, cron, forward_days):
    """Populate processed_data.dim_date for a date range.

    Examples:
      # 手动模式
      uv run python scripts/populate_date_dimension.py --start 2020-01-01 --end 2026-12-31
      # 定时模式（自动补充未来一年）
      uv run python scripts/populate_date_dimension.py -c
      # 定时模式（补充未来 90 天）
      uv run python scripts/populate_date_dimension.py -c --forward-days 90
    """
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    config_path = os.getenv("DB_CONFIG_FILE")

    # ── 确定日期范围 ──
    if cron:
        logger.info("Running in cron mode")
        if start or end:
            raise click.UsageError("定时模式不需要指定 --start / --end")
        db_manager = get_db_manager(
            config_path=config_path, environment=environment)
        with db_manager.read_session() as session:
            max_date = get_latest_date_dimension_date(session)
        if max_date is None:
            raise click.ClickException(
                "dim_date 表为空，请先手动填充初始日期范围")
        start_date = max_date + timedelta(days=1)
        end_date = start_date + timedelta(days=forward_days - 1)
        logger.info("Cron mode: max_date=%s → start=%s end=%s (%d days)",
                    max_date, start_date, end_date, forward_days)
    else:
        logger.info("Running in manual mode")
        if start is None or end is None:
            raise click.UsageError("手动模式需指定 --start 和 --end")
        start_date = start.date()
        end_date = end.date()

    if start_date > end_date:
        raise click.UsageError("--start must be earlier than or equal to --end.")

    total_days = (end_date - start_date).days + 1

    # ── Dry-run ──
    if dry_run:
        total_rows = 0
        batch_count = 0
        for chunk in get_date_dimension_chunks(start_date, end_date, chunk_size=batch_size):
            total_rows += len(chunk)
            batch_count += 1
        logger.info(
            "[dry-run] %s → %s: %d days, %d rows, %d batch(es) (batch_size=%d)",
            start_date, end_date, total_days, total_rows, batch_count, batch_size,
        )
        click.echo(
            f"[dry-run] {start_date} → {end_date}: "
            f"{total_days} days, {total_rows} rows, "
            f"{batch_count} batch(es) (batch_size={batch_size}). "
            f"No DB changes made."
        )
        return

    # ── Real run ──
    logger.info(
        "Populating dim_date: %s → %s (%d days, batch_size=%d, env=%s)",
        start_date, end_date, total_days, batch_size, environment,
    )
    click.echo(
        f"Populating dim_date: {start_date} → {end_date} "
        f"({total_days} days, batch_size={batch_size}, env={environment})"
    )

    try:
        if cron:
            # 已在上面创建
            pass
        else:
            db_manager = get_db_manager(
                config_path=config_path, environment=environment)
    except Exception as e:
        logger.error("Failed to initialise DB manager: %s", e)
        raise click.ClickException(f"Failed to initialise DB manager: {e}") from e

    try:
        with db_manager.write_session() as session:
            inserted = populate_date_dimension(
                session=session,
                start_date=start_date,
                end_date=end_date,
                batch_size=batch_size,
            )
    except NotImplementedError as e:
        logger.error("populate_date_dimension not implemented: %s", e)
        raise click.ClickException(str(e)) from e
    except Exception as e:
        logger.error("populate_date_dimension failed: %s", e)
        raise click.ClickException(f"populate_date_dimension failed: {e}") from e

    skipped = total_days - inserted
    logger.info("dim_date done: %d inserted, %d skipped", inserted, skipped)
    click.echo(
        f"Done. {click.style(str(inserted), fg='green')} row(s) inserted, "
        f"{click.style(str(skipped), fg='yellow')} skipped (already existed)."
    )


if __name__ == "__main__":
    main()
