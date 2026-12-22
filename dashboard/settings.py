"""Gesture settings: per-gesture switches, sensitivity / smoothing / cooldown / scroll speed, test mode."""
from __future__ import annotations

import customtkinter as ctk

from config import Settings
from dashboard import theme, viewmodel as vm
from dashboard.widgets import ViewContext, card, font, heading, muted, secondary_button, primary_button

DOUBLE_CLICK_LABELS = {"ring_pinch": "Thumb + ring finger", "pinky_pinch": "Thumb + pinky"}
CAMERA_CHOICES = [f"Camera {i}" for i in range(4)]
RESET_FIELDS = ("sensitivity", "smoothing", "click_cooldown_ms", "scroll_speed", "pinch_threshold",
                "double_click_gesture", "fist_hold_ms")


class SettingsView(ctk.CTkScrollableFrame):
    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self.grid_columnconfigure(0, weight=1)
        s = ctx.settings
        heading(self, "Gesture settings").grid(row=0, column=0, sticky="w", padx=theme.PAD, pady=(theme.PAD, 8))

        # ---- safety / test mode
        safety = card(self)
        safety.grid(row=1, column=0, sticky="ew", padx=theme.PAD, pady=8)
        safety.grid_columnconfigure(0, weight=1)
        self.test_var = ctk.BooleanVar(value=s.test_mode)
        ctk.CTkSwitch(safety, text="Test mode (recognize gestures but never move or click the real mouse)",
                      variable=self.test_var, command=self._on_test_mode, font=font(13), text_color=theme.TEXT,
                      progress_color=theme.ACCENT).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))
        muted(safety, "Failsafe is always on: push your physical mouse into the top-left screen corner to stop "
                      "mouse control instantly.", 12, wrap=760).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))

        # ---- gesture switches
        gestures = card(self)
        gestures.grid(row=2, column=0, sticky="ew", padx=theme.PAD, pady=8)
        gestures.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(gestures, text="Enabled gestures", font=font(15, "bold"), text_color=theme.TEXT,
                     anchor="w").grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        self.gesture_vars = {}
        for i, (key, label) in enumerate(vm.GESTURE_TOGGLES, start=1):
            var = ctk.BooleanVar(value=bool(s.gesture_enabled.get(key, True)))
            self.gesture_vars[key] = var
            ctk.CTkSwitch(gestures, text=label, variable=var, command=lambda k=key: self._on_gesture(k),
                          font=font(13), text_color=theme.TEXT, progress_color=theme.ACCENT).grid(
                row=i, column=0, sticky="w", padx=16, pady=5)
        ctk.CTkLabel(gestures, text="").grid(row=len(vm.GESTURE_TOGGLES) + 1, column=0, pady=4)

        # ---- sliders
        tuning = card(self)
        tuning.grid(row=3, column=0, sticky="ew", padx=theme.PAD, pady=8)
        tuning.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(tuning, text="Cursor and clicks", font=font(15, "bold"), text_color=theme.TEXT,
                     anchor="w").grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 6))
        self.sliders = {}
        for i, (field, label, lo, hi, steps, fmt) in enumerate(vm.SLIDERS, start=1):
            ctk.CTkLabel(tuning, text=label, font=font(13), text_color=theme.TEXT, anchor="w", width=150).grid(
                row=i, column=0, sticky="w", padx=(16, 8), pady=8)
            slider = ctk.CTkSlider(tuning, from_=lo, to=hi, number_of_steps=steps, progress_color=theme.ACCENT,
                                   button_color=theme.CYAN, button_hover_color=theme.ACCENT_HOVER,
                                   command=lambda v, f=field: self._on_slider(f, v))
            slider.grid(row=i, column=1, sticky="ew", padx=8, pady=8)
            value_label = ctk.CTkLabel(tuning, text="", font=font(13, "bold"), text_color=theme.CYAN, width=80, anchor="e")
            value_label.grid(row=i, column=2, sticky="e", padx=(8, 16), pady=8)
            self.sliders[field] = (slider, value_label, fmt)
        row = len(vm.SLIDERS) + 1
        ctk.CTkLabel(tuning, text="Double-click gesture", font=font(13), text_color=theme.TEXT, anchor="w",
                     width=150).grid(row=row, column=0, sticky="w", padx=(16, 8), pady=(8, 16))
        self.dc_menu = ctk.CTkOptionMenu(tuning, values=list(DOUBLE_CLICK_LABELS.values()),
                                         command=self._on_double_click, fg_color=theme.CARD_ALT,
                                         button_color=theme.ACCENT, button_hover_color=theme.ACCENT_HOVER)
        self.dc_menu.grid(row=row, column=1, sticky="w", padx=8, pady=(8, 16))

        # ---- camera and calibration
        cam = card(self)
        cam.grid(row=4, column=0, sticky="ew", padx=theme.PAD, pady=8)
        cam.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(cam, text="Camera", font=font(13), text_color=theme.TEXT, anchor="w", width=150).grid(
            row=0, column=0, sticky="w", padx=(16, 8), pady=(14, 6))
        self.camera_menu = ctk.CTkOptionMenu(cam, values=CAMERA_CHOICES, command=self._on_camera,
                                             fg_color=theme.CARD_ALT, button_color=theme.ACCENT,
                                             button_hover_color=theme.ACCENT_HOVER)
        self.camera_menu.grid(row=0, column=1, sticky="w", padx=8, pady=(14, 6))
        muted(cam, "Pick another number if the wrong camera opens (for example a virtual camera).", 12).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 6))
        secondary_button(cam, "Calibrate cursor area...", lambda: ctx.navigate("calibration"), width=240, height=38).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=16, pady=(6, 16))

        # ---- buttons
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=5, column=0, sticky="ew", padx=theme.PAD, pady=(8, theme.PAD))
        primary_button(buttons, "Save settings", self._save).grid(row=0, column=0, padx=(0, 10))
        secondary_button(buttons, "Reset to defaults", self._reset).grid(row=0, column=1)
        self.load_values()

    # -- sync widgets from settings
    def load_values(self) -> None:
        s = self.ctx.settings
        self.test_var.set(s.test_mode)
        for key, var in self.gesture_vars.items():
            var.set(bool(s.gesture_enabled.get(key, True)))
        for field, (slider, label, fmt) in self.sliders.items():
            value = getattr(s, field)
            slider.set(value)
            label.configure(text=fmt.format(value))
        self.dc_menu.set(DOUBLE_CLICK_LABELS[s.double_click_gesture])
        self.camera_menu.set(f"Camera {s.camera_index}")

    # -- callbacks
    def _on_test_mode(self) -> None:
        wanted = bool(self.test_var.get())
        ok, message = self.ctx.engine.set_test_mode(wanted)
        if not ok:
            self.test_var.set(not wanted)
            self.ctx.notify(message, "bad")
        else:
            self.ctx.notify(message, "info" if wanted else "warn")

    def _on_gesture(self, key: str) -> None:
        self.ctx.settings.gesture_enabled[key] = bool(self.gesture_vars[key].get())

    def _on_slider(self, field: str, value: float) -> None:
        s = self.ctx.settings
        current = getattr(s, field)
        setattr(s, field, int(round(value)) if isinstance(current, int) else float(value))
        s.validate()
        slider, label, fmt = self.sliders[field]
        label.configure(text=fmt.format(getattr(s, field)))

    def _on_double_click(self, choice: str) -> None:
        for key, text in DOUBLE_CLICK_LABELS.items():
            if text == choice:
                self.ctx.settings.double_click_gesture = key
        self.ctx.settings.validate()

    def _on_camera(self, choice: str) -> None:
        self.ctx.settings.camera_index = int(choice.split()[-1])
        self.ctx.settings.validate()
        if self.ctx.engine.tracking:                         # restart so the new camera is used right away
            self.ctx.engine.stop_tracking()
            self.ctx.engine.start_tracking()
        self.ctx.notify(f"Using {choice}.", "info")

    def _save(self) -> None:
        try:
            path = self.ctx.save(self.ctx.settings)
        except OSError as exc:
            self.ctx.notify(f"Could not save settings: {exc}", "bad")
            return
        self.ctx.notify(f"Settings saved to {path}", "ok")

    def _reset(self) -> None:
        defaults = Settings().validate()
        s = self.ctx.settings
        for field in RESET_FIELDS:
            setattr(s, field, getattr(defaults, field))
        s.gesture_enabled = dict(defaults.gesture_enabled)
        s.validate()
        self.load_values()
        self.ctx.notify("Gesture settings reset to defaults (not saved yet).", "info")
