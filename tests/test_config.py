import json
import tempfile
import unittest
from pathlib import Path

from config import Settings, load_settings, save_settings


class ConfigTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        s = Settings().validate()
        self.assertTrue(s.failsafe)
        self.assertFalse(s.test_mode)
        self.assertTrue(all(s.gesture_enabled.values()))

    def test_out_of_range_values_are_clamped(self):
        s = Settings(sensitivity=99, smoothing=-1, click_cooldown_ms=5, scroll_speed=500).validate()
        self.assertEqual(s.sensitivity, 3.0)
        self.assertEqual(s.smoothing, 0.0)
        self.assertEqual(s.click_cooldown_ms, 100)
        self.assertEqual(s.scroll_speed, 20)

    def test_wrong_types_fall_back_to_defaults(self):
        s = Settings(sensitivity="fast", scroll_speed=None).validate()
        self.assertEqual(s.sensitivity, 1.0)
        self.assertEqual(s.scroll_speed, 5)

    def test_double_click_gesture_and_fist_hold_validated(self):
        s = Settings(double_click_gesture="wave", fist_hold_ms=5).validate()
        self.assertEqual(s.double_click_gesture, "ring_pinch")
        self.assertEqual(s.fist_hold_ms, 200)
        self.assertEqual(Settings(double_click_gesture="pinky_pinch").validate().double_click_gesture, "pinky_pinch")

    def test_voice_language_validated(self):
        self.assertEqual(Settings(voice_language="en-IN").validate().voice_language, "en-IN")
        self.assertEqual(Settings(voice_language="rm -rf").validate().voice_language, "en-US")
        self.assertEqual(Settings(voice_language=5).validate().voice_language, "en-US")

    def test_voice_is_opt_in_by_default(self):
        self.assertFalse(Settings().validate().voice_enabled)

    def test_failsafe_cannot_be_disabled(self):
        self.assertTrue(Settings(failsafe=False).validate().failsafe)

    def test_degenerate_region_is_repaired(self):
        s = Settings(region_left=0.5, region_right=0.55).validate()
        self.assertGreaterEqual(s.region_right - s.region_left, 0.2)

    def test_unknown_gesture_keys_dropped_and_missing_filled(self):
        s = Settings.from_dict({"gesture_enabled": {"scroll": False, "bogus": True}})
        self.assertFalse(s.gesture_enabled["scroll"])
        self.assertNotIn("bogus", s.gesture_enabled)
        self.assertTrue(s.gesture_enabled["move"])

    def test_default_dict_is_not_shared_between_instances(self):
        a, b = Settings(), Settings()
        a.gesture_enabled["scroll"] = False
        self.assertTrue(b.gesture_enabled["scroll"])

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "settings.json"
            save_settings(Settings(sensitivity=2.0, test_mode=True), p)
            loaded = load_settings(p)
            self.assertEqual(loaded.sensitivity, 2.0)
            self.assertTrue(loaded.test_mode)

    def test_missing_and_corrupt_files_give_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load_settings(Path(d) / "nope.json").sensitivity, 1.0)
            bad = Path(d) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(load_settings(bad).sensitivity, 1.0)
            bad.write_text(json.dumps({"unknown": 1, "smoothing": 0.8}), encoding="utf-8")
            self.assertEqual(load_settings(bad).smoothing, 0.8)


if __name__ == "__main__":
    unittest.main()
