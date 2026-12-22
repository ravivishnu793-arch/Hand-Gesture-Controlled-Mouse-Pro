"""A strict stand-in for ``customtkinter`` so dashboard code can be EXECUTED without a display.

It catches typos, wrong method names, bad logic and unexpected keyword arguments (using a list of
the options I believe each real widget accepts). It cannot prove the real library behaves the same:
real rendering and exact signatures still need a run on a machine with customtkinter installed.
"""
from __future__ import annotations

CREATED: list = []

COMMON = {"fg_color", "bg_color", "corner_radius", "width", "height", "border_width", "border_color"}
ALLOWED = {
    "CTkFrame": COMMON,
    "CTkScrollableFrame": COMMON | {"label_text"},
    "CTkLabel": COMMON | {"text", "font", "text_color", "image", "compound", "anchor", "wraplength", "justify",
                          "padx", "pady", "text_color_disabled"},
    "CTkButton": COMMON | {"text", "command", "font", "hover_color", "text_color", "image", "compound", "anchor",
                           "state", "hover"},
    "CTkSwitch": COMMON | {"text", "variable", "command", "font", "text_color", "progress_color", "onvalue", "offvalue",
                           "button_color", "button_hover_color", "state"},
    "CTkSlider": COMMON | {"from_", "to", "number_of_steps", "progress_color", "button_color", "button_hover_color",
                           "command", "orientation", "variable", "state"},
    "CTkOptionMenu": COMMON | {"values", "command", "button_color", "button_hover_color", "variable", "font",
                               "dropdown_font", "text_color", "dynamic_resizing", "state"},
    "CTkProgressBar": COMMON | {"progress_color", "orientation", "mode"},
    "CTkTextbox": COMMON | {"text_color", "font", "wrap", "state", "activate_scrollbars"},
    "CTkImage": {"light_image", "dark_image", "size"},
    "CTkFont": {"family", "size", "weight", "slant", "underline", "overstrike"},
}
CONFIGURABLE_EXTRA = {"values"}


class _Var:
    def __init__(self, value=None, **kw):
        self._v = value
    def get(self): return self._v
    def set(self, v): self._v = v


class BooleanVar(_Var): pass
class StringVar(_Var): pass


class CTkFont:
    def __init__(self, **kw):
        _check("CTkFont", kw)
        self.kw = kw


class CTkImage:
    def __init__(self, light_image=None, dark_image=None, size=(20, 20)):
        self.light_image, self.dark_image, self.size = light_image, dark_image, size


def _check(kind, kwargs):
    bad = set(kwargs) - ALLOWED.get(kind, set())
    if bad:
        raise TypeError(f"{kind} got unexpected option(s) {sorted(bad)}")


class _Widget:
    KIND = ""

    def __init__(self, master=None, **kwargs):
        _check(self.KIND, kwargs)
        self.master = master
        self.kwargs = dict(kwargs)
        self.gridded = False
        self.destroyed = False
        self._value = kwargs.get("value")
        self.text_content = ""
        self.afters: list = []
        self.after_delays: list = []
        self.configure_count = 0
        CREATED.append(self)

    # --- the only widget methods the dashboard is allowed to call
    def configure(self, **kw):
        _check(self.KIND, kw)
        self.configure_count += 1
        self.kwargs.update(kw)

    def cget(self, key):
        return self.kwargs.get(key, "")

    def grid(self, *a, **k):
        self.gridded = True
        self.grid_kwargs = k

    def grid_remove(self):
        self.gridded = False

    def pack(self, *a, **k):
        self.packed = True

    def grid_columnconfigure(self, *a, **k): pass
    def grid_rowconfigure(self, *a, **k): pass
    def grid_propagate(self, flag): pass
    def destroy(self): self.destroyed = True

    def set(self, value):
        self._value = value
        if self.KIND == "CTkOptionMenu":
            self.kwargs["_current"] = value

    def get(self):
        return self._value

    def insert(self, index, text):
        self.text_content += text

    def delete(self, a, b=None):
        lines = self.text_content.split("\n")
        self.text_content = "\n".join(lines[1:])

    def see(self, idx): pass

    def index(self, idx):
        return f"{self.text_content.count(chr(10)) + 1}.{len(self.text_content)}"

    def invoke(self):
        self.kwargs["command"]()


def _make(kind):
    return type(kind, (_Widget,), {"KIND": kind})


CTkFrame, CTkScrollableFrame, CTkLabel, CTkButton, CTkSwitch, CTkSlider, CTkOptionMenu, CTkProgressBar, CTkTextbox = (
    _make(k) for k in ("CTkFrame", "CTkScrollableFrame", "CTkLabel", "CTkButton", "CTkSwitch", "CTkSlider",
                       "CTkOptionMenu", "CTkProgressBar", "CTkTextbox"))


class CTk(_Widget):
    KIND = "CTk"
    def __init__(self, **kw):
        super().__init__(None)
        self.mainloop_called = False
    def configure(self, **kw): self.kwargs.update(kw)
    def title(self, t): self._title = t
    def geometry(self, g): self._geometry = g
    def minsize(self, w, h): self._minsize = (w, h)
    def protocol(self, name, fn): self.protocols = getattr(self, "protocols", {}) | {name: fn}
    def after(self, ms, fn=None, *a):
        self.afters.append(fn)
        self.after_delays.append(ms)
    def mainloop(self): self.mainloop_called = True


def set_appearance_mode(mode): set_appearance_mode.last = mode
def set_default_color_theme(name): set_default_color_theme.last = name


def reset():
    CREATED.clear()


def find(kind, **match):
    """All created widgets of a kind whose kwargs contain the given values."""
    out = []
    for w in CREATED:
        if w.KIND == kind and all(w.kwargs.get(k) == v for k, v in match.items()):
            out.append(w)
    return out
