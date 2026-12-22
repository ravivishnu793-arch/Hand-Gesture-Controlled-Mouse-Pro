"""Voice commands: parsing, execution and the background listener.

Safety by construction:
* ``parse_command`` accepts ONLY phrases from a fixed table (after lower-casing, removing
  punctuation and the filler words "please", "the", "now"). Anything else - including any
  sentence that merely contains a valid phrase - is rejected as unrecognized.
* Spoken text is never executed, never placed in a command line and never used as an app name.
  A recognized phrase maps to a ``Command`` whose application key must exist in the
  ``core.app_controller.APPS`` allow-list.

Speech-to-text uses Google's free web recognizer through the SpeechRecognition package
(``recognize_google``). THAT MEANS YOUR SPOKEN AUDIO IS SENT TO GOOGLE AND AN INTERNET
CONNECTION IS REQUIRED. The recognizer is injectable (``recognize=``) so an offline engine can
be plugged in later.
"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from config import Settings
from core.app_controller import APPS, AppController

log = logging.getLogger(__name__)

FILLER_WORDS = {"please", "the", "now"}
MAX_PHRASE_WORDS = 6


class CommandKind(str, Enum):
    LEFT_CLICK = "left_click"
    RIGHT_CLICK = "right_click"
    DOUBLE_CLICK = "double_click"
    SCROLL_UP = "scroll_up"
    SCROLL_DOWN = "scroll_down"
    OPEN_APP = "open_app"
    CLOSE_APP = "close_app"
    START_TRACKING = "start_tracking"
    STOP_TRACKING = "stop_tracking"
    PAUSE = "pause"
    RESUME = "resume"
    QUIT = "quit"


@dataclass(frozen=True)
class Command:
    kind: CommandKind
    app: Optional[str] = None        # key in APPS for OPEN_APP / CLOSE_APP

    def label(self) -> str:
        if self.app:
            return f"{self.kind.value.replace('_app', '')} {APPS[self.app].display}"
        return self.kind.value.replace("_", " ")


_APP_PHRASES = {
    "notepad": ("notepad", "note pad"),
    "calculator": ("calculator",),
    "paint": ("paint",),
    "explorer": ("file explorer", "explorer"),
}


def _build_table() -> dict:
    table = {
        "left click": Command(CommandKind.LEFT_CLICK),
        "right click": Command(CommandKind.RIGHT_CLICK),
        "double click": Command(CommandKind.DOUBLE_CLICK),
        "scroll up": Command(CommandKind.SCROLL_UP),
        "scroll down": Command(CommandKind.SCROLL_DOWN),
        "start tracking": Command(CommandKind.START_TRACKING),
        "stop tracking": Command(CommandKind.STOP_TRACKING),
        "pause control": Command(CommandKind.PAUSE),
        "resume control": Command(CommandKind.RESUME),
        "quit application": Command(CommandKind.QUIT),
        "quit app": Command(CommandKind.QUIT),
        "exit application": Command(CommandKind.QUIT),
    }
    for key, names in _APP_PHRASES.items():
        assert key in APPS, f"voice phrase for app '{key}' that is not in the allow-list"
        for name in names:
            table[f"open {name}"] = Command(CommandKind.OPEN_APP, key)
            table[f"close {name}"] = Command(CommandKind.CLOSE_APP, key)
    return table


COMMAND_TABLE: dict = _build_table()


def normalize(text: str) -> str:
    text = (text or "").lower().replace("-", " ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    words = [w for w in text.split() if w not in FILLER_WORDS]
    return " ".join(words)


def parse_command(text: str) -> Optional[Command]:
    """Return the Command for an exact allow-listed phrase, else None."""
    phrase = normalize(text)
    if not phrase or len(phrase.split()) > MAX_PHRASE_WORDS:
        return None
    return COMMAND_TABLE.get(phrase)


def supported_phrases() -> list:
    """One canonical phrase per command, grouped for the Help / Voice views."""
    seen, out = set(), []
    for phrase, cmd in COMMAND_TABLE.items():
        if cmd not in seen:
            seen.add(cmd)
            out.append(phrase)
    return out


# ----------------------------------------------------------------------- execution
@dataclass
class CommandResult:
    ok: bool
    message: str


class CommandDispatcher:
    """Executes parsed commands. App-level actions are delegated to callbacks so the
    dashboard (Milestone 6-7) decides what 'start tracking', 'pause' or 'quit' really do."""

    def __init__(self, mouse, apps: AppController, settings: Settings, *,
                 on_start_tracking: Optional[Callable[[], Any]] = None,
                 on_stop_tracking: Optional[Callable[[], Any]] = None,
                 on_pause: Optional[Callable[[], Any]] = None,
                 on_resume: Optional[Callable[[], Any]] = None,
                 on_quit: Optional[Callable[[], Any]] = None):
        self.mouse, self.apps, self.settings = mouse, apps, settings
        self._callbacks = {
            CommandKind.START_TRACKING: on_start_tracking, CommandKind.STOP_TRACKING: on_stop_tracking,
            CommandKind.PAUSE: on_pause, CommandKind.RESUME: on_resume, CommandKind.QUIT: on_quit,
        }

    def execute(self, command: Command) -> CommandResult:
        kind = command.kind
        try:
            if kind in (CommandKind.LEFT_CLICK, CommandKind.RIGHT_CLICK, CommandKind.DOUBLE_CLICK,
                        CommandKind.SCROLL_UP, CommandKind.SCROLL_DOWN):
                return self._mouse(kind)
            if kind is CommandKind.OPEN_APP:
                res = self.apps.open(command.app)
                return CommandResult(res.ok, res.message)
            if kind is CommandKind.CLOSE_APP:
                res = self.apps.close(command.app)
                return CommandResult(res.ok, res.message)
            callback = self._callbacks.get(kind)
            if callback is None:
                return CommandResult(False, f"'{command.label()}' is not available yet in this window.")
            callback()
            return CommandResult(True, command.label().capitalize())
        except Exception as exc:       # a failing command must never kill the listener
            log.exception("Command %s failed", command)
            return CommandResult(False, f"{command.label()} failed: {exc}")

    def _mouse(self, kind: CommandKind) -> CommandResult:
        if kind is CommandKind.LEFT_CLICK:
            actions = self.mouse.click("left")
        elif kind is CommandKind.RIGHT_CLICK:
            actions = self.mouse.click("right")
        elif kind is CommandKind.DOUBLE_CLICK:
            actions = self.mouse.double_click()
        else:
            step = max(1, int(self.settings.scroll_speed))
            actions = self.mouse.scroll(step if kind is CommandKind.SCROLL_UP else -step)
        if not actions:
            return CommandResult(False, "Mouse control is halted (failsafe). Restart tracking to continue.")
        if actions[0].kind == "failsafe":
            return CommandResult(False, "Failsafe triggered - mouse control halted.")
        return CommandResult(True, kind.value.replace("_", " ").capitalize())


# ----------------------------------------------------------------------- microphones
def list_microphones(sr_module=None) -> tuple:
    """Return ([(index, name), ...], error_message). Never raises."""
    try:
        sr = sr_module or __import__("speech_recognition")
        return list(enumerate(sr.Microphone.list_microphone_names())), ""
    except ImportError:
        return [], "SpeechRecognition is not installed. Run: pip install -r requirements.txt"
    except (AttributeError, OSError) as exc:
        return [], f"Microphone access is unavailable ({exc}). Is PyAudio installed?"


@dataclass
class VoiceEvent:
    kind: str            # status | heard | command | unrecognized | error
    text: str = ""
    ok: bool = True
    timestamp: float = field(default_factory=time.time)


class VoiceController:
    """Listens on a background thread and dispatches recognized commands.

    status: off | starting | listening | processing | error | unavailable
    """

    def __init__(self, settings: Settings, dispatcher: Optional[CommandDispatcher] = None, *,
                 sr_module=None, recognize: Optional[Callable[[Any, str], str]] = None,
                 listen_timeout: float = 1.0, phrase_time_limit: float = 5.0,
                 retry_delay: float = 2.0, max_mic_errors: int = 3):
        self.settings = settings
        self.dispatcher = dispatcher
        self._sr = sr_module
        self._recognize = recognize
        self._listen_timeout = listen_timeout
        self._phrase_limit = phrase_time_limit
        self._retry_delay = retry_delay
        self._max_mic_errors = max_mic_errors
        self.events: "queue.Queue[VoiceEvent]" = queue.Queue(maxsize=200)
        self.history: deque = deque(maxlen=50)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.status = "off"
        self.last_error = ""

    # -- lifecycle
    def start(self) -> bool:
        if not self.settings.voice_enabled:
            self._set_status("off", "Voice control is disabled in settings.")
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        sr = self._load_sr()
        if sr is None:
            return False
        self._stop.clear()
        self._set_status("starting")
        self._thread = threading.Thread(target=self._run, args=(sr,), name="VoiceController", daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout: float = 4.0) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout)
        self._set_status("off")

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def recent(self) -> list:
        with self._lock:
            return list(self.history)

    # -- internals
    def _load_sr(self):
        if self._sr is not None:
            return self._sr
        try:
            import speech_recognition as sr
            return sr
        except ImportError:
            self._set_status("unavailable", "SpeechRecognition is not installed. Run: pip install -r requirements.txt")
            return None

    def _set_status(self, status: str, message: str = "") -> None:
        self.status = status
        if status in ("error", "unavailable"):
            self.last_error = message
        self._emit(VoiceEvent("error" if status in ("error", "unavailable") else "status", message or status,
                              ok=status not in ("error", "unavailable")))

    def _emit(self, event: VoiceEvent) -> None:
        with self._lock:
            if event.kind in ("heard", "command", "unrecognized", "error"):
                self.history.append(event)
        while True:
            try:
                self.events.put_nowait(event)
                return
            except queue.Full:
                try:
                    self.events.get_nowait()
                except queue.Empty:
                    pass

    def _transcribe(self, recognizer, audio) -> str:
        if self._recognize is not None:
            return self._recognize(audio, self.settings.voice_language)
        return recognizer.recognize_google(audio, language=self.settings.voice_language)

    def _run(self, sr) -> None:
        mic_errors = 0
        try:
            while not self._stop.is_set():
                try:
                    recognizer = sr.Recognizer()
                    recognizer.dynamic_energy_threshold = True
                    try:
                        mic = sr.Microphone(device_index=self.settings.microphone_index)
                    except (AttributeError, ImportError) as exc:      # PyAudio missing / broken
                        self._set_status("unavailable", f"Microphone support is missing ({exc}). Install PyAudio: pip install PyAudio")
                        return
                    with mic as source:
                        recognizer.adjust_for_ambient_noise(source, duration=1)
                        self._set_status("listening")
                        mic_errors = 0
                        while not self._stop.is_set():
                            self._listen_once(sr, recognizer, source)
                except OSError as exc:                                # no device / unplugged / busy
                    mic_errors += 1
                    self._set_status("error", f"Microphone problem: {exc}. Check that a microphone is connected and allowed in Windows privacy settings.")
                    if mic_errors >= self._max_mic_errors:
                        self._set_status("unavailable", "Giving up after repeated microphone errors. Fix the microphone and start voice control again.")
                        return
                    self._stop.wait(self._retry_delay)
                except Exception as exc:                              # never die silently
                    log.exception("Voice listener crashed")
                    self._set_status("unavailable", f"Voice control stopped unexpectedly: {exc}")
                    return
        finally:
            if self.status not in ("error", "unavailable"):
                self.status = "off"

    def _listen_once(self, sr, recognizer, source) -> None:
        try:
            audio = recognizer.listen(source, timeout=self._listen_timeout, phrase_time_limit=self._phrase_limit)
        except sr.WaitTimeoutError:
            return                                                  # silence: normal
        self.status = "processing"
        try:
            text = self._transcribe(recognizer, audio)
        except sr.UnknownValueError:
            self._emit(VoiceEvent("unrecognized", "(could not understand audio)", ok=False))
            self.status = "listening"
            return
        except sr.RequestError as exc:
            self._emit(VoiceEvent("error", f"Speech service unreachable ({exc}). Check your internet connection.", ok=False))
            self.last_error = "speech service unreachable"
            self._stop.wait(self._retry_delay)
            self.status = "listening"
            return
        self._handle_text(text)
        self.status = "listening"

    def _handle_text(self, text: str) -> None:
        self._emit(VoiceEvent("heard", text))
        command = parse_command(text)
        if command is None:
            self._emit(VoiceEvent("unrecognized", f"Not a supported command: \"{text}\"", ok=False))
            return
        if self.dispatcher is None:
            self._emit(VoiceEvent("command", command.label(), ok=True))
            return
        result = self.dispatcher.execute(command)
        self._emit(VoiceEvent("command", result.message, ok=result.ok))
