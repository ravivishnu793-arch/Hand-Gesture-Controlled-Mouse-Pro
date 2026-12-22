"""AppEngine: wires camera -> hand tracking -> gestures -> mouse, plus voice and app control.

The dashboard talks only to this class. It owns the background threads, exposes a cheap
``poll()`` that returns the latest ``EngineSnapshot`` for the UI thread, and guarantees an
orderly ``shutdown()``.
"""
from __future__ import annotations

import dataclasses
import logging
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from config import Settings
from core.app_controller import AppController
from core.gesture_recognition import GestureRecognizer, GestureState, hand_size
from core.hand_tracking import CameraWorker
from core.mouse_controller import (DryRunBackend, MouseControlError, MouseController, PyAutoGUIBackend, create_backend)
from core.voice_controller import CommandDispatcher, VoiceController

log = logging.getLogger(__name__)


@dataclass
class EngineSnapshot:
    frame: Optional[np.ndarray] = None
    tracking: bool = False               # camera worker running (or trying to)
    camera_status: str = "stopped"       # stopped | starting | running | reconnecting | error
    camera_message: str = ""
    hand_detected: bool = False
    gesture: str = "none"
    confidence: float = 0.0
    fps: float = 0.0
    mouse_status: str = "idle"           # idle | moving | clicking | scrolling | paused | inactive | halted
    control_active: bool = True          # toggled by the fist gesture
    paused: bool = False                 # paused from the dashboard or by voice
    gesture_paused: bool = False         # open palm showing
    voice_status: str = "off"
    last_action: str = ""
    test_mode: bool = False
    pointer: Optional[tuple] = None      # index fingertip, normalised camera coordinates
    hand_scale: float = 0.0              # hand size as a fraction of the frame height
    calibrating: bool = False


