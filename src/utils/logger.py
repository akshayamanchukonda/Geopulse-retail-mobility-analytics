"""
GeoPulse Logging Utility
Provides standardized structured logging across data generators, loaders, and validators.
"""

import logging
import os
import sys
from typing import Optional


def get_logger(name: str = "geopulse", level: Optional[str] = None) -> logging.Logger:
    """
    Configure and return a structured console and file logger.

    Args:
        name: Logger name (module name or component name)
        level: Logging level override (e.g., 'DEBUG', 'INFO', 'WARNING', 'ERROR')

    Returns:
        logging.Logger instance
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        log_level_str = level or os.getenv("LOG_LEVEL", "INFO").upper()
        log_level = getattr(logging, log_level_str, logging.INFO)
        logger.setLevel(log_level)

        # Formatter with timestamp, level, module, and message
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s:%(lineno)d | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        logger.propagate = False

    return logger
