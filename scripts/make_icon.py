#!/usr/bin/env python
"""
Render the ADB Central app icon: **a white hub with one accent and a green
centre**. Six devices sit around a ring on a rounded charcoal tile, each joined
to it by a spoke: five white, the one at the top amber. The ring in the middle
is green (Android's green) and holds a phone, what adb talks to. Every shape
is written here as SVG and rendered with Qt's QSvgRenderer (no PIL); nothing
is borrowed.

    python scripts/make_icon.py              # write the files below
    python scripts/make_icon.py --out DIR    # the same files under DIR instead

The mark has three masters, each drawn for the sizes it is shown at, and every
size is rendered from its own master rather than scaled from a big one:

    large   64 px and up: the phone drawn as a frame with a screen
    small   32 and 48 px: thicker spokes and ring, a solid phone
    tiny    16 and 24 px: no phone (it would be a smudge), a solid green centre

Each size is drawn up to 16 times larger and scaled down, for even edges.

Two variants, for Windows' dark and light taskbars (the app shows the one that
matches): dark, the default (a charcoal tile, white devices and phone), and
light (a light tile with a hairline edge, charcoal devices, spokes and phone
with a light screen); both keep the amber device and the green ring.

    adbcentral/assets/icon.png         1024x1024, dark
    adbcentral/assets/icon.ico         16, 24, 32, 48, 64, 128, 256, dark
    adbcentral/assets/icon-light.png   1024x1024, light
    adbcentral/assets/icon-light.ico   16, 24, 32, 48, 64, 128, 256, light
    docs/icon.png                      256x256, dark (the website)
    docs/favicon.ico                   16, 32, 48, 64, dark

The ICO files are written here too, Vista style: every image in them is a PNG.
Needs PySide6 (QtSvg); runs without a display.
"""

from __future__ import annotations

import argparse
import math
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GREEN = "#3DDC84"  # the centre ring
AMBER = "#F7B13C"  # the device at the top

# the tile (a gradient from its top left to its bottom right) and its edge;
# "ink" is the devices, the spokes and the phone; "well" fills the ring and is
# the phone's screen
PALETTES = {
    "dark": {"tile": ("#2C2F35", "#141518"), "edge": None,
             "ink": "#F4F5F7", "well": "#1A1C20"},
    # a light tile needs a hairline edge on a light taskbar, and dark ink
    "light": {"tile": ("#F4F5F7", "#F4F5F7"), "edge": "#C4CCD4",
              "ink": "#2A2D33", "well": "#FFFFFF"},
}

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
FAVICON_SIZES = (16, 32, 48, 64)
PNG_SIZE = 1024
DOCS_PNG_SIZE = 256

# where the six devices sit (degrees, counter-clockwise from 3 o'clock); the
# one at 90 (the top) is the amber one
ANGLES = (90, 30, -30, -90, 210, 150)
VIEW = 512  # the masters' viewBox is 512 x 512
TILE_RADIUS = 112

# large and small: device radius, orbit (centre to device), spoke width, ring
# radius and ring width, in viewBox units
LARGE = (42, 176, 18, 90, 24)
SMALL = (54, 168, 30, 84, 36)
# tiny: device radius, orbit, spoke width, where the spokes start, centre radius
TINY = (56, 166, 30, 110, 96)


def master_for(size: int) -> str:
    """The master an icon of *size* px is rendered from."""
    if size <= 24:
        return "tiny"
    if size <= 48:
        return "small"
    return "large"


def edge_px(size: int) -> float:
    """The light tile's hairline at *size* px: 1 px up to 128, 2 px at 256 and
    as thick, for its size, above that (so the 1024 PNG shrinks to the same)."""
    return max(1.0, round(size / 128))


def _pt(angle: float, r: float):
    a = math.radians(angle)
    return VIEW / 2 + r * math.cos(a), VIEW / 2 - r * math.sin(a)


def _line(p1, p2, colour: str, width: float) -> str:
    return (f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
            f'stroke="{colour}" stroke-width="{width}" stroke-linecap="round"/>')


def _circle(x: float, y: float, r: float, fill: str, extra: str = "") -> str:
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}"{extra}/>'


def _tile(pal: dict, size: int) -> str:
    top, bottom = pal["tile"]
    if top == bottom:
        parts = [f'<rect width="{VIEW}" height="{VIEW}" rx="{TILE_RADIUS}" fill="{top}"/>']
    else:
        parts = ['<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" '
                 f'x1="0" y1="0" x2="{VIEW}" y2="{VIEW}">'
                 f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>'
                 '</linearGradient></defs>',
                 f'<rect width="{VIEW}" height="{VIEW}" rx="{TILE_RADIUS}" fill="url(#g)"/>']
    if pal["edge"]:
        # a whole number of pixels, just inside the tile's outline
        w = edge_px(size) * VIEW / size
        parts.append(f'<rect x="{w / 2:.4f}" y="{w / 2:.4f}" width="{VIEW - w:.4f}" '
                     f'height="{VIEW - w:.4f}" rx="{TILE_RADIUS - w / 2:.4f}" fill="none" '
                     f'stroke="{pal["edge"]}" stroke-width="{w:.4f}"/>')
    return "".join(parts)


