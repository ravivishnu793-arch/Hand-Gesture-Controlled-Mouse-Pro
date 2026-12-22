"""Webcam capture and MediaPipe hand-landmark detection.

* ``HandDetector``  - turns a BGR frame into a ``HandFrame`` (21 landmarks) or None.
* ``draw_hand``     - draws all 21 landmarks, bones, and highlights thumb/index tips.
* ``CameraWorker``  - ONE background thread that owns the webcam, runs the detector
                      and publishes ``TrackingPacket`` objects on a thread-safe queue.

MediaPipe has two Python APIs. The legacy ``mp.solutions.hands`` API bundles its
model and is used when present (requirements.txt pins a version that has it). Newer
MediaPipe releases removed it, so ``HandDetector`` falls back to the Tasks API, which
needs the model file ``assets/models/hand_landmarker.task`` (see README).
"""
from __future__ import annotations

import logging
import platform
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from config import Settings

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parent.parent / "assets" / "models" / "hand_landmarker.task"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"

# Landmark indices (MediaPipe hand model)
WRIST = 0
THUMB_TIP, INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP = 4, 8, 12, 16, 20

HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
)

# BGR colours
CYAN = (255, 229, 0)
BLUE = (255, 140, 30)
WHITE = (240, 240, 240)
ORANGE = (0, 165, 255)


class HandTrackingError(RuntimeError):
    """Raised with a user-readable message when tracking cannot start."""


@dataclass(frozen=True)
class HandFrame:
    """One detected hand. ``norm`` holds normalised (x, y, z) per landmark, 21 x 3."""
    norm: np.ndarray
    width: int
    height: int
    handedness: str = ""
    confidence: float = 0.0

    @property
    def pts(self) -> np.ndarray:
        """Landmarks as (x, y) in pixels, 21 x 2. Isotropic, so distances are meaningful."""
        return self.norm[:, :2] * np.array([self.width, self.height], dtype=np.float32)


@dataclass
class TrackingPacket:
    """What the worker publishes for each processed frame."""
    frame: Optional[np.ndarray]          # BGR frame (mirrored, overlay drawn if enabled)
    hand: Optional[HandFrame]
    timestamp: float
    fps: float
    status: str                          # "running" | "reconnecting" | "stopped" | "error"
    message: str = ""
    result: Any = None                   # whatever ``on_hand`` returned for this frame


# --------------------------------------------------------------------------- detector
class _LegacyBackend:
    def __init__(self, mp, settings: Settings):
        self._hands = mp.solutions.hands.Hands(
            static_image_mode=False, max_num_hands=1, model_complexity=0,
            min_detection_confidence=settings.min_detection_confidence,
            min_tracking_confidence=settings.min_tracking_confidence)

    def detect(self, rgb: np.ndarray, timestamp_ms: int):
        res = self._hands.process(rgb)
        if not res.multi_hand_landmarks:
            return None
        lm = res.multi_hand_landmarks[0].landmark
        arr = np.array([[p.x, p.y, p.z] for p in lm], dtype=np.float32)
        label, score = "", 0.0
        if res.multi_handedness:
            cls = res.multi_handedness[0].classification[0]
            label, score = cls.label, float(cls.score)
        return arr, label, score

    def close(self):
        self._hands.close()


class _TasksBackend:
    def __init__(self, mp, settings: Settings, model_path: Path):
        if not Path(model_path).is_file():
            raise HandTrackingError(
                f"Hand model not found at {model_path}.\n"
                f"This MediaPipe version has no built-in model. Download it from\n  {MODEL_URL}\n"
                "and save it as assets/models/hand_landmarker.task, "
                "or install the pinned version: pip install -r requirements.txt")
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self._mp = mp
        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=settings.min_detection_confidence,
            min_hand_presence_confidence=settings.min_detection_confidence,
            min_tracking_confidence=settings.min_tracking_confidence)
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_ts = -1

    def detect(self, rgb: np.ndarray, timestamp_ms: int):
        timestamp_ms = max(timestamp_ms, self._last_ts + 1)   # must be strictly increasing
        self._last_ts = timestamp_ms
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        res = self._landmarker.detect_for_video(image, timestamp_ms)
        if not res.hand_landmarks:
            return None
        arr = np.array([[p.x, p.y, p.z] for p in res.hand_landmarks[0]], dtype=np.float32)
        label, score = "", 0.0
        if res.handedness and res.handedness[0]:
            label, score = res.handedness[0][0].category_name, float(res.handedness[0][0].score)
        return arr, label, score

    def close(self):
        self._landmarker.close()


