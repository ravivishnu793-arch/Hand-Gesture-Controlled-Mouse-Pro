"""End-to-end scenarios: fake camera/detector/microphone -> real engine, gestures, mouse, voice, apps."""
import sys
import threading
import time
import types
import unittest
from unittest import mock

import numpy as np

from config import Settings
from core.engine import AppEngine
from core.mouse_controller import DryRunBackend, FailSafeTriggered
from dashboard.viewmodel import home_tiles
from tests.fakes import PoseDetector, detector_for, make_fake_sr, wait_for
from tests.hand_fixtures import make_hand, pose_left, pose_move


class TrackedCapture:
    """Webcam stand-in that records every instance, and can unplug itself after N reads."""
    instances: list = []

    def __init__(self, fail_after=None):
        self.fail_after, self.reads, self.released = fail_after, 0, False
        TrackedCapture.instances.append(self)

    def isOpened(self): return not self.released

    def read(self):
        time.sleep(0.003)
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            return False, None
        return True, np.zeros((48, 64, 3), np.uint8)

    def release(self): self.released = True


def settings(**kw):
    base = dict(test_mode=True, smoothing=0.0, voice_enabled=True, click_cooldown_ms=300)
    base.update(kw)
    return Settings(**base).validate()


class IntegrationBase(unittest.TestCase):
    def setUp(self):
        TrackedCapture.instances.clear()
        self.engines = []

    def tearDown(self):
        for e in self.engines:
            e.shutdown()

    def engine(self, pose=None, s=None, capture=None, detector=None, backend="dry", **kw):
        """backend="dry" -> DryRunBackend; backend=None -> let the engine build the real (PyAutoGUI) backend."""
        eng = AppEngine(s or settings(), capture_factory=capture or (lambda i, w, h: TrackedCapture()),
                        detector_factory=detector or detector_for(pose),
                        backend=DryRunBackend() if backend == "dry" else backend, **kw)
        self.engines.append(eng)
        return eng

    def until(self, eng, cond, timeout=4.0):
        box = {}
        def check():
            box["s"] = eng.poll()
            return cond(box["s"])
        self.assertTrue(wait_for(check, timeout), f"timed out; last snapshot {box.get('s')}")
        return box["s"]

    @staticmethod
    def kinds(eng):
        return [a.kind for a in eng.mouse.backend.log]


class CameraRecoveryTests(IntegrationBase):
    def test_unplugged_camera_is_reported_then_tracking_resumes(self):
        caps = iter([TrackedCapture(fail_after=15), TrackedCapture(), TrackedCapture()])
        eng = self.engine(pose_move(), capture=lambda i, w, h: next(caps))
        eng.start_tracking()
        self.until(eng, lambda s: s.gesture == "move")
        snap = self.until(eng, lambda s: s.camera_status == "reconnecting", timeout=5)
        tile = {t.key: t for t in home_tiles(snap, True)}["camera"]
        self.assertEqual((tile.value, tile.level), ("Reconnecting...", "warn"))
        self.assertIn("disconnected", snap.camera_message.lower())
        moves_while_down = self.kinds(eng).count("move")
        time.sleep(0.2)
        self.assertEqual(self.kinds(eng).count("move"), moves_while_down)       # nothing happens while the camera is gone
        snap = self.until(eng, lambda s: s.camera_status == "running" and s.frame is not None, timeout=6)
        self.assertTrue(TrackedCapture.instances[0].released)                    # old handle was freed
        self.assertEqual(len([c for c in TrackedCapture.instances if c.reads and not c.released]), 1)   # exactly one live camera
        self.assertTrue(snap.tracking)


