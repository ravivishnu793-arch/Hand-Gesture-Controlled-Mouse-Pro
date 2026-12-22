import unittest

from config import Settings
from core.calibration import (HOLD_S, STEP_ORDER, TARGETS, VIRTUAL_H, VIRTUAL_W,
                              CalibrationSession, Step)
from core.mouse_controller import EDGE_MARGIN_PX, map_to_screen

DT = 1 / 30


class Driver:
    """Feeds a CalibrationSession with a synthetic hand at 30 fps."""
    def __init__(self, session):
        self.s, self.t, self.status = session, 0.0, None

    def feed(self, pointer, seconds, scale=0.2, detected=True):
        for _ in range(int(round(seconds / DT)) + 1):
            self.t += DT
            self.status = self.s.update(pointer, detected, scale, self.t)
        return self.status

    def hold(self, pointer, scale=0.2):
        return self.feed(pointer, HOLD_S + 0.2, scale)

    def to_sensitivity(self, tl=(0.2, 0.2), br=(0.8, 0.7)):
        self.hold((0.5, 0.5))
        self.hold(tl)
        return self.hold(br)


def pointer_for(session, fx, fy):
    """Inverse of map_to_screen: camera pointer that lands on screen fraction (fx, fy) of the virtual screen."""
    c = session.candidate()
    lo_x, hi_x = EDGE_MARGIN_PX, VIRTUAL_W - 1 - EDGE_MARGIN_PX
    lo_y, hi_y = EDGE_MARGIN_PX, VIRTUAL_H - 1 - EDGE_MARGIN_PX
    u = (fx * VIRTUAL_W - lo_x) / (hi_x - lo_x)
    v = (fy * VIRTUAL_H - lo_y) / (hi_y - lo_y)
    u_raw = 0.5 + (u - 0.5) / c.sensitivity
    v_raw = 0.5 + (v - 0.5) / c.sensitivity
    return (c.region_left + u_raw * (c.region_right - c.region_left), c.region_top + v_raw * (c.region_bottom - c.region_top))


class PositionStepTests(unittest.TestCase):
    def setUp(self):
        self.d = Driver(CalibrationSession(Settings().validate()))

    def test_starts_at_position_step(self):
        st = self.d.feed((0.5, 0.5), 0.0, detected=False)
        self.assertEqual(st.step, Step.POSITION)
        self.assertEqual([s for s in STEP_ORDER][0], Step.POSITION)

    def test_guidance_for_missing_hand_and_bad_distance(self):
        self.assertIn("Show one hand", self.d.feed(None, 0.3, detected=False).warning)
        self.assertIn("closer", self.d.feed((0.5, 0.5), 0.3, scale=0.03).warning)
        self.assertIn("farther", self.d.feed((0.5, 0.5), 0.3, scale=0.8).warning)
        self.assertEqual(self.d.status.step, Step.POSITION)

    def test_holding_still_advances_and_progress_grows(self):
        mid = self.d.feed((0.5, 0.5), 0.5)
        self.assertTrue(0.3 < mid.progress < 0.8)
        self.assertEqual(self.d.feed((0.5, 0.5), 0.8).step, Step.TOP_LEFT)

    def test_moving_resets_the_hold(self):
        self.d.feed((0.5, 0.5), 0.7)
        st = self.d.feed((0.7, 0.5), 0.1)                     # jumped farther than the steady radius
        self.assertLess(st.progress, 0.3)
        self.assertEqual(st.step, Step.POSITION)

    def test_small_wobble_is_tolerated(self):
        for i in range(40):
            self.d.t += DT
            wobble = 0.008 if i % 2 else -0.008
            st = self.d.s.update((0.5 + wobble, 0.5), True, 0.2, self.d.t)
        self.assertEqual(st.step, Step.TOP_LEFT)

    def test_losing_the_hand_resets_progress(self):
        self.d.feed((0.5, 0.5), 0.7)
        self.d.feed(None, 0.1, detected=False)
        st = self.d.feed((0.5, 0.5), 0.3)
        self.assertLess(st.progress, 0.5)


