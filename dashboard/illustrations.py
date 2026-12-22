"""Help-screen artwork, drawn from the SAME synthetic poses the tests feed to the recognizer.

``classify_help_gesture`` proves each illustration is recognized as the gesture it explains.
Images are RGB uint8 numpy arrays so they work with OpenCV, Pillow and CustomTkinter alike.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw

from core.gesture_recognition import Gesture, classify_pose
from core.hand_tracking import HAND_CONNECTIONS
from core.pose_library import make_points

CARD_BG = (18, 29, 51)
BONE = (30, 144, 255)
JOINT = (232, 241, 255)
CYAN = (0, 229, 255)


@dataclass(frozen=True)
class GestureHelp:
    key: str
    title: str
    expected: Gesture
    pose: dict
    instructions: str
    overlay: str                 # "", "cursor", "ring4:8", "arrows", "pause", "hold"


GESTURES = [
    GestureHelp("move", "Move the cursor", Gesture.MOVE, dict(extended=("index",)),
                "Point with your index finger and keep the other fingers curled. The cursor follows your fingertip.",
                "cursor"),
    GestureHelp("left_click", "Left click", Gesture.LEFT_CLICK, dict(bent="index", pinch="index"),
                "Touch your thumb and index fingertips together, then let go. One pinch gives exactly one click.",
                "ring:8"),
    GestureHelp("right_click", "Right click", Gesture.RIGHT_CLICK, dict(bent="middle", pinch="middle"),
                "Touch your thumb and middle fingertip together while your index finger stays curled.",
                "ring:12"),
    GestureHelp("double_click", "Double click", Gesture.DOUBLE_CLICK, dict(bent="ring", pinch="ring"),
                "Touch your thumb and ring fingertip together. You can switch this to the pinky in settings.",
                "ring:16"),
    GestureHelp("scroll", "Scroll", Gesture.SCROLL, dict(extended=("index", "middle")),
                "Raise index and middle fingers, ring and pinky down. Move your hand up to scroll up, down to scroll down.",
                "arrows"),
    GestureHelp("open_palm", "Pause", Gesture.OPEN_PALM, dict(extended=("index", "middle", "ring", "pinky")),
                "Show an open hand with the fingers up. The cursor stops until you point or pinch again.",
                "pause"),
    GestureHelp("fist", "Control on / off", Gesture.FIST, dict(extended=(), thumb_out=False),
                "Close your hand into a fist and hold it for about half a second to switch gesture control off, and again to switch it on.",
                "hold"),
]
BY_KEY = {g.key: g for g in GESTURES}


def classify_help_gesture(key: str) -> Gesture:
    return classify_pose(make_points(**BY_KEY[key].pose)).gesture


def _to_px(pts: np.ndarray, size: int) -> np.ndarray:
    scale = size * 0.36
    origin = np.array([size * 0.5 + 0.25 * scale, size * 0.9])
    return np.round(pts * scale + origin).astype(int)


def render_gesture(key: str, size: int = 240) -> np.ndarray:
    g = BY_KEY[key]
    pts = make_points(**g.pose)
    px = _to_px(pts, size)
    img = np.full((size, size, 3), CARD_BG, np.uint8)
    for a, b in HAND_CONNECTIONS:
        cv2.line(img, tuple(px[a]), tuple(px[b]), BONE, 3, cv2.LINE_AA)
    for i, (x, y) in enumerate(px):
        cv2.circle(img, (int(x), int(y)), 4, JOINT, -1, cv2.LINE_AA)
    for tip in (4, 8):
        cv2.circle(img, tuple(px[tip]), 7, CYAN, -1, cv2.LINE_AA)

    if g.overlay.startswith("ring:"):
        finger_tip = int(g.overlay.split(":")[1])
        centre = tuple(((px[4] + px[finger_tip]) // 2).tolist())
        cv2.circle(img, centre, 18, CYAN, 2, cv2.LINE_AA)
        cv2.circle(img, centre, 26, (0, 140, 160), 1, cv2.LINE_AA)
    elif g.overlay == "arrows":
        x = int(size * 0.88)
        cv2.arrowedLine(img, (x, int(size * 0.50)), (x, int(size * 0.18)), CYAN, 3, cv2.LINE_AA, tipLength=0.35)
        cv2.arrowedLine(img, (x, int(size * 0.56)), (x, int(size * 0.88)), BONE, 3, cv2.LINE_AA, tipLength=0.35)
    elif g.overlay == "pause":
        for dx in (-9, 9):
            cv2.rectangle(img, (int(size * 0.12) + dx - 4, int(size * 0.08)), (int(size * 0.12) + dx + 4, int(size * 0.24)), CYAN, -1)
    elif g.overlay == "hold":
        cv2.circle(img, (int(size * 0.84), int(size * 0.2)), 18, CYAN, 2, cv2.LINE_AA)
        cv2.line(img, (int(size * 0.84), int(size * 0.2)), (int(size * 0.84), int(size * 0.2) - 11), CYAN, 2, cv2.LINE_AA)
        cv2.line(img, (int(size * 0.84), int(size * 0.2)), (int(size * 0.84) + 8, int(size * 0.2)), CYAN, 2, cv2.LINE_AA)
    elif g.overlay == "cursor":
        tip = px[8]
        pts_arrow = np.array([[tip[0] + 14, tip[1] - 4], [tip[0] + 14, tip[1] + 22], [tip[0] + 21, tip[1] + 15],
                              [tip[0] + 27, tip[1] + 28], [tip[0] + 32, tip[1] + 25], [tip[0] + 26, tip[1] + 13],
                              [tip[0] + 36, tip[1] + 13]], np.int32)
        cv2.fillPoly(img, [pts_arrow], CYAN, cv2.LINE_AA)
    return img


def render_logo(size: int = 96) -> Image.Image:
    """App logo: rounded blue-to-cyan square with a white hand skeleton."""
    s = size * 4
    grad = np.zeros((s, s, 3), np.uint8)
    t = np.linspace(0, 1, s, dtype=np.float32)[None, :, None]
    c0, c1 = np.array([20, 90, 230], np.float32), np.array([0, 229, 255], np.float32)
    grad[:] = (c0 * (1 - t) + c1 * t).astype(np.uint8)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.24), fill=255)
    hand = make_points(extended=("index", "middle", "ring", "pinky"))
    scale = s * 0.30
    px = np.round(hand * scale + np.array([s * 0.5 + 0.25 * scale, s * 0.9])).astype(int)
    layer = np.ascontiguousarray(grad)
    for a, b in HAND_CONNECTIONS:
        cv2.line(layer, tuple(px[a]), tuple(px[b]), (255, 255, 255), max(3, s // 26), cv2.LINE_AA)
    for x, y in px:
        cv2.circle(layer, (int(x), int(y)), max(3, s // 34), (255, 255, 255), -1, cv2.LINE_AA)
    img = Image.fromarray(layer).convert("RGBA")
    img.putalpha(mask)
    return img.resize((size, size), Image.LANCZOS)