class FailsafeTests(IntegrationBase):
    def test_failsafe_stops_control_everywhere_and_restart_recovers(self):
        class Tripwire(DryRunBackend):
            trip = False
            def move_to(self, x, y):
                if Tripwire.trip:
                    raise FailSafeTriggered()
                super().move_to(x, y)
        class Wobble(PoseDetector):                          # a hand that keeps moving, so the cursor keeps moving
            n = 0
            def process(self, frame, ts=None):
                Wobble.n += 1
                return make_hand(**pose_move(), dx=0.3 if (Wobble.n // 4) % 2 else 0.0)
        eng = self.engine(None, detector=Wobble, backend=Tripwire())
        eng.start_tracking()
        self.until(eng, lambda s: s.mouse_status == "moving")
        Tripwire.trip = True
        # camera keeps running, but the mouse is halted
        snap = self.until(eng, lambda s: s.mouse_status == "halted")
        tile = {t.key: t for t in home_tiles(snap, True)}["mouse"]
        self.assertEqual((tile.value, tile.level), ("Stopped by failsafe", "bad"))
        self.assertTrue(snap.tracking)
        before = len(eng.mouse.backend.log)
        self.assertFalse(eng.mouse.click())                                      # voice/buttons are halted too
        time.sleep(0.15)
        self.assertEqual(len(eng.mouse.backend.log), before)
        Tripwire.trip = False
        eng.stop_tracking()
        eng.start_tracking()                                                     # restarting resumes control
        self.until(eng, lambda s: s.mouse_status == "moving")


class VoiceAndGesturesTogetherTests(IntegrationBase):
    def test_voice_clicks_while_gestures_drive_the_cursor(self):
        sr = make_fake_sr(["left click"] * 25 + ["scroll up", "double click", "right click"])
        eng = self.engine(pose_move(), sr_module=sr)
        eng.start_tracking()
        eng.start_voice()
        self.assertTrue(wait_for(lambda: self.kinds(eng).count("left_click") == 25, 6))
        self.assertTrue(wait_for(lambda: {"scroll", "double_click", "right_click"} <= set(self.kinds(eng)), 3))
        self.assertGreater(self.kinds(eng).count("move"), 0)
        self.assertTrue(eng.tracking and eng.voice.running)
        hist = [e for e in eng.voice.recent() if e.kind == "command"]
        self.assertTrue(all(e.ok for e in hist))

    def test_spoken_app_commands_never_launch_anything_in_test_mode(self):
        launched = []
        eng = self.engine(None, sr_module=make_fake_sr(["open notepad", "close calculator", "open cmd"]),
                          popen=lambda *a, **k: launched.append(a), run=lambda *a, **k: launched.append(a),
                          system=lambda: "Windows")
        eng.start_voice()
        self.assertTrue(wait_for(lambda: len(eng.apps.log) == 2))
        self.assertTrue(wait_for(lambda: any(e.kind == "unrecognized" for e in eng.voice.recent())))
        self.assertEqual(launched, [])
        self.assertEqual(eng.apps.log, [("open", "notepad"), ("close", "calculator")])

    def test_real_mode_launch_uses_allow_listed_constant_commands_only(self):
        launched = []
        s = settings(test_mode=False)
        fake_pg = types.SimpleNamespace(FAILSAFE=False, PAUSE=1, FailSafeException=type("F", (Exception,), {}),
                                        size=lambda: (1920, 1080), moveTo=lambda x, y: None,
                                        click=lambda button="left": None, doubleClick=lambda: None, scroll=lambda n: None)
        with mock.patch.dict(sys.modules, {"pyautogui": fake_pg}):
            eng = self.engine(None, s=s, backend=None, sr_module=make_fake_sr(["open notepad", "open paint now"]),
                              popen=lambda argv, **k: launched.append(argv), system=lambda: "Windows")
        eng.start_voice()
        self.assertTrue(wait_for(lambda: len(launched) == 2))
        self.assertEqual(launched, [["notepad.exe"], ["mspaint.exe"]])
        self.assertTrue(fake_pg.FAILSAFE)


class RealBackendWiringTests(IntegrationBase):
    def test_gestures_reach_pyautogui_when_not_in_test_mode(self):
        calls = []
        fake_pg = types.SimpleNamespace(
            FAILSAFE=False, PAUSE=1, FailSafeException=type("F", (Exception,), {}), size=lambda: (1920, 1080),
            moveTo=lambda x, y: calls.append(("moveTo", x, y)), click=lambda button="left": calls.append(("click", button)),
            doubleClick=lambda: calls.append(("doubleClick",)), scroll=lambda n: calls.append(("scroll", n)))
        with mock.patch.dict(sys.modules, {"pyautogui": fake_pg}):
            eng = self.engine(pose_move(), s=settings(test_mode=False), backend=None)
        self.assertTrue(fake_pg.FAILSAFE)
        self.assertEqual(fake_pg.PAUSE, 0)
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: any(c[0] == "moveTo" for c in calls)))
        x, y = next((c[1], c[2]) for c in calls if c[0] == "moveTo")
        self.assertTrue(2 <= x <= 1917 and 2 <= y <= 1077)
        eng.stop_tracking()
        self.assertFalse(any(c[0] == "click" for c in calls))                     # pointing alone never clicks

    def test_pinch_clicks_the_real_backend_exactly_once(self):
        calls = []
        fake_pg = types.SimpleNamespace(
            FAILSAFE=False, PAUSE=1, FailSafeException=type("F", (Exception,), {}), size=lambda: (1920, 1080),
            moveTo=lambda x, y: None, click=lambda button="left": calls.append(button),
            doubleClick=lambda: None, scroll=lambda n: None)
        with mock.patch.dict(sys.modules, {"pyautogui": fake_pg}):
            eng = self.engine(pose_left(), s=settings(test_mode=False), backend=None)
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: calls == ["left"]))
        time.sleep(0.4)
        self.assertEqual(calls, ["left"])


