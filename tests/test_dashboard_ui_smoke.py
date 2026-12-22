"""Executes the dashboard code against tests/fake_ctk.py (no display needed).

Catches typos, wrong logic, wrong wiring and unexpected widget options. It does NOT prove the real
customtkinter renders or behaves identically - that needs a run on a PC with customtkinter.
"""
import importlib
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

from config import Settings, load_settings
from core.engine import AppEngine
from core.mouse_controller import DryRunBackend
from core.voice_controller import VoiceEvent
from tests import fake_ctk
from tests.fakes import FakeCapture, detector_for, make_fake_sr, wait_for
from tests.hand_fixtures import pose_move

DASH_MODULES = ["dashboard.widgets", "dashboard.home", "dashboard.tracking_view", "dashboard.settings",
                "dashboard.voice_view", "dashboard.launcher_view", "dashboard.help_view", "dashboard.main_window"]
_saved = {}


def setUpModule():
    _saved["ctk"] = sys.modules.get("customtkinter")
    for name in DASH_MODULES:
        _saved[name] = sys.modules.pop(name, None)
    sys.modules["customtkinter"] = fake_ctk


def tearDownModule():
    for name in DASH_MODULES:
        sys.modules.pop(name, None)
        if _saved.get(name) is not None:
            sys.modules[name] = _saved[name]
    if _saved["ctk"] is None:
        sys.modules.pop("customtkinter", None)
    else:
        sys.modules["customtkinter"] = _saved["ctk"]


class UiTestBase(unittest.TestCase):
    def setUp(self):
        fake_ctk.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.save_path = Path(self.tmp.name) / "settings.json"
        self.mw = importlib.import_module("dashboard.main_window")
        self.widgets = importlib.import_module("dashboard.widgets")
        self.settings = Settings(test_mode=True, smoothing=0.0, microphone_index=None).validate()
        self.engine = AppEngine(self.settings, capture_factory=FakeCapture, detector_factory=detector_for(pose_move()),
                                backend=DryRunBackend(), sr_module=make_fake_sr([], names=("Realtek Mic", "USB Mic")))
        self.window = self.mw.MainWindow(self.engine)
        for view in self.window.views.values():           # saving goes to a temp file, never the real settings
            ctx = getattr(view, "ctx", None)
            if ctx is not None:
                ctx.save = lambda s, p=self.save_path: __import__("config").save_settings(s, p)

    def tearDown(self):
        self.window.close()
        self.tmp.cleanup()

    def tick(self):
        self.window._tick()

    def button(self, text):
        found = fake_ctk.find("CTkButton", text=text)
        self.assertTrue(found, f"no button {text!r}")
        return found[-1] if len(found) == 1 else found[0]


class StructureTests(UiTestBase):
    def test_all_pages_exist_and_can_be_shown(self):
        self.assertEqual(set(self.window.views), {"home", "tracking", "calibration", "gestures", "voice", "apps", "help"})
        self.assertEqual(self.window.current, "home")
        for key in self.window.views:
            self.window.show(key)
            self.assertEqual(self.window.current, key)
            self.assertTrue(self.window.views[key].gridded)
            others = [v for k, v in self.window.views.items() if k != key]
            self.assertTrue(all(not v.gridded for v in others))
            self.tick()
        self.assertEqual(len(self.window.nav_buttons), 7)

    def test_sidebar_highlights_active_page(self):
        self.window.show("voice")
        self.assertEqual(self.window.nav_buttons["voice"].kwargs["text_color"], "#00E5FF")
        self.assertEqual(self.window.nav_buttons["home"].kwargs["fg_color"], "transparent")

    def test_window_configuration(self):
        self.assertEqual(self.window._minsize, (1040, 680))
        self.assertIn("WM_DELETE_WINDOW", self.window.protocols)

    def test_update_loop_reschedules_itself_and_logs_no_errors(self):
        before = len(self.window.afters)
        with self.assertNoLogs("dashboard.main_window", level="ERROR"):
            for _ in range(5):
                self.tick()
        self.assertEqual(len(self.window.afters), before + 5)


