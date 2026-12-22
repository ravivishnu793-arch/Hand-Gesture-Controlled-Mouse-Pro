import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_environment.py"


def load():
    spec = importlib.util.spec_from_file_location("check_environment", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CheckEnvironmentTests(unittest.TestCase):
    def test_gesture_engine_check_passes(self):
        mod = load()
        mod.check_gesture_engine()
        self.assertEqual(mod.results[-1][:2], ("PASS", "Gesture engine"))
        self.assertIn("7/7", mod.results[-1][2])

    def test_hand_model_check_reports_a_clear_result(self):
        mod = load()
        mod.check_hand_model()
        status, name, detail = mod.results[-1]
        self.assertEqual(name, "Hand tracking model")
        self.assertIn(status, ("PASS", "FAIL"))
        if status == "FAIL":                      # e.g. new MediaPipe without the model file
            self.assertTrue("hand_landmarker.task" in detail or "MediaPipe" in detail)

    def test_python_version_and_os_checks_run(self):
        mod = load()
        mod.check_os()
        mod.check_python()
        self.assertEqual([r[1] for r in mod.results], ["Operating system", "Python", "Virtual env"])

    def test_main_returns_nonzero_when_something_required_is_missing(self):
        mod = load()
        import sys
        from unittest import mock
        with mock.patch.object(sys, "argv", ["check_environment.py"]):
            with mock.patch.dict(sys.modules, {"cv2": None}):
                code = mod.main()
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
