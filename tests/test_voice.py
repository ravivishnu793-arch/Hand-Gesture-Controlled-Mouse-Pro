import sys
import threading
import time
import types
import unittest
from unittest import mock

from config import Settings
from core.app_controller import APPS, AppController
from core.mouse_controller import DryRunBackend, FailSafeTriggered, MouseController
from core.voice_controller import (COMMAND_TABLE, Command, CommandDispatcher, CommandKind, VoiceController,
                                   list_microphones, normalize, parse_command, supported_phrases)


# ----------------------------------------------------------------------------- parsing
SPEC_COMMANDS = {
    "left click": (CommandKind.LEFT_CLICK, None), "right click": (CommandKind.RIGHT_CLICK, None),
    "double click": (CommandKind.DOUBLE_CLICK, None), "scroll up": (CommandKind.SCROLL_UP, None),
    "scroll down": (CommandKind.SCROLL_DOWN, None),
    "open notepad": (CommandKind.OPEN_APP, "notepad"), "close notepad": (CommandKind.CLOSE_APP, "notepad"),
    "open calculator": (CommandKind.OPEN_APP, "calculator"), "close calculator": (CommandKind.CLOSE_APP, "calculator"),
    "open paint": (CommandKind.OPEN_APP, "paint"), "close paint": (CommandKind.CLOSE_APP, "paint"),
    "open file explorer": (CommandKind.OPEN_APP, "explorer"), "close file explorer": (CommandKind.CLOSE_APP, "explorer"),
    "start tracking": (CommandKind.START_TRACKING, None), "stop tracking": (CommandKind.STOP_TRACKING, None),
    "pause control": (CommandKind.PAUSE, None), "resume control": (CommandKind.RESUME, None),
    "quit application": (CommandKind.QUIT, None),
}


class ParsingTests(unittest.TestCase):
    def test_every_command_in_the_spec_is_supported(self):
        for phrase, (kind, app) in SPEC_COMMANDS.items():
            self.assertEqual(parse_command(phrase), Command(kind, app), phrase)

    def test_case_punctuation_hyphens_and_filler_are_tolerated(self):
        for text in ("Open Notepad.", "  OPEN   NOTEPAD  ", "open the notepad", "Open notepad, please!", "please open notepad now"):
            self.assertEqual(parse_command(text), Command(CommandKind.OPEN_APP, "notepad"), text)
        self.assertEqual(parse_command("Double-click"), Command(CommandKind.DOUBLE_CLICK))
        self.assertEqual(parse_command("open note pad"), Command(CommandKind.OPEN_APP, "notepad"))
        self.assertEqual(parse_command("Open Explorer"), Command(CommandKind.OPEN_APP, "explorer"))

    def test_invalid_commands_are_rejected(self):
        bad = ["", "   ", None, "hello", "what time is it", "click", "left", "open", "close",
               "open notepad and delete everything", "open notepad && del C:\\*", "open notepad; shutdown /s /t 0",
               "open cmd", "open command prompt", "open powershell", "open task manager", "open chrome",
               "open calculator.exe", "close explorer.exe", "close notepad.exe", "kill explorer", "close all",
               "format disk", "run notepad", "left click left click", "left clique", "open notepad notepad",
               "sudo open notepad", "open notepad " + "x " * 50, "ouvrir notepad", "open \u0928\u094b\u091f\u092a\u0948\u0921",
               "$(calc)", "open `calc`", "quit", "exit"]
        for text in bad:
            self.assertIsNone(parse_command(text), repr(text))

    def test_shutdown_style_phrases_do_not_exist(self):
        for phrase in COMMAND_TABLE:
            for word in ("shutdown", "restart", "delete", "format", "cmd", "powershell", "sign out"):
                self.assertNotIn(word, phrase)

    def test_every_app_command_targets_an_allow_listed_app(self):
        for phrase, cmd in COMMAND_TABLE.items():
            if cmd.kind in (CommandKind.OPEN_APP, CommandKind.CLOSE_APP):
                self.assertIn(cmd.app, APPS, phrase)
            else:
                self.assertIsNone(cmd.app, phrase)

    def test_normalize(self):
        self.assertEqual(normalize("  The  Open-Notepad!! "), "open notepad")
        self.assertEqual(normalize(None), "")

    def test_supported_phrases_cover_every_command(self):
        phrases = supported_phrases()
        for phrase in SPEC_COMMANDS:
            self.assertTrue(any(parse_command(p) == parse_command(phrase) for p in phrases), phrase)