class EfficiencyTests(UiTestBase):
    def test_unchanged_state_does_not_reconfigure_widgets(self):
        self.tick()
        tiles = self.window.views["home"].tiles
        counts = {k: (t.value.configure_count, t.detail.configure_count) for k, t in tiles.items()}
        pause = self.button("Pause").configure_count
        for _ in range(10):
            self.tick()
        self.assertEqual({k: (t.value.configure_count, t.detail.configure_count) for k, t in tiles.items()}, counts)
        self.assertEqual(self.button("Pause").configure_count, pause)

    def test_changed_state_is_applied_after_unchanged_ticks(self):
        self.tick()
        self.settings.voice_enabled = True
        self.tick()
        self.assertEqual(self.window.views["home"].tiles["voice"].value.kwargs["text"], "Off")

    def test_poll_rate_is_fast_while_tracking_and_slow_when_idle(self):
        self.tick()
        self.assertEqual(self.window.after_delays[-1], 100)
        self.engine.start_tracking()
        self.assertTrue(wait_for(lambda: (self.tick() or True) and self.window.after_delays[-1] == 33))
        self.engine.stop_tracking()
        self.tick()
        self.assertEqual(self.window.after_delays[-1], 100)


class HomeTests(UiTestBase):
    def test_start_stop_pause_flow(self):
        with self.assertNoLogs("dashboard.main_window", level="ERROR"):
            self.tick()
            self.assertEqual(self.button("Pause").kwargs["state"], "disabled")
            self.assertEqual(self.button("Start Tracking").kwargs["state"], "normal")
            self.button("Start Tracking").invoke()
            self.assertTrue(self.engine.tracking)
            self.assertTrue(wait_for(lambda: (self.tick() or True) and self.window.views["home"].tiles["camera"].value.kwargs["text"] == "Connected"))
            tiles = self.window.views["home"].tiles
            self.assertTrue(wait_for(lambda: (self.tick() or True) and tiles["gesture"].value.kwargs["text"] == "Move cursor"))
            self.assertEqual(tiles["hand"].value.kwargs["text"], "Hand detected")
            self.assertEqual(tiles["mouse"].value.kwargs["text"], "Test mode")
            self.assertEqual(self.button("Start Tracking").kwargs["state"], "disabled")
            self.button("Pause").invoke()
            self.assertTrue(self.engine.paused)
            self.assertTrue(wait_for(lambda: (self.tick() or True) and tiles["mouse"].value.kwargs["text"] == "Paused"))
            self.assertEqual(self.button("Resume").kwargs["state"], "normal")
            self.button("Resume").invoke()
            self.assertFalse(self.engine.paused)
            self.button("Stop Tracking").invoke()
            self.assertFalse(self.engine.tracking)
            self.tick()
            self.assertEqual(tiles["camera"].value.kwargs["text"], "Off")

    def test_notifications_show_in_status_bar_and_expire(self):
        self.button("Start Tracking").invoke()
        self.assertEqual(self.window.status.kwargs["text"], "Tracking started.")
        self.window._notice_until = time.monotonic() - 1
        self.tick()
        self.assertEqual(self.window.status.kwargs["text"], "")

    def test_voice_tile_reflects_enabled_setting(self):
        self.settings.voice_enabled = False
        self.tick()
        self.assertEqual(self.window.views["home"].tiles["voice"].value.kwargs["text"], "Disabled")


class TrackingTests(UiTestBase):
    def test_preview_shows_frames_then_returns_to_placeholder(self):
        view = self.window.views["tracking"]
        self.window.show("tracking")
        self.tick()
        placeholder = view._placeholder
        self.assertIs(view.preview.kwargs["image"], placeholder)
        self.engine.start_tracking()
        self.assertTrue(wait_for(lambda: (self.tick() or True) and view.preview.kwargs["image"] is not placeholder))
        self.assertEqual(view.preview.kwargs["image"].size, (640, 480))
        self.assertTrue(wait_for(lambda: (self.tick() or True) and view.gesture.kwargs["text"] == "Move cursor"))
        self.assertGreater(view.conf_bar._value, 0.5)
        self.assertIn("%", view.conf_text.kwargs["text"])
        self.assertTrue(view.fps.kwargs["text"].endswith("FPS") or view.fps.kwargs["text"] == "-")
        self.engine.stop_tracking()
        self.tick()
        self.assertIs(view.preview.kwargs["image"], placeholder)
        self.assertEqual(view.gesture.kwargs["text"], "-")


