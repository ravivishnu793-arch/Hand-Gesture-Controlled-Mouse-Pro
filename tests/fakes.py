"""Shared fakes for engine and dashboard tests."""
from __future__ import annotations

import time
import types

import numpy as np

from tests.hand_fixtures import make_hand


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class FakeCapture:
    def __init__(self, *a, **k):
        self.released = False

    def isOpened(self):
        return not self.released

    def read(self):
        time.sleep(0.003)
        return True, np.zeros((48, 64, 3), np.uint8)

    def release(self):
        self.released = True


class PoseDetector:
    """Returns a hand in whatever pose ``self.pose`` currently holds (None = no hand)."""
    pose = None

    def __init__(self, settings=None):
        self.closed = False

    def process(self, frame, ts=None):
        pose = type(self).pose
        return make_hand(**pose) if pose is not None else None

    def close(self):
        self.closed = True


def detector_for(pose):
    return type("D", (PoseDetector,), {"pose": pose})


class WaitTimeoutError(Exception): pass
class UnknownValueError(Exception): pass
class RequestError(Exception): pass


def make_fake_sr(script, names=("Mic A", "Mic B")):
    script = list(script)

    class Recognizer:
        dynamic_energy_threshold = False
        def adjust_for_ambient_noise(self, source, duration=1): pass
        def listen(self, source, timeout=None, phrase_time_limit=None):
            time.sleep(0.002)
            if script:
                return script.pop(0)
            raise WaitTimeoutError()
        def recognize_google(self, audio, language="en-US"):
            return audio

    class Microphone:
        def __init__(self, device_index=None): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        @staticmethod
        def list_microphone_names(): return list(names)

    return types.SimpleNamespace(Recognizer=Recognizer, Microphone=Microphone, WaitTimeoutError=WaitTimeoutError,
                                 UnknownValueError=UnknownValueError, RequestError=RequestError)
