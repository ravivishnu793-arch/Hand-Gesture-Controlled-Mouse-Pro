import sys
import unittest
from unittest import mock

from config import Settings
from core.engine import AppEngine
from core.mouse_controller import DryRunBackend
from tests.fakes import FakeCapture, detector_for, make_fake_sr, wait_for
from tests.hand_fixtures import pose_fist, pose_left, pose_move, pose_palm


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.engines = []

    def tearDown(self):
        for e in self.engines:
            e.shutdown()

    def make(self, pose=None, settings=None, **kw):
        s = settings or Settings(test_mode=True, smoothing=0.0, fist_hold_ms=200, voice_enabled=True).validate()
        eng = AppEngine(s, capture_factory=FakeCapture, detector_factory=detector_for(pose), backend=DryRunBackend(),
                        **kw)
        self.engines.append(eng)
        return eng

    def snap_until(self, eng, cond, timeout=3.0):
        box = {}
        def check():
            box["s"] = eng.poll()
            return cond(box["s"])
        self.assertTrue(wait_for(check, timeout), f"condition not met; last snapshot: {box.get('s')}")
        return box["s"]

    def test_idle_snapshot_before_start(self):
        snap = self.make().poll()
        self.assertFalse(snap.tracking)
        self.assertEqual(snap.camera_status, "stopped")
        self.assertIsNone(snap.frame)
        self.assertEqual(snap.voice_status, "off")

    def test_tracking_publishes_frames_gesture_and_moves_cursor(self):
        eng = self.make(pose_move())
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.gesture == "move" and s.frame is not None)
        self.assertTrue(snap.tracking and snap.hand_detected)
        self.assertEqual(snap.camera_status, "running")
        self.assertGreater(snap.confidence, 0)
        self.assertTrue(wait_for(lambda: any(a.kind == "move" for a in eng.mouse.backend.log)))
        self.assertEqual(snap.mouse_status in ("moving", "idle"), True)

    def test_no_hand_reports_not_detected(self):
        eng = self.make(None)
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.camera_status == "running" and s.frame is not None)
        self.assertFalse(snap.hand_detected)
        self.assertEqual(eng.mouse.backend.log, [])

    def test_start_twice_keeps_one_worker(self):
        eng = self.make(pose_move())
        eng.start_tracking()
        first = eng._worker
        eng.start_tracking()
        self.assertIs(eng._worker, first)

    def test_stop_and_restart(self):
        eng = self.make(pose_move())
        eng.start_tracking()
        self.snap_until(eng, lambda s: s.frame is not None)
        eng.stop_tracking()
        snap = eng.poll()
        self.assertFalse(snap.tracking)
        self.assertEqual(snap.camera_status, "stopped")
        self.assertIsNone(snap.frame)
        eng.start_tracking()
        self.snap_until(eng, lambda s: s.frame is not None and s.tracking)

    def test_pause_blocks_mouse_and_resume_restores(self):
        eng = self.make(pose_move())
        eng.set_paused(True)
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.hand_detected)
        self.assertTrue(snap.paused)
        self.assertEqual(eng.mouse.backend.log, [])
        self.assertEqual(snap.mouse_status, "paused")
        self.assertFalse(eng.toggle_paused() is True)
        self.assertTrue(wait_for(lambda: any(a.kind == "move" for a in eng.mouse.backend.log)))

    def test_open_palm_is_reported_as_gesture_pause(self):
        eng = self.make(pose_palm())
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.gesture == "open_palm")
        self.assertTrue(snap.gesture_paused)
        self.assertEqual(eng.mouse.backend.log, [])

    def test_fist_hold_turns_control_off(self):
        eng = self.make(pose_fist())
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: not s.control_active)
        self.assertEqual(snap.mouse_status in ("inactive", "idle"), True)
        self.assertEqual(eng.mouse.backend.log, [])

    def test_pinch_clicks_once_in_test_mode(self):
        eng = self.make(pose_left())
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: any(a.kind == "left_click" for a in eng.mouse.backend.log)))
        import time; time.sleep(0.3)
        self.assertEqual(sum(1 for a in eng.mouse.backend.log if a.kind == "left_click"), 1)
        snap = self.snap_until(eng, lambda s: s.last_action != "")
        self.assertEqual(snap.last_action, "left click")

    def test_camera_error_surfaces_in_snapshot(self):
        def boom(settings):
            raise RuntimeError("model missing")
        eng = AppEngine(Settings(test_mode=True).validate(), capture_factory=FakeCapture, detector_factory=boom,
                        backend=DryRunBackend())
        self.engines.append(eng)
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.camera_status == "error")
        self.assertIn("model missing", snap.camera_message)

    def test_set_test_mode_toggles_backend_and_flags(self):
        eng = self.make()
        with mock.patch.dict(sys.modules, {"pyautogui": None}):
            ok, msg = eng.set_test_mode(False)
        self.assertFalse(ok)
        self.assertIn("pip install", msg)
        self.assertTrue(eng.settings.test_mode)               # unchanged on failure
        fake_pg = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": fake_pg}):
            ok, _ = eng.set_test_mode(False)
        self.assertTrue(ok)
        self.assertFalse(eng.settings.test_mode)
        self.assertFalse(eng.apps.dry_run)
        self.assertTrue(fake_pg.FAILSAFE)
        ok, _ = eng.set_test_mode(True)
        self.assertTrue(ok)
        self.assertIsInstance(eng.mouse.backend, DryRunBackend)
        self.assertTrue(eng.apps.dry_run)

    def test_missing_pyautogui_at_startup_falls_back_to_test_mode_with_warning(self):
        with mock.patch.dict(sys.modules, {"pyautogui": None}):
            eng = AppEngine(Settings(test_mode=False).validate(), capture_factory=FakeCapture,
                            detector_factory=detector_for(None))
        self.engines.append(eng)
        self.assertTrue(eng.settings.test_mode)
        self.assertTrue(eng.startup_warnings)
        self.assertIsInstance(eng.mouse.backend, DryRunBackend)

    def test_voice_commands_control_the_engine(self):
        sr = make_fake_sr(["pause control", "resume control", "pause control", "stop tracking", "quit application"])
        eng = self.make(pose_move(), sr_module=sr)
        eng.start_tracking()
        self.assertTrue(eng.start_voice())
        self.assertTrue(wait_for(eng.quit_requested.is_set))
        self.assertTrue(eng.paused)
        self.assertFalse(eng.tracking)

    def test_voice_start_tracking_command(self):
        eng = self.make(pose_move(), sr_module=make_fake_sr(["start tracking"]))
        eng.start_voice()
        self.assertTrue(wait_for(lambda: eng.tracking))

    def test_snapshot_exposes_pointer_and_hand_scale_for_calibration(self):
        eng = self.make(pose_move())
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.pointer is not None)
        self.assertEqual(len(snap.pointer), 2)
        self.assertTrue(0.0 < snap.hand_scale < 1.0)
        self.assertAlmostEqual(snap.hand_scale, 0.2, delta=0.02)        # fixture hand is 0.2 of the frame tall

    def test_no_pointer_without_a_hand(self):
        eng = self.make(None)
        eng.start_tracking()
        snap = self.snap_until(eng, lambda s: s.frame is not None)
        self.assertIsNone(snap.pointer)
        self.assertEqual(snap.hand_scale, 0.0)

    def test_calibration_blocks_the_mouse_and_starts_the_camera(self):
        eng = self.make(pose_move())
        eng.begin_calibration()
        self.assertTrue(eng.tracking and eng.calibrating)
        snap = self.snap_until(eng, lambda s: s.pointer is not None and s.calibrating)
        import time; time.sleep(0.2)
        self.assertEqual(eng.mouse.backend.log, [])                      # nothing moved
        eng.end_calibration()
        self.assertFalse(eng.tracking)                                   # we started it, so we stop it
        self.assertFalse(eng.calibrating)

    def test_calibration_leaves_tracking_running_if_it_was_already_on(self):
        eng = self.make(pose_move())
        eng.start_tracking()
        self.snap_until(eng, lambda s: s.gesture == "move")
        eng.begin_calibration()
        n = len(eng.mouse.backend.log)
        import time; time.sleep(0.2)
        self.assertEqual(len(eng.mouse.backend.log), n)
        eng.end_calibration()
        self.assertTrue(eng.tracking)
        eng.stop_tracking()

    def test_mouse_works_again_after_calibration(self):
        eng = self.make(pose_left())
        eng.start_tracking()
        eng.begin_calibration()
        import time; time.sleep(0.3)
        self.assertNotIn("left_click", [a.kind for a in eng.mouse.backend.log])
        eng.end_calibration()
        eng.stop_tracking()
        eng.start_tracking()
        self.assertTrue(wait_for(lambda: any(a.kind == "left_click" for a in eng.mouse.backend.log)))

    def test_shutdown_is_complete_and_idempotent(self):
        eng = self.make(pose_move(), sr_module=make_fake_sr([]))
        eng.start_tracking()
        eng.start_voice()
        self.snap_until(eng, lambda s: s.voice_status == "listening")
        eng.shutdown()
        eng.shutdown()
        self.assertFalse(eng.tracking)
        self.assertFalse(eng.voice.running)


if __name__ == "__main__":
    unittest.main()