class HandDetector:
    """Detects one hand per frame. Not thread-safe: use from a single thread."""

    def __init__(self, settings: Settings, model_path: Path | None = None):
        try:
            import mediapipe as mp
        except ImportError as exc:
            raise HandTrackingError("MediaPipe is not installed. Run: pip install -r requirements.txt") from exc
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._backend = _LegacyBackend(mp, settings)
            self.backend_name = "legacy-solutions"
        else:
            self._backend = _TasksBackend(mp, settings, model_path or MODEL_PATH)
            self.backend_name = "tasks"
        log.info("Hand tracking backend: %s", self.backend_name)

    def process(self, bgr: np.ndarray, timestamp: Optional[float] = None) -> Optional[HandFrame]:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        ts_ms = int((time.monotonic() if timestamp is None else timestamp) * 1000)
        found = self._backend.detect(rgb, ts_ms)
        if found is None:
            return None
        arr, label, score = found
        return HandFrame(norm=arr, width=w, height=h, handedness=label, confidence=score)

    def close(self) -> None:
        self._backend.close()


# --------------------------------------------------------------------------- drawing
def draw_hand(frame: np.ndarray, hand: HandFrame, highlight: tuple[int, ...] = (THUMB_TIP, INDEX_TIP)) -> np.ndarray:
    """Draw all 21 landmarks and bones in place; highlight the given landmarks."""
    pts = np.round(hand.pts).astype(int)
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, tuple(pts[a]), tuple(pts[b]), BLUE, 2, cv2.LINE_AA)
    for i, (x, y) in enumerate(pts):
        if i in highlight:
            cv2.circle(frame, (int(x), int(y)), 10, CYAN, -1, cv2.LINE_AA)
            cv2.circle(frame, (int(x), int(y)), 12, WHITE, 2, cv2.LINE_AA)
        else:
            cv2.circle(frame, (int(x), int(y)), 4, WHITE, -1, cv2.LINE_AA)
    return frame


def draw_text(frame: np.ndarray, text: str, org: tuple[int, int], color=WHITE, scale: float = 0.6) -> None:
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


# --------------------------------------------------------------------------- worker
def _open_camera(index: int, width: int, height: int):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if platform.system() == "Windows" else cv2.VideoCapture(index)
    if cap is not None and cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


