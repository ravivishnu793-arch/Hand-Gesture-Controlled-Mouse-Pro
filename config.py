"""Central, validated, persistent settings for Hand Gesture Controlled Mouse Pro."""
from __future__ import annotations

import json
import logging
import math
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "Hand Gesture Controlled Mouse Pro"
APP_VERSION = "1.0.0"
APP_DIR_NAME = "HandGestureMousePro"

log = logging.getLogger(__name__)


def default_config_path() -> Path:
    """%APPDATA%\\HandGestureMousePro\\settings.json on Windows, ~/.config/... elsewhere."""
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_DIR_NAME / "settings.json"


@dataclass
class Settings:
    # Camera
    camera_index: int = 0
    frame_width: int = 640
    frame_height: int = 480
    # Hand tracking
    min_detection_confidence: float = 0.7
    min_tracking_confidence: float = 0.6
    # Cursor
    sensitivity: float = 1.0          # 0.3 - 3.0
    smoothing: float = 0.5            # 0.0 (raw) - 0.95 (very smooth)
    # Active region of the camera frame mapped to the full screen (0-1 fractions)
    region_left: float = 0.15
    region_top: float = 0.15
    region_right: float = 0.85
    region_bottom: float = 0.75
    # Clicks and scrolling
    click_cooldown_ms: int = 350      # 100 - 2000
    scroll_speed: int = 5             # 1 - 20
    pinch_threshold: float = 0.35     # pinch distance / hand size
    double_click_gesture: str = "ring_pinch"   # "ring_pinch" or "pinky_pinch"
    fist_hold_ms: int = 600           # how long a fist is held to toggle control
    # Gesture toggles
    gesture_enabled: dict = field(default_factory=lambda: {
        "move": True, "left_click": True, "right_click": True,
        "double_click": True, "scroll": True, "pause": True, "toggle": True,
    })
    # Voice
    voice_enabled: bool = False       # opt-in: speech audio is sent to Google
    microphone_index: int | None = None
    voice_language: str = "en-US"       # e.g. "en-IN" for Indian English
    # Safety / testing
    failsafe: bool = True             # PyAutoGUI failsafe; validate() forces this to True
    test_mode: bool = False           # when True, never move or click the real mouse

    _RANGES = {
        "camera_index": (0, 10), "frame_width": (320, 1920), "frame_height": (240, 1080),
        "min_detection_confidence": (0.1, 1.0), "min_tracking_confidence": (0.1, 1.0),
        "sensitivity": (0.3, 3.0), "smoothing": (0.0, 0.95),
        "click_cooldown_ms": (100, 2000), "scroll_speed": (1, 20),
        "pinch_threshold": (0.1, 0.8), "fist_hold_ms": (200, 3000),
    }
    DOUBLE_CLICK_CHOICES = ("ring_pinch", "pinky_pinch")

    def validate(self) -> "Settings":
        """Clamp numeric values into safe ranges and repair the active region."""
        for name, (lo, hi) in self._RANGES.items():
            value = getattr(self, name)
            if not _is_number(value):
                value = _default_of(name)
            if isinstance(_default_of(name), int):
                value = int(round(value))
            setattr(self, name, max(lo, min(hi, value)))
        for name in ("region_left", "region_top", "region_right", "region_bottom"):
            value = getattr(self, name)
            if not _is_number(value):
                value = _default_of(name)
            setattr(self, name, max(0.0, min(1.0, float(value))))
        if self.region_right - self.region_left < 0.2 or self.region_bottom - self.region_top < 0.2:
            for name in ("region_left", "region_top", "region_right", "region_bottom"):
                setattr(self, name, _default_of(name))
        known = _default_of("gesture_enabled")
        current = self.gesture_enabled if isinstance(self.gesture_enabled, dict) else {}
        self.gesture_enabled = {k: bool(current.get(k, v)) for k, v in known.items()}
        if self.double_click_gesture not in self.DOUBLE_CLICK_CHOICES:
            self.double_click_gesture = _default_of("double_click_gesture")
        if not (isinstance(self.voice_language, str) and re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,4})?", self.voice_language)):
            self.voice_language = _default_of("voice_language")
        self.failsafe = True              # PyAutoGUI failsafe is always on (project safety rule)
        self.test_mode = bool(self.test_mode)
        self.voice_enabled = bool(self.voice_enabled)
        if not (self.microphone_index is None or (isinstance(self.microphone_index, int)
                                                  and not isinstance(self.microphone_index, bool)
                                                  and self.microphone_index >= 0)):
            self.microphone_index = None
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        names = {f.name for f in fields(cls)}
        clean = {k: v for k, v in (data or {}).items() if k in names}
        return cls(**clean).validate()


def _is_number(value) -> bool:
    """A real, finite number (bool, NaN and infinity are rejected)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


_FACTORY_DEFAULTS: "Settings | None" = None


def _default_of(name: str):
    """Return the factory default for a setting (used to repair bad values)."""
    global _FACTORY_DEFAULTS
    if _FACTORY_DEFAULTS is None:
        _FACTORY_DEFAULTS = Settings()
    value = getattr(_FACTORY_DEFAULTS, name)
    return dict(value) if isinstance(value, dict) else value


def load_settings(path: Path | None = None) -> Settings:
    """Load settings; fall back to defaults if the file is missing or corrupt."""
    path = path or default_config_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return Settings.from_dict(json.load(fh))
    except FileNotFoundError:
        return Settings().validate()
    except (json.JSONDecodeError, OSError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        log.warning("Could not read settings from %s (%s); using defaults.", path, exc)
        return Settings().validate()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Atomically write settings as JSON and return the path used."""
    path = path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(settings.validate().to_dict(), fh, indent=2)
    os.replace(tmp, path)
    return path