# ----------------------------------------------------------------------------- dispatcher
class DispatcherTests(unittest.TestCase):
    def make(self, **callbacks):
        self.s = Settings(scroll_speed=4).validate()
        self.backend = DryRunBackend()
        self.mouse = MouseController(self.s, self.backend)
        self.apps = AppController(self.s, dry_run=True)
        return CommandDispatcher(self.mouse, self.apps, self.s, **callbacks)

    def run_phrase(self, d, phrase):
        return d.execute(parse_command(phrase))

    def test_mouse_commands(self):
        d = self.make()
        for phrase in ("left click", "right click", "double click"):
            self.assertTrue(self.run_phrase(d, phrase).ok)
        self.run_phrase(d, "scroll up")
        self.run_phrase(d, "scroll down")
        self.assertEqual([a.kind for a in self.backend.log],
                         ["left_click", "right_click", "double_click", "scroll", "scroll"])
        self.assertEqual([a.amount for a in self.backend.log if a.kind == "scroll"], [4, -4])

    def test_app_commands_go_through_allow_list(self):
        d = self.make()
        self.assertTrue(self.run_phrase(d, "open calculator").ok)
        self.assertTrue(self.run_phrase(d, "close file explorer").ok)
        self.assertEqual(self.apps.log, [("open", "calculator"), ("close", "explorer")])

    def test_system_commands_call_callbacks(self):
        calls = []
        d = self.make(on_start_tracking=lambda: calls.append("start"), on_stop_tracking=lambda: calls.append("stop"),
                      on_pause=lambda: calls.append("pause"), on_resume=lambda: calls.append("resume"),
                      on_quit=lambda: calls.append("quit"))
        for phrase in ("start tracking", "stop tracking", "pause control", "resume control", "quit application"):
            self.assertTrue(self.run_phrase(d, phrase).ok)
        self.assertEqual(calls, ["start", "stop", "pause", "resume", "quit"])

    def test_missing_callback_is_reported_not_crashed(self):
        res = self.run_phrase(self.make(), "pause control")
        self.assertFalse(res.ok)

    def test_failing_callback_is_contained(self):
        def boom():
            raise RuntimeError("kaput")
        res = self.run_phrase(self.make(on_quit=boom), "quit application")
        self.assertFalse(res.ok)
        self.assertIn("kaput", res.message)

    def test_halted_mouse_reports_failure(self):
        d = self.make()
        self.mouse.halted = True
        self.assertFalse(self.run_phrase(d, "left click").ok)

    def test_failsafe_during_command_is_reported(self):
        class Boom(DryRunBackend):
            def click(self, button="left"):
                raise FailSafeTriggered()
        s = Settings().validate()
        d = CommandDispatcher(MouseController(s, Boom()), AppController(s, dry_run=True), s)
        res = d.execute(parse_command("left click"))
        self.assertFalse(res.ok)
        self.assertIn("ailsafe", res.message)


# ----------------------------------------------------------------------------- fake speech_recognition
class WaitTimeoutError(Exception): pass
class UnknownValueError(Exception): pass
class RequestError(Exception): pass


def make_fake_sr(script, *, mic_open_errors=(), mic_init_error=None, names=("Mic A", "Mic B")):
    """script: items returned by listen(); an Exception instance is raised instead.
    mic_open_errors: exceptions raised by successive `with Microphone()` entries."""
    state = types.SimpleNamespace(script=list(script), opens=0, device_indexes=[], mic_open_errors=list(mic_open_errors))

    class Recognizer:
        dynamic_energy_threshold = False
        def adjust_for_ambient_noise(self, source, duration=1): pass
        def listen(self, source, timeout=None, phrase_time_limit=None):
            time.sleep(0.002)
            if state.script:
                item = state.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
            raise WaitTimeoutError()

    class Microphone:
        def __init__(self, device_index=None):
            if mic_init_error:
                raise mic_init_error
            state.device_indexes.append(device_index)
        def __enter__(self):
            state.opens += 1
            if state.mic_open_errors:
                raise state.mic_open_errors.pop(0)
            return self
        def __exit__(self, *a): return False
        @staticmethod
        def list_microphone_names(): return list(names)

    mod = types.SimpleNamespace(Recognizer=Recognizer, Microphone=Microphone, WaitTimeoutError=WaitTimeoutError,
                                UnknownValueError=UnknownValueError, RequestError=RequestError, state=state)
    return mod


