"""Synthetic hand poses (21 landmarks) used for the Help illustrations and by the tests.

Image coordinates (y grows downward). Hand size, wrist -> middle knuckle, is exactly 1.0 and
the hand points up the screen. Because the Help screen draws THESE poses, a test can prove that
every illustration is classified as the gesture it claims to show.
"""
from __future__ import annotations

import numpy as np

_MCP_X = {"index": -0.35, "middle": 0.0, "ring": 0.30, "pinky": 0.55}
_BASE = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}
_TIP_ID = {"index": 8, "middle": 12, "ring": 16, "pinky": 20}


def make_points(extended=(), bent=None, pinch=None, thumb_out=True, dy=0.0, scale=1.0, dx=0.0):
    """extended: fingers held straight; others curled. bent: finger held half-bent (pinch pose).
    pinch: finger whose tip the thumb tip touches."""
    p = np.zeros((21, 2))
    p[0] = (0.0, 0.0)
    if thumb_out:
        p[1], p[2], p[3], p[4] = (-0.3, -0.2), (-0.55, -0.45), (-0.8, -0.65), (-1.05, -0.85)
    else:
        p[1], p[2], p[3], p[4] = (-0.3, -0.2), (-0.25, -0.4), (-0.15, -0.55), (-0.1, -0.6)
    for name, base in _BASE.items():
        x = _MCP_X[name]
        p[base] = (x, -1.0)
        if name in extended:
            p[base + 1], p[base + 2], p[base + 3] = (x, -1.45), (x, -1.75), (x, -2.0)
        elif name == bent:
            p[base + 1], p[base + 2], p[base + 3] = (x, -1.45), (x, -1.6), (x, -1.55)
        else:
            p[base + 1], p[base + 2], p[base + 3] = (x, -1.4), (x, -1.15), (x, -0.85)
    if pinch:
        p[4] = p[_TIP_ID[pinch]] + (0.05, 0.0)
    p = p * scale + np.array([dx, dy])
    return p


# Named poses
def pose_move():       return dict(extended=("index",))
def pose_scroll():     return dict(extended=("index", "middle"))
def pose_palm():       return dict(extended=("index", "middle", "ring", "pinky"))
def pose_fist():       return dict(extended=(), thumb_out=False)
def pose_left():       return dict(bent="index", pinch="index")
def pose_right():      return dict(bent="middle", pinch="middle")
def pose_double():     return dict(bent="ring", pinch="ring")
