"""Open and close a fixed allow-list of Windows applications.

Security model: the only programs this module can start or stop are the entries of ``APPS``
below, addressed by a short key (``notepad``, ``calculator``, ``paint``, ``explorer``).
Nothing the user says or types is ever placed into a command line, ``shell=True`` is never
used, and every command is a constant list defined in this file.

Closing is polite where data could be lost (Notepad and Paint get a normal close request, so
they can still ask "save changes?"). File Explorer is never killed by process name - that
would take down the Windows desktop - only its folder windows are asked to close.
"""
from __future__ import annotations

import logging
import platform
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from config import Settings

log = logging.getLogger(__name__)

EXPLORER_CLOSE_SCRIPT = "(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.Quit() }"


@dataclass(frozen=True)
class AppSpec:
    key: str
    display: str
    launch: tuple                     # constant argv
    processes: tuple = ()             # process image names to close
    force_close: bool = False         # taskkill /F (only for apps with no unsaved data)
    close_via_explorer_windows: bool = False


APPS: dict = {
    "notepad": AppSpec("notepad", "Notepad", ("notepad.exe",), ("notepad.exe",)),
    "calculator": AppSpec("calculator", "Calculator", ("calc.exe",),
                          ("CalculatorApp.exe", "Calculator.exe", "win32calc.exe"), force_close=True),
    "paint": AppSpec("paint", "Paint", ("mspaint.exe",), ("mspaint.exe", "PaintStudio.View.exe")),
    "explorer": AppSpec("explorer", "File Explorer", ("explorer.exe",), close_via_explorer_windows=True),
}


@dataclass
class AppResult:
    ok: bool
    message: str


class AppController:
    def __init__(self, settings: Optional[Settings] = None, *,
                 popen: Callable = subprocess.Popen, run: Callable = subprocess.run,
                 system: Callable[[], str] = platform.system, dry_run: Optional[bool] = None):
        self._popen = popen
        self._run = run
        self._system = system
        self.dry_run = bool(settings.test_mode) if dry_run is None and settings else bool(dry_run)
        self.log: list = []            # what happened in dry-run mode: ("open"|"close", key)

    @property
    def supported(self) -> list:
        return list(APPS)

    def open(self, key: str) -> AppResult:
        spec = APPS.get(key)
        if spec is None:
            return AppResult(False, f"'{key}' is not an allowed application.")
        if self.dry_run:
            self.log.append(("open", key))
            return AppResult(True, f"[test mode] would open {spec.display}")
        if self._system() != "Windows":
            return AppResult(False, "Application control is only available on Windows.")
        try:
            self._popen(list(spec.launch), shell=False)
        except FileNotFoundError:
            return AppResult(False, f"Could not find {spec.display} on this PC.")
        except OSError as exc:
            return AppResult(False, f"Could not open {spec.display}: {exc}")
        return AppResult(True, f"Opened {spec.display}")

    def close(self, key: str) -> AppResult:
        spec = APPS.get(key)
        if spec is None:
            return AppResult(False, f"'{key}' is not an allowed application.")
        if self.dry_run:
            self.log.append(("close", key))
            return AppResult(True, f"[test mode] would close {spec.display}")
        if self._system() != "Windows":
            return AppResult(False, "Application control is only available on Windows.")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            if spec.close_via_explorer_windows:
                done = self._run(["powershell", "-NoProfile", "-NonInteractive", "-Command", EXPLORER_CLOSE_SCRIPT],
                                 capture_output=True, timeout=10, shell=False, creationflags=flags)
                if done.returncode != 0:
                    return AppResult(False, f"Could not close {spec.display} windows.")
                return AppResult(True, f"Asked {spec.display} windows to close")
            closed_any = False
            for image in spec.processes:
                argv = ["taskkill", "/IM", image] + (["/F"] if spec.force_close else [])
                done = self._run(argv, capture_output=True, timeout=10, shell=False, creationflags=flags)
                closed_any = closed_any or done.returncode == 0
        except FileNotFoundError:
            return AppResult(False, "Required Windows tool (taskkill/powershell) was not found.")
        except (OSError, subprocess.SubprocessError) as exc:
            return AppResult(False, f"Could not close {spec.display}: {exc}")
        if closed_any:
            return AppResult(True, f"Closed {spec.display}")
        return AppResult(False, f"{spec.display} is not running.")