class CameraWorker:
    """Owns the single webcam and runs detection on a background thread.

    ``packets`` is a small queue; if the consumer is slow the oldest packet is dropped
    so the UI always sees the freshest frame. ``on_hand(hand, timestamp)`` runs in the
    worker thread each frame (used to run gesture recognition with minimal latency);
    its return value is attached to the packet as ``result``.
    """

    _instance_lock = threading.Lock()
    _active: Optional["CameraWorker"] = None

    def __init__(self, settings: Settings, *,
                 on_hand: Optional[Callable[[Optional[HandFrame], float], Any]] = None,
                 draw_overlay: bool = True,
                 capture_factory: Callable[[int, int, int], Any] = _open_camera,
                 detector_factory: Callable[[Settings], Any] = HandDetector,
                 max_failed_reads: int = 30, reconnect_delay: float = 1.0):
        self.settings = settings
        self.packets: "queue.Queue[TrackingPacket]" = queue.Queue(maxsize=2)
        self._on_hand = on_hand
        self._draw_overlay = draw_overlay
        self._capture_factory = capture_factory
        self._detector_factory = detector_factory
        self._max_failed_reads = max_failed_reads
        self._reconnect_delay = reconnect_delay
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.status = "stopped"
        self.last_error = ""

    # -- lifecycle
    def start(self) -> None:
        with CameraWorker._instance_lock:
            if CameraWorker._active is not None and CameraWorker._active._alive():
                raise RuntimeError("A camera worker is already running; stop it before starting another.")
            if self._alive():
                raise RuntimeError("This camera worker is already running.")
            self._stop.clear()
            self.last_error = ""
            self.status = "starting"
            self._thread = threading.Thread(target=self._run, name="CameraWorker", daemon=True)
            CameraWorker._active = self
            self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout)
        with CameraWorker._instance_lock:
            if CameraWorker._active is self and not self._alive():
                CameraWorker._active = None
        self.status = "stopped"

    def _alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def get_packet(self, timeout: float = 0.0) -> Optional[TrackingPacket]:
        try:
            return self.packets.get(timeout=timeout) if timeout else self.packets.get_nowait()
        except queue.Empty:
            return None

    # -- internals
    def _publish(self, packet: TrackingPacket) -> None:
        while True:
            try:
                self.packets.put_nowait(packet)
                return
            except queue.Full:
                try:
                    self.packets.get_nowait()
                except queue.Empty:
                    pass

    def _run(self) -> None:
        cap = None
        detector = None
        try:
            try:
                detector = self._detector_factory(self.settings)
            except Exception as exc:   # HandTrackingError or a broken install
                self._fail(str(exc))
                return
            fps, last = 0.0, time.monotonic()
            failed = 0
            while not self._stop.is_set():
                if cap is None:
                    cap = self._capture_factory(self.settings.camera_index, self.settings.frame_width, self.settings.frame_height)
                    if cap is None or not cap.isOpened():
                        self._reconnecting("Camera not available. Check that it is plugged in, allowed in Windows privacy settings, and not used by another app.")
                        if cap is not None:
                            cap.release()
                        cap = None
                        self._stop.wait(self._reconnect_delay)
                        continue
                    failed = 0
                    self.status = "running"
                    log.info("Camera %d opened", self.settings.camera_index)
                ok, frame = cap.read()
                if not ok or frame is None:
                    failed += 1
                    if failed >= self._max_failed_reads:
                        cap.release()
                        cap = None
                        self._reconnecting("Camera disconnected. Trying to reconnect...")
                        self._stop.wait(self._reconnect_delay)
                    else:
                        self._stop.wait(0.01)
                    continue
                failed = 0
                frame = cv2.flip(frame, 1)               # mirror so movement feels natural
                now = time.monotonic()
                try:
                    hand = detector.process(frame, now)
                    result = self._on_hand(hand, now) if self._on_hand else None
                except Exception as exc:
                    log.exception("Frame processing failed")
                    self._fail(f"Tracking error: {exc}")
                    return
                if self._draw_overlay and hand is not None:
                    draw_hand(frame, hand)
                dt = now - last
                last = now
                if dt > 0:
                    fps = 0.9 * fps + 0.1 * (1.0 / dt) if fps else 1.0 / dt
                self.status = "running"
                self._publish(TrackingPacket(frame, hand, now, fps, "running", "", result))
        finally:
            if cap is not None:
                cap.release()
            if detector is not None:
                try:
                    detector.close()
                except Exception:
                    log.exception("Detector close failed")
            if self.status not in ("error",):
                self.status = "stopped"
            log.info("Camera worker stopped")

    def _reconnecting(self, message: str) -> None:
        self.status = "reconnecting"
        self.last_error = message
        self._publish(TrackingPacket(None, None, time.monotonic(), 0.0, "reconnecting", message))

    def _fail(self, message: str) -> None:
        self.status = "error"
        self.last_error = message
        log.error(message)
        self._publish(TrackingPacket(None, None, time.monotonic(), 0.0, "error", message))