class AppEngine:
    def __init__(self, settings: Settings, *, capture_factory: Optional[Callable] = None,
                 detector_factory: Optional[Callable] = None, backend=None, sr_module=None,
                 popen: Callable = subprocess.Popen, run: Callable = subprocess.run,
                 system: Optional[Callable[[], str]] = None):
        self.settings = settings.validate()
        self.startup_warnings: list = []
        self._capture_factory = capture_factory
        self._detector_factory = detector_factory
        self.quit_requested = threading.Event()
        self._paused = False
        self._worker: Optional[CameraWorker] = None
        self._last_frame: Optional[np.ndarray] = None
        self._last_state: Optional[GestureState] = None
        self._last_fps = 0.0
        self._last_action = ""
        self._last_scale = 0.0
        self._calibrating = False
        self._calibration_started_tracking = False
        self._lock = threading.RLock()

        if backend is None:
            try:
                backend = create_backend(self.settings)
            except MouseControlError as exc:
                self.startup_warnings.append(f"{exc} Starting in test mode (the real mouse will not be touched).")
                self.settings.test_mode = True
                backend = DryRunBackend()
        self.mouse = MouseController(self.settings, backend)
        app_kwargs = {"popen": popen, "run": run}
        if system is not None:
            app_kwargs["system"] = system
        self.apps = AppController(self.settings, **app_kwargs)
        self.recognizer = GestureRecognizer(self.settings)
        self.dispatcher = CommandDispatcher(
            self.mouse, self.apps, self.settings,
            on_start_tracking=self.start_tracking, on_stop_tracking=self.stop_tracking,
            on_pause=lambda: self.set_paused(True), on_resume=lambda: self.set_paused(False),
            on_quit=self.quit_requested.set)
        self.voice = VoiceController(self.settings, self.dispatcher, sr_module=sr_module)

    # ------------------------------------------------------------------ tracking
    @property
    def tracking(self) -> bool:
        return self._worker is not None and self._worker._alive()

    @property
    def paused(self) -> bool:
        return self._paused

    def start_tracking(self) -> None:
        with self._lock:
            if self.tracking:
                return
            self.mouse.resume_after_failsafe()
            self.recognizer = GestureRecognizer(self.settings)
            kwargs: dict = {"on_hand": self._on_hand}
            if self._capture_factory is not None:
                kwargs["capture_factory"] = self._capture_factory
            if self._detector_factory is not None:
                kwargs["detector_factory"] = self._detector_factory
            self._worker = CameraWorker(self.settings, **kwargs)
            self._last_frame, self._last_state = None, None
            self._worker.start()

    def stop_tracking(self) -> None:
        with self._lock:
            worker, self._worker = self._worker, None
        if worker is not None:
            worker.stop()
        self._last_frame, self._last_state, self._last_fps = None, None, 0.0
        self.mouse.handle(GestureState(hand_detected=False))      # resets smoothing/scroll state

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)

    def toggle_paused(self) -> bool:
        self._paused = not self._paused
        return self._paused

    def _on_hand(self, hand, now: float):
        """Runs on the camera thread for every frame."""
        state = self.recognizer.update(hand, now)
        if hand is not None and hand.height:
            self._last_scale = hand_size(hand.pts) / hand.height
        if self._calibrating:                       # calibration never moves or clicks the real mouse
            self.mouse.handle(GestureState(hand_detected=False), now)
            return state, []
        if self._paused:
            state = dataclasses.replace(state, paused=True, actionable=False, events=[], scroll_dy=0.0,
                                        scroll_direction=None)
        actions = self.mouse.handle(state, now)
        for action in actions:
            if action.kind != "move":
                self._last_action = action.kind.replace("_", " ") + (f" {action.amount:+d}" if action.amount else "")
        return state, actions

    # ------------------------------------------------------------------ calibration
    @property
    def calibrating(self) -> bool:
        return self._calibrating

    def begin_calibration(self) -> None:
        """Start the camera if needed and stop gestures from driving the real mouse."""
        self._calibrating = True
        if not self.tracking:
            self._calibration_started_tracking = True
            self.start_tracking()

    def end_calibration(self) -> None:
        self._calibrating = False
        if self._calibration_started_tracking:
            self._calibration_started_tracking = False
            self.stop_tracking()

    # ------------------------------------------------------------------ settings
    def set_test_mode(self, enabled: bool) -> tuple:
        """Switch between the real mouse and dry-run. Returns (ok, message)."""
        if enabled:
            backend = DryRunBackend()
        else:
            try:
                backend = PyAutoGUIBackend()
            except MouseControlError as exc:
                return False, str(exc)
        with self.mouse._lock:
            self.mouse.backend = backend
            self.mouse.smoother.reset()
            self.mouse._last_pos = None
        self.settings.test_mode = bool(enabled)
        self.apps.dry_run = bool(enabled)
        return True, "Test mode on - the real mouse and apps are not touched." if enabled else "Test mode off - gestures control the real mouse."

    # ------------------------------------------------------------------ voice
    def start_voice(self) -> bool:
        return self.voice.start()

    def stop_voice(self) -> None:
        self.voice.stop()

    # ------------------------------------------------------------------ UI polling
    def poll(self) -> EngineSnapshot:
        worker = self._worker
        status, message = "stopped", ""
        if worker is not None:
            while True:
                packet = worker.get_packet()
                if packet is None:
                    break
                if packet.frame is not None:
                    self._last_frame = packet.frame
                    self._last_fps = packet.fps
                if packet.result is not None:
                    self._last_state = packet.result[0]
                if packet.status in ("reconnecting", "error"):
                    self._last_frame, self._last_state = None, None
            status, message = worker.status, worker.last_error
        state = self._last_state
        return EngineSnapshot(
            frame=self._last_frame,
            tracking=worker is not None and worker._alive(),
            camera_status=status, camera_message=message,
            hand_detected=bool(state and state.hand_detected),
            gesture=state.gesture.value if state else "none",
            confidence=state.confidence if state else 0.0,
            fps=self._last_fps,
            mouse_status=self.mouse.status,
            control_active=self.recognizer.control_active,
            paused=self._paused,
            gesture_paused=bool(state and state.paused),
            voice_status=self.voice.status,
            last_action=self._last_action,
            test_mode=self.settings.test_mode,
            pointer=state.pointer if state and state.hand_detected else None,
            hand_scale=self._last_scale if state and state.hand_detected else 0.0,
            calibrating=self._calibrating)

    # ------------------------------------------------------------------ lifecycle
    def shutdown(self) -> None:
        try:
            self.voice.stop(timeout=1.5)
        except Exception:
            log.exception("voice stop failed")
        try:
            self.stop_tracking()
        except Exception:
            log.exception("tracking stop failed")
