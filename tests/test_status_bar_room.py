"""The status bar is whole at every width and scale: nothing is cut without
"…", nothing overlaps, nothing lies below the window's edge.  Short of room,
the message gives way first, then the chips say it shorter.

Headless; no adb, scrcpy or device."""
import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, QSize  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402

from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import embedding, status_bar, theme  # noqa: E402
from adbcentral.gui.status_bar import StatusBar, StatusChip  # noqa: E402
from test_session_grid import _make_window, _wait  # noqa: E402

WIDTHS = (617, 676, 800, 1001, 1280, 1536, 1920)
LONG = ("Could not copy /sdcard/Android/data/com.example.recorder/files/recording_2026-12-13.mp4 "
        "to C:\\Users\\Public\\Documents\\recordings: there is not enough space on the disk")
DEVICES = [Device(serial=f"192.168.1.{50 + n}:5555", state="device" if n else "unauthorized",
                  model="Head unit") for n in range(4)]


def _fill(win):
    """The longest texts there are."""
    win._set_adb_indicator("pausing…")
    win._set_device_indicator(DEVICES)
    win._set_version_indicator("1.4.0")
    win.statusBar().show_message(LONG, "error")


def _problems(bar, chips, width, what=""):
    found = []
    inside = bar.rect()
    parts = [bar.message, *chips]
    places = [QRect(part.mapTo(bar, QPoint(0, 0)), part.size()) for part in parts]
    for part, place in zip(parts, places):
        if not inside.contains(place):
            found.append(f"{part} at {place} sticks out of {inside}")
    for left, right in zip(places, places[1:]):
        if left.right() >= right.left():
            found.append(f"{left} overlaps {right}")
    for chip in chips:
        shown = chip.shown_text()
        needs = chip.width_of(shown) - 1  # (the pixel to spare may go)
        if needs > chip.width() or chip.sizeHint().height() > chip.height():
            found.append(f"{shown!r} needs {needs} in {chip.width()}")
        if shown not in (chip.text(), chip._short) and not shown.endswith("…"):
            found.append(f"{shown!r} is cut")
        if shown != chip.text() and chip.text() not in chip.toolTip():
            found.append(f"{chip.text()!r} is said nowhere")
    message = bar.message
    label, text = message.shown()
    bold = QFontMetrics(status_bar._bar_font(message, bold=True))
    plain = QFontMetrics(status_bar._bar_font(message))
    needs = message._TEXT_AT + bold.horizontalAdvance(label) + plain.horizontalAdvance(text)
    if needs > message.width():
        found.append(f"the message needs {needs} in {message.width()}")
    if (label, text) != (message.label(), message.text()):
        if (text or label) and not (text or label).endswith("…"):  # (else: its icon alone)
            found.append(f"{label!r} {text!r} is cut")
        if message.text() not in message.toolTip():
            found.append("the tooltip has not the whole message")
    return [f"{what} {width}: {problem}" for problem in found]


@pytest.mark.parametrize("name", ["dark", "light"])
def test_the_bar_is_whole_at_every_width(qapp, tmp_path, monkeypatch, name):
    theme.apply_to_app(qapp, name)
    win = _make_window(tmp_path, monkeypatch, embedded=True)
    try:
        win.set_ui_parts(menubar=False, log=False, settings=False, statusbar=True)
        _fill(win)
        _wait()
        bar = win.statusBar()
        chips = [win._status_adb, win._status_devices, win._status_version]
        found = []
        for width in WIDTHS + WIDTHS[::-1]:
            area = QSize(width, 560)
            win.fit_host_area(area)
            win.resize(embedding.settable_size(win, area))
            win.layout().activate()
            for when in ("right after the resize", "later"):
                found += _problems(bar, chips, win.width(), when)
                edge = bar.mapTo(win, QPoint(0, bar.height())).y()
                if edge > win.height():
                    found.append(f"{width}: {edge - win.height()} px below the edge")
                _wait()
        assert not found, "\n".join(found)
    finally:
        theme.apply_to_app(qapp, "dark")
        win.close()
        win.deleteLater()
        _wait()


