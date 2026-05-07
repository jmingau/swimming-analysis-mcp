#!/usr/bin/env python
"""Populate the processed_data.dim_date dimension table for a given date range."""
import os
import click
from dotenv import load_dotenv
from swim_mcp.db import get_db_manager
from swim_mcp.db.utils import get_date_dimension_chunks, populate_date_dimension
from swim_mcp.utils.logger import setup_logger
from enums import Environment

load_dotenv()
logger = setup_logger(__name__)

@click.command()
@click.option(
    "--start",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Start date, inclusive (YYYY-MM-DD).",
)
@click.option(
    "--end",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="End date, inclusive (YYYY-MM-DD).",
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
def main(start, end, batch_size, dry_run, env):
    """Populate processed_data.dim_date for a date range.

    Existing dates are silently skipped (upsert / ON CONFLICT DO NOTHING).

    Examples:
      uv run python scripts/populate_date_dimension.py --start 2020-01-01 --end 2026-12-31
      uv run python scripts/populate_date_dimension.py --start 2024-01-01 --end 2024-12-31 --batch-size 500
      uv run python scripts/populate_date_dimension.py --start 2024-01-01 --end 2024-12-31 --dry-run
    """ 
    start_date = start.date()
    end_date   = end.date()

    if start_date > end_date:
        raise click.UsageError("--start must be earlier than or equal to --end.")

    total_days = (end_date - start_date).days + 1

    # ── Dry-run: no DB connection needed ────────────────────────────────────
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

    # ── Real run ─────────────────────────────────────────────────────────────
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    config_path = os.getenv("DB_CONFIG_FILE")

    logger.info(
        "Populating dim_date: %s → %s (%d days, batch_size=%d, env=%s)",
        start_date, end_date, total_days, batch_size, environment,
    )
    click.echo(
        f"Populating dim_date: {start_date} → {end_date} "
        f"({total_days} days, batch_size={batch_size}, env={environment})"
    )

    try:
        db_manager = get_db_manager(
            config_path=config_path,
            environment=environment,
        )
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
    logger.info(
        "dim_date done: %d inserted, %d skipped",
        inserted, skipped,
    )
    click.echo(
        f"Done. {click.style(str(inserted), fg='green')} row(s) inserted, "
        f"{click.style(str(skipped), fg='yellow')} skipped (already existed)."
    )


if __name__ == "__main__":
    main()