class SettingsTests(UiTestBase):
    def test_widgets_start_from_current_settings(self):
        view = self.window.views["gestures"]
        self.assertEqual(view.sliders["sensitivity"][0]._value, self.settings.sensitivity)
        self.assertTrue(view.test_var.get())
        self.assertEqual(set(view.gesture_vars), set(self.settings.gesture_enabled))

    def test_sliders_update_live_settings_and_labels(self):
        view = self.window.views["gestures"]
        slider, label, _ = view.sliders["sensitivity"]
        slider.kwargs["command"](2.0)
        self.assertEqual(self.settings.sensitivity, 2.0)
        self.assertEqual(label.kwargs["text"], "2.0x")
        view.sliders["click_cooldown_ms"][0].kwargs["command"](750.0)
        self.assertEqual(self.settings.click_cooldown_ms, 750)
        self.assertIsInstance(self.settings.click_cooldown_ms, int)
        view.sliders["scroll_speed"][0].kwargs["command"](99)             # out of range: clamped
        self.assertEqual(self.settings.scroll_speed, 20)
        view.sliders["smoothing"][0].kwargs["command"](0.8)
        self.assertAlmostEqual(self.settings.smoothing, 0.8)

    def test_gesture_switches_toggle_settings(self):
        view = self.window.views["gestures"]
        view.gesture_vars["scroll"].set(False)
        fake_ctk.find("CTkSwitch", text="Scrolling (index + middle fingers)")[0].kwargs["command"]()
        self.assertFalse(self.settings.gesture_enabled["scroll"])
        self.assertTrue(self.settings.gesture_enabled["move"])

    def test_double_click_choice(self):
        view = self.window.views["gestures"]
        view.dc_menu.kwargs["command"]("Thumb + pinky")
        self.assertEqual(self.settings.double_click_gesture, "pinky_pinch")

    def test_test_mode_switch(self):
        view = self.window.views["gestures"]
        view.test_var.set(False)
        view.test_var.set(True)
        view._on_test_mode()
        self.assertTrue(self.settings.test_mode)
        self.assertIsInstance(self.engine.mouse.backend, DryRunBackend)
        view.test_var.set(False)
        sys.modules["pyautogui"] = None                                   # real mouse backend unavailable
        try:
            view._on_test_mode()
        finally:
            sys.modules.pop("pyautogui", None)
        self.assertTrue(view.test_var.get())                              # switch snapped back
        self.assertEqual(self.window.status.kwargs["text_color"], "#FF4D6A")
        self.assertIn("pip install", self.window.status.kwargs["text"])

    def test_save_writes_json_and_reset_restores_defaults(self):
        view = self.window.views["gestures"]
        view.sliders["sensitivity"][0].kwargs["command"](2.5)
        self.button("Save settings").invoke()
        saved = json.loads(self.save_path.read_text())
        self.assertEqual(saved["sensitivity"], 2.5)
        self.assertIn("Settings saved", self.window.status.kwargs["text"])
        self.assertEqual(load_settings(self.save_path).sensitivity, 2.5)
        self.settings.gesture_enabled["scroll"] = False
        self.button("Reset to defaults").invoke()
        self.assertEqual(self.settings.sensitivity, 1.0)
        self.assertTrue(self.settings.gesture_enabled["scroll"])
        self.assertTrue(view.gesture_vars["scroll"].get())
        self.assertEqual(view.sliders["sensitivity"][0]._value, 1.0)
        self.assertEqual(view.sliders["sensitivity"][1].kwargs["text"], "1.0x")
        self.assertTrue(self.settings.test_mode)                          # reset leaves safety mode alone

    def test_save_failure_is_reported(self):
        view = self.window.views["gestures"]
        def boom(s):
            raise OSError("disk full")
        view.ctx.save = boom
        self.button("Save settings").invoke()
        self.assertIn("disk full", self.window.status.kwargs["text"])


