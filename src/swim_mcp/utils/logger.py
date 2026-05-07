"""Logging utilities"""
import logging
import sys
from pathlib import Path
from typing import Optional


def setup_logger(
    name: str,
    level: str = "INFO",
    log_file: Optional[str] = None,
    format_string: Optional[str] = None,
    use_stderr: bool = False,
) -> logging.Logger:
    """
    Set up a logger with console and optional file handlers.
    If the logger already has handlers configured, returns it as-is
    to avoid duplicate log output.

    Args:
        name: Logger name
        level: Logging level
        log_file: Optional log file path
        format_string: Custom format string
        use_stderr: If True, log to stderr instead of stdout.
                     Must be True for MCP handler modules so log output
                     does not interfere with the JSON-RPC protocol.

    Returns:
        Configured logger
    """
    logger = logging.getLogger(name)

    # Prevent duplicate handlers from repeated calls
    if logger.handlers:
        return logger

    if format_string is None:
        format_string = (
            "%(asctime)s - %(name)s - %(levelname)s - "
            "%(filename)s:%(lineno)d - %(message)s"
        )

    formatter = logging.Formatter(format_string)

    logger.setLevel(getattr(logging, level.upper()))

    # Console handler (stdout for CLI scripts, stderr for MCP handlers)
    stream = sys.stderr if use_stderr else sys.stdout
    console_handler = logging.StreamHandler(stream)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger