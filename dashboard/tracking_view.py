"""Live tracking: webcam preview with the 21 landmarks, gesture, confidence and cursor status."""
from __future__ import annotations

import customtkinter as ctk

from core.engine import EngineSnapshot
from dashboard import theme, viewmodel as vm
from dashboard.widgets import (ViewContext, bgr_frame_to_ctk, card, font, heading, muted, placeholder_image,
                               primary_button, secondary_button, to_ctk_image, update)

PLACEHOLDER_TEXT = "Camera is off - press Start Tracking"


class TrackingView(ctk.CTkFrame):
    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1, minsize=250)
        self.grid_rowconfigure(1, weight=1)

        heading(self, "Live tracking").grid(row=0, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(theme.PAD, 8))

        preview_card = card(self)
        preview_card.grid(row=1, column=0, sticky="nsew", padx=(theme.PAD, 8), pady=(0, theme.PAD))
        preview_card.grid_columnconfigure(0, weight=1)
        preview_card.grid_rowconfigure(0, weight=1)
        self._placeholder = to_ctk_image(placeholder_image(theme.PREVIEW_SIZE, PLACEHOLDER_TEXT), theme.PREVIEW_SIZE)
        self.preview = ctk.CTkLabel(preview_card, text="", image=self._placeholder)
        self.preview.grid(row=0, column=0, padx=12, pady=12)
        self._showing_placeholder = True
        self._last_frame_id = None

        side = card(self)
        side.grid(row=1, column=1, sticky="nsew", padx=(8, theme.PAD), pady=(0, theme.PAD))
        side.grid_columnconfigure(0, weight=1)
        muted(side, "Detected gesture", 12).grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 0))
        self.gesture = ctk.CTkLabel(side, text="-", font=font(20, "bold"), text_color=theme.CYAN, anchor="w",
                                    wraplength=220, justify="left")
        self.gesture.grid(row=1, column=0, sticky="ew", padx=16)
        muted(side, "Tracking confidence", 12).grid(row=2, column=0, sticky="ew", padx=16, pady=(16, 0))
        self.conf_bar = ctk.CTkProgressBar(side, progress_color=theme.ACCENT, fg_color=theme.BORDER)
        self.conf_bar.grid(row=3, column=0, sticky="ew", padx=16, pady=(6, 0))
        self.conf_bar.set(0)
        self.conf_text = muted(side, "-", 12)
        self.conf_text.grid(row=4, column=0, sticky="ew", padx=16)
        muted(side, "Cursor", 12).grid(row=5, column=0, sticky="ew", padx=16, pady=(16, 0))
        self.cursor = ctk.CTkLabel(side, text="-", font=font(15, "bold"), text_color=theme.TEXT, anchor="w")
        self.cursor.grid(row=6, column=0, sticky="ew", padx=16)
        muted(side, "Camera", 12).grid(row=7, column=0, sticky="ew", padx=16, pady=(16, 0))
        self.fps = ctk.CTkLabel(side, text="-", font=font(15, "bold"), text_color=theme.TEXT, anchor="w")
        self.fps.grid(row=8, column=0, sticky="ew", padx=16)
        self.message = muted(side, "", 12, wrap=220)
        self.message.grid(row=9, column=0, sticky="ew", padx=16, pady=(6, 0))
        primary_button(side, "Start Tracking", lambda: ctx.engine.start_tracking()).grid(
            row=10, column=0, sticky="ew", padx=16, pady=(20, 6))
        secondary_button(side, "Stop Tracking", lambda: ctx.engine.stop_tracking()).grid(
            row=11, column=0, sticky="ew", padx=16, pady=(0, 16))

    def refresh(self, snap: EngineSnapshot) -> None:
        if snap.frame is not None:
            if id(snap.frame) != self._last_frame_id:
                self._last_frame_id = id(snap.frame)
                image = bgr_frame_to_ctk(snap.frame, theme.PREVIEW_SIZE)
                self.preview.configure(image=image)
                self._image = image                              # keep a reference or Tk drops it
                self._showing_placeholder = False
        elif not self._showing_placeholder:
            self.preview.configure(image=self._placeholder)
            self._showing_placeholder = True
            self._last_frame_id = None

        if snap.tracking and snap.hand_detected:
            update(self.gesture, text=vm.gesture_label(snap.gesture))
            self.conf_bar.set(max(0.0, min(1.0, snap.confidence)))
            update(self.conf_text, text=f"{snap.confidence:.0%}")
        else:
            update(self.gesture, text="No hand detected" if snap.tracking else "-")
            self.conf_bar.set(0)
            update(self.conf_text, text="-")
        update(self.cursor, text=vm.cursor_status_text(snap))
        update(self.fps, text=f"{snap.fps:.0f} FPS" if snap.tracking and snap.fps else "-")
        update(self.message, text=snap.camera_message if snap.camera_status in ("reconnecting", "error") else "")
