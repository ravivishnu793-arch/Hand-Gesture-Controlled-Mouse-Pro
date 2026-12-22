import unittest

from config import Settings
from core.gesture_recognition import (Gesture, GestureRecognizer, classify_pose)
from tests.hand_fixtures import (make_hand, make_points, pose_double, pose_fist, pose_left, pose_move,
                                 pose_palm, pose_right, pose_scroll)


def classify(**pose):
    return classify_pose(make_points(**pose)).gesture


class ClassificationTests(unittest.TestCase):
    def test_each_pose(self):
        self.assertEqual(classify(**pose_move()), Gesture.MOVE)
        self.assertEqual(classify(**pose_scroll()), Gesture.SCROLL)
        self.assertEqual(classify(**pose_palm()), Gesture.OPEN_PALM)
        self.assertEqual(classify(**pose_fist()), Gesture.FIST)
        self.assertEqual(classify(**pose_left()), Gesture.LEFT_CLICK)
        self.assertEqual(classify(**pose_right()), Gesture.RIGHT_CLICK)
        self.assertEqual(classify(**pose_double()), Gesture.DOUBLE_CLICK)

    def test_scale_invariance(self):
        for scale in (0.3, 1.0, 4.0):
            self.assertEqual(classify(scale=scale, **pose_left()), Gesture.LEFT_CLICK)
            self.assertEqual(classify(scale=scale, **pose_scroll()), Gesture.SCROLL)

    def test_pinch_threshold_respected(self):
        pts = make_points(**pose_left())
        pts[4, 0] += 0.5                          # thumb pulled away from index tip
        self.assertNotEqual(classify_pose(pts).gesture, Gesture.LEFT_CLICK)

    def test_pinch_hysteresis(self):
        pts = make_points(**pose_left())
        pts[4] = pts[8] + (0.4, 0.0)              # 0.4 hand sizes: above 0.35, below 0.35*1.3
        self.assertNotEqual(classify_pose(pts).gesture, Gesture.LEFT_CLICK)
        self.assertEqual(classify_pose(pts, held_pinch=Gesture.LEFT_CLICK).gesture, Gesture.LEFT_CLICK)

    def test_fist_is_not_a_pinch(self):
        # Tightly curled fingers must not register as a click even if the thumb lies near them.
        pts = make_points(**pose_fist())
        pts[4] = pts[8] + (0.05, 0.0)
        self.assertEqual(classify_pose(pts).gesture, Gesture.FIST)

    def test_thumb_middle_touch_in_scroll_pose_is_not_right_click(self):
        pts = make_points(**pose_scroll())
        pts[4] = pts[12] + (0.02, 0.0)
        self.assertEqual(classify_pose(pts).gesture, Gesture.SCROLL)

    def test_closest_pinch_wins(self):
        pts = make_points(bent="index")
        pts[10] = (0.0, -1.45)
        pts[4] = pts[8] + (0.05, 0.0)             # touching index tip
        self.assertEqual(classify_pose(pts).gesture, Gesture.LEFT_CLICK)

    def test_double_click_gesture_configurable(self):
        pts = make_points(bent="pinky", pinch="pinky")
        self.assertEqual(classify_pose(pts, double_click_gesture="pinky_pinch").gesture, Gesture.DOUBLE_CLICK)
        self.assertNotEqual(classify_pose(pts, double_click_gesture="ring_pinch").gesture, Gesture.DOUBLE_CLICK)

    def test_disabled_gestures_are_ignored(self):
        off = lambda k: {k: False}
        self.assertEqual(classify_pose(make_points(**pose_scroll()), enabled=off("scroll")).gesture, Gesture.NONE)
        self.assertEqual(classify_pose(make_points(**pose_move()), enabled=off("move")).gesture, Gesture.NONE)
        self.assertEqual(classify_pose(make_points(**pose_palm()), enabled=off("pause")).gesture, Gesture.NONE)
        self.assertNotEqual(classify_pose(make_points(**pose_left()), enabled=off("left_click")).gesture, Gesture.LEFT_CLICK)

    def test_degenerate_input_returns_none(self):
        import numpy as np
        self.assertEqual(classify_pose(np.zeros((21, 2))).gesture, Gesture.NONE)

    def test_three_fingers_is_none(self):
        self.assertEqual(classify(extended=("index", "middle", "ring")), Gesture.NONE)


class RecognizerTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(click_cooldown_ms=400, fist_hold_ms=600).validate()
        self.r = GestureRecognizer(self.s)
        self.t = 0.0

    def feed(self, pose, frames=1, step=0.033, **kw):
        events, last = [], None
        for _ in range(frames):
            self.t += step
            last = self.r.update(make_hand(**pose, **kw), self.t)
            events += last.events
        return events, last

    def test_debounce_requires_confirm_frames(self):
        _, st = self.feed(pose_move(), 1)
        self.assertEqual(st.gesture, Gesture.NONE)
        _, st = self.feed(pose_move(), 1)
        self.assertEqual(st.gesture, Gesture.MOVE)

    def test_single_blip_frame_is_ignored(self):
        self.feed(pose_move(), 4)
        _, st = self.feed(pose_palm(), 1)
        self.assertEqual(st.gesture, Gesture.MOVE)
        _, st = self.feed(pose_move(), 1)
        self.assertEqual(st.gesture, Gesture.MOVE)

    def test_one_click_per_pinch_even_when_held(self):
        self.feed(pose_move(), 3)
        events, _ = self.feed(pose_left(), 40)    # ~1.3 s, far longer than the cooldown
        self.assertEqual(events, ["left_click"])

    def test_release_and_repinch_after_cooldown_clicks_again(self):
        self.feed(pose_move(), 3)
        e1, _ = self.feed(pose_left(), 5)
        self.feed(pose_move(), 3)
        e2, _ = self.feed(pose_left(), 5)         # ~0.3 s total since first click: cooldown 0.4 s
        self.assertEqual(e1, ["left_click"])
        self.assertEqual(e2, [])
        self.feed(pose_move(), 15)
        e3, _ = self.feed(pose_left(), 5)
        self.assertEqual(e3, ["left_click"])

    def test_blocked_pinch_does_not_click_later_while_held(self):
        self.feed(pose_move(), 3)
        self.feed(pose_left(), 4)
        self.feed(pose_move(), 2)
        e, _ = self.feed(pose_left(), 40)         # starts inside cooldown, held past it
        self.assertEqual(e, [])

    def test_switching_pinch_type_without_release_does_not_fire_second_event(self):
        self.feed(pose_move(), 3)
        e1, _ = self.feed(pose_left(), 20)        # held longer than the cooldown
        e2, _ = self.feed(pose_right(), 40)       # goes straight from index pinch to middle pinch
        self.assertEqual(e1, ["left_click"])
        self.assertEqual(e2, [])

    def test_right_and_double_click_events(self):
        self.feed(pose_move(), 3)
        e, _ = self.feed(pose_right(), 4)
        self.assertEqual(e, ["right_click"])
        self.feed(pose_move(), 20)
        e, _ = self.feed(pose_double(), 4)
        self.assertEqual(e, ["double_click"])

    def test_disabled_click_gesture_never_fires(self):
        self.s.gesture_enabled["left_click"] = False
        self.feed(pose_move(), 3)
        e, _ = self.feed(pose_left(), 10)
        self.assertNotIn("left_click", e)

    def test_fist_hold_toggles_control_once(self):
        _, st = self.feed(pose_fist(), 5)
        self.assertTrue(st.control_active)
        events, st = self.feed(pose_fist(), 30)   # ~1 s
        self.assertEqual(events, ["toggle_control"])
        self.assertFalse(st.control_active)
        self.assertFalse(self.r.control_active)

    def test_short_fist_does_not_toggle(self):
        events, st = self.feed(pose_fist(), 8)    # ~0.26 s
        self.assertEqual(events, [])
        self.assertTrue(st.control_active)

    def test_fist_toggle_back_on_after_release_and_cooldown(self):
        self.feed(pose_fist(), 30)
        self.feed(pose_move(), 40)
        events, st = self.feed(pose_fist(), 30)
        self.assertEqual(events, ["toggle_control"])
        self.assertTrue(st.control_active)

    def test_inactive_control_suppresses_clicks_scroll_and_actionable(self):
        self.feed(pose_fist(), 30)                # deactivate
        self.feed(pose_move(), 3)
        e, st = self.feed(pose_left(), 6)
        self.assertEqual(e, [])
        self.assertFalse(st.actionable)

    def test_open_palm_pauses(self):
        _, st = self.feed(pose_palm(), 4)
        self.assertTrue(st.paused)
        self.assertFalse(st.actionable)
        _, st = self.feed(pose_move(), 4)
        self.assertFalse(st.paused)
        self.assertTrue(st.actionable)

    def test_hand_loss_grace_then_reset(self):
        self.feed(pose_move(), 4)
        st = self.r.update(None, self.t + 0.03)
        self.assertEqual(st.gesture, Gesture.MOVE)       # brief dropout keeps the gesture
        for i in range(4):
            st = self.r.update(None, self.t + 0.06 + i * 0.03)
        self.assertEqual(st.gesture, Gesture.NONE)
        self.assertFalse(st.hand_detected)

    def test_control_state_survives_hand_loss(self):
        self.feed(pose_fist(), 30)
        for i in range(10):
            self.r.update(None, self.t + i * 0.03)
        self.assertFalse(self.r.control_active)

    def test_scroll_direction_up_and_down(self):
        self.feed(pose_scroll(), 4)
        _, st = None, None
        ups = [self.feed(pose_scroll(), 1, dy=-0.05 * i)[1] for i in range(1, 8)]
        self.assertEqual(ups[-1].scroll_direction, "up")
        self.assertLess(ups[-1].scroll_dy, 0)
        self.feed(pose_move(), 4)
        self.feed(pose_scroll(), 4)
        downs = [self.feed(pose_scroll(), 1, dy=0.05 * i)[1] for i in range(1, 8)]
        self.assertEqual(downs[-1].scroll_direction, "down")
        self.assertGreater(downs[-1].scroll_dy, 0)

    def test_scroll_ignores_small_jitter_and_still_hand(self):
        self.feed(pose_scroll(), 4)
        _, st = self.feed(pose_scroll(), 10)
        self.assertIsNone(st.scroll_direction)
        _, st = self.feed(pose_scroll(), 1, dy=0.001)
        self.assertIsNone(st.scroll_direction)

    def test_pointer_is_index_tip(self):
        _, st = self.feed(pose_move(), 3)
        hand = make_hand(**pose_move())
        self.assertAlmostEqual(st.pointer[0], float(hand.norm[8, 0]), places=5)
        self.assertAlmostEqual(st.pointer[1], float(hand.norm[8, 1]), places=5)

    def test_confidence_passthrough(self):
        self.t += 0.03
        st = self.r.update(make_hand(confidence=0.77, **pose_move()), self.t)
        self.assertAlmostEqual(st.confidence, 0.77)


if __name__ == "__main__":
    unittest.main()
