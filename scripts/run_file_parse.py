"""
scripts/run_file_parse.py

Execute the File Parse Service to process pending FIT/JSON files
from raw_file_layer into raw_data staging tables.

Usage:
    # 手动模式 — 指定日期范围
    python -m scripts.run_file_parse --start 2026-05-01 --end 2026-05-31

    # 定时任务模式 — 处理所有待处理文件
    python -m scripts.run_file_parse -c

    # 开启 AI 智能体辅助纠正
    python -m scripts.run_file_parse --start 2026-05-01 --need-agent
"""

import os
import sys
from datetime import datetime

import click
from dotenv import load_dotenv

load_dotenv()

from swim_mcp.services.file_parse_service import FileParseService, FileParseServiceConfig
from swim_mcp.db import get_db_manager
from swim_mcp.utils.logger import setup_logger
from enums import Environment

logger = setup_logger(__name__)


@click.command()
@click.option(
    "--start",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="开始日期，闭区间 (YYYY-MM-DD)。手动模式时至少指定 --start 或 --end 之一。",
)
@click.option(
    "--end",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="结束日期，闭区间 (YYYY-MM-DD)。默认取当天。",
)
@click.option(
    "-c", "--cron",
    is_flag=True,
    help="定时任务模式：直接处理所有待处理文件，无需指定日期。",
)
@click.option(
    "--raw-file-layer-dir",
    default=None,
    help="raw_file_layer 根目录路径，默认使用 RAW_FILE_LAYER_DIR 环境变量。",
)
@click.option(
    "--need-agent",
    is_flag=True,
    default=False,
    help="启用 AI 智能体辅助纠正解析结果。",
)
@click.option(
    '--env', 
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
def main(start, end, cron, raw_file_layer_dir, need_agent, env):
    """解析 raw_file_layer 中待处理的游泳数据文件（FIT / JSON）。"""
    try:
        # ── 1. 确定日期范围 ──────────────────────────────────────────────
        if cron:
            logger.info("Running in cron mode — processing all pending files")
            start_date = None
            end_date = None
        else:
            logger.info("Running in manual mode")
            if start is None and end is None:
                raise click.UsageError("请指定 --start 或 --end 参数")
            if start and end and start > end:
                raise click.UsageError(f"开始日期不能大于结束日期：{start.date()} > {end.date()}")
            start_date = start.strftime("%Y-%m-%d") if start else None
            end_date = end.strftime("%Y-%m-%d") if end else datetime.now().strftime("%Y-%m-%d")

        logger.info("Date range: %s ~ %s", start_date, end_date)

        # ── 2. 初始化数据库 ──────────────────────────────────────────────
        config_path = os.getenv("DB_CONFIG_FILE")
        environment = env.value if env else os.getenv("DB_ENVIRONMENT")
        logger.info("DB: config=%s, environment=%s", config_path, environment)
        db_manager = get_db_manager(config_path=config_path, environment=environment)

        # ── 3. raw_file_layer 目录 ──────────────────────────────────────
        if not raw_file_layer_dir:
            raw_file_layer_dir = os.getenv("RAW_FILE_LAYER_DIR")
        if not raw_file_layer_dir:
            raise click.UsageError(
                "请通过 --raw-file-layer-dir 参数或 RAW_FILE_LAYER_DIR 环境变量指定 raw_file_layer 路径。"
            )
        logger.info("raw_file_layer: %s", raw_file_layer_dir)

        # ── 4. 执行解析 ──────────────────────────────────────────────────
        config = FileParseServiceConfig(
            raw_file_layer_dir=raw_file_layer_dir,
            db_manager=db_manager,
            need_parse_agent=need_agent,
        )
        service = FileParseService(config=config)

        result = service.process(start_date=start_date, end_date=end_date)
        logger.info("File Parse Service completed: %s", result)

    except click.UsageError:
        raise
    except Exception:
        logger.exception("File Parse Service failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
