"""Small reusable CustomTkinter building blocks shared by the dashboard views."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import customtkinter as ctk
import numpy as np
from PIL import Image

from config import Settings, save_settings
from core.engine import AppEngine
from dashboard import theme
from dashboard.viewmodel import Tile


@dataclass
class ViewContext:
    """What every view needs: the engine, the live settings, and a way to show messages."""
    engine: AppEngine
    settings: Settings
    notify: Callable[[str, str], None]                      # (message, level: ok|warn|bad|info)
    save: Callable[[Settings], Path] = save_settings
    navigate: Callable[[str], None] = lambda key: None      # switch to another page by key


def update(widget, **options) -> bool:
    """configure() only when something changed. The 30 fps update loop would otherwise make every
    label and button repaint 30 times a second, which wastes CPU."""
    cache = getattr(widget, "_ui_cache", None)
    if cache is None:
        cache = widget._ui_cache = {}
    changed = {k: v for k, v in options.items() if k not in cache or cache[k] != v}
    if not changed:
        return False
    widget.configure(**changed)
    cache.update(changed)
    return True


def font(size: int = 13, weight: str = "normal"):
    # Created lazily: CTkFont needs the root window to exist already.
    return ctk.CTkFont(family=theme.FONT_FAMILY, size=size, weight=weight)


def card(parent, **kwargs):
    kwargs.setdefault("fg_color", theme.CARD)
    kwargs.setdefault("corner_radius", theme.RADIUS)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", theme.BORDER)
    return ctk.CTkFrame(parent, **kwargs)


def heading(parent, text: str, size: int = 22):
    return ctk.CTkLabel(parent, text=text, font=font(size, "bold"), text_color=theme.TEXT, anchor="w")


def muted(parent, text: str = "", size: int = 12, wrap: int = 0):
    return ctk.CTkLabel(parent, text=text, font=font(size), text_color=theme.MUTED, anchor="w",
                        justify="left", wraplength=wrap)


def primary_button(parent, text: str, command, **kw):
    options = dict(font=font(14, "bold"), height=42, corner_radius=12, fg_color=theme.ACCENT,
                   hover_color=theme.ACCENT_HOVER, text_color="#FFFFFF")
    options.update(kw)                                      # callers may override e.g. width / height
    return ctk.CTkButton(parent, text=text, command=command, **options)


def secondary_button(parent, text: str, command, **kw):
    options = dict(font=font(14, "bold"), height=42, corner_radius=12, fg_color="transparent", border_width=2,
                   border_color=theme.ACCENT, hover_color=theme.CARD_ALT, text_color=theme.TEXT)
    options.update(kw)
    return ctk.CTkButton(parent, text=text, command=command, **options)


def to_ctk_image(rgb: np.ndarray, size: tuple) -> "ctk.CTkImage":
    img = Image.fromarray(np.ascontiguousarray(rgb))
    return ctk.CTkImage(light_image=img, dark_image=img, size=size)


def pil_to_ctk(img: Image.Image, size: tuple) -> "ctk.CTkImage":
    return ctk.CTkImage(light_image=img, dark_image=img, size=size)


def bgr_frame_to_ctk(frame: np.ndarray, size: tuple) -> "ctk.CTkImage":
    rgb = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    return to_ctk_image(rgb, size)


def placeholder_image(size: tuple, message: str) -> np.ndarray:
    img = np.zeros((size[1], size[0], 3), np.uint8)
    img[:] = (24, 15, 8)[::-1]                                  # dark navy (RGB)
    (w, h), _ = cv2.getTextSize(message, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 1)
    cv2.putText(img, message, (max(10, (size[0] - w) // 2), size[1] // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (143, 164, 196), 1, cv2.LINE_AA)
    return img


class StatusTile(ctk.CTkFrame):
    """Card showing a title, a coloured status value and an optional detail line."""

    def __init__(self, parent, title: str):
        super().__init__(parent, fg_color=theme.CARD, corner_radius=theme.RADIUS, border_width=1,
                         border_color=theme.BORDER)
        self.title = ctk.CTkLabel(self, text=title, font=font(12), text_color=theme.MUTED, anchor="w")
        self.title.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 0))
        self.value = ctk.CTkLabel(self, text="-", font=font(18, "bold"), text_color=theme.OFF, anchor="w")
        self.value.grid(row=1, column=0, sticky="ew", padx=16, pady=(2, 0))
        self.detail = ctk.CTkLabel(self, text="", font=font(11), text_color=theme.MUTED, anchor="w",
                                   justify="left", wraplength=170)
        self.detail.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))
        self.grid_columnconfigure(0, weight=1)

    def show(self, tile: Tile) -> None:
        update(self.value, text=tile.value, text_color=theme.LEVEL_COLORS.get(tile.level, theme.TEXT))
        update(self.detail, text=tile.detail)
