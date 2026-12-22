import unittest

import numpy as np

from config import Settings
from core.engine import EngineSnapshot
from core.gesture_recognition import Gesture
from dashboard import viewmodel as vm
from dashboard.icons import ICON_NAMES, render_icon
from dashboard.illustrations import GESTURES, classify_help_gesture, render_gesture, render_logo


class IllustrationTests(unittest.TestCase):
    def test_every_gesture_the_app_supports_has_help(self):
        shown = {g.expected for g in GESTURES}
        self.assertEqual(shown, {Gesture.MOVE, Gesture.LEFT_CLICK, Gesture.RIGHT_CLICK, Gesture.DOUBLE_CLICK,
                                 Gesture.SCROLL, Gesture.OPEN_PALM, Gesture.FIST})

    def test_each_illustration_is_recognized_as_the_gesture_it_explains(self):
        for g in GESTURES:
            self.assertEqual(classify_help_gesture(g.key), g.expected, g.key)

    def test_illustrations_render_distinct_nonblank_images(self):
        images = {g.key: render_gesture(g.key, 200) for g in GESTURES}
        for key, img in images.items():
            self.assertEqual(img.shape, (200, 200, 3), key)
            self.assertEqual(img.dtype, np.uint8)
            self.assertGreater(len(np.unique(img.reshape(-1, 3), axis=0)), 5, key)
        keys = list(images)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                self.assertFalse(np.array_equal(images[keys[i]], images[keys[j]]), (keys[i], keys[j]))

    def test_instructions_are_present_and_plain(self):
        for g in GESTURES:
            self.assertGreater(len(g.instructions), 30)
            self.assertTrue(g.title)

    def test_logo_and_icons(self):
        logo = render_logo(96)
        self.assertEqual(logo.size, (96, 96))
        self.assertEqual(logo.getpixel((0, 0))[3], 0)           # rounded corner is transparent
        self.assertEqual(logo.getpixel((48, 90))[3], 255)
        seen = set()
        for name in ICON_NAMES:
            icon = render_icon(name, 24)
            self.assertEqual(icon.size, (24, 24))
            self.assertGreater(icon.getchannel("A").getextrema()[1], 200, name)
            seen.add(icon.tobytes())
        self.assertEqual(len(seen), len(ICON_NAMES))
        with self.assertRaises(KeyError):
            render_icon("nope")


class CalibrationDrawTests(unittest.TestCase):
    def status(self, **kw):
        from core.calibration import CalibrationStatus, Step
        base = dict(step=Step.TOP_LEFT, title="t", instruction="i")
        base.update(kw)
        return CalibrationStatus(**base)

    def test_overlay_draws_region_corners_and_progress_without_touching_the_original(self):
        from dashboard.calib_draw import draw_overlay
        frame = np.zeros((480, 640, 3), np.uint8)
        st = self.status(region=(0.2, 0.2, 0.8, 0.7), captured={"top_left": (0.2, 0.2)}, progress=0.5)
        out = draw_overlay(frame, st, (0.5, 0.5))
        self.assertEqual(int(frame.sum()), 0)
        self.assertGreater(int(out.sum()), 0)
        self.assertNotEqual(tuple(out[int(0.2 * 480), 320]), (0, 0, 0))            # top edge of the region box

    def test_overlay_without_pointer_or_region_is_fine(self):
        from core.calibration import Step
        from dashboard.calib_draw import draw_overlay
        out = draw_overlay(np.zeros((120, 160, 3), np.uint8), self.status(step=Step.POSITION), None)
        self.assertGreater(int(out.sum()), 0)                                       # position guide box

    def test_test_screen_shows_targets_hits_and_cursor(self):
        from core.calibration import TARGETS, VIRTUAL_H, VIRTUAL_W
        from dashboard.calib_draw import render_test_screen
        empty = render_test_screen(self.status())
        self.assertEqual(empty.shape, (VIRTUAL_H, VIRTUAL_W, 3))
        hit = render_test_screen(self.status(targets_hit=frozenset({0})))
        cx, cy = int(TARGETS[0][0] * VIRTUAL_W), int(TARGETS[0][1] * VIRTUAL_H)
        self.assertNotEqual(tuple(empty[cy, cx]), tuple(hit[cy, cx]))              # target centre turns green when hit
        self.assertEqual(tuple(hit[cy, cx]), (46, 230, 166))
        with_cursor = render_test_screen(self.status(cursor=(0.3, 0.5)))
        self.assertEqual(tuple(with_cursor[int(0.5 * VIRTUAL_H), int(0.3 * VIRTUAL_W)]), (255, 255, 255))


