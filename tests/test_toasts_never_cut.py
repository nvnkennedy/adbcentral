"""A toast never cuts its text.  It grows to all of it up to the window's
height, and beyond that the text scrolls inside the toast (its buttons stay
in view).  A saved file's name wraps instead of losing its middle.
Headless (Qt offscreen)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from test_toasts_and_targets import (  # noqa: E402,F401  (fixtures)
    _screen_work, _show_activity, host, themed,
)

ZWSP = "​"
STACK = "\n".join(f"  at com.android.server.pm.PackageManagerService.installStage(PMS.java:{i})"
                  for i in range(60))


def _text(label):
    """A label's text as read: without the break points the toast may add."""
    return label.text().replace(ZWSP, "")


def _scrolls(label):
    from PySide6.QtCore import Qt

    return label._box.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOn


def _all_lines_in_label(label):
    from PySide6.QtCore import QRect, Qt

    flags = int(Qt.AlignLeft | Qt.TextWordWrap)
    needed = label.fontMetrics().boundingRect(QRect(0, 0, label.width(), 1 << 24), flags,
                                              label.text())
    assert needed.width() <= label.width() and needed.height() <= label.height()


def _room(host):
    from adbcentral.gui import fileutil

    return fileutil._toast_room(host)


def test_a_short_device_controls_result_shows_whole_without_scrolling(qapp, host, themed):
    themed("dark")
    message = ("YouTube: nothing happened — not available on this device (on an IVI the app "
               "may not be installed; try the Apps tab to launch what IS installed)")
    toast = _show_activity(qapp, host, message, level="warning")
    assert _text(toast.text) == message and not _scrolls(toast.text)
    _all_lines_in_label(toast.text)
    assert toast.text._box.height() == toast.text.height()


def test_a_long_activity_message_is_all_there_and_scrolls_inside(qapp, host, themed):
    themed("dark")
    message = "logcat: " + STACK
    toast = _show_activity(qapp, host, message, level="warning",
                           action_text="Show log", action=lambda: None)
    assert _text(toast.text) == message and "shortened" not in toast.text.text()
    _all_lines_in_label(toast.text)
    assert _scrolls(toast.text)
    assert toast.height() <= _room(host)
    assert _screen_work(qapp).contains(toast.geometry())
    bar = toast.text._box.verticalScrollBar()
    bar.setValue(bar.maximum())  # the last line can be read
    assert bar.maximum() > 0


def test_a_long_detail_line_is_all_there(qapp, host, themed):
    themed("light")
    detail = " ".join(f"word{i}" for i in range(120))
    toast = _show_activity(qapp, host, "Copied", detail=detail)
    assert _text(toast.detail) == detail
    _all_lines_in_label(toast.detail)


def test_a_stack_trace_error_is_all_there_with_its_buttons_on_screen(qapp, host, themed):
    from PySide6.QtCore import QPoint

    from adbcentral.gui import fileutil

    themed("dark")
    message = "adb: failed to install app.apk: Failure [INSTALL_FAILED]\n" + STACK
    error = fileutil.error_toast(host, message, action=lambda: None)
    qapp.processEvents()
    assert _text(error.text) == message and error.message == message
    _all_lines_in_label(error.text)
    assert _scrolls(error.text) and error.height() <= _room(host)
    work = _screen_work(qapp)
    assert work.contains(error.geometry())
    bottom = error.action.mapToGlobal(QPoint(0, error.action.height())).y()
    assert bottom <= work.bottom() + 1


def test_a_long_saved_file_name_wraps_whole(qapp, host, themed, tmp_path):
    from adbcentral.gui import fileutil

    themed("light")
    name = ("bugreport-V2318-UP1A.231005.007-2026-12-05-18-10-12-with-a-very-long-build-"
            "fingerprint-name-and-even-more-of-it-to-be-sure-it-cannot-fit.zip")
    path = tmp_path / name
    path.write_bytes(b"0123456789")
    fileutil.saved_toast(host, str(path), "bugreport")
    qapp.processEvents()
    note = host._adbcentral_toasts[-1]
    try:
        assert _text(note.body) == name and "…" not in note.body.text()
        _all_lines_in_label(note.body)
        assert qapp.primaryScreen().availableGeometry().contains(note.geometry())
    finally:
        note.close()
        qapp.processEvents()