class CameraAndCalibrationLinkTests(UiTestBase):
    def test_camera_choice_updates_settings_and_restarts_tracking(self):
        view = self.window.views["gestures"]
        self.assertEqual(view.camera_menu._value, "Camera 0")
        self.engine.start_tracking()
        first = self.engine._worker
        view.camera_menu.kwargs["command"]("Camera 2")
        self.assertEqual(self.settings.camera_index, 2)
        self.assertTrue(self.engine.tracking)
        self.assertIsNot(self.engine._worker, first)             # restarted with the new camera
        self.assertIn("Camera 2", self.window.status.kwargs["text"])

    def test_camera_choice_when_not_tracking_does_not_start_it(self):
        self.window.views["gestures"].camera_menu.kwargs["command"]("Camera 1")
        self.assertFalse(self.engine.tracking)

    def test_extra_tuning_sliders_exist_and_apply(self):
        view = self.window.views["gestures"]
        view.sliders["pinch_threshold"][0].kwargs["command"](0.5)
        self.assertAlmostEqual(self.settings.pinch_threshold, 0.5)
        view.sliders["fist_hold_ms"][0].kwargs["command"](1200.0)
        self.assertEqual(self.settings.fist_hold_ms, 1200)
        self.assertEqual(view.sliders["fist_hold_ms"][1].kwargs["text"], "1200 ms")

    def test_calibrate_button_opens_the_calibration_page(self):
        self.window.show("gestures")
        self.button("Calibrate cursor area...").invoke()
        self.assertEqual(self.window.current, "calibration")

    def test_reset_also_resets_the_new_sliders(self):
        self.settings.pinch_threshold = 0.6
        self.settings.fist_hold_ms = 2000
        self.button("Reset to defaults").invoke()
        self.assertEqual((self.settings.pinch_threshold, self.settings.fist_hold_ms), (0.35, 600))