class ViewModelTests(unittest.TestCase):
    def snap(self, **kw):
        base = dict(tracking=True, camera_status="running", hand_detected=True, gesture="move", confidence=0.93,
                    mouse_status="moving", control_active=True)
        base.update(kw)
        return EngineSnapshot(**base)

    def tiles(self, s, voice=True):
        return {t.key: t for t in vm.home_tiles(s, voice)}

    def test_everything_off_when_tracking_stopped(self):
        t = self.tiles(EngineSnapshot(), voice=False)
        self.assertEqual([t[k].level for k in ("camera", "hand", "mouse", "voice", "gesture")], ["off"] * 5)
        self.assertEqual(vm.cursor_status_text(EngineSnapshot()), "Tracking stopped")

    def test_running_state(self):
        t = self.tiles(self.snap())
        self.assertEqual((t["camera"].value, t["camera"].level), ("Connected", "ok"))
        self.assertEqual(t["hand"].value, "Hand detected")
        self.assertIn("93%", t["hand"].detail)
        self.assertEqual((t["mouse"].value, t["mouse"].level), ("Active", "ok"))
        self.assertEqual(t["gesture"].value, "Move cursor")

    def test_no_hand(self):
        t = self.tiles(self.snap(hand_detected=False, gesture="none"))
        self.assertEqual((t["hand"].value, t["hand"].level), ("No hand in view", "warn"))
        self.assertEqual(t["gesture"].value, "-")

    def test_camera_problems_are_visible_with_message(self):
        t = self.tiles(self.snap(camera_status="reconnecting", camera_message="Camera disconnected.", hand_detected=False))
        self.assertEqual(t["camera"].level, "warn")
        self.assertIn("disconnected", t["camera"].detail)
        t = self.tiles(self.snap(camera_status="error", camera_message="model missing"))
        self.assertEqual((t["camera"].value, t["camera"].level), ("Error", "bad"))

    def test_mouse_tile_reasons(self):
        self.assertEqual(self.tiles(self.snap(paused=True))["mouse"].value, "Paused")
        self.assertEqual(self.tiles(self.snap(control_active=False))["mouse"].value, "Off (fist)")
        self.assertEqual(self.tiles(self.snap(gesture_paused=True))["mouse"].value, "Paused (open palm)")
        self.assertEqual(self.tiles(self.snap(test_mode=True))["mouse"].level, "info")
        halted = self.tiles(self.snap(mouse_status="halted"))["mouse"]
        self.assertEqual((halted.level, halted.value), ("bad", "Stopped by failsafe"))

    def test_voice_tile(self):
        self.assertEqual(self.tiles(self.snap(voice_status="listening"))["voice"].level, "ok")
        self.assertEqual(self.tiles(self.snap(voice_status="unavailable"))["voice"].level, "bad")
        self.assertEqual(self.tiles(self.snap(voice_status="listening"), voice=False)["voice"].value, "Disabled")

    def test_labels_and_formatting(self):
        self.assertEqual(vm.gesture_label("double_click"), "Double click")
        self.assertEqual(vm.gesture_label("something_new"), "Something new")
        self.assertEqual(vm.pause_button_text(True), "Resume")
        self.assertEqual(vm.pause_button_text(False), "Pause")
        line = vm.format_voice_event("command", "Left click", True, 0.0)
        self.assertIn("Left click", line)
        self.assertIn("OK", line)
        self.assertIn("FAIL", vm.format_voice_event("command", "x", False, 0.0))
        self.assertIn("?", vm.format_voice_event("unrecognized", "x", False, 0.0))

    def test_toggle_and_slider_definitions_match_settings(self):
        s = Settings().validate()
        for key, _ in vm.GESTURE_TOGGLES:
            self.assertIn(key, s.gesture_enabled)
        self.assertEqual({k for k, _ in vm.GESTURE_TOGGLES}, set(s.gesture_enabled))
        for field, _, lo, hi, steps, fmt in vm.SLIDERS:
            self.assertTrue(hasattr(s, field))
            self.assertLess(lo, hi)
            lo_clamp, hi_clamp = Settings._RANGES[field]
            self.assertEqual((lo, hi), (lo_clamp, hi_clamp), field)
            fmt.format(lo)


if __name__ == "__main__":
    unittest.main()