class LiveSettingsTests(IntegrationBase):
    def test_sensitivity_change_applies_to_the_running_engine(self):
        s = settings(sensitivity=1.0)
        eng = self.engine(pose_move(), s=s)
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: eng.mouse.backend.pos != (960, 540) and "move" in self.kinds(eng)))
        time.sleep(0.1)
        w, h = eng.mouse.backend.size()
        p1 = eng.mouse.backend.pos
        s.sensitivity = 2.0
        s.validate()
        self.assertTrue(wait_for(lambda: eng.mouse.backend.pos != p1))
        p2 = eng.mouse.backend.pos
        cx = (w - 1) / 2
        self.assertGreater(abs(p2[0] - cx) + abs(p2[1] - (h - 1) / 2), abs(p1[0] - cx) + abs(p1[1] - (h - 1) / 2))

    def test_disabling_a_gesture_takes_effect_immediately(self):
        s = settings()
        s.gesture_enabled["left_click"] = False
        eng = self.engine(pose_left(), s=s)
        eng.start_tracking()
        time.sleep(0.4)
        self.assertNotIn("left_click", self.kinds(eng))
        s.gesture_enabled["left_click"] = True                                   # re-enable: next pinch works
        eng.stop_tracking()
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: "left_click" in self.kinds(eng)))

    def test_cooldown_setting_is_honoured_between_pinches(self):
        class Toggler(PoseDetector):
            n = 0
            def process(self, frame, ts=None):
                Toggler.n += 1
                phase = (Toggler.n // 6) % 2                                      # pinch for ~6 frames, release for ~6
                return make_hand(**(pose_left() if phase == 1 else pose_move()))
        s = settings(click_cooldown_ms=2000)
        eng = self.engine(None, s=s, detector=Toggler)
        eng.start_tracking()
        time.sleep(1.0)
        self.assertEqual(self.kinds(eng).count("left_click"), 1)                 # many pinches, one click inside the cooldown


class FaultInjectionTests(IntegrationBase):
    def test_detector_crash_is_reported_and_tracking_can_be_restarted(self):
        class Flaky(PoseDetector):
            calls = 0
            def process(self, frame, ts=None):
                Flaky.calls += 1
                if Flaky.calls == 5:
                    raise RuntimeError("inference exploded")
                return super().process(frame, ts)
        Flaky.pose = pose_move()
        eng = self.engine(None, detector=Flaky)
        eng.start_tracking()
        snap = self.until(eng, lambda s: s.camera_status == "error")
        self.assertIn("inference exploded", snap.camera_message)
        self.assertFalse(snap.tracking)                                          # worker ended; Start becomes available
        self.assertTrue(TrackedCapture.instances[0].released)
        eng.start_tracking()
        self.until(eng, lambda s: s.camera_status == "running" and s.gesture == "move")

    def test_hand_disappearing_stops_all_mouse_activity(self):
        class Gone(PoseDetector):
            visible = True
            def process(self, frame, ts=None):
                return make_hand(**pose_move()) if Gone.visible else None
        eng = self.engine(None, detector=Gone)
        eng.start_tracking()
        self.until(eng, lambda s: s.gesture == "move")
        Gone.visible = False
        snap = self.until(eng, lambda s: not s.hand_detected)
        n = len(eng.mouse.backend.log)
        time.sleep(0.2)
        self.assertEqual(len(eng.mouse.backend.log), n)
        self.assertIn(snap.mouse_status, ("idle", "paused"))


class ResourceHygieneTests(IntegrationBase):
    @staticmethod
    def app_threads():
        return [t for t in threading.enumerate() if t.name in ("CameraWorker", "VoiceController") and t.is_alive()]

    def test_repeated_start_stop_leaks_nothing(self):
        eng = self.engine(pose_move())
        for _ in range(12):
            eng.start_tracking()
            self.until(eng, lambda s: s.frame is not None)
            eng.stop_tracking()
        self.assertEqual(len(TrackedCapture.instances), 12)
        self.assertTrue(all(c.released for c in TrackedCapture.instances))
        self.assertEqual([t for t in self.app_threads() if t.name == "CameraWorker"], [])

    def test_shutdown_while_everything_is_running_ends_all_threads(self):
        eng = self.engine(pose_move(), sr_module=make_fake_sr([]))
        eng.start_tracking()
        eng.start_voice()
        self.until(eng, lambda s: s.voice_status == "listening" and s.frame is not None)
        started = time.time()
        eng.shutdown()
        self.assertLess(time.time() - started, 3)
        self.assertEqual(self.app_threads(), [])
        self.assertTrue(all(c.released for c in TrackedCapture.instances))

    def test_only_one_camera_is_ever_open(self):
        eng = self.engine(pose_move())
        eng.start_tracking()
        eng.start_tracking()
        eng.start_tracking()
        self.until(eng, lambda s: s.frame is not None)
        self.assertEqual(len(TrackedCapture.instances), 1)

    def test_idle_engine_uses_no_threads(self):
        before = threading.active_count()
        eng = self.engine(pose_move())
        eng.poll()
        self.assertEqual(threading.active_count(), before)


if __name__ == "__main__":
    unittest.main()
