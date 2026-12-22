"""Help: every gesture with an illustration and plain instructions, plus voice and safety notes."""
from __future__ import annotations

import customtkinter as ctk

from config import APP_NAME, APP_VERSION
from core.voice_controller import supported_phrases
from dashboard import theme
from dashboard.illustrations import GESTURES, render_gesture
from dashboard.widgets import card, font, heading, muted, to_ctk_image

IMG = 190


class HelpView(ctk.CTkScrollableFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure((0, 1), weight=1, uniform="g")
        heading(self, "Help: gestures").grid(row=0, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(theme.PAD, 4))
        muted(self, "Sit about an arm's length from the camera with your hand clearly in view and good light on it. "
                    "Use one hand.", 13, wrap=820).grid(row=1, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(0, 8))
        self._images = []
        for i, g in enumerate(GESTURES):
            box = card(self)
            box.grid(row=2 + i // 2, column=i % 2, sticky="nsew", padx=theme.PAD, pady=8)
            box.grid_columnconfigure(1, weight=1)
            image = to_ctk_image(render_gesture(g.key, IMG), (IMG, IMG))
            self._images.append(image)
            ctk.CTkLabel(box, text="", image=image).grid(row=0, column=0, rowspan=2, padx=12, pady=12)
            ctk.CTkLabel(box, text=g.title, font=font(17, "bold"), text_color=theme.CYAN, anchor="w").grid(
                row=0, column=1, sticky="sw", padx=(4, 12), pady=(16, 2))
            ctk.CTkLabel(box, text=g.instructions, font=font(13), text_color=theme.TEXT, anchor="nw", justify="left",
                         wraplength=250).grid(row=1, column=1, sticky="new", padx=(4, 12), pady=(0, 12))
        row = 2 + (len(GESTURES) + 1) // 2
        heading(self, "Voice commands", 18).grid(row=row, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(18, 4))
        muted(self, "Say any of: " + ", ".join(supported_phrases()) + ".", 13, wrap=820).grid(
            row=row + 1, column=0, columnspan=2, sticky="w", padx=theme.PAD)
        heading(self, "Safety", 18).grid(row=row + 2, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(18, 4))
        muted(self, "Your physical mouse and keyboard always keep working. To stop gesture control instantly, push the "
                    "mouse into the top-left corner of the screen (failsafe), hold a closed fist, or press Stop Tracking.",
              13, wrap=820).grid(row=row + 3, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(0, 8))
        muted(self, f"{APP_NAME}  -  version {APP_VERSION}", 12).grid(
            row=row + 4, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(0, theme.PAD))
