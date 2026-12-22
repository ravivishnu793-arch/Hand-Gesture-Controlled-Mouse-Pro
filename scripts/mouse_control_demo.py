"""Gesture -> mouse demo for Milestone 4.

    python scripts/mouse_control_demo.py            # DRY RUN: shows what would happen, mouse untouched
    python scripts/mouse_control_demo.py --live     # really moves and clicks your mouse

Safety: push your physical mouse into the top-left screen corner (PyAutoGUI failsafe) or press
q / Esc in the preview window to stop. Hold a closed fist for ~0.6 s to switch gesture control off/on.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2

from config import load_settings
from core.gesture_recognition import GestureRecognizer
from core.hand_tracking import CYAN, ORANGE, WHITE, CameraWorker, draw_text
from core.mouse_controller import DryRunBackend, MouseControlError, MouseController, PyAutoGUIBackend


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="control the real mouse (default is dry run)")
    ap.add_argument("--camera", type=int, default=None)
    args = ap.parse_args()

    settings = load_settings()
    if args.camera is not None:
        settings.camera_index = args.camera
    try:
        backend = PyAutoGUIBackend() if args.live else DryRunBackend()
    except MouseControlError as exc:
        print(exc)
        return 1
    if args.live:
        print("LIVE MODE: your mouse will be controlled in 3 seconds.")
        print("Stop with q/Esc in the preview window, or move the physical mouse to the top-left corner.")
        time.sleep(3)

    recognizer = GestureRecognizer(settings)
    controller = MouseController(settings, backend)

    def on_hand(hand, now):
        state = recognizer.update(hand, now)
        return state, controller.handle(state, now)

    worker = CameraWorker(settings, on_hand=on_hand)
    worker.start()
    recent: list[str] = []
    try:
        while True:
            pkt = worker.get_packet(timeout=0.1)
            if pkt is not None and pkt.status == "error":
                print(pkt.message)
                return 1
            if pkt is not None and pkt.frame is not None:
                frame = pkt.frame
                state, actions = pkt.result if pkt.result else (None, [])
                mode = "LIVE" if args.live else "DRY RUN (mouse untouched)"
                draw_text(frame, f"{mode}   FPS {pkt.fps:4.1f}", (10, 22), ORANGE if args.live else WHITE)
                if state is not None and state.hand_detected:
                    draw_text(frame, f"Gesture: {state.gesture.value}", (10, 48), CYAN, 0.8)
                    draw_text(frame, f"Mouse: {controller.status}", (10, 72))
                    draw_text(frame, "Control: " + ("ACTIVE" if state.control_active else "OFF - hold fist to re-enable"), (10, 96))
                else:
                    draw_text(frame, "No hand detected", (10, 48), ORANGE, 0.8)
                for a in actions:
                    if a.kind != "move":
                        recent = (recent + [a.kind + (f" {a.amount:+d}" if a.amount else "")])[-4:]
                if controller.halted:
                    draw_text(frame, "FAILSAFE TRIGGERED - restart to continue", (10, 120), ORANGE, 0.7)
                if recent:
                    draw_text(frame, "Actions: " + ", ".join(recent), (10, frame.shape[0] - 14), CYAN)
                cv2.imshow("Hand Gesture Mouse Pro - control demo (q to quit)", frame)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                break
    finally:
        worker.stop()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
