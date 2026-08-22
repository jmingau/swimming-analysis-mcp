#!/usr/bin/env python3
"""Sync remote cloud files into the raw file layer.

This script supports two modes:
- once: fetch and process files once, then exit
- interval: keep polling the cloud driver and process new files until interrupted

The implementation keeps script responsibilities minimal and delegates cloud
provider logic to driver classes and upload handling to the existing raw file
upload service.
"""

import os
import time
from pathlib import Path

import click
from dotenv import load_dotenv

from swim_mcp.services.api.raw_file_service import RawFileUploadService
from swim_mcp.services.cloud.cloud_sync_service import (
    CloudSyncService,
    CloudSyncResult,
    load_cloud_driver_from_config,
)
from swim_mcp.db.engine import get_db_manager
from swim_mcp.utils.config import get_config
from swim_mcp.utils.logger import setup_logger

load_dotenv()
logger = None


def load_sync_config(config_path: str, environment: str) -> dict:
    config = get_config(config_path)
    if not isinstance(config, dict):
        raise click.BadParameter(f"Cloud sync config file is invalid: {config_path}")

    if environment not in config:
        raise click.BadParameter(
            f"Environment '{environment}' not found in {config_path}."
        )

    env_config = config[environment] or {}
    if not isinstance(env_config, dict):
        raise click.BadParameter(
            f"Environment '{environment}' section must be a mapping."
        )

    return env_config


@click.command()
@click.option(
    "--config",
    "config_path",
    default=os.getenv("CLOUD_SYNC_CONFIG", "conf/cloud_sync.yaml"),
    help="Cloud sync configuration file.",
)
@click.option(
    "--env",
    "environment",
    default=os.getenv("CLOUD_SYNC_ENV", "development"),
    help="Configuration environment section.",
)
@click.option(
    "--db-config",
    "db_config_path",
    default=os.getenv("DB_CONFIG_FILE", "conf/db.yaml"),
    help="Database configuration file.",
)
@click.option(
    "--db-env",
    "db_environment",
    default=os.getenv("DB_ENVIRONMENT", "development"),
    help="Database environment section.",
)
@click.option(
    "--interval",
    type=int,
    default=int(os.getenv("CLOUD_SYNC_INTERVAL", "0")),
    help="If set, run continuously and sleep this many seconds between polls.",
)
@click.option(
    "--once",
    is_flag=True,
    default=False,
    help="Run one synchronization pass and exit.",
)
@click.option(
    "--log-file",
    default=os.getenv("LOG_FILE"),
    help="Optional log file path for script output.",
)
@click.option(
    "--file-owner",
    default=os.getenv("CLOUD_SYNC_FILE_OWNER"),
    help="Override the default owner used for uploaded files.",
)
def main(
    config_path: str,
    environment: str,
    db_config_path: str,
    db_environment: str,
    interval: int,
    once: bool,
    log_file: str | None,
    file_owner: str | None,
) -> None:
    """Synchronize remote cloud files into the raw file layer."""
    if log_file:
        os.environ["LOG_FILE"] = log_file

    global logger
    logger = setup_logger(__name__)

    logger.info("Starting cloud sync script")
    logger.info("Using cloud config=%s env=%s", config_path, environment)
    logger.info("Using db config=%s env=%s", db_config_path, db_environment)

    config = load_sync_config(config_path, environment)
    cloud_config = config.get("cloud") or config
    active_driver = cloud_config.get("active_driver")
    if not active_driver:
        raise click.BadParameter("cloud sync config must specify 'active_driver'.")

    driver_config = (cloud_config.get("drivers") or {}).get(active_driver)
    if driver_config is None:
        raise click.BadParameter(
            f"Cloud driver '{active_driver}' not found in config."
        )

    raw_file_layer_dir = os.getenv(
        "RAW_FILE_LAYER_DIR",
        cloud_config.get("raw_file_layer_dir", str(Path.cwd() / "data" / "raw_files")),
    )
    driver = load_cloud_driver_from_config(driver_config, logger, raw_file_layer_dir)
    file_owner = file_owner or cloud_config.get("file_owner") or "cloud-sync"

    if interval <= 0:
        interval = int(
            cloud_config.get("sync", {}).get("interval_seconds", interval) or interval
        )

    db_manager = get_db_manager(
        config_path=db_config_path,
        environment=db_environment,
    )
    upload_service = RawFileUploadService(raw_file_layer_dir)
    sync_service = CloudSyncService(
        driver=driver,
        upload_service=upload_service,
        db_manager=db_manager,
        file_owner=file_owner,
        logger=logger,
    )

    if once or interval <= 0:
        logger.info("Running one-time sync pass.")
        try:
            results = sync_service.sync_once()
            _report_summary(results)
        except Exception as exc:
            logger.exception("Cloud sync failed: %s", exc)
        return

    logger.info("Entering continuous polling mode; interval=%s seconds", interval)
    try:
        while True:
            try:
                results = sync_service.sync_once()
                _report_summary(results)
            except Exception as exc:
                logger.exception("Cloud sync pass failed: %s", exc)
            logger.info("Sleeping for %s seconds before next poll.", interval)
            time.sleep(interval)
    except KeyboardInterrupt:
        logger.info("Cloud sync stopped by user.")
    except Exception as exc:
        logger.exception("Cloud sync stopped due to error: %s", exc)


def _report_summary(results: list["CloudSyncResult"]) -> None:
    success_count = sum(1 for item in results if item.status == "synced")
    duplicate_count = sum(1 for item in results if item.status == "duplicate")
    failed_count = sum(1 for item in results if item.status == "failed")
    skipped_count = sum(1 for item in results if item.status == "skipped")

    logger.info(
        "Sync summary: synced=%d duplicate=%d failed=%d skipped=%d",
        success_count,
        duplicate_count,
        failed_count,
        skipped_count,
    )


if __name__ == "__main__":
    main()
