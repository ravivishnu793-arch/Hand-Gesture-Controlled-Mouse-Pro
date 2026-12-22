"""Voice command demo for Milestone 5.

    python scripts/voice_demo.py --list-mics      # show microphone numbers
    python scripts/voice_demo.py                  # TEST MODE: recognizes commands, touches nothing
    python scripts/voice_demo.py --live           # really clicks/scrolls and opens/closes the 4 allowed apps
    python scripts/voice_demo.py --mic 1 --lang en-IN

PRIVACY: speech recognition uses Google's free web service, so your voice audio is sent to
Google and you need internet. Press Ctrl+C to stop.
Say: left click, right click, double click, scroll up/down, open/close notepad|calculator|paint|
file explorer, start/stop tracking, pause/resume control, quit application.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import load_settings
from core.app_controller import AppController
from core.mouse_controller import DryRunBackend, MouseControlError, MouseController, PyAutoGUIBackend
from core.voice_controller import CommandDispatcher, VoiceController, list_microphones, supported_phrases


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--list-mics", action="store_true")
    ap.add_argument("--mic", type=int, default=None)
    ap.add_argument("--lang", default=None)
    args = ap.parse_args()

    if args.list_mics:
        devices, err = list_microphones()
        for index, name in devices:
            print(f"  {index}: {name}")
        if err:
            print(err)
        return 0 if devices else 1

    settings = load_settings()
    settings.test_mode = not args.live
    if args.mic is not None:
        settings.microphone_index = args.mic
    if args.lang:
        settings.voice_language = args.lang
    settings.validate()
    try:
        backend = PyAutoGUIBackend() if args.live else DryRunBackend()
    except MouseControlError as exc:
        print(exc)
        return 1

    stop_flag = {"quit": False}
    dispatcher = CommandDispatcher(
        MouseController(settings, backend), AppController(settings), settings,
        on_start_tracking=lambda: print("   -> (start tracking would happen here)"),
        on_stop_tracking=lambda: print("   -> (stop tracking would happen here)"),
        on_pause=lambda: print("   -> (pause would happen here)"),
        on_resume=lambda: print("   -> (resume would happen here)"),
        on_quit=lambda: stop_flag.update(quit=True))
    voice = VoiceController(settings, dispatcher)
    print("LIVE MODE" if args.live else "TEST MODE (nothing is clicked or opened)")
    print("Commands:", ", ".join(supported_phrases()))
    if not voice.start():
        print(voice.last_error or "Voice control could not start.")
        return 1
    try:
        while not stop_flag["quit"]:
            try:
                ev = voice.events.get(timeout=0.2)
            except Exception:
                if not voice.running:
                    print(voice.last_error or "Voice listener stopped.")
                    return 1
                continue
            mark = "" if ev.ok else " !"
            print(f"[{time.strftime('%H:%M:%S', time.localtime(ev.timestamp))}] {ev.kind:12s}{mark} {ev.text}")
    except KeyboardInterrupt:
        pass
    finally:
        voice.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