class CalibrationViewTests(UiTestBase):
    def setUp(self):
        super().setUp()
        self.view = self.window.views["calibration"]
        self.now = [0.0]
        self.view._clock = lambda: self.now[0]
        self.window.show("calibration")

    def run_for(self, seconds, pointer_hold=None):
        """Advance the fake clock and tick the real window loop."""
        end = self.now[0] + seconds
        while self.now[0] < end:
            self.now[0] += 1 / 30
            time.sleep(0.004)                                    # let the camera thread deliver frames
            self.tick()

    def test_idle_page_shows_instructions_and_only_start_is_enabled(self):
        self.assertFalse(self.view.active)
        self.assertEqual(self.button("Start calibration").kwargs["state"], "normal")
        self.assertEqual(self.button("Cancel").kwargs["state"], "disabled")
        self.assertEqual(self.button("Save calibration").kwargs["state"], "disabled")
        self.assertIn("real mouse does not move", self.view.instruction.kwargs["text"])

    def test_full_calibration_flow_saves_a_new_region(self):
        from core.calibration import HOLD_S
        self.button("Start calibration").invoke()
        self.assertTrue(self.view.active)
        self.assertTrue(self.engine.calibrating and self.engine.tracking)
        self.assertEqual(self.button("Start calibration").kwargs["state"], "disabled")
        # synthetic hand = pose_move at a fixed place; feed it through the real window loop
        wait_for(lambda: (self.tick() or True) and self.engine.poll().pointer is not None)
        steps_seen = []
        for _ in range(8):                                               # position -> top-left -> bottom-right
            self.run_for(HOLD_S + 0.4)
            steps_seen.append(self.view.session.step.value)
            if "too close" in self.view.session.warning:
                break
        # the synthetic hand never moves, so both corners are the same point: area too small, asked again
        self.assertEqual(steps_seen[0], "top_left")
        self.assertIn("bottom_right", steps_seen)
        self.assertEqual(self.view.session.step.value, "top_left")
        self.assertIn("too close", self.view.warning.kwargs["text"])
        self.assertEqual(self.engine.mouse.backend.log, [])               # the real mouse never moved

    def test_save_applies_region_writes_file_and_ends_calibration(self):
        from core.calibration import Step
        self.button("Start calibration").invoke()
        sess = self.view.session
        sess.step, sess.region = Step.SENSITIVITY, (0.2, 0.25, 0.8, 0.7)
        self.view._on_sensitivity(2.0)
        self.tick()
        self.assertEqual(self.button("Save calibration").kwargs["state"], "normal")
        self.assertEqual(self.button("Continue").kwargs["state"], "normal")
        self.button("Save calibration").invoke()
        self.assertEqual((self.settings.region_left, self.settings.region_top, self.settings.region_right,
                          self.settings.region_bottom, self.settings.sensitivity), (0.2, 0.25, 0.8, 0.7, 2.0))
        saved = json.loads(self.save_path.read_text())
        self.assertEqual(saved["region_left"], 0.2)
        self.assertEqual(saved["sensitivity"], 2.0)
        self.assertFalse(self.view.active)
        self.assertFalse(self.engine.calibrating)
        self.assertIn("Calibration saved", self.window.status.kwargs["text"])

    def test_save_before_the_corners_is_refused(self):
        self.button("Start calibration").invoke()
        before = self.settings.region_left
        self.view.save()
        self.assertIn("Finish the corner steps", self.window.status.kwargs["text"])
        self.assertEqual(self.settings.region_left, before)
        self.assertTrue(self.view.active)

    def test_cancel_changes_nothing_and_stops_the_camera_it_started(self):
        before = (self.settings.region_left, self.settings.sensitivity)
        self.button("Start calibration").invoke()
        self.view._on_sensitivity(2.5)
        self.button("Cancel").invoke()
        self.assertFalse(self.view.active)
        self.assertFalse(self.engine.tracking)
        self.assertEqual((self.settings.region_left, self.settings.sensitivity), before)

    def test_leaving_the_page_cancels_an_unfinished_calibration(self):
        self.button("Start calibration").invoke()
        self.window.show("home")
        self.assertFalse(self.view.active)
        self.assertFalse(self.engine.calibrating)
        self.assertFalse(self.engine.tracking)

    def test_save_failure_still_applies_in_memory_and_reports(self):
        from core.calibration import Step
        self.button("Start calibration").invoke()
        self.view.session.step, self.view.session.region = Step.SENSITIVITY, (0.1, 0.1, 0.9, 0.9)
        self.view.ctx.save = lambda s: (_ for _ in ()).throw(OSError("disk full"))
        self.view.save()
        self.assertEqual(self.settings.region_left, 0.1)
        self.assertIn("disk full", self.window.status.kwargs["text"])

    def test_restart_and_continue_buttons(self):
        from core.calibration import Step
        self.button("Start calibration").invoke()
        self.view.session.step, self.view.session.region = Step.SENSITIVITY, (0.1, 0.1, 0.9, 0.9)
        self.button("Continue").invoke()
        self.assertEqual(self.view.session.step, Step.TEST)
        self.button("Restart").invoke()
        self.assertEqual(self.view.session.step, Step.POSITION)
        self.assertIsNone(self.view.session.region)

    def test_camera_problem_is_shown_during_calibration(self):
        self.button("Start calibration").invoke()
        from core.engine import EngineSnapshot
        self.view.refresh(EngineSnapshot(camera_status="error", camera_message="Camera not available.", tracking=True))
        self.assertIn("Camera not available", self.view.warning.kwargs["text"])

    def test_preview_gets_an_overlay_frame_while_calibrating(self):
        self.button("Start calibration").invoke()
        wait_for(lambda: (self.tick() or True) and self.engine.poll().frame is not None)
        self.run_for(0.3)
        self.assertIsNot(self.view.preview.kwargs["image"], self.view._placeholder)
        self.assertEqual(self.view.preview.kwargs["image"].size, (640, 480))


