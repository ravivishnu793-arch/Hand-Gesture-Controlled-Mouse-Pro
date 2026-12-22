"""Live webcam demo for Milestones 2-3. It NEVER moves or clicks the real mouse.

    python scripts/live_tracking_demo.py            # default camera 0
    python scripts/live_tracking_demo.py --camera 1 --debug

Shows the 21 landmarks, the stable gesture, tracking confidence, FPS and fired events.
--debug also shows each finger's extension ratio and the thumb-pinch distances, which
is what to send me if a gesture does not trigger the way you expect.
Keys: q or Esc = quit.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2

from config import load_settings
from core.gesture_recognition import GestureRecognizer
from core.hand_tracking import CYAN, ORANGE, WHITE, CameraWorker, draw_text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    settings = load_settings()
    if args.camera is not None:
        settings.camera_index = args.camera
    recognizer = GestureRecognizer(settings)
    worker = CameraWorker(settings, on_hand=recognizer.update)
    worker.start()
    recent: list[str] = []
    try:
        while True:
            pkt = worker.get_packet(timeout=0.1)
            if pkt is not None and pkt.status == "error":
                print(pkt.message)
                return 1
            if pkt is not None and pkt.frame is not None:
                frame, state = pkt.frame, pkt.result
                draw_text(frame, f"FPS {pkt.fps:4.1f}", (10, 22))
                if state is not None and state.hand_detected:
                    colour = ORANGE if state.paused or not state.control_active else CYAN
                    draw_text(frame, f"Gesture: {state.gesture.value}", (10, 48), colour, 0.8)
                    draw_text(frame, f"Confidence: {state.confidence:.0%}", (10, 72))
                    draw_text(frame, "Control: " + ("ACTIVE" if state.control_active else "OFF (hold fist to re-enable)")
                              + ("  [PAUSED]" if state.paused else ""), (10, 96))
                    if state.scroll_direction:
                        draw_text(frame, f"Scroll {state.scroll_direction}", (10, 120), CYAN)
                    for ev in state.events:
                        recent = (recent + [ev])[-4:]
                    if args.debug and state.classification:
                        c = state.classification
                        y = 150
                        for name, ratio in c.ratios.items():
                            draw_text(frame, f"{name:6s} ext {ratio:4.2f} {'UP' if c.extended[name] else 'down'}", (10, y), WHITE, 0.5)
                            y += 20
                        for name, d in c.pinch.items():
                            draw_text(frame, f"thumb-{name:6s} {d:4.2f}", (10, y), WHITE, 0.5)
                            y += 20
                else:
                    draw_text(frame, "No hand detected", (10, 48), ORANGE, 0.8)
                if recent:
                    draw_text(frame, "Events: " + ", ".join(recent), (10, frame.shape[0] - 14), CYAN)
                cv2.imshow("Hand Gesture Mouse Pro - tracking demo (q to quit)", frame)
            elif pkt is not None and pkt.status == "reconnecting":
                print(pkt.message)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                break
    finally:
        worker.stop()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
