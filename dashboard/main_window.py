"""Main window: sidebar navigation, page container, status bar and the UI update loop."""
from __future__ import annotations

import logging
import queue
import time
from typing import Optional

import customtkinter as ctk

from config import Settings, load_settings
from core.engine import AppEngine
from dashboard import theme
from dashboard.calibration_view import CalibrationView
from dashboard.help_view import HelpView
from dashboard.home import HomeView
from dashboard.icons import render_icon
from dashboard.illustrations import render_logo
from dashboard.launcher_view import LauncherView
from dashboard.settings import SettingsView
from dashboard.tracking_view import TrackingView
from dashboard.voice_view import VoiceView
from dashboard.widgets import ViewContext, font, pil_to_ctk, update

log = logging.getLogger(__name__)

TICK_MS = 33              # while tracking: smooth video
IDLE_TICK_MS = 100        # tracking stopped: nothing moves, so poll less and save CPU
NOTICE_SECONDS = 6.0
NAV = [("home", "Home", "home"), ("tracking", "Live tracking", "tracking"), ("calibration", "Calibration", "calibrate"),
       ("gestures", "Gesture settings", "gestures"),
       ("voice", "Voice settings", "voice"), ("apps", "Apps", "apps"), ("help", "Help", "help")]


class MainWindow(ctk.CTk):
    def __init__(self, engine: AppEngine):
        super().__init__()
        self.engine = engine
        self.title("Hand Gesture Controlled Mouse Pro")
        self.geometry("1200x780")
        self.minsize(theme.MIN_WIDTH, theme.MIN_HEIGHT)
        self.configure(fg_color=theme.BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._closing = False
        self._notice_until = 0.0
        self._fast = False

        ctx = ViewContext(engine=engine, settings=engine.settings, notify=self.notify, navigate=self.show)

        # ---- sidebar
        sidebar = ctk.CTkFrame(self, fg_color=theme.SIDEBAR, corner_radius=0, width=230)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsw")
        sidebar.grid_propagate(False)
        self._logo = pil_to_ctk(render_logo(44), (44, 44))
        top = ctk.CTkFrame(sidebar, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(20, 18))
        ctk.CTkLabel(top, text="", image=self._logo).pack(side="left")
        ctk.CTkLabel(top, text="Gesture Mouse\nPro", font=font(15, "bold"), text_color=theme.TEXT, justify="left",
                     anchor="w").pack(side="left", padx=10)
        self._icons = {}
        self.nav_buttons = {}
        for key, label, icon in NAV:
            self._icons[key] = (pil_to_ctk(render_icon(icon, 22, (143, 164, 196, 255)), (22, 22)),
                                pil_to_ctk(render_icon(icon, 22, (0, 229, 255, 255)), (22, 22)))
            btn = ctk.CTkButton(sidebar, text="  " + label, image=self._icons[key][0], compound="left", anchor="w",
                                height=44, corner_radius=12, font=font(14, "bold"), fg_color="transparent",
                                text_color=theme.MUTED, hover_color=theme.CARD_ALT,
                                command=lambda k=key: self.show(k))
            btn.pack(fill="x", padx=12, pady=3)
            self.nav_buttons[key] = btn
        self.mode_label = ctk.CTkLabel(sidebar, text="", font=font(12, "bold"), text_color=theme.CYAN)
        self.mode_label.pack(side="bottom", pady=16)

        # ---- pages
        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.grid(row=0, column=1, sticky="nsew")
        self.container.grid_columnconfigure(0, weight=1)
        self.container.grid_rowconfigure(0, weight=1)
        self.views = {
            "home": HomeView(self.container, ctx),
            "tracking": TrackingView(self.container, ctx),
            "calibration": CalibrationView(self.container, ctx),
            "gestures": SettingsView(self.container, ctx),
            "voice": VoiceView(self.container, ctx),
            "apps": LauncherView(self.container, ctx),
            "help": HelpView(self.container),
        }
        for view in self.views.values():
            view.grid(row=0, column=0, sticky="nsew")
            view.grid_remove()
        self.current = ""

        # ---- status bar
        self.status = ctk.CTkLabel(self, text="", font=font(12), text_color=theme.MUTED, anchor="w", height=30)
        self.status.grid(row=1, column=1, sticky="ew", padx=theme.PAD)

        for warning in engine.startup_warnings:
            self.notify(warning, "warn")
        self.show("home")
        self.after(TICK_MS, self._tick)

    # ------------------------------------------------------------------ navigation / messages
    def show(self, key: str) -> None:
        if key == self.current:
            return
        if self.current:
            on_hide = getattr(self.views[self.current], "on_hide", None)
            if on_hide is not None:
                on_hide()
            self.views[self.current].grid_remove()
        self.current = key
        self.views[key].grid()
        for name, btn in self.nav_buttons.items():
            active = name == key
            btn.configure(fg_color=theme.CARD_ALT if active else "transparent",
                          text_color=theme.CYAN if active else theme.MUTED,
                          image=self._icons[name][1 if active else 0])

    def notify(self, message: str, level: str = "info") -> None:
        color = theme.LEVEL_COLORS.get(level, theme.MUTED)
        self.status.configure(text=message, text_color=color)
        self._notice_until = time.monotonic() + NOTICE_SECONDS

    # ------------------------------------------------------------------ update loop
    def _tick(self) -> None:
        if self._closing:
            return
        try:
            snap = self.engine.poll()
            self._fast = snap.tracking
            self.views["home"].refresh(snap)
            if self.current == "tracking":
                self.views["tracking"].refresh(snap)
            elif self.current == "calibration":
                self.views["calibration"].refresh(snap)
            self.views["voice"].refresh(snap.voice_status, self.engine.voice.last_error)
            self.views["apps"].refresh()
            while True:
                try:
                    self.views["voice"].add_event(self.engine.voice.events.get_nowait())
                except queue.Empty:
                    break
            update(self.mode_label, text="TEST MODE" if snap.test_mode else "")
            if self.status.cget("text") and time.monotonic() > self._notice_until:
                self.status.configure(text="")
            if self.engine.quit_requested.is_set():
                self.close()
                return
        except Exception:                      # a UI glitch must never kill the loop silently
            log.exception("UI update failed")
        self.after(TICK_MS if self._fast else IDLE_TICK_MS, self._tick)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self.engine.shutdown()
        finally:
            self.destroy()


def run_dashboard(settings: Optional[Settings] = None) -> int:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    engine = AppEngine(settings or load_settings())
    window = MainWindow(engine)
    window.mainloop()
    return 0
