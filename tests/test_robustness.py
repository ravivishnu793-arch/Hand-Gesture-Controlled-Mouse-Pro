"""Fuzz, property, matrix and soak tests (Milestone 9). Seeded, so every run is reproducible."""
import itertools
import math
import random
import string
import time
import unittest

import numpy as np

from config import Settings
from core.gesture_recognition import CLICK_GESTURES, Gesture, GestureRecognizer, SETTINGS_KEY, classify_pose
from core.hand_tracking import HandFrame, draw_hand
from core.mouse_controller import EDGE_MARGIN_PX, DryRunBackend, MouseController, map_to_screen
from core.voice_controller import COMMAND_TABLE, normalize, parse_command
from tests.hand_fixtures import (make_hand, make_points, pose_double, pose_fist, pose_left, pose_move, pose_palm, pose_right,
                                 pose_scroll)

POSES = [pose_move, pose_scroll, pose_palm, pose_fist, pose_left, pose_right, pose_double]
DT = 1 / 30


def random_hand(rng, finite=True):
    norm = np.array([[rng.uniform(-0.5, 1.5) for _ in range(3)] for _ in range(21)], dtype=np.float32)
    if not finite:
        idx = rng.randrange(21)
        norm[idx, rng.randrange(3)] = rng.choice([np.nan, np.inf, -np.inf])
    return HandFrame(norm=norm, width=rng.choice([64, 640, 1920]), height=rng.choice([48, 480, 1080]), confidence=rng.random())


class ClassifierFuzzTests(unittest.TestCase):
    def test_random_landmarks_never_raise(self):
        rng = random.Random(1)
        for _ in range(3000):
            self.assertIsInstance(classify_pose(random_hand(rng).pts).gesture, Gesture)

    def test_degenerate_hands_are_not_a_gesture(self):
        for pts in (np.zeros((21, 2)), np.full((21, 2), 5.0), np.ones((21, 2)) * 1e-12):
            self.assertEqual(classify_pose(pts).gesture, Gesture.NONE)

    def test_non_finite_landmarks_are_not_a_gesture(self):
        rng = random.Random(2)
        for _ in range(300):
            pts = random_hand(rng).pts.copy()
            pts[rng.randrange(21), rng.randrange(2)] = rng.choice([np.nan, np.inf, -np.inf])
            self.assertEqual(classify_pose(pts).gesture, Gesture.NONE)
        pts = make_points(**pose_fist())
        pts[3, 0] = np.nan                                           # a fist with one corrupt landmark is not a fist
        self.assertEqual(classify_pose(pts).gesture, Gesture.NONE)

    def test_wrong_shapes_are_not_a_gesture(self):
        self.assertEqual(classify_pose(np.zeros((5, 2))).gesture, Gesture.NONE)

    def test_pose_noise_does_not_flip_gestures(self):
        rng = np.random.default_rng(3)
        for factory in POSES:
            expected = classify_pose(make_points(**factory())).gesture
            flips = 0
            for _ in range(200):
                pts = make_points(**factory()) + rng.normal(0, 0.01, (21, 2))        # ~1% of hand size
                flips += classify_pose(pts).gesture != expected
            self.assertLess(flips, 10, f"{expected} flipped {flips}/200 under 1% landmark noise")


