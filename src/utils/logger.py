"""
日志模块 - 支持多级别、文件输出、彩色控制台
"""
import logging
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List
import colorlog


LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
COLOR_FORMAT = "%(log_color)s%(asctime)s | %(levelname)-8s | %(name)s | %(message)s%(reset)s"

_loggers = {}
_log_dir: Optional[Path] = None
_extra_file_handlers: List[logging.FileHandler] = []


def setup_logger(
    log_dir: Optional[str] = None,
    level: int = logging.INFO,
    console_output: bool = True,
    log_file_prefix: str = "kz_vllm",
    extra_log_file: Optional[str] = None
) -> None:
    global _log_dir, _extra_file_handlers
    
    if log_dir:
        _log_dir = Path(log_dir)
        _log_dir.mkdir(parents=True, exist_ok=True)
    
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    _extra_file_handlers.clear()
    
    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        formatter = colorlog.ColoredFormatter(
            COLOR_FORMAT,
            datefmt="%Y-%m-%d %H:%M:%S",
            log_colors={
                "DEBUG": "cyan",
                "INFO": "green",
                "WARNING": "yellow",
                "ERROR": "red",
                "CRITICAL": "red,bg_white",
            }
        )
        console_handler.setFormatter(formatter)
        root_logger.addHandler(console_handler)
    
    if _log_dir:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = _log_dir / f"{log_file_prefix}_{timestamp}.log"
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(level)
        file_formatter = logging.Formatter(LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
        file_handler.setFormatter(file_formatter)
        root_logger.addHandler(file_handler)
    
    if extra_log_file:
        extra_path = Path(extra_log_file)
        extra_path.parent.mkdir(parents=True, exist_ok=True)
        extra_handler = logging.FileHandler(extra_log_file, encoding="utf-8")
        extra_handler.setLevel(level)
        extra_formatter = logging.Formatter(LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
        extra_handler.setFormatter(extra_formatter)
        root_logger.addHandler(extra_handler)
        _extra_file_handlers.append(extra_handler)


def add_log_file(log_file: str, level: int = logging.INFO) -> None:
    extra_path = Path(log_file)
    extra_path.parent.mkdir(parents=True, exist_ok=True)
    
    extra_handler = logging.FileHandler(log_file, encoding="utf-8")
    extra_handler.setLevel(level)
    extra_formatter = logging.Formatter(LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
    extra_handler.setFormatter(extra_formatter)
    
    root_logger = logging.getLogger()
    root_logger.addHandler(extra_handler)
    _extra_file_handlers.append(extra_handler)


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if name not in _loggers:
        _loggers[name] = logger
    return logger