class CornerStepTests(unittest.TestCase):
    def test_region_from_two_corners_in_any_order(self):
        d = Driver(CalibrationSession(Settings().validate()))
        st = d.to_sensitivity(tl=(0.2, 0.25), br=(0.8, 0.7))
        self.assertEqual(st.step, Step.SENSITIVITY)
        self.assertEqual(st.region, (0.2, 0.25, 0.8, 0.7))
        self.assertTrue(st.can_save)
        d2 = Driver(CalibrationSession(Settings().validate()))
        st2 = d2.to_sensitivity(tl=(0.8, 0.7), br=(0.2, 0.25))        # user points at the opposite corners
        self.assertEqual(st2.region, (0.2, 0.25, 0.8, 0.7))

    def test_steps_progress_in_order(self):
        d = Driver(CalibrationSession(Settings().validate()))
        seen = [d.feed((0.5, 0.5), 0.1).step]
        for pointer in [(0.5, 0.5), (0.2, 0.2), (0.8, 0.7)]:
            seen.append(d.hold(pointer).step)
        self.assertEqual(seen, [Step.POSITION, Step.TOP_LEFT, Step.BOTTOM_RIGHT, Step.SENSITIVITY])

    def test_too_small_area_is_rejected_and_asks_again(self):
        d = Driver(CalibrationSession(Settings().validate()))
        d.hold((0.5, 0.5))
        d.hold((0.45, 0.45))
        st = d.hold((0.5, 0.5))
        self.assertEqual(st.step, Step.TOP_LEFT)
        self.assertIsNone(st.region)
        self.assertFalse(st.can_save)
        self.assertIn("too close", st.warning)
        self.assertEqual(st.captured, {})

    def test_region_is_clamped_to_camera_frame(self):
        d = Driver(CalibrationSession(Settings().validate()))
        st = d.to_sensitivity(tl=(-0.1, -0.2), br=(1.2, 1.3))
        self.assertEqual(st.region, (0.0, 0.0, 1.0, 1.0))

    def test_corner_capture_needs_a_hand(self):
        d = Driver(CalibrationSession(Settings().validate()))
        d.hold((0.5, 0.5))
        st = d.feed(None, 2.0, detected=False)
        self.assertEqual(st.step, Step.TOP_LEFT)
        self.assertIn("No hand", st.warning)

    def test_captured_corner_is_the_mean_of_the_held_position(self):
        d = Driver(CalibrationSession(Settings().validate()))
        d.hold((0.5, 0.5))
        d.hold((0.30, 0.30))
        st = d.status
        self.assertAlmostEqual(st.captured["top_left"][0], 0.30, places=2)
        self.assertAlmostEqual(st.captured["top_left"][1], 0.30, places=2)
        self.assertEqual(st.step, Step.BOTTOM_RIGHT)


class SettingsHandlingTests(unittest.TestCase):
    def test_real_settings_untouched_until_apply(self):
        s = Settings().validate()
        before = (s.region_left, s.region_top, s.region_right, s.region_bottom, s.sensitivity)
        sess = CalibrationSession(s)
        Driver(sess).to_sensitivity(tl=(0.1, 0.1), br=(0.9, 0.8))
        sess.set_sensitivity(2.0)
        self.assertEqual((s.region_left, s.region_top, s.region_right, s.region_bottom, s.sensitivity), before)
        cand = sess.candidate()
        self.assertEqual((cand.region_left, cand.region_right, cand.sensitivity), (0.1, 0.9, 2.0))
        self.assertTrue(sess.apply_to(s))
        self.assertEqual((s.region_left, s.region_top, s.region_right, s.region_bottom, s.sensitivity),
                         (0.1, 0.1, 0.9, 0.8, 2.0))

    def test_apply_without_a_region_does_nothing(self):
        s = Settings().validate()
        self.assertFalse(CalibrationSession(s).apply_to(s))
        self.assertEqual(s.sensitivity, 1.0)

    def test_sensitivity_is_clamped(self):
        sess = CalibrationSession(Settings().validate())
        sess.set_sensitivity(99)
        self.assertEqual(sess.sensitivity, 3.0)
        sess.set_sensitivity(-1)
        self.assertEqual(sess.sensitivity, 0.3)

    def test_after_applying_the_mouse_mapping_uses_the_new_area(self):
        s = Settings().validate()
        sess = CalibrationSession(s)
        Driver(sess).to_sensitivity(tl=(0.3, 0.2), br=(0.7, 0.6))
        sess.set_sensitivity(1.0)
        sess.apply_to(s)
        x, y = map_to_screen(0.3, 0.2, s, 1920, 1080)
        self.assertEqual((x, y), (EDGE_MARGIN_PX, EDGE_MARGIN_PX))
        x, y = map_to_screen(0.7, 0.6, s, 1920, 1080)
        self.assertEqual((x, y), (1920 - 1 - EDGE_MARGIN_PX, 1080 - 1 - EDGE_MARGIN_PX))

    def test_restart_clears_region_but_keeps_sensitivity(self):
        sess = CalibrationSession(Settings().validate())
        Driver(sess).to_sensitivity()
        sess.set_sensitivity(2.5)
        sess.restart()
        st = sess.update((0.5, 0.5), True, 0.2, 0.0)
        self.assertEqual(st.step, Step.POSITION)
        self.assertIsNone(st.region)
        self.assertEqual(sess.sensitivity, 2.5)


