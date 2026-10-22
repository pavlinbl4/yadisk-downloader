"""
Модуль для настройки логирования с использованием loguru
"""

import sys
from loguru import logger
from src.config import LoggingConfig


def setup_logger(config: LoggingConfig) -> logger:
    logger.remove()

    logger.add(
        sys.stderr,
        level=config.level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        colorize=True
    )

    logger.add(
        config.log_file,
        level=config.level,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        rotation=config.rotation,
        retention=config.retention,
        compression="zip",
        encoding="utf-8"
    )

    logger.info(f"Логгер настроен. Уровень: {config.level}")
    return logger