def fake_recognize(audio, language):
    fake_recognize.languages.append(language)
    if audio == "<unk>":
        raise UnknownValueError()
    if audio == "<net>":
        raise RequestError("no internet")
    return audio
fake_recognize.languages = []


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class VoiceControllerTests(unittest.TestCase):
    def setUp(self):
        fake_recognize.languages.clear()
        self.s = Settings(microphone_index=2, voice_language="en-IN", voice_enabled=True).validate()
        self.backend = DryRunBackend()
        self.mouse = MouseController(self.s, self.backend)
        self.popen_calls = []
        self.apps = AppController(self.s, popen=lambda *a, **k: self.popen_calls.append(a), run=lambda *a, **k: None,
                                  system=lambda: "Windows", dry_run=False)
        self.dispatcher = CommandDispatcher(self.mouse, self.apps, self.s)
        self.vcs = []

    def tearDown(self):
        for v in self.vcs:
            v.stop()

    def make(self, sr, **kw):
        kw.setdefault("retry_delay", 0.01)
        v = VoiceController(self.s, self.dispatcher, sr_module=sr, recognize=fake_recognize, **kw)
        self.vcs.append(v)
        return v

    def test_recognizes_dispatches_and_records_history(self):
        sr = make_fake_sr(["left click", "scroll down"])
        v = self.make(sr)
        self.assertTrue(v.start())
        self.assertTrue(wait_for(lambda: len([a for a in self.backend.log]) >= 2))
        self.assertEqual([a.kind for a in self.backend.log], ["left_click", "scroll"])
        kinds = [e.kind for e in v.recent()]
        self.assertEqual(kinds, ["heard", "command", "heard", "command"])
        self.assertEqual(v.status, "listening")
        self.assertEqual(sr.state.device_indexes[0], 2)               # selected microphone is used
        self.assertEqual(set(fake_recognize.languages), {"en-IN"})    # configured language is used

    def test_unrecognized_speech_is_reported_and_never_executed(self):
        v = self.make(make_fake_sr(["tell me a joke", "open notepad && del *"]))
        v.start()
        self.assertTrue(wait_for(lambda: len([e for e in v.recent() if e.kind == "unrecognized"]) == 2))
        self.assertEqual(self.backend.log, [])
        self.assertEqual(self.popen_calls, [])

    def test_audio_that_cannot_be_understood_does_not_stop_listening(self):
        v = self.make(make_fake_sr(["<unk>", "right click"]))
        v.start()
        self.assertTrue(wait_for(lambda: [a.kind for a in self.backend.log] == ["right_click"]))
        self.assertTrue(any(e.kind == "unrecognized" and not e.ok for e in v.recent()))

    def test_network_failure_is_reported_and_recovers(self):
        v = self.make(make_fake_sr(["<net>", "double click"]))
        v.start()
        self.assertTrue(wait_for(lambda: [a.kind for a in self.backend.log] == ["double_click"]))
        errors = [e for e in v.recent() if e.kind == "error"]
        self.assertTrue(errors and "internet" in errors[0].text)

    def test_missing_pyaudio_reports_unavailable_with_fix(self):
        v = self.make(make_fake_sr([], mic_init_error=AttributeError("Could not find PyAudio; check installation")))
        v.start()
        self.assertTrue(wait_for(lambda: v.status == "unavailable"))
        self.assertIn("PyAudio", v.last_error)
        self.assertTrue(wait_for(lambda: not v.running))

    def test_microphone_error_retries_then_succeeds(self):
        sr = make_fake_sr(["left click"], mic_open_errors=[OSError("device busy")])
        v = self.make(sr)
        v.start()
        self.assertTrue(wait_for(lambda: [a.kind for a in self.backend.log] == ["left_click"]))
        self.assertEqual(sr.state.opens, 2)
        self.assertTrue(any(e.kind == "error" and "Microphone" in e.text for e in v.recent()))

    def test_repeated_microphone_errors_give_up_with_message(self):
        sr = make_fake_sr([], mic_open_errors=[OSError("no device")] * 10)
        v = self.make(sr, max_mic_errors=3)
        v.start()
        self.assertTrue(wait_for(lambda: v.status == "unavailable"))
        self.assertEqual(sr.state.opens, 3)
        self.assertIn("microphone", v.last_error.lower())

    def test_unexpected_crash_is_reported_not_silent(self):
        class Bomb(Exception): pass
        v = self.make(make_fake_sr([Bomb("boom")]))
        v.start()
        self.assertTrue(wait_for(lambda: v.status == "unavailable"))
        self.assertIn("boom", v.last_error)

    def test_voice_disabled_does_not_start(self):
        self.s.voice_enabled = False
        v = self.make(make_fake_sr(["left click"]))
        self.assertFalse(v.start())
        self.assertEqual(v.status, "off")
        self.assertFalse(v.running)
        time.sleep(0.05)
        self.assertEqual(self.backend.log, [])

    def test_stop_ends_thread_and_sets_status(self):
        v = self.make(make_fake_sr([]))
        v.start()
        self.assertTrue(wait_for(lambda: v.status == "listening"))
        started = time.time()
        v.stop()
        self.assertFalse(v.running)
        self.assertEqual(v.status, "off")
        self.assertLess(time.time() - started, 2)

    def test_start_twice_does_not_create_two_listeners(self):
        sr = make_fake_sr([])
        v = self.make(sr)
        v.start()
        v.start()
        self.assertTrue(wait_for(lambda: v.status == "listening"))
        self.assertEqual(sr.state.opens, 1)

    def test_missing_speechrecognition_package_is_reported(self):
        v = VoiceController(self.s, self.dispatcher)
        with mock.patch.dict(sys.modules, {"speech_recognition": None}):
            self.assertFalse(v.start())
        self.assertEqual(v.status, "unavailable")
        self.assertIn("pip install", v.last_error)

    def test_event_queue_never_blocks_when_nobody_reads_it(self):
        v = self.make(make_fake_sr([]))
        for i in range(1000):
            v._emit(__import__("core.voice_controller", fromlist=["VoiceEvent"]).VoiceEvent("heard", str(i)))
        self.assertLessEqual(v.events.qsize(), 200)
        self.assertLessEqual(len(v.recent()), 50)

    def test_voice_and_camera_threads_can_share_the_mouse_safely(self):
        from core.gesture_recognition import Gesture, GestureState
        stop = threading.Event()
        def camera():
            i = 0
            while not stop.is_set():
                i += 1
                self.mouse.handle(GestureState(gesture=Gesture.MOVE, hand_detected=True, actionable=True,
                                               control_active=True, pointer=(0.3 + (i % 10) * 0.03, 0.5)), i * 0.01)
        t = threading.Thread(target=camera)
        t.start()
        try:
            for _ in range(200):
                self.assertTrue(self.mouse.click("left"))
        finally:
            stop.set()
            t.join()
        self.assertEqual(sum(1 for a in self.backend.log if a.kind == "left_click"), 200)


class MicrophoneListingTests(unittest.TestCase):
    def test_lists_devices_with_indexes(self):
        devices, err = list_microphones(make_fake_sr([], names=("Realtek", "USB Mic")))
        self.assertEqual(devices, [(0, "Realtek"), (1, "USB Mic")])
        self.assertEqual(err, "")

    def test_errors_are_returned_not_raised(self):
        class Broken:
            class Microphone:
                @staticmethod
                def list_microphone_names():
                    raise AttributeError("Could not find PyAudio")
        devices, err = list_microphones(Broken)
        self.assertEqual(devices, [])
        self.assertIn("PyAudio", err)
        with mock.patch.dict(sys.modules, {"speech_recognition": None}):
            devices, err = list_microphones()
        self.assertEqual(devices, [])
        self.assertIn("pip install", err)


if __name__ == "__main__":
    unittest.main()
