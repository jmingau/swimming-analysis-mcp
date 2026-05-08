"""
handlers/monitor/tools.py

MCP tools for application-wide monitoring and log inspection.

This service is **independent** of any domain-specific MCP service
(e.g. swim_coach).  It reads the shared log files (configured via
LOG_FILE in .env) and reports on system health.
"""

from fastmcp.tools import tool
from fastmcp import Context
from swim_mcp.utils.logger import read_latest_logs, _resolve_log_path_str, generate_error_id, setup_logger
from pathlib import Path

logger = setup_logger(__name__, use_stderr=True)


@tool
async def query_app_logs(
    ctx: Context,
    level: str = "INFO",
    limit: int = 50,
    tail_lines: int = 500,
) -> dict:
    """查询应用程序运行日志，用于监控所有 MCP 服务和脚本的运行情况。

    适用场景：
    - 查看 MCP 工具调用的执行记录
    - 检查最近发生的错误（将 level 设为 ERROR）
    - 监控脚本的运行状态

    Args:
        level: 最小日志级别，可选 DEBUG/INFO/WARNING/ERROR/CRITICAL，默认 INFO
        limit: 返回的最大日志行数，默认 50
        tail_lines: 从文件末尾扫描的行数，默认 500

    Return:
        - logs: 日志行列表（按时间倒序，最新的在前）
        - log_file: 日志文件绝对路径
        - note: 使用提示
    """
    try:
        logs = read_latest_logs(level=level, limit=limit, tail_lines=tail_lines)
        log_path = _resolve_log_path_str() or "(未配置 LOG_FILE)"

        return {
            "success": True,
            "logs": logs,
            "log_file": log_path,
            "query": {"level": level, "limit": limit, "tail_lines": tail_lines},
            "note": "日志文件路径由 .env 中的 LOG_FILE 配置。如需实时监控，可使用: tail -f <log_file>",
        }
    except Exception as e:
        eid = generate_error_id()
        logger.exception("[%s] query_app_logs failed: %s", eid, e)
        return {"success": False, "error": f"查询日志失败 [{eid}]"}


@tool
async def check_app_health(
    ctx: Context,
) -> dict:
    """检查应用日志系统的运行状态。

    适用场景：
    - 确认日志文件是否正常写入
    - 检查服务器进程是否在运行
    - 快速查看近期错误统计

    Return:
        日志系统各检查项的健康状态
    """
    try:
        log_path = _resolve_log_path_str()
        result = {}

        # ── 日志文件检查 ──────────────────────────────────────────────────
        if log_path:
            p = Path(log_path)
            exists = p.exists()
            is_recent = False
            size_bytes = 0
            recent_errors = 0
            recent_warnings = 0

            if exists:
                stat = p.stat()
                size_bytes = stat.st_size
                # 检查文件是否在最近 5 分钟内被修改过
                import time
                is_recent = (time.time() - stat.st_mtime) < 300

                # 快速扫描最近行统计错误/警告数
                with open(p, encoding="utf-8") as f:
                    lines = f.readlines()
                recent = lines[-100:]
                for line in recent:
                    if " - ERROR - " in line:
                        recent_errors += 1
                    elif " - WARNING - " in line:
                        recent_warnings += 1

            result["logging"] = {
                "status": "ok" if exists else "no_log_file_yet",
                "log_file": log_path,
                "size_bytes": size_bytes,
                "file_recently_updated": is_recent,
                "recent_errors_count": recent_errors,
                "recent_warnings_count": recent_warnings,
            }
        else:
            result["logging"] = {
                "status": "not_configured",
                "note": "LOG_FILE 未在 .env 中配置，日志仅输出到控制台",
            }

        # ── 错误日志文件 ──────────────────────────────────────────────────
        if log_path:
            error_path = Path(log_path).parent / "error.log"
            result["error_log_file"] = {
                "exists": error_path.exists(),
                "size_bytes": error_path.stat().st_size if error_path.exists() else 0,
            }

        return {"success": True, **result}

    except Exception as e:
        eid = generate_error_id()
        logger.exception("[%s] check_app_health failed: %s", eid, e)
        return {"success": False, "error": f"健康检查失败 [{eid}]"}
