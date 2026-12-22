"""Environment inspector for Hand Gesture Controlled Mouse Pro.

Run on YOUR Windows machine (inside the virtual environment):
    python scripts/check_environment.py
    python scripts/check_environment.py --camera     # also test webcam frames
Prints a PASS/WARN/FAIL report and exits 1 if anything required is missing.
Uses only the standard library until it tests individual packages.
"""
from __future__ import annotations

import argparse
import importlib
import os
import platform
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

REQUIRED = [
    ("cv2", "opencv-python", "webcam capture and drawing"),
    ("mediapipe", "mediapipe", "hand landmark detection"),
    ("numpy", "numpy", "coordinate math"),
    ("pyautogui", "pyautogui", "mouse and keyboard control"),
    ("customtkinter", "customtkinter", "dashboard UI"),
    ("PIL", "Pillow", "image display in the dashboard"),
    ("speech_recognition", "SpeechRecognition", "voice commands"),
]
OPTIONAL = [("pyaudio", "PyAudio", "microphone access (needed for voice)")]

results: list[tuple[str, str, str]] = []


def add(status: str, name: str, detail: str) -> None:
    results.append((status, name, detail))
    print(f"[{status:<4}] {name}: {detail}")


def check_python() -> None:
    v = sys.version_info
    detail = f"{platform.python_version()} ({platform.architecture()[0]})"
    if (v.major, v.minor) == (3, 11):
        add("PASS", "Python", detail)
    else:
        add("WARN", "Python", f"{detail} - project targets 3.11; mediapipe/PyAudio wheels may be missing")
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        add("PASS", "Virtual env", sys.prefix)
    else:
        add("WARN", "Virtual env", "not active - run .venv\\Scripts\\activate first")


def check_os() -> None:
    system = platform.system()
    detail = f"{system} {platform.release()} {platform.version()}"
    add("PASS" if system == "Windows" else "WARN", "Operating system",
        detail if system == "Windows" else detail + " - app controls are designed for Windows")


def check_packages() -> None:
    for module, pip_name, purpose in REQUIRED + OPTIONAL:
        required = (module, pip_name, purpose) in REQUIRED
        try:
            mod = importlib.import_module(module)
            version = getattr(mod, "__version__", "installed")
            add("PASS", pip_name, f"{version} - {purpose}")
        except Exception as exc:  # ImportError or a broken native install
            add("FAIL" if required else "WARN", pip_name,
                f"cannot import ({type(exc).__name__}: {exc}) - pip install {pip_name}")
    try:
        import tkinter  # noqa: F401
        add("PASS", "tkinter", "available")
    except Exception as exc:
        add("FAIL", "tkinter", f"missing ({exc}) - reinstall Python with tcl/tk enabled")


def check_hand_model() -> None:
    """Load the hand-tracking model and run it on a blank frame (needs no webcam)."""
    try:
        import numpy as np
        from config import Settings
        from core.hand_tracking import HandDetector, HandTrackingError
    except ImportError as exc:
        add("FAIL", "Hand tracking model", f"cannot test: {exc}")
        return
    try:
        detector = HandDetector(Settings())
    except HandTrackingError as exc:
        add("FAIL", "Hand tracking model", str(exc).replace("\n", " "))
        return
    except Exception as exc:
        add("FAIL", "Hand tracking model", f"{type(exc).__name__}: {exc}")
        return
    try:
        found = detector.process(np.zeros((480, 640, 3), np.uint8))
        add("PASS" if found is None else "WARN", "Hand tracking model",
            f"{detector.backend_name} backend loaded and processed a frame")
    except Exception as exc:
        add("FAIL", "Hand tracking model", f"loaded but failed on a frame: {type(exc).__name__}: {exc}")
    finally:
        detector.close()


def check_gesture_engine() -> None:
    """Classify the built-in reference poses; proves the gesture code works on this machine."""
    try:
        from core.gesture_recognition import classify_pose
        from dashboard.illustrations import GESTURES
        from core.pose_library import make_points
    except ImportError as exc:
        add("FAIL", "Gesture engine", f"cannot test: {exc}")
        return
    wrong = [g.key for g in GESTURES if classify_pose(make_points(**g.pose)).gesture != g.expected]
    if wrong:
        add("FAIL", "Gesture engine", "misclassified reference poses: " + ", ".join(wrong))
    else:
        add("PASS", "Gesture engine", f"{len(GESTURES)}/{len(GESTURES)} reference poses classified correctly")


def check_screen() -> None:
    try:
        import pyautogui
        w, h = pyautogui.size()
        add("PASS", "Screen", f"{w}x{h}; failsafe={'ON' if pyautogui.FAILSAFE else 'OFF'}")
    except Exception as exc:
        add("WARN", "Screen", f"could not query ({exc})")


def check_camera(max_index: int = 3) -> None:
    try:
        import cv2
    except ImportError:
        add("FAIL", "Webcam", "OpenCV not installed")
        return
    found = False
    for index in range(max_index):
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if platform.system() == "Windows" else cv2.VideoCapture(index)
        if cap.isOpened():
            ok, frame = cap.read()
            cap.release()
            if ok and frame is not None:
                add("PASS", f"Webcam {index}", f"frame {frame.shape[1]}x{frame.shape[0]}")
                found = True
                continue
        cap.release()
    if not found:
        add("FAIL", "Webcam", "no working camera. Check Settings > Privacy & security > Camera, and close other apps using it")


def check_microphones() -> None:
    try:
        import speech_recognition as sr
        names = sr.Microphone.list_microphone_names()
    except Exception as exc:
        add("WARN", "Microphone", f"cannot list devices ({type(exc).__name__}: {exc}) - voice control will be unavailable")
        return
    if names:
        add("PASS", "Microphone", f"{len(names)} device(s); first: {names[0]}")
    else:
        add("WARN", "Microphone", "no input devices found - check Settings > Privacy & security > Microphone")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", action="store_true", help="also open the webcam(s) and read a frame")
    args = parser.parse_args()
    print("== Hand Gesture Controlled Mouse Pro: environment check ==")
    check_os()
    check_python()
    check_packages()
    check_screen()
    check_microphones()
    check_gesture_engine()
    check_hand_model()
    if args.camera:
        check_camera()
    else:
        print("[INFO] Webcam test skipped (run with --camera to include it)")
    fails = [r for r in results if r[0] == "FAIL"]
    warns = [r for r in results if r[0] == "WARN"]
    print(f"\nSummary: {len(results) - len(fails) - len(warns)} passed, {len(warns)} warnings, {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