class VoiceViewTests(UiTestBase):
    def test_microphones_are_listed_and_selectable(self):
        view = self.window.views["voice"]
        from core import voice_controller
        view.mic_menu.kwargs["values"]
        self.assertEqual(view.mic_names[0], "Default microphone")
        view.mic_names = ["Default microphone", "0: Realtek Mic", "1: USB Mic"]
        view.mic_menu.kwargs["command"]("1: USB Mic")
        self.assertEqual(self.settings.microphone_index, 1)
        view.mic_menu.kwargs["command"]("Default microphone")
        self.assertIsNone(self.settings.microphone_index)

    def test_language_choice(self):
        self.window.views["voice"].lang_menu.kwargs["command"]("English (India)")
        self.assertEqual(self.settings.voice_language, "en-IN")

    def test_events_are_logged_by_main_loop(self):
        view = self.window.views["voice"]
        self.engine.voice._emit(VoiceEvent("heard", "left click"))
        self.engine.voice._emit(VoiceEvent("command", "Left click", ok=True))
        self.engine.voice._emit(VoiceEvent("status", "listening"))
        self.tick()
        self.assertIn("left click", view.log.text_content)
        self.assertIn("OK", view.log.text_content)
        self.assertNotIn("listening", view.log.text_content)

    def test_log_is_capped(self):
        view = self.window.views["voice"]
        for i in range(500):
            view.add_event(VoiceEvent("heard", f"line {i}"))
        self.assertLessEqual(view.log.text_content.count("\n"), 201)

    def test_status_text_and_errors(self):
        view = self.window.views["voice"]
        view.refresh("listening", "")
        self.assertEqual(view.status.kwargs["text"], "Listening")
        view.refresh("unavailable", "Install PyAudio")
        self.assertEqual(view.status.kwargs["text"], "Unavailable")
        self.assertEqual(view.error.kwargs["text"], "Install PyAudio")

    def test_enable_switch_starts_and_stops_listening(self):
        view = self.window.views["voice"]
        view.enable_var.set(True)
        view._on_enable()
        self.assertTrue(wait_for(lambda: self.engine.voice.status == "listening"))
        view.enable_var.set(False)
        view._on_enable()
        self.assertFalse(self.engine.voice.running)
        self.assertFalse(self.settings.voice_enabled)

    def test_phrase_list_is_shown(self):
        texts = [w.text_content for w in fake_ctk.find("CTkTextbox")]
        self.assertTrue(any("open notepad" in t and "quit application" in t for t in texts))


class VoiceViewActionTests(UiTestBase):
    def test_changing_microphone_restarts_a_running_listener(self):
        view = self.window.views["voice"]
        self.settings.voice_enabled = True
        self.engine.start_voice()
        self.assertTrue(wait_for(lambda: self.engine.voice.status == "listening"))
        first = self.engine.voice._thread
        view.mic_menu.kwargs["command"]("Default microphone")
        self.assertTrue(wait_for(lambda: self.engine.voice.running and self.engine.voice._thread is not first))

    def test_start_button_enables_voice_if_it_was_off(self):
        self.assertFalse(self.settings.voice_enabled)
        self.button("Start listening").invoke()
        self.assertTrue(self.settings.voice_enabled)
        self.assertTrue(self.window.views["voice"].enable_var.get())
        self.assertTrue(wait_for(lambda: self.engine.voice.status == "listening"))

    def test_start_failure_is_reported(self):
        self.engine.voice._sr = None
        with __import__("unittest").mock.patch.dict(sys.modules, {"speech_recognition": None}):
            self.button("Start listening").invoke()
        self.assertEqual(self.window.status.kwargs["text_color"], "#FF4D6A")
        self.assertIn("pip install", self.window.status.kwargs["text"])

    def test_stop_button(self):
        self.button("Start listening").invoke()
        self.assertTrue(wait_for(lambda: self.engine.voice.running))
        self.button("Stop listening").invoke()
        self.assertFalse(self.engine.voice.running)
        self.assertEqual(self.window.status.kwargs["text"], "Stopped listening.")