class TestStepTests(unittest.TestCase):
    def setUp(self):
        self.sess = CalibrationSession(Settings().validate())
        self.d = Driver(self.sess)
        self.d.to_sensitivity(tl=(0.2, 0.2), br=(0.8, 0.7))

    def test_advance_only_from_sensitivity_step(self):
        fresh = CalibrationSession(Settings().validate())
        fresh.advance()
        self.assertEqual(fresh.step, Step.POSITION)
        self.sess.advance()
        self.assertEqual(self.sess.step, Step.TEST)

    def test_virtual_cursor_maps_region_corners_to_screen_corners(self):
        self.sess.set_sensitivity(1.0)
        fx, fy = self.sess.virtual_cursor((0.2, 0.2))
        self.assertAlmostEqual(fx, EDGE_MARGIN_PX / VIRTUAL_W, places=3)
        self.assertAlmostEqual(fy, EDGE_MARGIN_PX / VIRTUAL_H, places=3)
        fx, fy = self.sess.virtual_cursor((0.5, 0.45))
        self.assertAlmostEqual(fx, 0.5, delta=0.01)
        self.assertAlmostEqual(fy, 0.5, delta=0.01)

    def test_higher_sensitivity_moves_the_cursor_farther(self):
        self.sess.set_sensitivity(1.0)
        a = self.sess.virtual_cursor((0.6, 0.45))
        self.sess.set_sensitivity(2.0)
        b = self.sess.virtual_cursor((0.6, 0.45))
        self.assertGreater(b[0] - 0.5, a[0] - 0.5)

    def test_reaching_all_targets_completes_the_test(self):
        self.sess.advance()
        st = None
        for i, (fx, fy) in enumerate(TARGETS):
            st = self.d.feed(pointer_for(self.sess, fx, fy), 0.6)
            self.assertIn(i, st.targets_hit)
            self.assertAlmostEqual(st.progress, (i + 1) / len(TARGETS))
        self.assertTrue(st.complete)
        self.assertTrue(st.can_save)

    def test_quick_pass_over_a_target_does_not_count(self):
        self.sess.advance()
        self.d.feed(pointer_for(self.sess, *TARGETS[1]), 0.1)
        st = self.d.feed(pointer_for(self.sess, 0.5, 0.5), 0.05)
        self.assertNotIn(1, st.targets_hit)

    def test_dwell_resets_when_leaving_a_target(self):
        self.sess.advance()
        self.d.feed(pointer_for(self.sess, *TARGETS[1]), 0.2)
        self.d.feed(pointer_for(self.sess, 0.6, 0.6), 0.1)             # leave
        st = self.d.feed(pointer_for(self.sess, *TARGETS[1]), 0.2)     # 0.2 + 0.2 would have exceeded 0.3 without a reset
        self.assertNotIn(1, st.targets_hit)

    def test_no_hand_means_no_progress(self):
        self.sess.advance()
        st = self.d.feed(None, 1.0, detected=False)
        self.assertEqual(len(st.targets_hit), 0)
        self.assertIsNone(st.cursor)

    def test_can_save_from_sensitivity_step_without_finishing_the_test(self):
        st = self.sess.update((0.5, 0.5), True, 0.2, self.d.t + DT)
        self.assertEqual(st.step, Step.SENSITIVITY)
        self.assertTrue(st.can_save)

    def test_cannot_save_before_the_region_exists(self):
        st = CalibrationSession(Settings().validate()).update((0.5, 0.5), True, 0.2, 0.0)
        self.assertFalse(st.can_save)


if __name__ == "__main__":
    unittest.main()
