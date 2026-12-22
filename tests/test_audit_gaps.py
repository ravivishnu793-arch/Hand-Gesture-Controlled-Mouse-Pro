"""Tests for failure paths found uncovered during the Milestone 9 audit."""
import subprocess
import types
import unittest
from unittest import mock

from config import Settings
from core.app_controller import AppController
from core.engine import AppEngine
from core.mouse_controller import DryRunBackend
from core.voice_controller import Command, CommandKind, VoiceController, parse_command
from tests.fakes import FakeCapture, detector_for


def controller(run):
    return AppController(Settings().validate(), popen=lambda *a, **k: None, run=run, system=lambda: "Windows", dry_run=False)


class AppCloseFailureTests(unittest.TestCase):
    def test_explorer_close_failure_is_reported(self):
        res = controller(lambda *a, **k: types.SimpleNamespace(returncode=1)).close("explorer")
        self.assertFalse(res.ok)
        self.assertIn("File Explorer", res.message)

    def test_missing_windows_tool_is_reported(self):
        def run(*a, **k):
            raise FileNotFoundError()
        res = controller(run).close("notepad")
        self.assertFalse(res.ok)
        self.assertIn("taskkill", res.message)

    def test_timeout_is_reported_not_raised(self):
        def run(*a, **k):
            raise subprocess.TimeoutExpired("taskkill", 10)
        res = controller(run).close("paint")
        self.assertFalse(res.ok)
        self.assertIn("Paint", res.message)

    def test_supported_list(self):
        self.assertEqual(controller(None).supported, ["notepad", "calculator", "paint", "explorer"])


class EngineShutdownContainmentTests(unittest.TestCase):
    def test_shutdown_survives_failures_in_voice_and_tracking_stop(self):
        eng = AppEngine(Settings(test_mode=True).validate(), capture_factory=FakeCapture,
                        detector_factory=detector_for(None), backend=DryRunBackend())
        eng.voice.stop = mock.Mock(side_effect=RuntimeError("voice exploded"))
        eng.stop_tracking = mock.Mock(side_effect=RuntimeError("camera exploded"))
        with self.assertLogs("core.engine", level="ERROR") as logs:
            eng.shutdown()                                   # must not raise
        text = "\n".join(logs.output)
        self.assertIn("voice stop failed", text)
        self.assertIn("tracking stop failed", text)
        eng.stop_tracking.assert_called_once()               # tracking is still stopped even if voice failed


class VoiceMiscTests(unittest.TestCase):
    def test_command_labels(self):
        self.assertEqual(Command(CommandKind.OPEN_APP, "explorer").label(), "open File Explorer")
        self.assertEqual(Command(CommandKind.CLOSE_APP, "notepad").label(), "close Notepad")
        self.assertEqual(Command(CommandKind.SCROLL_UP).label(), "scroll up")

    def test_listener_without_dispatcher_just_reports_the_recognized_command(self):
        v = VoiceController(Settings(voice_enabled=True).validate(), dispatcher=None)
        v._handle_text("open paint")
        kinds = [(e.kind, e.text) for e in v.recent()]
        self.assertEqual(kinds, [("heard", "open paint"), ("command", "open Paint")])
        v._handle_text("format my disk")
        self.assertEqual(v.recent()[-1].kind, "unrecognized")
        self.assertIsNotNone(parse_command("open paint"))


class ConfigRepairTests(unittest.TestCase):
    def test_non_numeric_region_values_are_repaired(self):
        s = Settings(region_left="a", region_top=None, region_right=True, region_bottom=[1]).validate()
        d = Settings().validate()
        self.assertEqual((s.region_left, s.region_top, s.region_right, s.region_bottom),
                         (d.region_left, d.region_top, d.region_right, d.region_bottom))

    def test_invalid_microphone_index_becomes_default(self):
        for bad in (-1, "1", True, 2.5):
            self.assertIsNone(Settings(microphone_index=bad).validate().microphone_index, bad)
        self.assertEqual(Settings(microphone_index=3).validate().microphone_index, 3)

    def test_bool_is_not_accepted_as_a_number(self):
        self.assertEqual(Settings(sensitivity=True).validate().sensitivity, 1.0)


if __name__ == "__main__":
    unittest.main()