class RecognizerRobustnessTests(unittest.TestCase):
    def test_non_finite_hand_is_treated_as_missing_not_as_a_fist(self):
        rec = GestureRecognizer(Settings(fist_hold_ms=200).validate())
        rng = random.Random(4)
        t = 0.0
        for _ in range(60):
            t += DT
            st = rec.update(random_hand(rng, finite=False), t)
            self.assertNotEqual(st.gesture, Gesture.FIST)
            self.assertNotIn("toggle_control", st.events)
        self.assertTrue(rec.control_active)

    def test_controller_survives_non_finite_pointers(self):
        s = Settings(test_mode=True).validate()
        rec, ctl = GestureRecognizer(s), MouseController(s, DryRunBackend())
        rng, t = random.Random(5), 0.0
        for i in range(200):
            t += DT
            hand = random_hand(rng, finite=(i % 3 != 0))
            ctl.handle(rec.update(hand, t), t)                                       # must not raise

    def test_random_poses_obey_the_safety_rules(self):
        for seed in range(6):
            rng = random.Random(100 + seed)
            cooldown = rng.choice([100, 300, 800, 2000])
            s = Settings(test_mode=True, click_cooldown_ms=cooldown, fist_hold_ms=rng.choice([200, 600]),
                         sensitivity=rng.choice([0.3, 1.0, 3.0]), smoothing=rng.choice([0.0, 0.5, 0.95])).validate()
            rec, backend = GestureRecognizer(s), DryRunBackend(1920, 1080)
            ctl = MouseController(s, backend)
            t, click_times = 0.0, []
            for _ in range(250):                                                      # 250 random segments
                kind = rng.choice(POSES + [None])
                for _ in range(rng.randint(1, 20)):
                    t += DT
                    hand = None if kind is None else make_hand(**kind(), dx=rng.gauss(0, 0.01), dy=rng.gauss(0, 0.01))
                    state = rec.update(hand, t)
                    before = len(backend.log)
                    ctl.handle(state, t)
                    new = backend.log[before:]
                    if not state.actionable:
                        self.assertEqual(new, [], f"seed {seed}: action while not actionable ({state.gesture})")
                    for a in new:
                        if a.kind in ("left_click", "right_click", "double_click"):
                            click_times.append(t)
                        if a.kind == "move":
                            self.assertTrue(EDGE_MARGIN_PX <= a.x <= 1919 - EDGE_MARGIN_PX, a)
                            self.assertTrue(EDGE_MARGIN_PX <= a.y <= 1079 - EDGE_MARGIN_PX, a)
            gaps = [b - a for a, b in zip(click_times, click_times[1:])]
            self.assertTrue(all(g >= cooldown / 1000 - 1e-9 for g in gaps),
                            f"seed {seed}: clicks {min(gaps, default=9):.3f}s apart with cooldown {cooldown} ms")

    def test_every_combination_of_enabled_gestures(self):
        keys = list(Settings().gesture_enabled)
        for combo in itertools.product([True, False], repeat=len(keys)):
            enabled = dict(zip(keys, combo))
            s = Settings(test_mode=True, fist_hold_ms=200).validate()
            s.gesture_enabled = dict(enabled)
            for factory in POSES:
                rec = GestureRecognizer(s)
                t = 0.0
                for _ in range(12):
                    t += DT
                    st = rec.update(make_hand(**factory()), t)
                    gesture_key = SETTINGS_KEY.get(st.gesture)
                    if st.gesture not in (Gesture.NONE,):
                        self.assertTrue(enabled[gesture_key], f"{st.gesture} reported while disabled: {enabled}")
                    for ev in st.events:
                        if ev != "toggle_control":
                            self.assertTrue(enabled[ev], f"event {ev} fired while disabled")


class HandLossClickTests(unittest.TestCase):
    """A hand that vanishes for a few frames mid-pinch must not turn one pinch into two clicks."""
    def setUp(self):
        self.s = Settings(test_mode=True, click_cooldown_ms=300).validate()
        self.rec = GestureRecognizer(self.s)
        self.t, self.clicks = 0.0, 0

    def feed(self, pose, frames):
        for _ in range(frames):
            self.t += DT
            st = self.rec.update(None if pose is None else make_hand(**pose()), self.t)
            self.clicks += sum(e == "left_click" for e in st.events)

    def test_dropout_during_a_held_pinch_does_not_click_again(self):
        self.feed(pose_move, 4)
        self.feed(pose_left, 6)                      # click
        self.feed(None, 5)                           # tracking loses the hand for ~0.17 s (> lost_frames)
        self.feed(pose_left, 40)                     # still pinching long after the cooldown expired
        self.assertEqual(self.clicks, 1)

    def test_cooldown_survives_a_dropout(self):
        self.s.click_cooldown_ms = 2000
        self.feed(pose_move, 4)
        self.feed(pose_left, 6)
        self.feed(None, 4)
        self.feed(pose_move, 3)
        self.feed(pose_left, 4)                      # released and re-pinched ~0.4 s after the click, inside the 2 s cooldown
        self.assertEqual(self.clicks, 1)

    def test_a_long_absence_makes_the_next_pinch_a_new_click(self):
        self.feed(pose_move, 4)
        self.feed(pose_left, 6)
        self.feed(None, 30)                          # ~1 s without a hand
        self.feed(pose_left, 6)
        self.assertEqual(self.clicks, 2)

    def test_release_after_a_dropout_allows_the_next_click(self):
        self.feed(pose_move, 4)
        self.feed(pose_left, 6)
        self.feed(None, 5)
        self.feed(pose_move, 20)
        self.feed(pose_left, 6)
        self.assertEqual(self.clicks, 2)


