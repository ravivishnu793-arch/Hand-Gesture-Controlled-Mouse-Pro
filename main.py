"""Entry point for Hand Gesture Controlled Mouse Pro.

    python main.py                 open the dashboard
    python main.py --test-mode     open the dashboard with the real mouse and apps untouched
    python main.py --camera-index 1   use the second webcam
    python main.py --check         run the environment check (add --camera to test the webcam)
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

from config import APP_NAME, APP_VERSION, default_config_path, load_settings
from core.logging_setup import install_excepthooks, setup_logging
from core.single_instance import SingleInstance

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="main.py", description=APP_NAME)
    parser.add_argument("--check", action="store_true", help="run the environment check and exit")
    parser.add_argument("--camera", action="store_true", help="with --check, also test the webcam")
    parser.add_argument("--test-mode", action="store_true",
                        help="never move or click the real mouse or open apps (this run only)")
    parser.add_argument("--camera-index", type=int, default=None, metavar="N",
                        help="use webcam number N (0 is the default camera)")
    parser.add_argument("--verbose", action="store_true", help="more detailed logging")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    args = parser.parse_args(argv)
    log_path = setup_logging(args.verbose)
    install_excepthooks()

    if args.check:
        cmd = [sys.executable, str(ROOT / "scripts" / "check_environment.py")]
        if args.camera:
            cmd.append("--camera")
        return subprocess.call(cmd)

    settings = load_settings()
    if args.test_mode:
        settings.test_mode = True
    if args.camera_index is not None:
        settings.camera_index = args.camera_index
        settings.validate()
    log = logging.getLogger("main")
    log.info("%s starting. Settings: %s  Log: %s", APP_NAME, default_config_path(), log_path)
    try:
        from dashboard.main_window import run_dashboard
    except ImportError as exc:
        print(f"The dashboard needs CustomTkinter and Pillow ({exc}).\n"
              "Run: pip install -r requirements.txt\n"
              "You can still check your setup with: python main.py --check")
        return 1
    instance = SingleInstance()
    if not instance.acquire():
        print(f"{APP_NAME} is already running. Only one copy can use the webcam at a time.")
        return 2
    try:
        return run_dashboard(settings)
    finally:
        instance.release()


if __name__ == "__main__":
    sys.exit(main())