def _bar():
    bar = StatusBar()
    adb, devices, version = StatusChip(), StatusChip(), StatusChip()
    bar.add_chips(adb, devices, version, shorten=(version, adb, devices))
    adb.set_state("Downloading ADB…", "warn", short="ADB…", tooltip="Click for more.")
    devices.set_state("3 of 4 online", "warn", short="3 of 4")
    version.set_state("v1.3.0 · 1.4.0 available", "accent", short="Get 1.4.0")
    bar.show_message(LONG, "error")
    return bar, (adb, devices, version)


def test_the_message_gives_way_first_then_the_chips_one_by_one(qapp):
    bar, chips = _bar()
    adb, devices, version = chips
    try:
        bar.show()
        seen = []
        for width in range(1600, 60, -20):
            bar.resize(width, 24)
            if width >= 260:
                assert not _problems(bar, chips, width)
            shortened = tuple(c.shown_text() != c.text() for c in (version, adb, devices))
            if shortened not in seen:
                seen.append(shortened)
            if not any(shortened):
                assert bar.message.width() >= bar.message.LEAST
        assert seen == [(False,) * 3, (True, False, False), (True, True, False), (True,) * 3]
        bar.resize(1600, 24)
        assert adb.shown_text() == "Downloading ADB…" and adb.toolTip() == "Click for more."
        assert bar.minimumSizeHint().width() < 260  # (it never asks for a wider window)
        # a text that gets longer is fitted too
        bar.resize(620, 24)
        adb.set_state("ADB ready", "ok", short="ADB")
        _wait()
        adb.set_state("ADB Central pausing…", "warn", short="Pausing…")
        _wait()
        assert not _problems(bar, chips, 620)
    finally:
        bar.deleteLater()


def test_a_label_without_room_ends_in_dots_too(qapp):
    bar, chips = _bar()
    try:
        bar.clearMessage()
        bar.set_summary("click Connect to add one", "idle", "plug", label="No device connected")
        bar.show()
        bar.resize(sum(c.short_width() for c in chips) + 100, 24)
        label, text = bar.message.shown()
        assert label.endswith("…") and text == ""
        assert bar.message.toolTip() == "No device connected: click Connect to add one"
    finally:
        bar.deleteLater()


@pytest.mark.skipif("QT_SCALE_FACTOR" in os.environ, reason="runs at a scale already")
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_same_at_other_scales(scale):
    """(Qt reads the scale once, as it starts: a process of its own.)"""
    env = dict(os.environ, QT_SCALE_FACTOR=scale, QT_QPA_PLATFORM="offscreen")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", "whole or way",
         os.path.abspath(__file__)],
        env=env, capture_output=True, text=True, timeout=600,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]


class _Fractional:
    """Font metrics as at 125 %: a text is a fraction wider than its width in
    whole pixels, and elidedText goes by the fraction."""

    def horizontalAdvance(self, text):  # noqa: N802
        return int(len(text) * 6.9)

    def elidedText(self, text, _mode, width):  # noqa: N802
        return text if len(text) * 6.9 <= width else text[:-3] + "…"


def test_a_text_is_not_cut_in_the_room_measured_for_it():
    """"ADB rea…" stood in the bar with free room beside it."""
    from PySide6.QtCore import Qt

    from adbcentral.gui.qtutil import elided

    metrics = _Fractional()
    for text in ("ADB ready", "2 devices online", "ADB unavailable"):
        room = metrics.horizontalAdvance(text)
        assert elided(metrics, text, Qt.ElideRight, room) == text
        assert elided(metrics, text, Qt.ElideRight, room - 1).endswith("…")


def test_every_shortened_text_goes_that_way():
    folder = os.path.dirname(status_bar.__file__)
    for name in sorted(os.listdir(folder)):
        if name.endswith(".py") and name != "qtutil.py":
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                assert "elidedText(" not in fh.read(), f"{name}: use qtutil.elided"
