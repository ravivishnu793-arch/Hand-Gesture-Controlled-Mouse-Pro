"""Application launcher: open / close buttons for the four allow-listed apps."""
from __future__ import annotations

import queue
import threading

import customtkinter as ctk

from core.app_controller import APPS
from dashboard import theme
from dashboard.widgets import ViewContext, card, font, heading, muted, primary_button, secondary_button, update


class LauncherView(ctk.CTkFrame):
    ORDER = ("notepad", "calculator", "paint", "explorer")

    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self._results: "queue.Queue[tuple]" = queue.Queue()
        self.grid_columnconfigure((0, 1), weight=1, uniform="app")
        heading(self, "Application launcher").grid(row=0, column=0, columnspan=2, sticky="w", padx=theme.PAD,
                                                   pady=(theme.PAD, 4))
        muted(self, "Only these four applications can be opened or closed from here or by voice.", 13).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(0, 8))
        self.buttons = {}
        for i, key in enumerate(self.ORDER):
            box = card(self)
            box.grid(row=2 + i // 2, column=i % 2, sticky="nsew", padx=theme.PAD, pady=8)
            box.grid_columnconfigure((0, 1), weight=1, uniform="b")
            ctk.CTkLabel(box, text=APPS[key].display, font=font(18, "bold"), text_color=theme.TEXT, anchor="w").grid(
                row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 8))
            open_btn = primary_button(box, f"Open {APPS[key].display}", lambda k=key: self._run("open", k))
            open_btn.grid(row=1, column=0, sticky="ew", padx=(16, 6), pady=(0, 16))
            close_btn = secondary_button(box, f"Close {APPS[key].display}", lambda k=key: self._run("close", k))
            close_btn.grid(row=1, column=1, sticky="ew", padx=(6, 16), pady=(0, 16))
            self.buttons[(key, "open")], self.buttons[(key, "close")] = open_btn, close_btn
        self.result = ctk.CTkLabel(self, text="", font=font(13), text_color=theme.TEXT, anchor="w")
        self.result.grid(row=4, column=0, columnspan=2, sticky="ew", padx=theme.PAD + 4, pady=(8, 0))
        self.mode = muted(self, "", 12)
        self.mode.grid(row=5, column=0, columnspan=2, sticky="ew", padx=theme.PAD + 4)

    def _run(self, action: str, key: str) -> None:
        """Run on a worker thread: closing apps shells out and must not freeze the window."""
        apps = self.ctx.engine.apps
        def work():
            result = apps.open(key) if action == "open" else apps.close(key)
            self._results.put(result)
        threading.Thread(target=work, name=f"app-{action}-{key}", daemon=True).start()

    def refresh(self) -> None:
        while True:
            try:
                res = self._results.get_nowait()
            except queue.Empty:
                break
            self.result.configure(text=res.message, text_color=theme.OK if res.ok else theme.WARN)
            self.ctx.notify(res.message, "ok" if res.ok else "warn")
        update(self.mode, text="Test mode is on: nothing is really opened or closed." if self.ctx.settings.test_mode else "")
