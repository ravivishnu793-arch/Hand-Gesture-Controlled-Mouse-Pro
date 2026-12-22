"""Turns ``GestureState`` objects into real (or dry-run) mouse actions.

* ``map_to_screen``   - camera coordinates -> screen pixels (active region + sensitivity).
* ``CursorSmoother``  - exponential smoothing with a jitter dead-zone.
* ``MouseBackend``    - ``PyAutoGUIBackend`` (real mouse) or ``DryRunBackend`` (records only).
* ``MouseController`` - applies gestures: move, left/right/double click, scroll.

Safety: PyAutoGUI's failsafe is always on. Tracked positions never reach the screen's
(0, 0) corner, so only your PHYSICAL mouse can trigger it; when it fires, the controller
halts until ``resume_after_failsafe()`` is called.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Optional, Protocol

from config import Settings
from core.gesture_recognition import Gesture, GestureState

EDGE_MARGIN_PX = 2          # tracked cursor stays this far from every screen edge
MOVE_DEADZONE_PX = 2.0      # smoothed movement smaller than this is ignored (jitter)
SCROLL_GAIN = 6.0           # wheel clicks per hand-size of travel per unit of scroll_speed
CLICK_REWIND_S = 0.12       # a click lands where the cursor was this long ago (see below)
HISTORY_S = 0.5


class MouseControlError(RuntimeError):
    """Raised when the real mouse backend cannot be created."""


class FailSafeTriggered(Exception):
    """The physical mouse hit the PyAutoGUI failsafe corner."""


@dataclass
class Action:
    kind: str                      # move | left_click | right_click | double_click | scroll | failsafe
    x: Optional[int] = None
    y: Optional[int] = None
    amount: Optional[int] = None   # scroll clicks, + = up


# ----------------------------------------------------------------------- pure helpers
def map_to_screen(nx: float, ny: float, settings: Settings, screen_w: int, screen_h: int) -> tuple[float, float]:
    """Map normalised camera coords to screen pixels.

    Only the calibrated region (region_left..region_right, region_top..region_bottom) of the
    camera frame is used, so you never need to reach the frame edges. ``sensitivity`` scales
    movement about the centre of that region; the result is clamped to the screen.
    """
    width = settings.region_right - settings.region_left
    height = settings.region_bottom - settings.region_top
    u = (nx - settings.region_left) / width
    v = (ny - settings.region_top) / height
    u = 0.5 + (u - 0.5) * settings.sensitivity
    v = 0.5 + (v - 0.5) * settings.sensitivity
    u = min(1.0, max(0.0, u))
    v = min(1.0, max(0.0, v))
    lo_x, hi_x = EDGE_MARGIN_PX, max(EDGE_MARGIN_PX, screen_w - 1 - EDGE_MARGIN_PX)
    lo_y, hi_y = EDGE_MARGIN_PX, max(EDGE_MARGIN_PX, screen_h - 1 - EDGE_MARGIN_PX)
    return lo_x + u * (hi_x - lo_x), lo_y + v * (hi_y - lo_y)


class CursorSmoother:
    """Exponential moving average; ``smoothing`` 0 = raw, 0.95 = very smooth."""

    def __init__(self, deadzone: float = MOVE_DEADZONE_PX):
        self.deadzone = deadzone
        self.pos: Optional[tuple[float, float]] = None

    def reset(self) -> None:
        self.pos = None

    def update(self, target: tuple[float, float], smoothing: float) -> tuple[float, float]:
        if self.pos is None:
            self.pos = target
            return target
        px, py = self.pos
        tx, ty = target
        if math.hypot(tx - px, ty - py) < self.deadzone:
            return self.pos                       # holding still: absorb sensor jitter
        alpha = 1.0 - min(0.95, max(0.0, smoothing))
        self.pos = (px + alpha * (tx - px), py + alpha * (ty - py))
        return self.pos


# ----------------------------------------------------------------------- backends
class MouseBackend(Protocol):
    def size(self) -> tuple[int, int]: ...
    def move_to(self, x: int, y: int) -> None: ...
    def click(self, button: str = "left") -> None: ...
    def double_click(self) -> None: ...
    def scroll(self, clicks: int) -> None: ...


class DryRunBackend:
    """Test mode: records what WOULD happen and never touches the real mouse."""

    def __init__(self, width: int = 1920, height: int = 1080):
        self._size = (width, height)
        self.pos = (width // 2, height // 2)
        self.log: list[Action] = []

    def size(self):
        return self._size

    def move_to(self, x, y):
        self.pos = (x, y)
        self.log.append(Action("move", x, y))

    def click(self, button="left"):
        self.log.append(Action(f"{button}_click", *self.pos))

    def double_click(self):
        self.log.append(Action("double_click", *self.pos))

    def scroll(self, clicks):
        self.log.append(Action("scroll", amount=clicks))


class PyAutoGUIBackend:
    """Real mouse via PyAutoGUI (failsafe forced on, no built-in delays)."""

    def __init__(self, pyautogui_module=None):
        if pyautogui_module is None:
            try:
                import pyautogui as pyautogui_module
            except ImportError as exc:
                raise MouseControlError("PyAutoGUI is not installed. Run: pip install -r requirements.txt") from exc
        self._pg = pyautogui_module
        self._pg.FAILSAFE = True
        self._pg.PAUSE = 0

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except self._pg.FailSafeException as exc:
            raise FailSafeTriggered("Failsafe: mouse moved to the screen corner.") from exc

    def size(self):
        w, h = self._pg.size()
        return int(w), int(h)

    def move_to(self, x, y):
        self._call(self._pg.moveTo, int(x), int(y))

    def click(self, button="left"):
        self._call(self._pg.click, button=button)

    def double_click(self):
        self._call(self._pg.doubleClick)

    def scroll(self, clicks):
        self._call(self._pg.scroll, int(clicks))


def create_backend(settings: Settings) -> MouseBackend:
    return DryRunBackend() if settings.test_mode else PyAutoGUIBackend()


# ----------------------------------------------------------------------- controller
class MouseController:
    def __init__(self, settings: Settings, backend: Optional[MouseBackend] = None):
        self.settings = settings
        self.backend = backend or create_backend(settings)
        self.smoother = CursorSmoother()
        self.halted = False
        self.status = "idle"        # idle | moving | clicking | scrolling | paused | inactive | halted
        self._history: deque = deque()        # (time, x, y) of recent cursor moves
        self._last_pos: Optional[tuple[int, int]] = None
        self._scroll_acc = 0.0
        self._lock = threading.RLock()   # camera thread (gestures) and voice thread (commands) share this

    # -- main entry: call once per frame with the recognizer's state
    def handle(self, state: GestureState, now: Optional[float] = None) -> list[Action]:
        with self._lock:
            return self._handle(state, now)

    def _handle(self, state: GestureState, now: Optional[float]) -> list[Action]:
        now = time.monotonic() if now is None else now
        actions: list[Action] = []
        if self.halted:
            self.status = "halted"
            return actions
        try:
            if not state.hand_detected:
                self._idle("idle")
            elif not state.control_active:
                self._idle("inactive")
            elif state.paused:
                self._idle("paused")
            else:
                self._apply(state, now, actions)
        except FailSafeTriggered:
            self.halted = True
            self.status = "halted"
            actions.append(Action("failsafe"))
        return actions

    def resume_after_failsafe(self) -> None:
        with self._lock:
            self.halted = False
            self.smoother.reset()
            self.status = "idle"

    # -- direct commands (voice / dashboard buttons); not gated by gesture state
    def click(self, button: str = "left") -> list[Action]:
        return self._direct(lambda: self.backend.click(button), Action(f"{button}_click", *self._pos_or_none()))

    def double_click(self) -> list[Action]:
        return self._direct(self.backend.double_click, Action("double_click", *self._pos_or_none()))

    def scroll(self, clicks: int) -> list[Action]:
        return self._direct(lambda: self.backend.scroll(clicks), Action("scroll", amount=clicks))

    # -- internals
    def _pos_or_none(self):
        return self._last_pos or (None, None)

    def _direct(self, fn, action: Action) -> list[Action]:
        with self._lock:
            if self.halted:
                return []
            try:
                fn()
            except FailSafeTriggered:
                self.halted = True
                self.status = "halted"
                return [Action("failsafe")]
            return [action]

    def _idle(self, status: str) -> None:
        self.status = status
        self.smoother.reset()
        self._scroll_acc = 0.0

    def _apply(self, state: GestureState, now: float, actions: list[Action]) -> None:
        gesture = state.gesture
        self.status = "idle"
        if gesture is Gesture.MOVE and state.pointer is not None:
            self._move(state.pointer, now, actions)
        else:
            self.smoother.reset()           # next MOVE starts fresh from the finger position
        if gesture is Gesture.SCROLL:
            self._scroll(state, actions)
        else:
            self._scroll_acc = 0.0

        for event in state.events:
            if event in ("left_click", "right_click", "double_click"):
                self._click_event(event, now, actions)

    def _move(self, pointer, now: float, actions: list[Action]) -> None:
        w, h = self.backend.size()
        target = map_to_screen(pointer[0], pointer[1], self.settings, w, h)
        x, y = self.smoother.update(target, self.settings.smoothing)
        pos = (int(round(x)), int(round(y)))
        self.status = "moving"
        if pos == self._last_pos:
            return
        self.backend.move_to(*pos)
        self._last_pos = pos
        self._history.append((now, *pos))
        while self._history and now - self._history[0][0] > HISTORY_S:
            self._history.popleft()
        actions.append(Action("move", *pos))

    def _click_event(self, event: str, now: float, actions: list[Action]) -> None:
        # Pinching bends the index finger, which drags the tracked fingertip (and cursor)
        # away from where the user was aiming. The click is therefore placed where the
        # cursor was CLICK_REWIND_S before the pinch was recognised.
        rewind = self._rewind_position(now)
        if rewind is not None and rewind != self._last_pos:
            self.backend.move_to(*rewind)
            self._last_pos = rewind
            actions.append(Action("move", *rewind))
        self._history.clear()
        if event == "double_click":
            self.backend.double_click()
        else:
            self.backend.click("left" if event == "left_click" else "right")
        self.status = "clicking"
        actions.append(Action(event, *self._pos_or_none()))

    def _rewind_position(self, now: float) -> Optional[tuple[int, int]]:
        chosen = None
        for t, x, y in self._history:
            if t <= now - CLICK_REWIND_S:
                chosen = (x, y)
        if chosen is None and self._history:
            chosen = self._history[0][1:]
        return chosen

    def _scroll(self, state: GestureState, actions: list[Action]) -> None:
        if state.scroll_direction is None or not state.scroll_dy:
            return
        # Hand moves up (dy < 0) -> scroll up (+ clicks).
        self._scroll_acc += -state.scroll_dy * self.settings.scroll_speed * SCROLL_GAIN
        clicks = int(self._scroll_acc)          # truncates toward zero
        if clicks:
            self._scroll_acc -= clicks
            self.backend.scroll(clicks)
            self.status = "scrolling"
            actions.append(Action("scroll", amount=clicks))
