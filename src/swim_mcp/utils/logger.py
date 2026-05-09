"""Logging utilities — file-persisted logging with auto rotation"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


# ── Error-safe helpers ────────────────────────────────────────────────────────

import threading
from datetime import date

_error_id_lock = threading.Lock()
_error_id_date: date | None = None
_error_id_counter = 0


def generate_error_id(trace_id: str | None = None) -> str:
    """生成时序错误ID，用于安全错误上报。

    格式：ERR-YYYYMMDD-NNNN
    例如：ERR-20260508-0001

    未来对接 OpenTelemetry 时，传入 trace_id 参数即可无缝衔接::

        generate_error_id(trace_id="0af7651916cd43dd8448eb211c80319c")
        → "ERR-8448eb211c80319c"

    Args:
        trace_id: OpenTelemetry trace ID（32 位 hex，可选）。

    Returns:
        错误 ID 字符串。
    """
    if trace_id:
        return f"ERR-{trace_id[-12:]}"

    global _error_id_date, _error_id_counter
    today = date.today()
    with _error_id_lock:
        if _error_id_date != today:
            _error_id_date = today
            _error_id_counter = 0
        _error_id_counter += 1
        return f"ERR-{today.strftime('%Y%m%d')}-{_error_id_counter:04d}"


def safe_error(
    logger: logging.Logger,
    context: str,
    message_to_user: str = "系统错误",
) -> tuple[str, str]:
    """安全处理异常 — 在 ``except`` 块中调用。

    完整做法：
    1. 生成 ``[ERR-YYYYMMDD-NNNN]`` 错误 ID。
    2. 用 ``logger.exception`` 将完整 traceback 写入日志，带上错误 ID。
    3. 返回脱敏消息给调用方（不含敏感信息，仅含错误 ID 供排查）。

    Args:
        logger: 日志记录器。
        context: 错误上下文描述，如 ``"add_swim_medley_style failed"``。
        message_to_user: 返回给用户的消息前缀，默认 ``"系统错误"``。

    Returns:
        (脱敏后的用户消息（含错误 ID），如 ``"系统错误 [ERR-20260508-0001]"``, 错误 ID)
    """
    eid = generate_error_id()
    logger.exception("[%s] %s", eid, context)
    return (f"{message_to_user} [{eid}]", eid)


# ── Runtime helpers ──────────────────────────────────────────────────────────

def _resolve_log_path(log_file: str) -> Path:
    """Resolve a possibly-relative log path against the project root.

    If the path is absolute it is returned as-is.
    Relative paths are resolved from the project root.
    The project root is the parent of the ``src/`` directory.
    """
    p = Path(log_file)
    if p.is_absolute():
        return p
    # Physical location:  .../src/swim_mcp/utils/logger.py
    here = Path(__file__).resolve().parent          # swim_mcp/utils
    swim_mcp_pkg = here.parent                       # swim_mcp
    src_dir = swim_mcp_pkg.parent                    # src
    project_root = src_dir.parent                    # <project-root>
    return project_root / p


def _get_log_file_from_env() -> Optional[str]:
    """Return the ``LOG_FILE`` env value if set and non-empty, else ``None``."""
    val = os.getenv("LOG_FILE")
    return val.strip() if val else None


# ── Public API ───────────────────────────────────────────────────────────────

def setup_logger(
    name: str,
    level: Optional[str] = None,
    log_file: Optional[str] = None,
    format_string: Optional[str] = None,
    use_stderr: bool = False,
) -> logging.Logger:
    """Set up a logger with console output **and** file output.

    File output is enabled automatically when the ``LOG_FILE`` environment
    variable is set (see ``.env``).  Log files are rotated at 10 MB with up
    to 5 backups kept.  ERROR-level messages are additionally written to a
    separate ``error.log`` in the same directory.

    If the logger already has handlers configured this is a no-op.

    Args:
        name: Logger name.
        level: Logging level (overrides ``LOG_LEVEL`` env var).
        log_file: Log file path (overrides ``LOG_FILE`` env var).
        format_string: ``logging.Formatter`` format string.
        use_stderr: If ``True``, console output goes to stderr instead of
                    stdout.  **Must be True for MCP handler modules** so
                    log output does not interfere with JSON-RPC over stdout.

    Returns:
        Configured :class:`logging.Logger`.
    """
    logger = logging.getLogger(name)

    # Prevent duplicate handlers from repeated calls
    if logger.handlers:
        return logger

    # ── Resolve configuration ────────────────────────────────────────────
    if level is None:
        level = os.getenv("LOG_LEVEL", "INFO")
    if log_file is None:
        log_file = _get_log_file_from_env()

    if format_string is None:
        format_string = (
            "%(asctime)s - %(name)s - %(levelname)s - "
            "%(filename)s:%(lineno)d - %(message)s"
        )

    formatter = logging.Formatter(format_string)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # ── Console handler (stdout for scripts, stderr for MCP handlers) ────
    stream = sys.stderr if use_stderr else sys.stdout
    console_handler = logging.StreamHandler(stream)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # ── File handler (persistent storage for monitoring) ─────────────────
    if log_file:
        log_path = _resolve_log_path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        # Main log file — 10 MB per file, keep 5 backups
        main_handler = RotatingFileHandler(
            str(log_path), maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8",
        )
        main_handler.setFormatter(formatter)
        logger.addHandler(main_handler)

        # Separate error log file — ERROR+ only, 10 MB, keep 3 backups
        error_log_path = log_path.parent / "error.log"
        error_handler = RotatingFileHandler(
            str(error_log_path), maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8",
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(formatter)
        logger.addHandler(error_handler)

    return logger


# ── Log query helpers (used by the query_app_logs MCP tool) ──────────────────

_LOG_PATHS_CACHE: dict[str, str] = {}


def _resolve_log_path_str() -> Optional[str]:
    """Return the absolute log file path, or ``None`` if not configured."""
    log_file = _get_log_file_from_env()
    if not log_file:
        return None
    return str(_resolve_log_path(log_file))


def read_latest_logs(
    level: str = "INFO",
    limit: int = 50,
    tail_lines: int = 500,
) -> list[str]:
    """Read the latest log entries matching *level* from the persisted log file.

    Args:
        level: Minimum log level to include (DEBUG/INFO/WARNING/ERROR/CRITICAL).
        limit: Maximum number of matching lines to return.
        tail_lines: How many recent lines to scan (read from end of file).

    Returns:
        List of matching log lines (newest first).
    """
    log_path = _resolve_log_path_str()
    if not log_path:
        return ["[App Logging Not Configured] Set LOG_FILE in .env"]

    path = Path(log_path)
    if not path.exists():
        return ["[No log file yet]"]

    # Map level name to numeric value
    level_num = getattr(logging, level.upper(), logging.INFO)

    # Read from end of file efficiently
    try:
        with open(path, encoding="utf-8") as f:
            # Read last `tail_lines` lines
            lines = f.readlines()
    except OSError as e:
        return [f"[Error reading log: {e}]"]

    tail = lines[-tail_lines:] if len(lines) > tail_lines else lines
    # Reverse so newest first
    matched = []
    for line in reversed(tail):
        # Quick level check via text search in the formatted line
        log_level_str = f" - {level.upper()} - "
        line_upper = line.upper()
        # This is a heuristic; exact match on the formatted pattern
        if _line_meets_level(line_upper, level_num):
            matched.append(line.rstrip("\n"))
        if len(matched) >= limit:
            break

    return matched


_LEVEL_ORDER = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def _line_meets_level(line_upper: str, min_level_num: int) -> bool:
    """Check if a log line's level meets the minimum threshold.

    This parses the formatted log line::
        ``... - LEVELNAME - ...``
    """
    for lvl_name in _LEVEL_ORDER:
        if f" - {lvl_name} - " in line_upper:
            return getattr(logging, lvl_name) >= min_level_num
    return False  # unparseable line, skip


def log_response(logger: logging.Logger, success: bool, message: str):
    """
    Log a response from a MCP handler.
    This is a convenience function for MCP handlers to log their responses.

    Args:
        logger: Logger instance to use.
        success: If ``False``, log the response as an warning.
        message: Response message.
    """
    _level = [logging.WARNING, logging.INFO]
    logger.log(_level[success], message)
