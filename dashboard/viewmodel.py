"""UI-independent formatting: turns engine snapshots and voice events into display text.

Everything here is plain Python so it is unit-tested without a display.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from core.engine import EngineSnapshot

GESTURE_NAMES = {
    "none": "No gesture", "move": "Move cursor", "left_click": "Left click", "right_click": "Right click",
    "double_click": "Double click", "scroll": "Scroll", "open_palm": "Open palm (pause)",
    "fist": "Closed fist (toggle control)",
}


@dataclass(frozen=True)
class Tile:
    key: str
    title: str
    value: str
    level: str          # ok | warn | bad | info | off
    detail: str = ""


def gesture_label(value: str) -> str:
    return GESTURE_NAMES.get(value, value.replace("_", " ").capitalize())


def camera_tile(s: EngineSnapshot) -> Tile:
    table = {
        "running": ("Connected", "ok"), "starting": ("Connecting...", "warn"),
        "reconnecting": ("Reconnecting...", "warn"), "error": ("Error", "bad"), "stopped": ("Off", "off"),
    }
    value, level = table.get(s.camera_status, (s.camera_status.capitalize(), "warn"))
    return Tile("camera", "Webcam", value, level, s.camera_message if s.camera_status in ("reconnecting", "error") else "")


def hand_tile(s: EngineSnapshot) -> Tile:
    if not s.tracking or s.camera_status != "running":
        return Tile("hand", "Hand detection", "Off", "off")
    if s.hand_detected:
        return Tile("hand", "Hand detection", "Hand detected", "ok", f"Confidence {s.confidence:.0%}")
    return Tile("hand", "Hand detection", "No hand in view", "warn")


def mouse_tile(s: EngineSnapshot) -> Tile:
    if not s.tracking:
        return Tile("mouse", "Mouse control", "Off", "off")
    if s.mouse_status == "halted":
        return Tile("mouse", "Mouse control", "Stopped by failsafe", "bad", "Press Start Tracking to resume")
    if s.paused:
        return Tile("mouse", "Mouse control", "Paused", "warn", "Press Resume to continue")
    if not s.control_active:
        return Tile("mouse", "Mouse control", "Off (fist)", "warn", "Hold a fist to turn control back on")
    if s.gesture_paused:
        return Tile("mouse", "Mouse control", "Paused (open palm)", "warn")
    if s.test_mode:
        return Tile("mouse", "Mouse control", "Test mode", "info", "Gestures are recognized, mouse untouched")
    return Tile("mouse", "Mouse control", "Active", "ok")


def voice_tile(s: EngineSnapshot, enabled: bool) -> Tile:
    if not enabled:
        return Tile("voice", "Voice recognition", "Disabled", "off")
    table = {
        "listening": ("Listening", "ok"), "processing": ("Processing...", "info"), "starting": ("Starting...", "warn"),
        "error": ("Microphone error", "bad"), "unavailable": ("Unavailable", "bad"), "off": ("Off", "off"),
    }
    value, level = table.get(s.voice_status, (s.voice_status.capitalize(), "warn"))
    return Tile("voice", "Voice recognition", value, level)


def gesture_tile(s: EngineSnapshot) -> Tile:
    if not s.tracking or not s.hand_detected:
        return Tile("gesture", "Current gesture", "-", "off")
    return Tile("gesture", "Current gesture", gesture_label(s.gesture), "info")


def home_tiles(s: EngineSnapshot, voice_enabled: bool) -> list:
    return [camera_tile(s), hand_tile(s), mouse_tile(s), voice_tile(s, voice_enabled), gesture_tile(s)]


def cursor_status_text(s: EngineSnapshot) -> str:
    return {
        "moving": "Cursor moving", "clicking": "Clicking", "scrolling": "Scrolling", "paused": "Paused",
        "inactive": "Control off (fist)", "halted": "Stopped by failsafe", "idle": "Idle",
    }.get(s.mouse_status, s.mouse_status.capitalize()) if s.tracking else "Tracking stopped"


def pause_button_text(paused: bool) -> str:
    return "Resume" if paused else "Pause"


def format_voice_event(kind: str, text: str, ok: bool, timestamp: float) -> str:
    stamp = time.strftime("%H:%M:%S", time.localtime(timestamp))
    marks = {"heard": "heard", "command": "OK " if ok else "FAIL", "unrecognized": "?   ", "error": "ERR "}
    return f"[{stamp}] {marks.get(kind, kind):5s} {text}"


# Gesture settings screen: key in Settings.gesture_enabled -> label
GESTURE_TOGGLES = [
    ("move", "Cursor movement (index finger)"),
    ("left_click", "Left click (thumb + index pinch)"),
    ("right_click", "Right click (thumb + middle pinch)"),
    ("double_click", "Double click (thumb + ring pinch)"),
    ("scroll", "Scrolling (index + middle fingers)"),
    ("pause", "Pause (open palm)"),
    ("toggle", "Toggle control (closed fist)"),
]

# (settings field, label, min, max, steps, unit/format)
SLIDERS = [
    ("sensitivity", "Cursor sensitivity", 0.3, 3.0, 27, "{:.1f}x"),
    ("smoothing", "Smoothing", 0.0, 0.95, 19, "{:.2f}"),
    ("click_cooldown_ms", "Click cooldown", 100, 2000, 19, "{:.0f} ms"),
    ("scroll_speed", "Scroll speed", 1, 20, 19, "{:.0f}"),
    ("pinch_threshold", "Pinch distance", 0.1, 0.8, 14, "{:.2f}"),
    ("fist_hold_ms", "Fist hold time", 200, 3000, 28, "{:.0f} ms"),
]
