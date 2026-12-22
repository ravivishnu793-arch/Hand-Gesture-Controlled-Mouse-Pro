"""Voice settings: enable switch, microphone and language choice, status, command history."""
from __future__ import annotations

import customtkinter as ctk

from core.voice_controller import VoiceEvent, list_microphones, supported_phrases
from dashboard import theme, viewmodel as vm
from dashboard.widgets import ViewContext, card, font, heading, muted, primary_button, secondary_button, update

DEFAULT_MIC = "Default microphone"
LANGUAGES = {"English (US)": "en-US", "English (India)": "en-IN", "English (UK)": "en-GB", "English (Australia)": "en-AU"}
MAX_LOG_LINES = 200
STATUS_TEXT = {"off": ("Not listening", "off"), "starting": ("Starting...", "warn"), "listening": ("Listening", "ok"),
               "processing": ("Processing...", "info"), "error": ("Microphone error", "bad"),
               "unavailable": ("Unavailable", "bad")}


class VoiceView(ctk.CTkFrame):
    def __init__(self, parent, ctx: ViewContext):
        super().__init__(parent, fg_color="transparent")
        self.ctx = ctx
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        heading(self, "Voice settings").grid(row=0, column=0, sticky="w", padx=theme.PAD, pady=(theme.PAD, 8))

        top = card(self)
        top.grid(row=1, column=0, sticky="ew", padx=theme.PAD, pady=8)
        top.grid_columnconfigure(1, weight=1)
        self.enable_var = ctk.BooleanVar(value=ctx.settings.voice_enabled)
        ctk.CTkSwitch(top, text="Enable voice control", variable=self.enable_var, command=self._on_enable,
                      font=font(14, "bold"), text_color=theme.TEXT, progress_color=theme.ACCENT).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 8))
        self.status = ctk.CTkLabel(top, text="Not listening", font=font(14, "bold"), text_color=theme.OFF, anchor="e")
        self.status.grid(row=0, column=2, sticky="e", padx=16, pady=(14, 8))

        ctk.CTkLabel(top, text="Microphone", font=font(13), text_color=theme.TEXT, anchor="w").grid(
            row=1, column=0, sticky="w", padx=16, pady=6)
        self.mic_names = [DEFAULT_MIC]
        self.mic_menu = ctk.CTkOptionMenu(top, values=self.mic_names, command=self._on_mic, fg_color=theme.CARD_ALT,
                                          button_color=theme.ACCENT, button_hover_color=theme.ACCENT_HOVER)
        self.mic_menu.grid(row=1, column=1, sticky="ew", padx=8, pady=6)
        secondary_button(top, "Refresh", self.refresh_microphones, width=100, height=34).grid(
            row=1, column=2, sticky="e", padx=16, pady=6)
        ctk.CTkLabel(top, text="Language", font=font(13), text_color=theme.TEXT, anchor="w").grid(
            row=2, column=0, sticky="w", padx=16, pady=6)
        self.lang_menu = ctk.CTkOptionMenu(top, values=list(LANGUAGES), command=self._on_language,
                                           fg_color=theme.CARD_ALT, button_color=theme.ACCENT,
                                           button_hover_color=theme.ACCENT_HOVER)
        self.lang_menu.grid(row=2, column=1, sticky="w", padx=8, pady=6)
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=3, column=0, columnspan=3, sticky="w", padx=16, pady=(8, 6))
        primary_button(btns, "Start listening", self._start, width=160).grid(row=0, column=0, padx=(0, 10))
        secondary_button(btns, "Stop listening", self._stop, width=160).grid(row=0, column=1)
        self.note = muted(top, "Speech is transcribed by Google's web service: your voice audio is sent to Google "
                               "and an internet connection is required.", 12, wrap=760)
        self.note.grid(row=4, column=0, columnspan=3, sticky="w", padx=16, pady=(4, 4))
        self.error = ctk.CTkLabel(top, text="", font=font(12), text_color=theme.DANGER, anchor="w", justify="left",
                                  wraplength=760)
        self.error.grid(row=5, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 12))

        lower = ctk.CTkFrame(self, fg_color="transparent")
        lower.grid(row=2, column=0, sticky="nsew", padx=theme.PAD - 6, pady=(0, theme.PAD))
        lower.grid_columnconfigure(0, weight=3)
        lower.grid_columnconfigure(1, weight=2)
        lower.grid_rowconfigure(0, weight=1)
        hist = card(lower)
        hist.grid(row=0, column=0, sticky="nsew", padx=6)
        hist.grid_columnconfigure(0, weight=1)
        hist.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(hist, text="Recognized command history", font=font(14, "bold"), text_color=theme.TEXT,
                     anchor="w").grid(row=0, column=0, sticky="w", padx=16, pady=(12, 4))
        self.log = ctk.CTkTextbox(hist, fg_color=theme.SURFACE, text_color=theme.TEXT, font=("Consolas", 12),
                                  wrap="word", height=200)
        self.log.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self.log.configure(state="disabled")
        cmds = card(lower)
        cmds.grid(row=0, column=1, sticky="nsew", padx=6)
        cmds.grid_columnconfigure(0, weight=1)
        cmds.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(cmds, text="You can say", font=font(14, "bold"), text_color=theme.TEXT, anchor="w").grid(
            row=0, column=0, sticky="w", padx=16, pady=(12, 4))
        phrases = ctk.CTkTextbox(cmds, fg_color=theme.SURFACE, text_color=theme.MUTED, font=("Consolas", 12), height=200)
        phrases.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        phrases.insert("1.0", "\n".join(supported_phrases()))
        phrases.configure(state="disabled")

        self._sync_language()
        self.refresh_microphones()

    # -- microphone / language
    def refresh_microphones(self) -> None:
        devices, error = list_microphones()
        self.mic_names = [DEFAULT_MIC] + [f"{i}: {name}" for i, name in devices]
        self.mic_menu.configure(values=self.mic_names)
        index = self.ctx.settings.microphone_index
        chosen = next((n for n in self.mic_names if n.startswith(f"{index}:")), DEFAULT_MIC) if index is not None else DEFAULT_MIC
        self.mic_menu.set(chosen)
        self.error.configure(text=error)

    def _on_mic(self, choice: str) -> None:
        self.ctx.settings.microphone_index = None if choice == DEFAULT_MIC else int(choice.split(":", 1)[0])
        self._restart_if_running()

    def _sync_language(self) -> None:
        current = self.ctx.settings.voice_language
        self.lang_menu.set(next((name for name, code in LANGUAGES.items() if code == current), "English (US)"))

    def _on_language(self, choice: str) -> None:
        self.ctx.settings.voice_language = LANGUAGES[choice]

    def _restart_if_running(self) -> None:
        if self.ctx.engine.voice.running:
            self.ctx.engine.stop_voice()
            self.ctx.engine.start_voice()

    # -- enable / start / stop
    def _on_enable(self) -> None:
        enabled = bool(self.enable_var.get())
        self.ctx.settings.voice_enabled = enabled
        if enabled:
            self._start()
        else:
            self.ctx.engine.stop_voice()
            self.ctx.notify("Voice control disabled.", "info")

    def _start(self) -> None:
        if not self.ctx.settings.voice_enabled:
            self.ctx.settings.voice_enabled = True
            self.enable_var.set(True)
        if self.ctx.engine.start_voice():
            self.ctx.notify("Voice control starting...", "info")
        else:
            self.ctx.notify(self.ctx.engine.voice.last_error or "Voice control could not start.", "bad")

    def _stop(self) -> None:
        self.ctx.engine.stop_voice()
        self.ctx.notify("Stopped listening.", "info")

    # -- called by the main loop
    def add_event(self, ev: VoiceEvent) -> None:
        if ev.kind == "status":
            return
        self.log.configure(state="normal")
        self.log.insert("end", vm.format_voice_event(ev.kind, ev.text, ev.ok, ev.timestamp) + "\n")
        if int(float(self.log.index("end-1c").split(".")[0])) > MAX_LOG_LINES:
            self.log.delete("1.0", "2.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def refresh(self, voice_status: str, last_error: str) -> None:
        text, level = STATUS_TEXT.get(voice_status, (voice_status.capitalize(), "warn"))
        update(self.status, text=text, text_color=theme.LEVEL_COLORS[level])
        if voice_status in ("error", "unavailable") and last_error:
            update(self.error, text=last_error)
