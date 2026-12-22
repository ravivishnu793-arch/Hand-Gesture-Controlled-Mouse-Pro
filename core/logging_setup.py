"""Console + rotating-file logging, and hooks so crashes are written to the log."""
from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from config import default_config_path

_MARK = "_gesture_mouse_handler"
FORMAT = "%(asctime)s %(levelname)-7s %(threadName)s %(name)s: %(message)s"


def default_log_dir() -> Path:
    return default_config_path().parent / "logs"


def setup_logging(verbose: bool = False, directory: Optional[Path] = None) -> Optional[Path]:
    """Configure the root logger. Returns the log file path, or None if only the console is used."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _MARK, False):
            root.removeHandler(handler)
            handler.close()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    formatter = logging.Formatter(FORMAT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    setattr(console, _MARK, True)
    root.addHandler(console)

    path: Optional[Path] = None
    try:
        directory = Path(directory) if directory else default_log_dir()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "app.log"
        file_handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(formatter)
        setattr(file_handler, _MARK, True)
        root.addHandler(file_handler)
    except OSError as exc:
        root.warning("Could not create a log file (%s); logging to the console only.", exc)
        path = None
    return path


def install_excepthooks() -> None:
    """Send uncaught exceptions (main thread and background threads) to the log."""
    log = logging.getLogger("crash")

    def main_hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        log.critical("Uncaught exception in thread %s", getattr(args.thread, "name", "?"),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = main_hook
    threading.excepthook = thread_hook
