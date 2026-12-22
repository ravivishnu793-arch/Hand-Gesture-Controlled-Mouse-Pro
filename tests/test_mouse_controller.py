import sys
import types
import unittest
from unittest import mock

from config import Settings
from core.gesture_recognition import Gesture, GestureRecognizer, GestureState
from core.mouse_controller import (SCROLL_GAIN, DryRunBackend, FailSafeTriggered, MouseControlError,
                                   MouseController, PyAutoGUIBackend, create_backend, map_to_screen)
from tests.hand_fixtures import (make_hand, pose_double, pose_fist, pose_left, pose_move, pose_palm, pose_right,
                                 pose_scroll)


class Rig:
    """Recognizer + controller + dry-run backend driven by synthetic hands."""

    def __init__(self, **settings):
        self.s = Settings(click_cooldown_ms=300, **settings).validate()
        self.backend = DryRunBackend(1920, 1080)
        self.ctl = MouseController(self.s, self.backend)
        self.rec = GestureRecognizer(self.s)
        self.t = 0.0

    def feed(self, pose, frames=1, step=0.033, **kw):
        out = []
        for _ in range(frames):
            self.t += step
            state = self.rec.update(make_hand(**pose, **kw), self.t)
            out += self.ctl.handle(state, self.t)
        return out

    def kinds(self, actions):
        return [a.kind for a in actions]


class MovementTests(unittest.TestCase):
    def test_pointing_moves_cursor_to_mapped_position(self):
        rig = Rig(smoothing=0.0)
        rig.feed(pose_move(), 4)
        x, y = rig.backend.pos
        hand = make_hand(**pose_move())
        ex, ey = map_to_screen(hand.norm[8, 0], hand.norm[8, 1], rig.s, 1920, 1080)
        self.assertAlmostEqual(x, ex, delta=1)
        self.assertAlmostEqual(y, ey, delta=1)

    def test_cursor_follows_hand_direction(self):
        rig = Rig(smoothing=0.0)
        rig.feed(pose_move(), 4)
        x0, y0 = rig.backend.pos
        rig.feed(pose_move(), 3, dx=0.4)
        self.assertGreater(rig.backend.pos[0], x0)
        rig.feed(pose_move(), 3, dx=0.4, dy=0.3)
        self.assertGreater(rig.backend.pos[1], y0)

    def test_still_hand_produces_no_repeated_moves(self):
        rig = Rig()
        rig.feed(pose_move(), 4)
        n = len(rig.backend.log)
        rig.feed(pose_move(), 20)
        self.assertEqual(len(rig.backend.log), n)

    def test_no_movement_when_paused_inactive_or_hand_missing(self):
        rig = Rig()
        rig.feed(pose_palm(), 6)
        self.assertEqual(rig.backend.log, [])
        self.assertEqual(rig.ctl.status, "paused")
        rig.ctl.handle(GestureState(hand_detected=False), 1.0)
        self.assertEqual(rig.ctl.status, "idle")
        rig.feed(pose_fist(), 30)                          # hold fist -> control off
        rig.feed(pose_move(), 6)
        self.assertEqual(rig.backend.log, [])
        self.assertEqual(rig.ctl.status, "inactive")

    def test_move_gesture_disabled_means_no_movement(self):
        rig = Rig()
        rig.s.gesture_enabled["move"] = False
        rig.feed(pose_move(), 8)
        self.assertEqual(rig.backend.log, [])


class ClickTests(unittest.TestCase):
    def count(self, rig, kind):
        return sum(1 for a in rig.backend.log if a.kind == kind)

    def test_one_left_click_per_pinch(self):
        rig = Rig()
        rig.feed(pose_move(), 4)
        rig.feed(pose_left(), 40)                          # held pinch
        self.assertEqual(self.count(rig, "left_click"), 1)

    def test_right_and_double_click(self):
        rig = Rig()
        rig.feed(pose_move(), 4)
        rig.feed(pose_right(), 5)
        rig.feed(pose_move(), 20)
        rig.feed(pose_double(), 5)
        self.assertEqual(self.count(rig, "right_click"), 1)
        self.assertEqual(self.count(rig, "double_click"), 1)
        self.assertEqual(self.count(rig, "left_click"), 0)

    def test_cursor_is_frozen_for_the_rest_of_a_held_pinch(self):
        rig = Rig(smoothing=0.0)
        rig.feed(pose_move(), 4)
        aimed = rig.backend.pos
        rig.feed(pose_left(), 10, dx=0.3)                  # fingertip drifts while pinching
        click_index = next(i for i, a in enumerate(rig.backend.log) if a.kind == "left_click")
        after = rig.backend.log[click_index + 1:]
        self.assertEqual([a for a in after if a.kind == "move"], [])
        click = rig.backend.log[click_index]
        self.assertEqual((click.x, click.y), aimed)        # clicked where the user was aiming

    def test_click_lands_where_cursor_was_before_the_pinch_drag(self):
        s = Settings().validate()
        be = DryRunBackend()
        ctl = MouseController(s, be)
        aim = (0.5, 0.45)
        for i in range(10):                                 # steady aim
            ctl.handle(GestureState(gesture=Gesture.MOVE, hand_detected=True, actionable=True,
                                    control_active=True, pointer=aim), i * 0.033)
        aimed = be.pos
        t = 10 * 0.033
        for k in range(1, 4):                               # pinch drags the fingertip sideways
            ctl.handle(GestureState(gesture=Gesture.MOVE, hand_detected=True, actionable=True,
                                    control_active=True, pointer=(0.5 + 0.03 * k, 0.45)), t + k * 0.033)
        self.assertNotEqual(be.pos, aimed)
        ctl.handle(GestureState(gesture=Gesture.LEFT_CLICK, hand_detected=True, actionable=True,
                                control_active=True, events=["left_click"]), t + 4 * 0.033)
        click = [a for a in be.log if a.kind == "left_click"][0]
        self.assertEqual((click.x, click.y), aimed)

    def test_events_ignored_when_not_actionable(self):
        be = DryRunBackend()
        ctl = MouseController(Settings().validate(), be)
        ctl.handle(GestureState(hand_detected=True, paused=True, actionable=False, control_active=True,
                                events=["left_click"]), 1.0)
        ctl.handle(GestureState(hand_detected=True, actionable=False, control_active=False,
                                events=["left_click"]), 2.0)
        self.assertEqual(be.log, [])


class ScrollTests(unittest.TestCase):
    def scroll_total(self, rig, direction, frames=10, **kw):
        rig.feed(pose_scroll(), 4)
        n = len(rig.backend.log)
        for i in range(1, frames):
            rig.feed(pose_scroll(), 1, dy=direction * 0.05 * i)
        return sum(a.amount for a in rig.backend.log[n:] if a.kind == "scroll")

    def test_hand_up_scrolls_up_and_hand_down_scrolls_down(self):
        self.assertGreater(self.scroll_total(Rig(), -1), 0)
        self.assertLess(self.scroll_total(Rig(), +1), 0)

    def test_scroll_speed_setting_scales_amount(self):
        slow = abs(self.scroll_total(Rig(scroll_speed=2), -1))
        fast = abs(self.scroll_total(Rig(scroll_speed=10), -1))
        self.assertGreater(fast, slow * 2)

    def test_no_scroll_when_hand_is_still(self):
        rig = Rig()
        rig.feed(pose_scroll(), 30)
        self.assertEqual([a for a in rig.backend.log if a.kind == "scroll"], [])

    def test_fractional_scroll_accumulates(self):
        be = DryRunBackend()
        ctl = MouseController(Settings(scroll_speed=1).validate(), be)
        dy = -(0.4 / SCROLL_GAIN)                           # 0.4 clicks per frame
        for i in range(10):
            ctl.handle(GestureState(gesture=Gesture.SCROLL, hand_detected=True, actionable=True,
                                    control_active=True, scroll_dy=dy, scroll_direction="up"), i * 0.03)
        self.assertEqual(sum(a.amount for a in be.log), 4)


class SafetyTests(unittest.TestCase):
    def test_failsafe_halts_until_resumed(self):
        class Boom(DryRunBackend):
            def move_to(self, x, y):
                raise FailSafeTriggered()
        ctl = MouseController(Settings().validate(), Boom())
        state = GestureState(gesture=Gesture.MOVE, hand_detected=True, actionable=True, control_active=True,
                             pointer=(0.5, 0.5))
        self.assertEqual([a.kind for a in ctl.handle(state, 1.0)], ["failsafe"])
        self.assertTrue(ctl.halted)
        self.assertEqual(ctl.handle(state, 1.1), [])
        self.assertEqual(ctl.status, "halted")
        self.assertEqual(ctl.click(), [])
        ctl.resume_after_failsafe()
        self.assertFalse(ctl.halted)

    def test_test_mode_never_creates_the_real_backend(self):
        self.assertIsInstance(create_backend(Settings(test_mode=True).validate()), DryRunBackend)

    def test_direct_commands_for_voice_and_buttons(self):
        be = DryRunBackend()
        ctl = MouseController(Settings().validate(), be)
        self.assertEqual(ctl.click()[0].kind, "left_click")
        self.assertEqual(ctl.click("right")[0].kind, "right_click")
        self.assertEqual(ctl.double_click()[0].kind, "double_click")
        self.assertEqual(ctl.scroll(-3)[0].amount, -3)
        self.assertEqual([a.kind for a in be.log], ["left_click", "right_click", "double_click", "scroll"])


class PyAutoGUIAdapterTests(unittest.TestCase):
    """Tests OUR adapter against a fake pyautogui module (real pyautogui is not installed here)."""

    def fake(self):
        pg = types.SimpleNamespace(FAILSAFE=False, PAUSE=1.0, calls=[])
        class FailSafeException(Exception):
            pass
        pg.FailSafeException = FailSafeException
        pg.size = lambda: (1366, 768)
        pg.moveTo = lambda x, y: pg.calls.append(("moveTo", x, y))
        pg.click = lambda button="left": pg.calls.append(("click", button))
        pg.doubleClick = lambda: pg.calls.append(("doubleClick",))
        pg.scroll = lambda n: pg.calls.append(("scroll", n))
        return pg

    def test_forces_failsafe_on_and_no_pause_and_translates_calls(self):
        pg = self.fake()
        be = PyAutoGUIBackend(pg)
        self.assertTrue(pg.FAILSAFE)
        self.assertEqual(pg.PAUSE, 0)
        self.assertEqual(be.size(), (1366, 768))
        be.move_to(10.0, 20.0)
        be.click("right")
        be.double_click()
        be.scroll(-2)
        self.assertEqual(pg.calls, [("moveTo", 10, 20), ("click", "right"), ("doubleClick",), ("scroll", -2)])

    def test_pyautogui_failsafe_exception_becomes_failsafe_triggered(self):
        pg = self.fake()
        def raiser(x, y):
            raise pg.FailSafeException()
        pg.moveTo = raiser
        with self.assertRaises(FailSafeTriggered):
            PyAutoGUIBackend(pg).move_to(1, 1)

    def test_missing_pyautogui_gives_clear_error(self):
        with mock.patch.dict(sys.modules, {"pyautogui": None}):
            with self.assertRaises(MouseControlError) as ctx:
                PyAutoGUIBackend()
        self.assertIn("pip install", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
