"""Test helpers: build HandFrame objects from the shared pose library."""
from __future__ import annotations

import numpy as np

from core.hand_tracking import HandFrame
from core.pose_library import (make_points, pose_double, pose_fist, pose_left, pose_move, pose_palm,  # noqa: F401
                               pose_right, pose_scroll)

W = H = 1000


def make_hand(points=None, confidence=0.9, **kwargs) -> HandFrame:
    pts = make_points(**kwargs) if points is None else points
    norm = np.zeros((21, 3), dtype=np.float32)
    norm[:, 0] = 0.5 + pts[:, 0] * 0.2
    norm[:, 1] = 0.9 + pts[:, 1] * 0.2
    return HandFrame(norm=norm, width=W, height=H, handedness="Right", confidence=confidence)