class SoakTests(unittest.TestCase):
    def test_twenty_minutes_of_frames_is_stable_and_cheap(self):
        rng = random.Random(7)
        s = Settings(test_mode=True).validate()
        rec, backend = GestureRecognizer(s), DryRunBackend()
        ctl = MouseController(s, backend)
        hands = {i: make_hand(**f()) for i, f in enumerate(POSES)}
        frames, t, kind = 36000, 0.0, 0
        started = time.perf_counter()
        for i in range(frames):
            if i % 15 == 0:
                kind = rng.choice(list(hands) + [None])
            t += DT
            ctl.handle(rec.update(None if kind is None else hands[kind], t), t)
        per_frame_ms = (time.perf_counter() - started) / frames * 1000
        self.assertLess(per_frame_ms, 5.0, f"{per_frame_ms:.3f} ms per frame is too slow")
        self.assertLess(len(ctl._history), 50)                                       # bounded memory
        self.assertLess(len(backend.log), frames)                                    # no action storm
        print(f"\n[soak] {frames} frames, {per_frame_ms:.4f} ms/frame (gesture + mouse logic), {len(backend.log)} actions")


class MappingFuzzTests(unittest.TestCase):
    def test_mapping_is_always_on_screen_for_any_settings_and_pointer(self):
        rng = random.Random(8)
        for _ in range(3000):
            s = Settings(sensitivity=rng.uniform(0.3, 3.0), region_left=rng.uniform(0, 0.5), region_top=rng.uniform(0, 0.5),
                         region_right=rng.uniform(0.6, 1), region_bottom=rng.uniform(0.6, 1)).validate()
            w, h = rng.choice([(800, 600), (1920, 1080), (3840, 2160), (1366, 768)])
            x, y = map_to_screen(rng.uniform(-2, 3), rng.uniform(-2, 3), s, w, h)
            self.assertTrue(EDGE_MARGIN_PX <= x <= w - 1 - EDGE_MARGIN_PX and EDGE_MARGIN_PX <= y <= h - 1 - EDGE_MARGIN_PX)
            self.assertFalse(math.isnan(x) or math.isnan(y))


class DrawingFuzzTests(unittest.TestCase):
    def test_drawing_a_hand_partly_outside_the_frame_does_not_raise(self):
        rng = random.Random(9)
        frame = np.zeros((120, 160, 3), np.uint8)
        for _ in range(200):
            draw_hand(frame, HandFrame(norm=rng.uniform(-3, 4) * np.ones((21, 3), np.float32) + np.random.rand(21, 3).astype(np.float32),
                                       width=160, height=120))


class VoiceFuzzTests(unittest.TestCase):
    def test_random_text_never_raises_and_only_exact_phrases_match(self):
        rng = random.Random(10)
        alphabet = string.printable + "éüñ\u0928\u094d\U0001F600\x00\u202e"
        for _ in range(5000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
            cmd = parse_command(text)
            if cmd is not None:
                self.assertIn(normalize(text), COMMAND_TABLE)
                self.assertEqual(COMMAND_TABLE[normalize(text)], cmd)

    def test_random_word_salads_of_valid_words_are_rejected(self):
        rng = random.Random(11)
        words = ["open", "close", "notepad", "left", "click", "scroll", "up", "down", "paint", "quit", "application",
                 "tracking", "start", "stop", "control", "calculator", "explorer", "file", "double", "right", "pause"]
        accepted = 0
        for _ in range(5000):
            phrase = " ".join(rng.choice(words) for _ in range(rng.randint(1, 5)))
            cmd = parse_command(phrase)
            if cmd is not None:
                accepted += 1
                self.assertIn(normalize(phrase), COMMAND_TABLE)
        self.assertGreater(accepted, 0)                                               # some salads happen to be valid phrases


class SettingsFuzzTests(unittest.TestCase):
    def test_garbage_settings_are_always_repaired_into_valid_ranges(self):
        rng = random.Random(12)
        junk = [None, True, False, -5, 10 ** 9, 0.5, float("nan"), float("inf"), "x", "", [], {}, [1, 2], {"a": 1}, b"b"]
        fields = list(Settings().to_dict())
        for _ in range(1500):
            data = {f: rng.choice(junk) for f in rng.sample(fields, rng.randint(1, len(fields)))}
            data["unknown_key"] = rng.choice(junk)
            s = Settings.from_dict(data)
            self.assertTrue(s.failsafe)
            for name, (lo, hi) in Settings._RANGES.items():
                value = getattr(s, name)
                self.assertTrue(lo <= value <= hi and not (isinstance(value, float) and math.isnan(value)), (name, value))
            self.assertGreaterEqual(s.region_right - s.region_left, 0.2)
            self.assertGreaterEqual(s.region_bottom - s.region_top, 0.2)
            self.assertIn(s.double_click_gesture, Settings.DOUBLE_CLICK_CHOICES)
            self.assertEqual(set(s.gesture_enabled), set(Settings().gesture_enabled))
            self.assertTrue(all(isinstance(v, bool) for v in s.gesture_enabled.values()))
            self.assertIsInstance(s.voice_language, str)


if __name__ == "__main__":
    unittest.main()
