import unittest

from config import Settings
from core.mouse_controller import EDGE_MARGIN_PX, MOVE_DEADZONE_PX, CursorSmoother, map_to_screen

W, H = 1920, 1080


def mapped(nx, ny, **kw):
    return map_to_screen(nx, ny, Settings(**kw).validate(), W, H)


class MappingTests(unittest.TestCase):
    def test_region_centre_maps_to_screen_centre(self):
        s = Settings().validate()
        cx = (s.region_left + s.region_right) / 2
        cy = (s.region_top + s.region_bottom) / 2
        x, y = map_to_screen(cx, cy, s, W, H)
        self.assertAlmostEqual(x, (W - 1) / 2, delta=1)
        self.assertAlmostEqual(y, (H - 1) / 2, delta=1)

    def test_region_edges_map_to_screen_edges_with_margin(self):
        s = Settings().validate()
        x0, y0 = map_to_screen(s.region_left, s.region_top, s, W, H)
        x1, y1 = map_to_screen(s.region_right, s.region_bottom, s, W, H)
        self.assertEqual((x0, y0), (EDGE_MARGIN_PX, EDGE_MARGIN_PX))
        self.assertEqual((x1, y1), (W - 1 - EDGE_MARGIN_PX, H - 1 - EDGE_MARGIN_PX))

    def test_outside_region_is_clamped_and_never_hits_the_failsafe_corner(self):
        for nx, ny in [(0, 0), (-5, -5), (9, 9), (0, 1), (1, 0)]:
            x, y = mapped(nx, ny)
            self.assertTrue(EDGE_MARGIN_PX <= x <= W - 1 - EDGE_MARGIN_PX)
            self.assertTrue(EDGE_MARGIN_PX <= y <= H - 1 - EDGE_MARGIN_PX)
        x, y = mapped(0, 0)
        self.assertNotEqual((int(x), int(y)), (0, 0))

    def test_movement_is_proportional_to_the_hand(self):
        a = mapped(0.50, 0.45)
        b = mapped(0.60, 0.45)
        c = mapped(0.70, 0.45)
        self.assertAlmostEqual(c[0] - b[0], b[0] - a[0], places=3)
        self.assertGreater(b[0], a[0])

    def test_sensitivity_scales_movement_about_the_centre(self):
        base = mapped(0.60, 0.45, sensitivity=1.0)
        double = mapped(0.60, 0.45, sensitivity=2.0)
        half = mapped(0.60, 0.45, sensitivity=0.5)
        centre = (W - 1) / 2
        self.assertAlmostEqual(double[0] - centre, 2 * (base[0] - centre), delta=2)
        self.assertAlmostEqual(half[0] - centre, 0.5 * (base[0] - centre), delta=2)

    def test_axes_not_swapped_and_y_grows_downward(self):
        top = mapped(0.5, 0.2)
        bottom = mapped(0.5, 0.7)
        self.assertGreater(bottom[1], top[1])
        self.assertAlmostEqual(top[0], bottom[0], places=3)

    def test_other_screen_sizes(self):
        s = Settings().validate()
        x, y = map_to_screen(s.region_right, s.region_bottom, s, 2560, 1440)
        self.assertEqual((x, y), (2560 - 1 - EDGE_MARGIN_PX, 1440 - 1 - EDGE_MARGIN_PX))


class SmootherTests(unittest.TestCase):
    def test_first_sample_passes_through(self):
        self.assertEqual(CursorSmoother().update((100, 200), 0.8), (100, 200))

    def test_zero_smoothing_follows_target_exactly(self):
        sm = CursorSmoother()
        sm.update((0, 0), 0.0)
        self.assertEqual(sm.update((50, 0), 0.0), (50, 0))

    def test_smoothing_lags_then_converges_without_overshoot(self):
        sm = CursorSmoother()
        sm.update((0, 0), 0.8)
        xs = [sm.update((500, 0), 0.8)[0] for _ in range(60)]
        self.assertLess(xs[0], 500 * 0.5)                       # lags
        self.assertTrue(all(b >= a for a, b in zip(xs, xs[1:])))  # monotonic
        self.assertLessEqual(max(xs), 500)                        # no overshoot
        self.assertGreater(xs[-1], 500 - 2 * MOVE_DEADZONE_PX)    # converges (within the dead-zone)

    def test_more_smoothing_means_slower_response(self):
        def after(smoothing):
            sm = CursorSmoother()
            sm.update((0, 0), smoothing)
            return sm.update((100, 0), smoothing)[0]
        self.assertGreater(after(0.2), after(0.6))
        self.assertGreater(after(0.6), after(0.9))

    def test_jitter_inside_deadzone_is_ignored(self):
        sm = CursorSmoother()
        sm.update((300, 300), 0.5)
        for dx, dy in [(1, 0), (-1, 1), (0.5, -1), (-1, -1)]:
            self.assertEqual(sm.update((300 + dx, 300 + dy), 0.5), (300, 300))

    def test_reset_restarts_from_the_next_sample(self):
        sm = CursorSmoother()
        sm.update((0, 0), 0.9)
        sm.reset()
        self.assertEqual(sm.update((700, 400), 0.9), (700, 400))


if __name__ == "__main__":
    unittest.main()
