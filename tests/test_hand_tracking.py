import time
import unittest
from pathlib import Path

import numpy as np

from config import Settings
from core.hand_tracking import (CYAN, CameraWorker, HandDetector, HandTrackingError, draw_hand)
from tests.hand_fixtures import W, H, make_hand, pose_move


class FakeCapture:
    """Yields frames; can be told to start failing (simulated unplug)."""
    instances = []

    def __init__(self, opened=True, fail_after=None):
        self.opened, self.fail_after, self.reads, self.released = opened, fail_after, 0, False
        FakeCapture.instances.append(self)

    def isOpened(self):
        return self.opened and not self.released

    def read(self):
        time.sleep(0.002)
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            return False, None
        frame = np.zeros((48, 64, 3), np.uint8)
        frame[0, 0] = (0, 0, 255)               # marker in the top-left corner
        return True, frame

    def release(self):
        self.released = True


class FakeDetector:
    def __init__(self, settings=None):
        self.closed = False
        self.calls = 0

    def process(self, frame, ts=None):
        self.calls += 1
        return make_hand(**pose_move())

    def close(self):
        self.closed = True


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class DrawingTests(unittest.TestCase):
    def test_hand_frame_pixel_coordinates(self):
        hand = make_hand(**pose_move())
        self.assertEqual(hand.pts.shape, (21, 2))
        self.assertAlmostEqual(float(hand.pts[0, 0]), hand.norm[0, 0] * W, places=2)
        self.assertAlmostEqual(float(hand.pts[0, 1]), hand.norm[0, 1] * H, places=2)

    def test_draw_hand_draws_landmarks_and_highlights_tips(self):
        frame = np.zeros((H, W, 3), np.uint8)
        hand = make_hand(**pose_move())
        draw_hand(frame, hand)
        self.assertGreater(int(frame.sum()), 0)
        for idx in (4, 8):                      # thumb and index fingertips are highlighted
            x, y = np.round(hand.pts[idx]).astype(int)
            self.assertEqual(tuple(int(v) for v in frame[y, x]), CYAN)
        x, y = np.round(hand.pts[12]).astype(int)   # ordinary landmark is not cyan
        self.assertNotEqual(tuple(int(v) for v in frame[y, x]), CYAN)


class DetectorTests(unittest.TestCase):
    def test_detector_without_model_gives_actionable_error_or_runs_on_blank(self):
        import mediapipe as mp
        if hasattr(mp, "solutions"):
            det = HandDetector(Settings())
            try:
                self.assertIsNone(det.process(np.zeros((480, 640, 3), np.uint8)))
            finally:
                det.close()
        else:
            with self.assertRaises(HandTrackingError) as ctx:
                HandDetector(Settings(), model_path=Path("/nonexistent/x.task"))
            self.assertIn("hand_landmarker.task", str(ctx.exception))


class CameraWorkerTests(unittest.TestCase):
    def setUp(self):
        FakeCapture.instances.clear()
        self.workers = []

    def tearDown(self):
        for w in self.workers:
            w.stop()

    def make(self, **kw):
        kw.setdefault("capture_factory", lambda i, w, h: FakeCapture())
        kw.setdefault("detector_factory", FakeDetector)
        kw.setdefault("reconnect_delay", 0.02)
        w = CameraWorker(Settings(), **kw)
        self.workers.append(w)
        return w

    def test_publishes_mirrored_frames_with_hand_and_callback_result(self):
        seen = []
        w = self.make(on_hand=lambda hand, ts: seen.append(ts) or "gesture-result")
        w.start()
        self.assertTrue(wait_for(lambda: not w.packets.empty()))
        pkt = w.get_packet(timeout=1.0)
        self.assertEqual(pkt.status, "running")
        self.assertIsNotNone(pkt.hand)
        self.assertEqual(pkt.result, "gesture-result")
        self.assertEqual(pkt.frame.shape, (48, 64, 3))
        self.assertEqual(tuple(pkt.frame[0, 63]), (0, 0, 255))   # marker moved to top-right: mirrored
        self.assertGreater(len(seen), 0)

    def test_queue_never_grows_beyond_limit(self):
        w = self.make()
        w.start()
        time.sleep(0.2)
        self.assertLessEqual(w.packets.qsize(), 2)

    def test_stop_releases_camera_and_detector(self):
        det = FakeDetector()
        w = self.make(detector_factory=lambda s: det)
        w.start()
        self.assertTrue(wait_for(lambda: FakeCapture.instances and FakeCapture.instances[0].reads > 2))
        w.stop()
        self.assertTrue(FakeCapture.instances[0].released)
        self.assertTrue(det.closed)
        self.assertEqual(w.status, "stopped")

    def test_only_one_worker_at_a_time(self):
        a, b = self.make(), self.make()
        a.start()
        with self.assertRaises(RuntimeError):
            b.start()
        a.stop()
        b.start()                                  # allowed once the first has fully stopped
        self.assertTrue(wait_for(lambda: b.status == "running"))

    def test_disconnect_reports_reconnecting_then_recovers(self):
        caps = iter([FakeCapture(fail_after=5), FakeCapture()])
        w = self.make(capture_factory=lambda i, ww, hh: next(caps), max_failed_reads=5)
        w.start()
        statuses = set()
        self.assertTrue(wait_for(lambda: statuses.add(w.status) or "reconnecting" in statuses))
        self.assertTrue(wait_for(lambda: w.status == "running" and w.packets.qsize() > 0 and len(FakeCapture.instances) >= 2))
        self.assertTrue(FakeCapture.instances[0].released)

    def test_camera_that_never_opens_reports_message_and_keeps_retrying(self):
        w = self.make(capture_factory=lambda i, ww, hh: FakeCapture(opened=False))
        w.start()
        self.assertTrue(wait_for(lambda: w.status == "reconnecting"))
        pkt = w.get_packet(timeout=1.0)
        self.assertIn("Camera", pkt.message)
        self.assertTrue(wait_for(lambda: len(FakeCapture.instances) > 1))    # retried

    def test_detector_failure_reports_error(self):
        def boom(settings):
            raise HandTrackingError("model missing")
        w = self.make(detector_factory=boom)
        w.start()
        self.assertTrue(wait_for(lambda: w.status == "error"))
        self.assertIn("model missing", w.last_error)
        self.assertEqual(w.get_packet(timeout=1.0).status, "error")

    def test_no_hand_still_publishes_frames(self):
        class NoHand(FakeDetector):
            def process(self, frame, ts=None):
                return None
        w = self.make(detector_factory=NoHand)
        w.start()
        self.assertTrue(wait_for(lambda: not w.packets.empty()))
        pkt = w.get_packet(timeout=1.0)
        self.assertIsNone(pkt.hand)
        self.assertEqual(pkt.status, "running")


if __name__ == "__main__":
    unittest.main()
