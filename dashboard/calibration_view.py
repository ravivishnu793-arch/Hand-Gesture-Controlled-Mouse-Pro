"""Calibration page: guided steps, live preview with overlay, virtual-screen cursor test, save."""
from __future__ import annotations

import time

import customtkinter as ctk

from core.calibration import STEP_ORDER, TITLES, CalibrationSession, Step
from core.engine import EngineSnapshot
from dashboard import theme
from dashboard.calib_draw import draw_overlay, render_test_screen
from dashboard.widgets import (ViewContext, bgr_frame_to_ctk, card, font, heading, muted, placeholder_image,
                               primary_button, secondary_button, to_ctk_image, update)

TEST_SIZE = (320, 180)
IDLE_TEXT = ("Calibration teaches the app which part of the camera view should cover your whole screen. "
             "It takes about a minute. The real mouse does not move while you calibrate.")


class CalibrationView(ctk.CTkFrame):
    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self.session = None
        self._clock = time.monotonic
        self._last_frame_id = None
        self._image = None
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1, minsize=330)
        self.grid_rowconfigure(1, weight=1)
        heading(self, "Calibration").grid(row=0, column=0, columnspan=2, sticky="w", padx=theme.PAD, pady=(theme.PAD, 8))

        preview_card = card(self)
        preview_card.grid(row=1, column=0, sticky="nsew", padx=(theme.PAD, 8), pady=(0, theme.PAD))
        self._placeholder = to_ctk_image(placeholder_image(theme.PREVIEW_SIZE, "Press Start calibration"), theme.PREVIEW_SIZE)
        self.preview = ctk.CTkLabel(preview_card, text="", image=self._placeholder)
        self.preview.grid(row=0, column=0, padx=12, pady=12)

        side = card(self)
        side.grid(row=1, column=1, sticky="nsew", padx=(8, theme.PAD), pady=(0, theme.PAD))
        side.grid_columnconfigure(0, weight=1)
        self.step_labels = {}
        for i, step in enumerate(STEP_ORDER):
            label = ctk.CTkLabel(side, text=TITLES[step], font=font(13), text_color=theme.MUTED, anchor="w")
            label.grid(row=i, column=0, sticky="ew", padx=16, pady=(14 if i == 0 else 2, 0))
            self.step_labels[step] = label
        self.instruction = muted(side, IDLE_TEXT, 13, wrap=290)
        self.instruction.grid(row=5, column=0, sticky="ew", padx=16, pady=(14, 4))
        self.progress = ctk.CTkProgressBar(side, progress_color=theme.CYAN, fg_color=theme.BORDER)
        self.progress.grid(row=6, column=0, sticky="ew", padx=16, pady=4)
        self.progress.set(0)
        self.warning = ctk.CTkLabel(side, text="", font=font(12), text_color=theme.WARN, anchor="w", justify="left",
                                    wraplength=290)
        self.warning.grid(row=7, column=0, sticky="ew", padx=16, pady=(2, 4))

        self._test_placeholder = to_ctk_image(render_test_screen(_EmptyStatus()), TEST_SIZE)
        self.test_screen = ctk.CTkLabel(side, text="", image=self._test_placeholder)
        self.test_screen.grid(row=8, column=0, padx=16, pady=6)
        sens_row = ctk.CTkFrame(side, fg_color="transparent")
        sens_row.grid(row=9, column=0, sticky="ew", padx=16, pady=2)
        sens_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(sens_row, text="Sensitivity", font=font(12), text_color=theme.TEXT, anchor="w").grid(row=0, column=0)
        self.sens_slider = ctk.CTkSlider(sens_row, from_=0.3, to=3.0, number_of_steps=27, progress_color=theme.ACCENT,
                                         button_color=theme.CYAN, command=self._on_sensitivity)
        self.sens_slider.grid(row=0, column=1, sticky="ew", padx=8)
        self.sens_label = ctk.CTkLabel(sens_row, text="1.0x", font=font(12, "bold"), text_color=theme.CYAN, width=44)
        self.sens_label.grid(row=0, column=2)

        buttons = ctk.CTkFrame(side, fg_color="transparent")
        buttons.grid(row=10, column=0, sticky="ew", padx=16, pady=(10, 16))
        buttons.grid_columnconfigure((0, 1), weight=1, uniform="cb")
        self.start_btn = primary_button(buttons, "Start calibration", self.start, height=38)
        self.start_btn.grid(row=0, column=0, columnspan=2, sticky="ew", pady=3)
        self.continue_btn = secondary_button(buttons, "Continue", self._continue, height=36)
        self.continue_btn.grid(row=1, column=0, sticky="ew", padx=(0, 4), pady=3)
        self.restart_btn = secondary_button(buttons, "Restart", self._restart, height=36)
        self.restart_btn.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=3)
        self.save_btn = primary_button(buttons, "Save calibration", self.save, height=38)
        self.save_btn.grid(row=2, column=0, sticky="ew", padx=(0, 4), pady=3)
        self.cancel_btn = secondary_button(buttons, "Cancel", self.cancel, height=38)
        self.cancel_btn.grid(row=2, column=1, sticky="ew", padx=(4, 0), pady=3)
        self._set_buttons(None)

    # ------------------------------------------------------------------ actions
    @property
    def active(self) -> bool:
        return self.session is not None

    def start(self) -> None:
        if self.session is not None:
            return
        self.session = CalibrationSession(self.ctx.settings)
        self.sens_slider.set(self.session.sensitivity)
        self.sens_label.configure(text=f"{self.session.sensitivity:.1f}x")
        self.ctx.engine.begin_calibration()
        update(self.start_btn, state="disabled")                 # don't wait for the next refresh
        update(self.cancel_btn, state="normal")
        update(self.restart_btn, state="normal")
        self.ctx.notify("Calibration started: the real mouse will not move.", "info")

    def cancel(self, quiet: bool = False) -> None:
        if self.session is None:
            return
        self.session = None
        self.ctx.engine.end_calibration()
        self._reset_display()
        if not quiet:
            self.ctx.notify("Calibration cancelled. Nothing was changed.", "info")

    def on_hide(self) -> None:
        """Leaving the page cancels an unfinished calibration so the camera is not left running."""
        self.cancel(quiet=True)

    def _restart(self) -> None:
        if self.session is not None:
            self.session.restart()
            self.sens_slider.set(self.session.sensitivity)

    def _continue(self) -> None:
        if self.session is not None:
            self.session.advance()

    def _on_sensitivity(self, value: float) -> None:
        if self.session is not None:
            self.session.set_sensitivity(value)
            self.sens_label.configure(text=f"{self.session.sensitivity:.1f}x")

    def save(self) -> None:
        if self.session is None or not self.session.apply_to(self.ctx.settings):
            self.ctx.notify("Finish the corner steps before saving.", "warn")
            return
        try:
            path = self.ctx.save(self.ctx.settings)
        except OSError as exc:
            self.ctx.notify(f"Calibration applied but could not be saved to disk: {exc}", "bad")
        else:
            self.ctx.notify(f"Calibration saved to {path}", "ok")
        self.cancel(quiet=True)

    # ------------------------------------------------------------------ display
    def _reset_display(self) -> None:
        for step, label in self.step_labels.items():
            update(label, text_color=theme.MUTED)
        update(self.instruction, text=IDLE_TEXT)
        update(self.warning, text="")
        self.progress.set(0)
        self.preview.configure(image=self._placeholder)
        self._last_frame_id = None
        self.test_screen.configure(image=self._test_placeholder)
        self._set_buttons(None)

    def _set_buttons(self, status) -> None:
        running = status is not None
        update(self.start_btn, state="disabled" if running else "normal")
        update(self.cancel_btn, state="normal" if running else "disabled")
        update(self.restart_btn, state="normal" if running else "disabled")
        update(self.continue_btn, state="normal" if running and status.step is Step.SENSITIVITY else "disabled")
        update(self.save_btn, state="normal" if running and status.can_save else "disabled")

    def refresh(self, snap: EngineSnapshot) -> None:
        if self.session is None:
            return
        status = self.session.update(snap.pointer, snap.hand_detected, snap.hand_scale, self._clock())
        order = STEP_ORDER.index(status.step)
        for i, step in enumerate(STEP_ORDER):
            color = theme.CYAN if i == order else (theme.OK if i < order else theme.MUTED)
            update(self.step_labels[step], text_color=color)
        update(self.instruction, text=status.instruction)
        camera_problem = snap.camera_message if snap.camera_status in ("error", "reconnecting") else ""
        update(self.warning, text=camera_problem or status.warning)
        self.progress.set(status.progress)
        self._set_buttons(status)

        if snap.frame is not None:
            frame = draw_overlay(snap.frame, status, snap.pointer)
            image = bgr_frame_to_ctk(frame, theme.PREVIEW_SIZE)
            self.preview.configure(image=image)
            self._image = image
        if status.step in (Step.SENSITIVITY, Step.TEST):
            test_image = to_ctk_image(render_test_screen(status), TEST_SIZE)
            self.test_screen.configure(image=test_image)
            self._test_image = test_image


class _EmptyStatus:
    targets_hit = frozenset()
    cursor = None
