"""Hand-gesture classification and the stateful recognizer that turns it into events.

Two layers:

1. ``classify_pose``  - pure function: 21 landmark points -> one raw ``Gesture`` plus the
   measurements behind the decision. No state, no time, easy to test.
2. ``GestureRecognizer`` - adds hysteresis, frame debouncing, one-event-per-pinch latching,
   shared click cooldown, fist-hold toggle, hand-loss handling and scroll tracking.

All distances are divided by the hand size (wrist -> middle-finger knuckle), so gestures
work the same whether the hand is near or far from the camera.

Gesture priority (conflict prevention), highest first:
    pinch (closest to its threshold wins) > fist > open palm > scroll > move
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import numpy as np

from config import Settings
from core.hand_tracking import HandFrame

WRIST, THUMB_CMC, THUMB_IP, THUMB_TIP = 0, 1, 3, 4
INDEX_MCP, INDEX_PIP, INDEX_TIP = 5, 6, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP = 9, 10, 12
RING_MCP, RING_PIP, RING_TIP = 13, 14, 16
PINKY_MCP, PINKY_PIP, PINKY_TIP = 17, 18, 20

# finger -> (pip, tip); extension = dist(tip, wrist) / dist(pip, wrist)
FINGER_JOINTS = {
    "index": (INDEX_PIP, INDEX_TIP),
    "middle": (MIDDLE_PIP, MIDDLE_TIP),
    "ring": (RING_PIP, RING_TIP),
    "pinky": (PINKY_PIP, PINKY_TIP),
}
EXTENDED_RATIO = 1.2        # finger counts as straight above this
PINCH_MIN_RATIO = 0.95      # a pinching finger must not be fully curled into a fist
PINCH_RELEASE_FACTOR = 1.3  # hysteresis: a held pinch releases at threshold * this
TOGGLE_COOLDOWN_S = 1.0
LATCH_CLEAR_S = 0.5         # hand missing this long: forget that the last pinch already clicked
SCROLL_DEADZONE = 0.01      # hand-size units per frame (after smoothing)
SCROLL_SMOOTHING = 0.5


class Gesture(str, Enum):
    NONE = "none"
    MOVE = "move"
    LEFT_CLICK = "left_click"
    RIGHT_CLICK = "right_click"
    DOUBLE_CLICK = "double_click"
    SCROLL = "scroll"
    OPEN_PALM = "open_palm"
    FIST = "fist"


CLICK_GESTURES = {Gesture.LEFT_CLICK, Gesture.RIGHT_CLICK, Gesture.DOUBLE_CLICK}
# Gesture -> key in Settings.gesture_enabled
SETTINGS_KEY = {
    Gesture.MOVE: "move", Gesture.LEFT_CLICK: "left_click", Gesture.RIGHT_CLICK: "right_click",
    Gesture.DOUBLE_CLICK: "double_click", Gesture.SCROLL: "scroll",
    Gesture.OPEN_PALM: "pause", Gesture.FIST: "toggle",
}


def _dist(pts: np.ndarray, a: int, b: int) -> float:
    return float(np.linalg.norm(pts[a] - pts[b]))


def hand_size(pts: np.ndarray) -> float:
    return _dist(pts, WRIST, MIDDLE_MCP)


@dataclass
class Classification:
    gesture: Gesture
    ratios: dict = field(default_factory=dict)      # finger -> extension ratio
    extended: dict = field(default_factory=dict)    # finger -> bool
    thumb_extended: bool = False
    pinch: dict = field(default_factory=dict)       # finger -> thumb-tip distance / hand size


def classify_pose(pts: np.ndarray, *, pinch_threshold: float = 0.35,
                  double_click_gesture: str = "ring_pinch",
                  enabled: Optional[dict] = None,
                  held_pinch: Optional[Gesture] = None) -> Classification:
    """Classify one hand pose. ``pts`` is 21 x 2+ in any isotropic unit (e.g. pixels)."""
    pts = np.asarray(pts, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[0] != 21 or pts.shape[1] < 2 or not np.isfinite(pts).all():
        return Classification(Gesture.NONE)           # wrong shape or NaN/inf: never guess a gesture
    pts = pts[:, :2]
    hs = hand_size(pts)
    if hs < 1e-6:
        return Classification(Gesture.NONE)
    enabled = enabled or {}

    def on(g: Gesture) -> bool:
        return bool(enabled.get(SETTINGS_KEY[g], True))

    ratios = {n: _dist(pts, tip, WRIST) / max(_dist(pts, pip, WRIST), 1e-9)
              for n, (pip, tip) in FINGER_JOINTS.items()}
    ext = {n: r > EXTENDED_RATIO for n, r in ratios.items()}
    thumb_ext = (_dist(pts, THUMB_TIP, PINKY_MCP) > _dist(pts, THUMB_IP, PINKY_MCP)
                 and _dist(pts, THUMB_TIP, INDEX_MCP) > 0.45 * hs)
    pinch = {n: _dist(pts, THUMB_TIP, FINGER_JOINTS[n][1]) / hs for n in FINGER_JOINTS}
    result = Classification(Gesture.NONE, ratios, ext, thumb_ext, pinch)

    dc_finger = "pinky" if double_click_gesture == "pinky_pinch" else "ring"
    # (finger, gesture, extra condition that avoids clashing with another pose)
    pinch_specs = [
        ("index", Gesture.LEFT_CLICK, True),
        ("middle", Gesture.RIGHT_CLICK, not ext["index"]),   # index+middle straight = scroll pose
        (dc_finger, Gesture.DOUBLE_CLICK, True),
    ]
    best, best_score = None, None
    for finger, gesture, extra in pinch_specs:
        if not (on(gesture) and extra and ratios[finger] >= PINCH_MIN_RATIO):
            continue
        limit = pinch_threshold * (PINCH_RELEASE_FACTOR if held_pinch == gesture else 1.0)
        if pinch[finger] < limit:
            score = pinch[finger] / limit              # 0 = touching, 1 = at the limit
            if best_score is None or score < best_score:
                best, best_score = gesture, score
    if best is not None:
        result.gesture = best
        return result

    four = [ext["index"], ext["middle"], ext["ring"], ext["pinky"]]
    if not any(four):
        raw = Gesture.FIST
    elif all(four):
        raw = Gesture.OPEN_PALM
    elif ext["index"] and ext["middle"] and not ext["ring"] and not ext["pinky"]:
        raw = Gesture.SCROLL
    elif ext["index"] and not ext["middle"]:
        raw = Gesture.MOVE
    else:
        raw = Gesture.NONE
    result.gesture = raw if (raw is Gesture.NONE or on(raw)) else Gesture.NONE
    return result


@dataclass
class GestureState:
    gesture: Gesture = Gesture.NONE            # stable (debounced) gesture
    raw_gesture: Gesture = Gesture.NONE        # this frame's classification
    hand_detected: bool = False
    confidence: float = 0.0
    events: list = field(default_factory=list)  # one-shot: left_click, right_click, double_click, toggle_control
    scroll_dy: float = 0.0                     # smoothed hand-size units/frame, + = hand moved down
    scroll_direction: Optional[str] = None     # "up" | "down" | None
    control_active: bool = True
    paused: bool = False                       # open palm is showing
    actionable: bool = False                   # True when the mouse may be driven right now
    pointer: Optional[tuple] = None            # normalised (x, y) of the index fingertip
    classification: Optional[Classification] = None


class GestureRecognizer:
    """Stateful wrapper around ``classify_pose``. Call ``update`` once per frame."""

    def __init__(self, settings: Settings, *, confirm_frames: int = 2, lost_frames: int = 3,
                 control_active: bool = True):
        self.settings = settings
        self.confirm_frames = max(1, confirm_frames)
        self.lost_frames = max(1, lost_frames)
        self.control_active = control_active
        self._absent_since: Optional[float] = None      # when the hand was last seen to disappear
        self._reset()

    def _reset(self) -> None:
        self.stable = Gesture.NONE
        self._pending: Optional[Gesture] = None
        self._pending_count = 0
        self._lost = 0
        self._pinch_latched = False
        self._last_click = -1e9
        self._fist_start: Optional[float] = None
        self._fist_fired = False
        self._last_toggle = -1e9
        self._scroll_prev: Optional[float] = None
        self._scroll_ema = 0.0

    # -- public
    def update(self, hand: Optional[HandFrame], now: Optional[float] = None) -> GestureState:
        now = time.monotonic() if now is None else now
        state = GestureState(control_active=self.control_active)
        if hand is not None and not np.isfinite(hand.norm).all():
            hand = None                               # corrupt detection: treat as a missing hand
        if hand is None:
            if self._absent_since is None:
                self._absent_since = now
            self._lost += 1
            if self._lost >= self.lost_frames:
                # A hand that drops out for a few frames (common mid-pinch) must NOT forget the click
                # cooldown or the "this pinch already clicked" latch, or one held pinch could click twice.
                keep = (self.control_active, self._last_toggle, self._last_click, self._pinch_latched)
                self._reset()
                self.control_active, self._last_toggle, self._last_click, self._pinch_latched = keep
            state.gesture = self.stable
            state.paused = self.stable is Gesture.OPEN_PALM
            return state
        if self._absent_since is not None and (now - self._absent_since) >= LATCH_CLEAR_S:
            self._pinch_latched = False                # away long enough: a new pinch is a new click
        self._absent_since = None
        self._lost = 0

        cls = classify_pose(
            hand.pts, pinch_threshold=self.settings.pinch_threshold,
            double_click_gesture=self.settings.double_click_gesture,
            enabled=self.settings.gesture_enabled,
            held_pinch=self.stable if self.stable in CLICK_GESTURES else None)
        raw = cls.gesture
        self._debounce(raw, now, state)
        self._fist_toggle(now, state)
        self._scroll(hand, state)

        state.raw_gesture = raw
        state.gesture = self.stable
        state.hand_detected = True
        state.confidence = hand.confidence
        state.control_active = self.control_active
        state.paused = self.stable is Gesture.OPEN_PALM
        state.actionable = self.control_active and not state.paused
        state.pointer = (float(hand.norm[INDEX_TIP, 0]), float(hand.norm[INDEX_TIP, 1]))
        state.classification = cls
        if not self.control_active:
            state.scroll_dy, state.scroll_direction = 0.0, None
        return state

    # -- internals
    def _debounce(self, raw: Gesture, now: float, state: GestureState) -> None:
        if raw == self.stable:
            self._pending, self._pending_count = None, 0
            return
        if raw == self._pending:
            self._pending_count += 1
        else:
            self._pending, self._pending_count = raw, 1
        if self._pending_count < self.confirm_frames:
            return
        self.stable = raw
        self._pending, self._pending_count = None, 0
        self._on_change(raw, now, state)

    def _on_change(self, new: Gesture, now: float, state: GestureState) -> None:
        if new is not Gesture.FIST:
            self._fist_start, self._fist_fired = None, False
        else:
            self._fist_start, self._fist_fired = now, False
        if new is not Gesture.SCROLL:
            self._scroll_prev, self._scroll_ema = None, 0.0
        if new not in CLICK_GESTURES:
            self._pinch_latched = False
            return
        # Entering a pinch. A pinch that follows another pinch without a release is ignored
        # (latched), and every pinch start - fired or blocked - consumes the latch so a held
        # pinch can never click later when the cooldown expires.
        if self._pinch_latched:
            return
        self._pinch_latched = True
        cooldown = self.settings.click_cooldown_ms / 1000.0
        if self.control_active and (now - self._last_click) >= cooldown:
            self._last_click = now
            state.events.append(new.value)

    def _fist_toggle(self, now: float, state: GestureState) -> None:
        if self.stable is not Gesture.FIST or self._fist_fired or self._fist_start is None:
            return
        if (now - self._fist_start) >= self.settings.fist_hold_ms / 1000.0:
            self._fist_fired = True
            if (now - self._last_toggle) >= TOGGLE_COOLDOWN_S:
                self._last_toggle = now
                self.control_active = not self.control_active
                state.events.append("toggle_control")

    def _scroll(self, hand: HandFrame, state: GestureState) -> None:
        if self.stable is not Gesture.SCROLL:
            return
        pts = hand.pts
        hs = hand_size(pts)
        if hs < 1e-6:
            return
        y = float((pts[INDEX_TIP, 1] + pts[MIDDLE_TIP, 1]) / 2.0) / hs
        if self._scroll_prev is None:
            self._scroll_prev = y
            return
        dy = y - self._scroll_prev
        self._scroll_prev = y
        self._scroll_ema = SCROLL_SMOOTHING * self._scroll_ema + (1 - SCROLL_SMOOTHING) * dy
        if abs(self._scroll_ema) >= SCROLL_DEADZONE:
            state.scroll_dy = self._scroll_ema
            state.scroll_direction = "down" if self._scroll_ema > 0 else "up"
