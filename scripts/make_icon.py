#!/usr/bin/env python
"""
Render the ADB Central app icon: **one centre that every device connects to**.
Six spokes run from a disc in the middle, which holds a phone (what adb talks
to), out to dots around it in cyan → amber → red. Drawn supersampled, then
downscaled for crisp edges, and exported as both a PNG and a multi-size
Windows ICO. Every shape is drawn here; nothing is borrowed.

    python scripts/make_icon.py

Two variants, for Windows' dark and light taskbars (the app shows the one
that matches):

    adbcentral/assets/icon.png         (1024x1024, dark: the default)
    adbcentral/assets/icon.ico         (16..256 multi-size)
    adbcentral/assets/icon-light.png   (light)
    adbcentral/assets/icon-light.ico
"""

from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw

OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "adbcentral", "assets"
)

# the tile and its edge, the spokes (cyan → amber → red) and the phone's ink
PALETTES = {
    "dark": {
        "bg": (10, 10, 10, 255), "edge": None,
        "cyan": (40, 194, 214, 255), "amber": (255, 195, 77, 255), "red": (255, 94, 94, 255),
        "ink": (226, 234, 240, 255),
    },
    # a light tile needs a hairline edge on a light taskbar, and dark ink
    "light": {
        "bg": (246, 248, 250, 255), "edge": (196, 204, 212, 255),
        "cyan": (16, 156, 178, 255), "amber": (234, 152, 20, 255), "red": (224, 66, 66, 255),
        "ink": (38, 50, 64, 255),
    },
}

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(4))


def _colour(pal, t):
    """A spoke's colour at *t* (0..1): cyan, then amber, then red."""
    t = max(0.0, min(1.0, t))
    if t < 0.55:
        return _lerp(pal["cyan"], pal["amber"], t / 0.55)
    return _lerp(pal["amber"], pal["red"], (t - 0.55) / 0.45)


def _tile(d, size, pal):
    r = int(size * 0.22)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=pal["bg"])
    if pal["edge"]:
        d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, outline=pal["edge"],
                            width=int(size * 0.012))


def _spokes(d, size, pal, nodes=6):
    """The devices around the centre, each joined to it."""
    cx = cy = size / 2
    ring, node_r = size * 0.33, size * 0.075
    for k in range(nodes):
        a = -math.pi / 2 + 2 * math.pi * k / nodes
        x, y = cx + ring * math.cos(a), cy + ring * math.sin(a)
        c = _colour(pal, k / (nodes - 1))
        d.line([cx, cy, x, y], fill=c, width=int(size * 0.035))
        d.ellipse([x - node_r, y - node_r, x + node_r, y + node_r], fill=c)


def _centre(d, size, pal):
    """The disc in the middle, with a phone in it."""
    cx = cy = size / 2
    hub = size * 0.17
    d.ellipse([cx - hub, cy - hub, cx + hub, cy + hub], fill=pal["bg"], outline=pal["cyan"],
              width=int(size * 0.022))
    ink = pal["ink"]
    w, h, stroke = size * 0.13, size * 0.21, size * 0.026
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    d.rounded_rectangle([x0, y0, x1, y1], radius=int(w * 0.2), outline=ink, width=int(stroke))
    d.line([cx - w * 0.14, y1 - stroke * 1.9, cx + w * 0.14, y1 - stroke * 1.9], fill=ink,
           width=max(3, int(stroke * 0.7)))


def render(size=1024, variant="dark"):
    pal = PALETTES[variant]
    ss = 2
    S = size * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    _tile(d, S, pal)
    _spokes(d, S, pal)
    _centre(d, S, pal)
    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    for variant, stem in (("dark", "icon"), ("light", "icon-light")):
        img = render(1024, variant)
        png = os.path.join(OUT, f"{stem}.png")
        img.save(png)
        ico = os.path.join(OUT, f"{stem}.ico")
        img.save(ico, sizes=SIZES)
        print(f"Wrote {png}")
        print(f"Wrote {ico}")


if __name__ == "__main__":
    main()
