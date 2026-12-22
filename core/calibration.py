"""Calibration logic (no UI): a step-by-step session that learns the cursor area and sensitivity.

Steps:  POSITION -> TOP_LEFT -> BOTTOM_RIGHT -> SENSITIVITY -> TEST
1. POSITION      show one hand at a comfortable distance and hold still
2. TOP_LEFT      point at the top-left of the area you want to use and hold still
3. BOTTOM_RIGHT  point at the bottom-right of that area and hold still
4. SENSITIVITY   adjust sensitivity (the session never touches the real mouse)
5. TEST          reach five targets on a virtual screen; the real cursor does not move

Nothing is written to the real settings until ``apply_to`` is called (the Save button).
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from config import Settings
from core.mouse_controller import map_to_screen

HOLD_S = 1.0                      # how long a position must be held
STEADY_RADIUS = 0.02              # allowed wobble while holding (normalised camera units)
HAND_SCALE_RANGE = (0.08, 0.5)    # hand size (wrist -> middle knuckle) as a fraction of frame height
MIN_REGION = 0.2                  # smallest allowed width/height of the cursor area (matches Settings)
VIRTUAL_W, VIRTUAL_H = 320, 180   # virtual screen used by the movement test
TARGET_RADIUS_PX = 16
TARGET_DWELL_S = 0.3
TARGETS = [(0.5, 0.5), (0.12, 0.15), (0.88, 0.15), (0.12, 0.85), (0.88, 0.85)]   # screen fractions


class Step(str, Enum):
    POSITION = "position"
    TOP_LEFT = "top_left"
    BOTTOM_RIGHT = "bottom_right"
    SENSITIVITY = "sensitivity"
    TEST = "test"


STEP_ORDER = [Step.POSITION, Step.TOP_LEFT, Step.BOTTOM_RIGHT, Step.SENSITIVITY, Step.TEST]
TITLES = {
    Step.POSITION: "1. Position your hand",
    Step.TOP_LEFT: "2. Top-left corner",
    Step.BOTTOM_RIGHT: "3. Bottom-right corner",
    Step.SENSITIVITY: "4. Sensitivity",
    Step.TEST: "5. Test the cursor",
}
INSTRUCTIONS = {
    Step.POSITION: "Sit comfortably and hold one hand up, fingers pointing up, about an arm's length from the camera.",
    Step.TOP_LEFT: "Point your index finger at the TOP-LEFT of the area you want to use, then hold still.",
    Step.BOTTOM_RIGHT: "Now point at the BOTTOM-RIGHT of that area and hold still.",
    Step.SENSITIVITY: "Drag the sensitivity slider, then press Continue. Higher means the cursor moves farther for the same hand movement.",
    Step.TEST: "Point at each target on the virtual screen. The real mouse does not move during this test.",
}


@dataclass
class CalibrationStatus:
    step: Step
    title: str
    instruction: str
    progress: float = 0.0                 # 0..1 for the current hold / test
    warning: str = ""
    region: Optional[tuple] = None        # (left, top, right, bottom) once both corners are captured
    targets_hit: frozenset = frozenset()
    complete: bool = False                # every test target reached
    can_save: bool = False
    cursor: Optional[tuple] = None        # virtual-screen cursor as screen fractions (fx, fy)
    captured: dict = field(default_factory=dict)


class CalibrationSession:
    def __init__(self, settings: Settings):
        self.base = settings
        self.sensitivity = settings.sensitivity
        self.step = Step.POSITION
        self.region: Optional[tuple] = None
        self.corners: dict = {}
        self.warning = ""
        self._hold_start: Optional[float] = None
        self._anchor: Optional[tuple] = None
        self._samples: list = []
        self._hits: set = set()
        self._dwell: dict = {}
        self._last_now: Optional[float] = None

    # ------------------------------------------------------------------ public API
    def update(self, pointer: Optional[tuple], hand_detected: bool, hand_scale: float, now: float) -> CalibrationStatus:
        warning = ""
        progress = 0.0
        cursor = None
        if self.step is Step.POSITION:
            progress, warning = self._hold_position(pointer, hand_detected, hand_scale, now)
        elif self.step in (Step.TOP_LEFT, Step.BOTTOM_RIGHT):
            progress, warning = self._capture_corner(pointer, hand_detected, now)
        elif self.step is Step.TEST:
            cursor = self.virtual_cursor(pointer) if (hand_detected and pointer is not None) else None
            self._update_test(cursor, now)
            progress = len(self._hits) / len(TARGETS)
            if not hand_detected:
                warning = "No hand detected."
        elif self.step is Step.SENSITIVITY:
            cursor = self.virtual_cursor(pointer) if (hand_detected and pointer is not None) else None
        warning = warning or self.warning
        self._last_now = now
        return CalibrationStatus(
            step=self.step, title=TITLES[self.step], instruction=INSTRUCTIONS[self.step], progress=progress,
            warning=warning, region=self.region, targets_hit=frozenset(self._hits),
            complete=len(self._hits) == len(TARGETS), can_save=self.region is not None and self.step in (Step.SENSITIVITY, Step.TEST),
            cursor=cursor, captured=dict(self.corners))

    def set_sensitivity(self, value: float) -> None:
        lo, hi = Settings._RANGES["sensitivity"]
        self.sensitivity = max(lo, min(hi, float(value)))

    def advance(self) -> None:
        """SENSITIVITY -> TEST (the other steps advance on their own)."""
        if self.step is Step.SENSITIVITY:
            self.step = Step.TEST
            self._hits.clear()
            self._dwell.clear()

    def restart(self) -> None:
        sens = self.sensitivity
        self.__init__(self.base)
        self.sensitivity = sens

    def candidate(self) -> Settings:
        """Settings as they would be after saving; used for the test, never applied implicitly."""
        changes = {"sensitivity": self.sensitivity}
        if self.region is not None:
            changes.update(region_left=self.region[0], region_top=self.region[1],
                           region_right=self.region[2], region_bottom=self.region[3])
        return dataclasses.replace(self.base, **changes).validate()

    def virtual_cursor(self, pointer: tuple) -> tuple:
        x, y = map_to_screen(pointer[0], pointer[1], self.candidate(), VIRTUAL_W, VIRTUAL_H)
        return x / VIRTUAL_W, y / VIRTUAL_H

    def apply_to(self, settings: Settings) -> bool:
        """Write the calibrated region and sensitivity into ``settings``. False if nothing to save."""
        if self.region is None:
            return False
        cand = self.candidate()
        for name in ("region_left", "region_top", "region_right", "region_bottom", "sensitivity"):
            setattr(settings, name, getattr(cand, name))
        settings.validate()
        return True

    # ------------------------------------------------------------------ steps
    def _reset_hold(self) -> None:
        self._hold_start, self._anchor, self._samples = None, None, []

    def _hold(self, pointer: tuple, now: float) -> float:
        """Track how long ``pointer`` has stayed within STEADY_RADIUS; returns progress 0..1."""
        if self._anchor is None or math.dist(pointer, self._anchor) > STEADY_RADIUS:
            self._anchor, self._hold_start, self._samples = pointer, now, []
        self._samples.append(pointer)
        return min(1.0, (now - self._hold_start) / HOLD_S)

    def _hold_position(self, pointer, detected, scale, now):
        if not detected or pointer is None:
            self._reset_hold()
            return 0.0, "Show one hand to the camera."
        lo, hi = HAND_SCALE_RANGE
        if scale < lo:
            self._reset_hold()
            return 0.0, "Move your hand closer to the camera."
        if scale > hi:
            self._reset_hold()
            return 0.0, "Move your hand a little farther from the camera."
        progress = self._hold(pointer, now)
        if progress >= 1.0:
            self._reset_hold()
            self.step = Step.TOP_LEFT
            return 1.0, ""
        return progress, ""

    def _capture_corner(self, pointer, detected, now):
        if not detected or pointer is None:
            self._reset_hold()
            return 0.0, "No hand detected - show your hand to the camera."
        progress = self._hold(pointer, now)
        if progress < 1.0:
            return progress, ""
        mean = (sum(p[0] for p in self._samples) / len(self._samples), sum(p[1] for p in self._samples) / len(self._samples))
        self._reset_hold()
        self.corners[self.step.value] = mean
        if self.step is Step.TOP_LEFT:
            self.step = Step.BOTTOM_RIGHT
            self.warning = ""
            return 1.0, ""
        return 1.0, self._finish_region()

    def _finish_region(self) -> str:
        (x1, y1), (x2, y2) = self.corners["top_left"], self.corners["bottom_right"]
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        if right - left < MIN_REGION or bottom - top < MIN_REGION:
            self.corners.clear()
            self.step = Step.TOP_LEFT
            self.warning = ("Those two corners are too close together. Use a bigger area: point at the top-left, "
                            "then the bottom-right, with your hand moving at least a fifth of the camera view.")
            return self.warning
        self.region = (max(0.0, left), max(0.0, top), min(1.0, right), min(1.0, bottom))
        self.step = Step.SENSITIVITY
        self.warning = ""
        return ""

    def _update_test(self, cursor: Optional[tuple], now: float) -> None:
        dt = 0.0 if self._last_now is None else max(0.0, min(0.2, now - self._last_now))
        if cursor is None:
            return
        for i, (tx, ty) in enumerate(TARGETS):
            if i in self._hits:
                continue
            dist = math.hypot((cursor[0] - tx) * VIRTUAL_W, (cursor[1] - ty) * VIRTUAL_H)
            if dist <= TARGET_RADIUS_PX:
                self._dwell[i] = self._dwell.get(i, 0.0) + dt
                if self._dwell[i] >= TARGET_DWELL_S:
                    self._hits.add(i)
            else:
                self._dwell[i] = 0.0
