import sys
import types
import unittest
from unittest import mock

import main as app_main
from config import Settings


class FakeInstance:
    acquired = True
    def acquire(self): return type(self).acquired
    def release(self): type(self).released = True


class MainTests(unittest.TestCase):
    def setUp(self):
        FakeInstance.acquired, FakeInstance.released = True, False
        patches = [mock.patch("main.setup_logging", return_value=None), mock.patch("main.install_excepthooks"),
                   mock.patch("main.SingleInstance", FakeInstance)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, argv, settings=None):
        seen = {}
        def run_dashboard(s):
            seen["settings"] = s
            return 0
        fake = types.SimpleNamespace(run_dashboard=run_dashboard)
        with mock.patch.dict(sys.modules, {"dashboard.main_window": fake}):
            with mock.patch("main.load_settings", return_value=settings or Settings(test_mode=False).validate()):
                code = app_main.main(argv)
        return code, seen

    def test_missing_dashboard_dependency_gives_clear_message(self):
        with mock.patch.dict(sys.modules, {"customtkinter": None, "dashboard.main_window": None}):
            with mock.patch("builtins.print") as printed:
                code = app_main.main([])
        self.assertEqual(code, 1)
        self.assertIn("pip install -r requirements.txt", " ".join(str(c.args[0]) for c in printed.call_args_list))

    def test_test_mode_flag_is_passed_to_the_dashboard(self):
        code, seen = self.run_main(["--test-mode"])
        self.assertEqual(code, 0)
        self.assertTrue(seen["settings"].test_mode)

    def test_real_mode_is_default(self):
        _, seen = self.run_main([])
        self.assertFalse(seen["settings"].test_mode)

    def test_camera_index_flag(self):
        _, seen = self.run_main(["--camera-index", "2"])
        self.assertEqual(seen["settings"].camera_index, 2)
        _, seen = self.run_main(["--camera-index", "99"])
        self.assertEqual(seen["settings"].camera_index, 10)          # clamped by validation

    def test_second_copy_is_refused_and_does_not_start_dashboard(self):
        FakeInstance.acquired = False
        with mock.patch("builtins.print") as printed:
            code, seen = self.run_main([])
        self.assertEqual(code, 2)
        self.assertNotIn("settings", seen)
        self.assertIn("already running", str(printed.call_args_list[0].args[0]))

    def test_instance_lock_is_released_after_the_dashboard_exits(self):
        self.run_main([])
        self.assertTrue(FakeInstance.released)

    def test_instance_lock_is_released_even_if_the_dashboard_crashes(self):
        def boom(s):
            raise RuntimeError("ui exploded")
        fake = types.SimpleNamespace(run_dashboard=boom)
        with mock.patch.dict(sys.modules, {"dashboard.main_window": fake}):
            with self.assertRaises(RuntimeError):
                app_main.main([])
        self.assertTrue(FakeInstance.released)

    def test_check_runs_the_environment_script(self):
        with mock.patch("main.subprocess.call", return_value=0) as call:
            self.assertEqual(app_main.main(["--check", "--camera"]), 0)
        argv = call.call_args.args[0]
        self.assertTrue(argv[1].endswith("check_environment.py"))
        self.assertIn("--camera", argv)

    def test_check_does_not_take_the_instance_lock(self):
        FakeInstance.acquired = False
        with mock.patch("main.subprocess.call", return_value=0):
            self.assertEqual(app_main.main(["--check"]), 0)


if __name__ == "__main__":
    unittest.main()