def _devices(pal: dict, orbit: float, node_r: float, spoke_w: float, start: float) -> str:
    """The six devices on their orbit, each joined to the centre by a spoke."""
    ink = pal["ink"]
    parts = [_line(_pt(a, start), _pt(a, orbit), ink, spoke_w) for a in ANGLES]
    parts += [_circle(*_pt(a, orbit), node_r, AMBER if a == 90 else ink) for a in ANGLES]
    return "".join(parts)


def _hub(pal: dict, small: bool) -> str:
    """The large and small masters: the green ring and the phone in it."""
    node_r, orbit, spoke_w, ring_r, ring_w = SMALL if small else LARGE
    ink, well = pal["ink"], pal["well"]
    parts = [_devices(pal, orbit, node_r, spoke_w, ring_r + ring_w / 2 - 2),
             _circle(VIEW / 2, VIEW / 2, ring_r, well,
                     f' stroke="{GREEN}" stroke-width="{ring_w}"')]
    if small:  # a solid phone: a frame and a screen would blur into one
        parts.append(f'<rect x="224" y="200" width="64" height="112" rx="16" fill="{ink}"/>')
    else:  # the phone's frame, its screen and the bar under it
        parts.append(f'<rect x="227" y="204" width="58" height="104" rx="15" fill="{ink}"/>'
                     f'<rect x="237" y="219" width="38" height="68" rx="5" fill="{well}"/>'
                     f'<rect x="248" y="294" width="16" height="5" rx="2.5" fill="{well}"/>')
    return "".join(parts)


def _tiny(pal: dict) -> str:
    """The tiny master: spokes to a solid green centre."""
    node_r, orbit, spoke_w, start, centre_r = TINY
    return (_devices(pal, orbit, node_r, spoke_w, start)
            + _circle(VIEW / 2, VIEW / 2, centre_r, GREEN))


def svg(variant: str = "dark", size: int = PNG_SIZE) -> str:
    """The icon as an SVG document for rendering at *size* px: the master
    for that size, in the *variant*'s colours."""
    pal = PALETTES[variant]
    master = master_for(size)
    mark = _tiny(pal) if master == "tiny" else _hub(pal, small=master == "small")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW} {VIEW}" '
            f'width="{size}" height="{size}">' + _tile(pal, size) + mark + "</svg>")


# ------------------------------------------------------------------ rendering
def _qt():
    """PySide6's classes, with a QGuiApplication (no window: offscreen unless
    the caller chose a platform)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    if QGuiApplication.instance() is None:
        _qt.app = QGuiApplication([sys.argv[0] if sys.argv else "make_icon"])
    return QBuffer, QByteArray, QIODevice, QRectF, Qt, QImage, QPainter, QSvgRenderer


def supersampling(size: int) -> int:
    """How many times larger *size* is drawn before it is scaled down: up to
    16 times, at most 2048 px. Qt's antialiasing alone leaves the 16 px icon's
    spokes a little lopsided; an average of many samples per pixel is even."""
    return max(1, min(16, 2048 // size))


def render(variant: str = "dark", size: int = PNG_SIZE):
    """The icon at *size* x *size* px as a QImage (ARGB32), from its master:
    drawn supersampled, then each pixel the average of the ones it covers."""
    QBuffer, QByteArray, QIODevice, QRectF, Qt, QImage, QPainter, QSvgRenderer = _qt()
    renderer = QSvgRenderer(QByteArray(svg(variant, size).encode("utf-8")))
    if not renderer.isValid():
        raise RuntimeError("the icon's SVG did not parse")
    big = size * supersampling(size)
    img = QImage(big, big, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, big, big))
    p.end()
    if big != size:
        img = img.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return img.convertToFormat(QImage.Format.Format_ARGB32)


def png_bytes(variant: str, size: int) -> bytes:
    QBuffer, QByteArray, QIODevice, *_rest = _qt()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not render(variant, size).save(buf, "PNG"):
        raise RuntimeError(f"could not encode the {size} px icon")
    buf.close()
    return bytes(data.data())


def ico_bytes(images) -> bytes:
    """A Vista-style ICO of *images*, (size, PNG bytes) pairs: a header, one
    directory entry per image (a width and height of 0 mean 256), then the
    PNGs themselves."""
    images = list(images)
    head = struct.pack("<HHH", 0, 1, len(images))  # reserved, 1 = icon, count
    entries, blobs = [], []
    offset = len(head) + 16 * len(images)
    for size, png in images:
        dim = 0 if size >= 256 else size
        # width, height, colours, reserved, planes, bits per pixel, bytes, offset
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        blobs.append(png)
        offset += len(png)
    return head + b"".join(entries) + b"".join(blobs)


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    print(f"Wrote {path}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render ADB Central's icon files.")
    ap.add_argument("--out", default=ROOT,
                    help="the folder that gets adbcentral/assets and docs (default: this repo)")
    args = ap.parse_args(argv)
    assets = os.path.join(args.out, "adbcentral", "assets")
    docs = os.path.join(args.out, "docs")
    for variant, stem in (("dark", "icon"), ("light", "icon-light")):
        _write(os.path.join(assets, stem + ".png"), png_bytes(variant, PNG_SIZE))
        _write(os.path.join(assets, stem + ".ico"),
               ico_bytes((s, png_bytes(variant, s)) for s in ICO_SIZES))
    _write(os.path.join(docs, "icon.png"), png_bytes("dark", DOCS_PNG_SIZE))
    _write(os.path.join(docs, "favicon.ico"),
           ico_bytes((s, png_bytes("dark", s)) for s in FAVICON_SIZES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
