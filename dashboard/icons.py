"""Small flat sidebar icons drawn with Pillow (no image files to ship)."""
from __future__ import annotations

from PIL import Image, ImageDraw

ICON_NAMES = ("home", "tracking", "calibrate", "gestures", "voice", "apps", "help")


def render_icon(name: str, size: int = 24, color=(143, 164, 196, 255)) -> Image.Image:
    if name not in ICON_NAMES:
        raise KeyError(name)
    k = 8
    s = size * k
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(2, int(s * 0.085))
    u = s / 24.0
    if name == "home":
        d.polygon([(12 * u, 3 * u), (21 * u, 11 * u), (3 * u, 11 * u)], outline=color, width=w)
        d.rectangle((5.5 * u, 11 * u, 18.5 * u, 20.5 * u), outline=color, width=w)
        d.rectangle((10 * u, 14.5 * u, 14 * u, 20.5 * u), fill=color)
    elif name == "tracking":
        d.ellipse((4 * u, 4 * u, 20 * u, 20 * u), outline=color, width=w)
        d.ellipse((10 * u, 10 * u, 14 * u, 14 * u), fill=color)
        for a, b, c, e in ((12, 1, 12, 5), (12, 19, 12, 23), (1, 12, 5, 12), (19, 12, 23, 12)):
            d.line((a * u, b * u, c * u, e * u), fill=color, width=w)
    elif name == "calibrate":
        for (x0, y0, dx, dy) in ((3, 3, 1, 1), (21, 3, -1, 1), (3, 21, 1, -1), (21, 21, -1, -1)):
            d.line((x0 * u, y0 * u, (x0 + 5 * dx) * u, y0 * u), fill=color, width=w)
            d.line((x0 * u, y0 * u, x0 * u, (y0 + 5 * dy) * u), fill=color, width=w)
        d.ellipse((10 * u, 10 * u, 14 * u, 14 * u), fill=color)
    elif name == "gestures":
        for y, knob in ((6, 8), (12, 16), (18, 11)):
            d.line((3 * u, y * u, 21 * u, y * u), fill=color, width=w)
            d.ellipse(((knob - 2.2) * u, (y - 2.2) * u, (knob + 2.2) * u, (y + 2.2) * u), fill=color)
    elif name == "voice":
        d.rounded_rectangle((8.5 * u, 2.5 * u, 15.5 * u, 14 * u), radius=3.5 * u, outline=color, width=w)
        d.arc((5 * u, 7 * u, 19 * u, 19 * u), 0, 180, fill=color, width=w)
        d.line((12 * u, 19 * u, 12 * u, 22 * u), fill=color, width=w)
        d.line((8.5 * u, 22 * u, 15.5 * u, 22 * u), fill=color, width=w)
    elif name == "apps":
        for x0, y0 in ((3.5, 3.5), (13.5, 3.5), (3.5, 13.5), (13.5, 13.5)):
            d.rounded_rectangle((x0 * u, y0 * u, (x0 + 7) * u, (y0 + 7) * u), radius=1.6 * u, outline=color, width=w)
    elif name == "help":
        d.ellipse((2.5 * u, 2.5 * u, 21.5 * u, 21.5 * u), outline=color, width=w)
        d.arc((8 * u, 6.5 * u, 16 * u, 13.5 * u), 180, 40, fill=color, width=w)
        d.line((12.2 * u, 12.8 * u, 12 * u, 15 * u), fill=color, width=w)
        d.ellipse((11 * u, 16.8 * u, 13 * u, 18.8 * u), fill=color)
    return img.resize((size, size), Image.LANCZOS)
