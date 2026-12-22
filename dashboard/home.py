"""Home dashboard: status tiles and the Start / Stop / Pause controls."""
from __future__ import annotations

import customtkinter as ctk

from core.engine import EngineSnapshot
from dashboard import theme, viewmodel as vm
from dashboard.illustrations import render_logo
from dashboard.widgets import (StatusTile, ViewContext, heading, muted, pil_to_ctk, primary_button,
                               secondary_button, update)

TILE_TITLES = {"camera": "Webcam", "hand": "Hand detection", "mouse": "Mouse control",
               "voice": "Voice recognition", "gesture": "Current gesture"}
TILE_ORDER = tuple(TILE_TITLES)


class HomeView(ctk.CTkFrame):
    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=theme.PAD, pady=(theme.PAD, 8))
        header.grid_columnconfigure(1, weight=1)
        self._logo = pil_to_ctk(render_logo(72), (72, 72))
        ctk.CTkLabel(header, text="", image=self._logo).grid(row=0, column=0, rowspan=2, padx=(0, 16))
        heading(header, "Hand Gesture Controlled Mouse Pro", 26).grid(row=0, column=1, sticky="sw")
        muted(header, "Control your computer with your hand and your voice - no mouse needed.", 13).grid(
            row=1, column=1, sticky="nw")

        tiles = ctk.CTkFrame(self, fg_color="transparent")
        tiles.grid(row=1, column=0, sticky="ew", padx=theme.PAD - 6, pady=8)
        self.tiles = {}
        for col, key in enumerate(TILE_ORDER):
            tiles.grid_columnconfigure(col, weight=1, uniform="tile")
            tile = StatusTile(tiles, TILE_TITLES[key])
            tile.grid(row=0, column=col, sticky="nsew", padx=6)
            self.tiles[key] = tile

        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=2, column=0, sticky="ew", padx=theme.PAD, pady=(18, 8))
        for col in range(3):
            controls.grid_columnconfigure(col, weight=1, uniform="btn")
        self.start_btn = primary_button(controls, "Start Tracking", self._start)
        self.start_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.stop_btn = secondary_button(controls, "Stop Tracking", self._stop)
        self.stop_btn.grid(row=0, column=1, sticky="ew", padx=8)
        self.pause_btn = secondary_button(controls, "Pause", self._toggle_pause)
        self.pause_btn.grid(row=0, column=2, sticky="ew", padx=(8, 0))

        self.last_action = muted(self, "", 13)
        self.last_action.grid(row=3, column=0, sticky="ew", padx=theme.PAD + 4, pady=(8, 0))
        self.tip = muted(self, "Tip: hold a closed fist for half a second to switch gesture control off and on. "
                               "Your physical mouse and keyboard always keep working.", 12, wrap=820)
        self.tip.grid(row=4, column=0, sticky="ew", padx=theme.PAD + 4, pady=(4, 0))

    # -- actions
    def _start(self):
        self.ctx.engine.start_tracking()
        self.ctx.notify("Tracking started.", "ok")

    def _stop(self):
        self.ctx.engine.stop_tracking()
        self.ctx.notify("Tracking stopped.", "info")

    def _toggle_pause(self):
        paused = self.ctx.engine.toggle_paused()
        self.ctx.notify("Mouse control paused." if paused else "Mouse control resumed.", "warn" if paused else "ok")

    # -- periodic update
    def refresh(self, snap: EngineSnapshot) -> None:
        for tile in vm.home_tiles(snap, self.ctx.settings.voice_enabled):
            self.tiles[tile.key].show(tile)
        update(self.pause_btn, text=vm.pause_button_text(snap.paused), state="normal" if snap.tracking else "disabled")
        update(self.stop_btn, state="normal" if snap.tracking else "disabled")
        update(self.start_btn, state="disabled" if snap.tracking else "normal")
        update(self.last_action, text=f"Last action: {snap.last_action}" if snap.last_action else "")