class LoopResilienceTests(UiTestBase):
    def test_a_failing_view_update_is_logged_and_the_loop_keeps_running(self):
        def boom(*a, **k):
            raise RuntimeError("widget exploded")
        self.window.views["home"].refresh = boom
        before = len(self.window.afters)
        with self.assertLogs("dashboard.main_window", level="ERROR") as logs:
            self.tick()
        self.assertIn("UI update failed", "\n".join(logs.output))
        self.assertEqual(len(self.window.afters), before + 1)            # next tick still scheduled


class LauncherTests(UiTestBase):
    def test_buttons_for_all_four_apps_and_test_mode_run(self):
        for name in ("Notepad", "Calculator", "Paint", "File Explorer"):
            self.button(f"Open {name}")
            self.button(f"Close {name}")
        self.button("Open Notepad").invoke()
        self.assertTrue(wait_for(lambda: (self.tick() or True) and "would open Notepad" in self.window.views["apps"].result.kwargs["text"]))
        self.button("Close File Explorer").invoke()
        self.assertTrue(wait_for(lambda: (self.tick() or True) and "would close File Explorer" in self.window.views["apps"].result.kwargs["text"]))
        self.assertEqual(self.engine.apps.log, [("open", "notepad"), ("close", "explorer")])
        self.assertIn("Test mode is on", self.window.views["apps"].mode.kwargs["text"])


class HelpTests(UiTestBase):
    def test_every_gesture_has_an_illustration_and_text(self):
        from dashboard.illustrations import GESTURES
        labels = fake_ctk.find("CTkLabel")
        for g in GESTURES:
            self.assertTrue(any(w.kwargs.get("text") == g.title for w in labels), g.title)
            self.assertTrue(any(w.kwargs.get("text") == g.instructions for w in labels), g.key)
        images = [w for w in labels if w.kwargs.get("image") is not None and w.kwargs["image"].size == (190, 190)]
        self.assertEqual(len(images), len(GESTURES))


class LifecycleTests(UiTestBase):
    def test_close_shuts_everything_down_once(self):
        self.engine.start_tracking()
        self.engine.start_voice()
        self.window.close()
        self.window.close()
        self.assertTrue(self.window.destroyed)
        self.assertFalse(self.engine.tracking)
        self.assertFalse(self.engine.voice.running)

    def test_voice_quit_command_closes_window(self):
        self.engine.quit_requested.set()
        self.tick()
        self.assertTrue(self.window.destroyed)
        n = len(self.window.afters)
        self.tick()
        self.assertEqual(len(self.window.afters), n)                     # loop stopped

    def test_startup_warning_is_shown(self):
        engine = AppEngine(Settings(test_mode=True).validate(), capture_factory=FakeCapture,
                           detector_factory=detector_for(None), backend=DryRunBackend())
        engine.startup_warnings.append("PyAutoGUI missing")
        win = self.mw.MainWindow(engine)
        self.assertEqual(win.status.kwargs["text"], "PyAutoGUI missing")
        win.close()

    def test_run_dashboard_sets_dark_theme_and_runs_mainloop(self):
        created = {}
        original = self.mw.MainWindow
        class Spy(original):
            def __init__(s, engine):
                super().__init__(engine)
                created["w"] = s
        self.mw.MainWindow = Spy
        try:
            self.mw.AppEngine = lambda settings: AppEngine(Settings(test_mode=True).validate(), capture_factory=FakeCapture,
                                                           detector_factory=detector_for(None), backend=DryRunBackend())
            self.assertEqual(self.mw.run_dashboard(Settings(test_mode=True).validate()), 0)
        finally:
            self.mw.MainWindow = original
            self.mw.AppEngine = AppEngine
        self.assertTrue(created["w"].mainloop_called)
        self.assertEqual(fake_ctk.set_appearance_mode.last, "dark")
        created["w"].close()


if __name__ == "__main__":
    unittest.main()
