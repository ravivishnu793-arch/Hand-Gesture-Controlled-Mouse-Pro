"""Drawing helpers for the calibration screen (OpenCV / numpy only, so they are unit-testable)."""
from __future__ import annotations

import cv2
import numpy as np

from core.calibration import TARGETS, TARGET_RADIUS_PX, VIRTUAL_H, VIRTUAL_W, Step

# frame overlay colours are BGR
B_CYAN = (255, 229, 0)
B_WHITE = (240, 240, 240)
B_GREEN = (166, 230, 46)
B_AMBER = (32, 176, 255)


def draw_overlay(frame: np.ndarray, status, pointer) -> np.ndarray:
    """Return a copy of the camera frame with guides, the captured area and a hold-progress ring."""
    out = frame.copy()
    h, w = out.shape[:2]

    def px(p):
        return int(round(p[0] * w)), int(round(p[1] * h))

    if status.step is Step.POSITION:
        cv2.rectangle(out, px((0.2, 0.15)), px((0.8, 0.9)), B_WHITE, 1, cv2.LINE_AA)
    if status.region is not None:
        left, top, right, bottom = status.region
        cv2.rectangle(out, px((left, top)), px((right, bottom)), B_CYAN, 2, cv2.LINE_AA)
    for key, point in status.captured.items():
        cv2.circle(out, px(point), 9, B_GREEN, 2, cv2.LINE_AA)
    if pointer is not None:
        centre = px(pointer)
        cv2.circle(out, centre, 6, B_AMBER, -1, cv2.LINE_AA)
        if 0.0 < status.progress < 1.0 and status.step in (Step.POSITION, Step.TOP_LEFT, Step.BOTTOM_RIGHT):
            cv2.ellipse(out, centre, (18, 18), -90, 0, int(360 * status.progress), B_CYAN, 3, cv2.LINE_AA)
    return out


def render_test_screen(status, size=(VIRTUAL_W, VIRTUAL_H)) -> np.ndarray:
    """RGB image of the virtual screen: targets (green when reached) and the cursor."""
    w, h = size
    img = np.full((h, w, 3), (10, 17, 31), np.uint8)
    cv2.rectangle(img, (0, 0), (w - 1, h - 1), (30, 47, 80), 2)
    scale_x, scale_y = w / VIRTUAL_W, h / VIRTUAL_H
    for i, (fx, fy) in enumerate(TARGETS):
        centre = (int(fx * w), int(fy * h))
        radius = max(4, int(TARGET_RADIUS_PX * scale_x))
        if i in status.targets_hit:
            cv2.circle(img, centre, radius, (46, 230, 166), -1, cv2.LINE_AA)
        else:
            cv2.circle(img, centre, radius, (0, 229, 255), 2, cv2.LINE_AA)
    if status.cursor is not None:
        cv2.circle(img, (int(status.cursor[0] * w), int(status.cursor[1] * h)), 6, (255, 255, 255), -1, cv2.LINE_AA)
    return img
