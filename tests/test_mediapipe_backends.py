"""Exercises our MediaPipe wrapper code against fake `mediapipe` modules.

This proves OUR conversion logic (landmark arrays, handedness, RGB conversion, timestamps, error
messages). It cannot prove the real MediaPipe behaves the same - that needs the real package.
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from config import Settings
from core.hand_tracking import HandDetector, HandTrackingError


def fake_landmarks(offset=0.0):
    return [types.SimpleNamespace(x=0.01 * i + offset, y=0.02 * i, z=-0.001 * i) for i in range(21)]


class FakeHands:
    instances = []
    def __init__(self, **kwargs):
        self.kwargs, self.closed, self.seen_rgb = kwargs, False, None
        self.result = None
        FakeHands.instances.append(self)
    def process(self, rgb):
        self.seen_rgb = rgb
        return self.result
    def close(self):
        self.closed = True


def legacy_mp():
    hands_mod = types.SimpleNamespace(Hands=FakeHands)
    return types.SimpleNamespace(solutions=types.SimpleNamespace(hands=hands_mod))


class LegacyBackendTests(unittest.TestCase):
    def setUp(self):
        FakeHands.instances.clear()

    def detector(self, **settings):
        with mock.patch.dict(sys.modules, {"mediapipe": legacy_mp()}):
            return HandDetector(Settings(**settings).validate())

    def test_uses_legacy_backend_with_settings_thresholds(self):
        det = self.detector(min_detection_confidence=0.8, min_tracking_confidence=0.55)
        self.assertEqual(det.backend_name, "legacy-solutions")
        kw = FakeHands.instances[0].kwargs
        self.assertEqual(kw["max_num_hands"], 1)
        self.assertEqual(kw["model_complexity"], 0)                 # fastest model: keeps CPU low
        self.assertAlmostEqual(kw["min_detection_confidence"], 0.8)
        self.assertAlmostEqual(kw["min_tracking_confidence"], 0.55)
        self.assertFalse(kw["static_image_mode"])

    def test_converts_landmarks_handedness_and_frame_size(self):
        det = self.detector()
        FakeHands.instances[0].result = types.SimpleNamespace(
            multi_hand_landmarks=[types.SimpleNamespace(landmark=fake_landmarks())],
            multi_handedness=[types.SimpleNamespace(classification=[types.SimpleNamespace(label="Left", score=0.91)])])
        hand = det.process(np.zeros((480, 640, 3), np.uint8))
        self.assertEqual(hand.norm.shape, (21, 3))
        self.assertEqual(hand.norm.dtype, np.float32)
        self.assertAlmostEqual(float(hand.norm[5, 0]), 0.05, places=5)
        self.assertAlmostEqual(float(hand.norm[5, 1]), 0.10, places=5)
        self.assertEqual((hand.width, hand.height), (640, 480))
        self.assertEqual(hand.handedness, "Left")
        self.assertAlmostEqual(hand.confidence, 0.91, places=5)
        self.assertAlmostEqual(float(hand.pts[5, 0]), 0.05 * 640, places=2)       # pixel scaling is per axis

    def test_no_hand_returns_none(self):
        det = self.detector()
        FakeHands.instances[0].result = types.SimpleNamespace(multi_hand_landmarks=None, multi_handedness=None)
        self.assertIsNone(det.process(np.zeros((48, 64, 3), np.uint8)))

    def test_missing_handedness_is_tolerated(self):
        det = self.detector()
        FakeHands.instances[0].result = types.SimpleNamespace(
            multi_hand_landmarks=[types.SimpleNamespace(landmark=fake_landmarks())], multi_handedness=None)
        hand = det.process(np.zeros((48, 64, 3), np.uint8))
        self.assertEqual((hand.handedness, hand.confidence), ("", 0.0))

    def test_frame_is_converted_from_bgr_to_rgb(self):
        det = self.detector()
        FakeHands.instances[0].result = types.SimpleNamespace(multi_hand_landmarks=None, multi_handedness=None)
        frame = np.zeros((4, 4, 3), np.uint8)
        frame[0, 0] = (1, 2, 3)                                                    # B, G, R
        det.process(frame)
        self.assertEqual(tuple(FakeHands.instances[0].seen_rgb[0, 0]), (3, 2, 1))

    def test_close_releases_the_model(self):
        det = self.detector()
        det.close()
        self.assertTrue(FakeHands.instances[0].closed)


class FakeTasksLandmarker:
    instances = []
    def __init__(self, options):
        self.options, self.timestamps, self.closed, self.result = options, [], False, None
        FakeTasksLandmarker.instances.append(self)
    @classmethod
    def create_from_options(cls, options):
        return cls(options)
    def detect_for_video(self, image, timestamp_ms):
        self.timestamps.append(timestamp_ms)
        self.last_image = image
        return self.result
    def close(self):
        self.closed = True


def tasks_modules():
    class Image:
        def __init__(self, image_format, data):
            self.image_format, self.data = image_format, data
    mp = types.ModuleType("mediapipe")
    mp.Image = Image
    mp.ImageFormat = types.SimpleNamespace(SRGB="SRGB")                              # note: no `solutions` attribute
    tasks = types.ModuleType("mediapipe.tasks")
    py = types.ModuleType("mediapipe.tasks.python")
    py.BaseOptions = lambda model_asset_path: types.SimpleNamespace(model_asset_path=model_asset_path)
    vision = types.ModuleType("mediapipe.tasks.python.vision")
    vision.RunningMode = types.SimpleNamespace(VIDEO="VIDEO")
    vision.HandLandmarkerOptions = lambda **kw: types.SimpleNamespace(**kw)
    vision.HandLandmarker = FakeTasksLandmarker
    tasks.python, py.vision = py, vision
    return {"mediapipe": mp, "mediapipe.tasks": tasks, "mediapipe.tasks.python": py,
            "mediapipe.tasks.python.vision": vision}


class TasksBackendTests(unittest.TestCase):
    def setUp(self):
        FakeTasksLandmarker.instances.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.model = Path(self.tmp.name) / "hand_landmarker.task"
        self.model.write_bytes(b"fake model")

    def tearDown(self):
        self.tmp.cleanup()

    def detector(self, **kw):
        with mock.patch.dict(sys.modules, tasks_modules()):
            return HandDetector(Settings(**kw).validate(), model_path=self.model)

    def test_falls_back_to_tasks_when_solutions_api_is_missing(self):
        det = self.detector(min_detection_confidence=0.75)
        self.assertEqual(det.backend_name, "tasks")
        opts = FakeTasksLandmarker.instances[0].options
        self.assertEqual(opts.base_options.model_asset_path, str(self.model))
        self.assertEqual(opts.num_hands, 1)
        self.assertEqual(opts.running_mode, "VIDEO")
        self.assertAlmostEqual(opts.min_hand_detection_confidence, 0.75)

    def test_missing_model_file_gives_actionable_error(self):
        with mock.patch.dict(sys.modules, tasks_modules()):
            with self.assertRaises(HandTrackingError) as ctx:
                HandDetector(Settings().validate(), model_path=Path(self.tmp.name) / "nope.task")
        text = str(ctx.exception)
        self.assertIn("hand_landmarker.task", text)
        self.assertIn("https://", text)

    def test_converts_results_and_keeps_timestamps_strictly_increasing(self):
        det = self.detector()
        lm = FakeTasksLandmarker.instances[0]
        lm.result = types.SimpleNamespace(hand_landmarks=[fake_landmarks()],
                                          handedness=[[types.SimpleNamespace(category_name="Right", score=0.88)]])
        frame = np.zeros((120, 160, 3), np.uint8)
        hand = det.process(frame, timestamp=5.000)
        det.process(frame, timestamp=5.000)                                           # same millisecond again
        det.process(frame, timestamp=4.000)                                           # clock went backwards
        self.assertEqual(hand.handedness, "Right")
        self.assertAlmostEqual(hand.confidence, 0.88, places=5)
        self.assertEqual((hand.width, hand.height), (160, 120))
        ts = lm.timestamps
        self.assertTrue(all(b > a for a, b in zip(ts, ts[1:])), ts)
        self.assertEqual(lm.last_image.image_format, "SRGB")
        self.assertTrue(lm.last_image.data.flags["C_CONTIGUOUS"])

    def test_no_hand_and_close(self):
        det = self.detector()
        lm = FakeTasksLandmarker.instances[0]
        lm.result = types.SimpleNamespace(hand_landmarks=[], handedness=[])
        self.assertIsNone(det.process(np.zeros((48, 64, 3), np.uint8)))
        det.close()
        self.assertTrue(lm.closed)


class MissingPackageTests(unittest.TestCase):
    def test_mediapipe_not_installed_is_reported(self):
        with mock.patch.dict(sys.modules, {"mediapipe": None}):
            with self.assertRaises(HandTrackingError) as ctx:
                HandDetector(Settings().validate())
        self.assertIn("pip install", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
