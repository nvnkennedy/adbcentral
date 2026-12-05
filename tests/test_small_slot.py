"""ADB Central in a host program's small area (1.1.0).

On a 1366 x 768 screen a host gave ADB Central about 930 x 520 logical px at
100 % and 718 x 386 at 125 %.  There the device's page list cut its last
pages off with no way to them, Remote Control's screen pushed its Start
buttons off the page once its toolbar had wrapped, the window's minimum
counted a hidden tab row (35 px) and pages that were not on screen, and the
Settings dialog showed "adb  scrcpy" (a lone "&" is a shortcut mark).

Every page is checked with tests/cutcheck.py (text cut mid-word, buttons
narrower than their text, widgets cut by their parent, pages squeezed
instead of scrolling), at the area's size and at the minimum the window
reports to the host.  Headless (Qt offscreen, whose fonts are wider than
Windows' ones: the window may be larger than the area there, as a host sees
from its minimum); a profile of its own; no adb, scrcpy or device.
"""
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")
# A host program's small area is a Windows one (ADB Central goes into its
# window there), and what is cut is measured in Windows' fonts and style.
pytestmark = pytest.mark.skipif(sys.platform != "win32",
                                reason="a Windows host's area, in Windows' fonts")

from PySide6.QtCore import QEventLoop, QSize, Qt, QThread, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QLabel, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

import cutcheck  # noqa: E402
from adbcentral.gui import embedding  # noqa: E402
from adbcentral.results import OperationResult  # noqa: E402

SLOTS = {"100%": (930, 520), "125%": (718, 386)}
# (Remote Control, key "controls": see test_remote_control_shows_whole_at_every_width;
# File Transfer's key is "files")
PAGES = ("shell", "logcat", "files", "apps", "phone")


def _wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(int(ms), loop.quit)
    loop.exec()


class _Quiet(QThread):
    result = Signal(list)
    failed = Signal(str)
    ready = Signal(bool, str)
    note = Signal(str)

    def __init__(self, *a, **k):
        super().__init__()

    def stop(self):
        pass

    def run(self):
        pass


class _Handler:
    """A made-up device: a folder listing for File Transfer, a failure for the rest."""

    config = None

    def __init__(self, serial):
        self.serial = serial

    def shell(self, *_a, **_k):
        return OperationResult(True, "shell", value="\n".join(
            f"-rw-rw---- 1 root sdcard_rw {1000 + i} 2026-09-01 10:00 file{i:03d}.txt"
            for i in range(30)))

    def __getattr__(self, name):
        def call(*_a, **_k):
            return OperationResult(False, name, error=RuntimeError("(a made-up device)"))
        return call


_real_popen = subprocess.Popen


class _NoAdb(_real_popen):
    def __init__(self, args, *a, **k):
        text = " ".join(map(str, args)) if isinstance(args, (list, tuple)) else str(args)
        if "adb" in text.lower() or "scrcpy" in text.lower():
            raise OSError("(no adb or scrcpy in these tests)")
        super().__init__(args, *a, **k)


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    """ADB Central's window as a host holds it (menu bar, log and settings
    hidden), a phone's tab open on a made-up device."""
    import adbcentral.gui.main_window as mw

    for name, value in (("HOME", tmp_path), ("USERPROFILE", tmp_path),
                        ("LOCALAPPDATA", tmp_path / "local"), ("APPDATA", tmp_path / "roaming")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(subprocess, "Popen", _NoAdb)
    monkeypatch.setattr(embedding, "_ACTIVE", embedding.EmbedOptions(parent=1))
    for name in ("_DeviceTracker", "_DevicesPoll", "_AdbInitThread"):
        monkeypatch.setattr(mw, name, _Quiet)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools", "_download_adb_first", "_begin_adb_startup"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    monkeypatch.setattr(mw, "user_path", lambda name: str(tmp_path / name))
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: None)
    win = mw.MainWindow()
    monkeypatch.setattr(mw.DeviceTab, "start_connect", lambda self, *a, **k: None)
    monkeypatch.setattr(mw.DeviceTab, "_auto_start_connect", lambda self, *a, **k: None)
    win.set_ui_parts(menubar=False, log=False, settings=False)
    win.resize(*SLOTS["100%"])
    win.show()
    _wait(200)
    win._add_device_tab({"name": "Pixel 8 Pro", "type": "usb", "serial": "R58M12345"},
                        "Pixel 8 Pro")
    tab = win.tabs.currentWidget()
    tab._started_connect = True
    tab._on_connected(_Handler("R58M12345"), {"_probe_pending": True, "_quick_identity": True,
                                              "manufacturer": "Google", "model": "Pixel 8 Pro"})
    _wait(300)
    win.phone = tab
    yield win
    win.close()
    win.deleteLater()
    _wait(50)


def _settle(win, steady=4, most=30):
    """Until the minimum holds (a wrapped toolbar's rows reach the window
    in a few turns of the event loop), the window kept at it, as Qt keeps a
    top-level window."""
    last, same = None, 0
    for _ in range(most):
        _wait(60)
        now = embedding.minimum_report(win)
        now = QSize(now["min_width"], now["min_height"])
        if win.width() < now.width() or win.height() < now.height():
            win.resize(win.size().expandedTo(now))
        same = same + 1 if now == last else 0
        last = now
        if same >= steady:
            break
    return last


def _in_slot(win, slot):
    """As the Embedder sizes the window: the area, never below the minimum."""
    for _ in range(3):
        win.resize(embedding.settable_size(win, QSize(*slot)))
        _settle(win)


def _cut(win, *, page_list=True):
    """What shows cut, the session tree left out (see the report: it needs
    main_window.py to scroll).  *page_list* False leaves out the page list
    too: at 1100 x 600 it shows the pages' names, and the offscreen test
    platform's stand-in font is far wider than Windows' (Terminal: 94 px,
    where the real list shows it whole in 68)."""
    skip = [w for w in (win.findChild(QWidget, "sidebarDock"),) if w is not None]
    if not page_list:
        skip += win.findChildren(QWidget, "pageBar")
    issues = cutcheck.cut_widgets(win, skip=skip)
    return cutcheck.describe(issues) if issues else ""


@pytest.mark.parametrize("scale, theme_name", [("100%", "light"), ("125%", "dark")])
def test_every_page_shows_whole_in_a_small_area_and_at_its_minimum(qapp, window, scale,
                                                                    theme_name):
    from adbcentral.gui import theme

    theme.apply_to_app(qapp, theme_name)
    try:
        for page in PAGES:
            window.phone.show_subtab(page)
            _wait(300)
            _in_slot(window, SLOTS[scale])
            assert not _cut(window), f"{page} at {scale}:\n{_cut(window)}"
            report = embedding.minimum_report(window)
            least = QSize(report["min_width"], report["min_height"])
            window.resize(least)
            _settle(window)
            assert not _cut(window), f"{page} at its minimum {least}:\n{_cut(window)}"
            # what the host is told is what the window takes
            now = embedding.minimum_report(window)
            assert window.minimumSize().expandedTo(window.minimumSizeHint()) == QSize(
                now["min_width"], now["min_height"])
    finally:
        theme.apply_to_app(qapp, "dark")


def test_the_minimum_follows_the_page_and_the_host_hears_of_it(qapp, window):
    """Each page asks for its own height (a page not on screen kept the window
    as tall as it once needed), and the min_size event says so."""
    from adbcentral.gui import control_api

    api = control_api.ControlApi(window, token="secret")
    api.start()  # (stop() ends its server, which must be serving)
    try:
        window.phone.show_subtab("phone")
        _wait(300)
        _in_slot(window, SLOTS["125%"])
        api._notice()
        phone = embedding.minimum_report(window)
        last = api.events.last
        window.phone.show_subtab("logcat")
        _wait(300)
        _in_slot(window, SLOTS["125%"])
        api._notice()
        logcat = embedding.minimum_report(window)
        assert logcat["min_height"] > phone["min_height"]  # its toolbar's rows and its log
        sizes = [e for e in api.events.after(last)[0] if e["type"] == "min_size"]
        assert sizes and sizes[-1]["min_height"] == logcat["min_height"]
        window.phone.show_subtab("phone")
        _wait(300)
        _settle(window)
        assert embedding.minimum_report(window)["min_height"] == phone["min_height"]
    finally:
        api.stop()


def test_the_hidden_tab_row_takes_no_room(qapp):
    """The device tab's pages hide their tab row (the page bar lists them):
    its height no longer counts, and only the page on screen sets the
    minimum height."""
    from adbcentral.gui.qtutil import AnimatedTabWidget

    tabs = AnimatedTabWidget(transition_ms=0)
    short, tall = QWidget(), QWidget()
    short.setMinimumSize(300, 100)
    tall.setMinimumSize(200, 260)
    tabs.addTab(short, "Short")
    tabs.addTab(tall, "Tall")
    try:
        shown = tabs.minimumSizeHint()
        tabs.tabBar().hide()
        hidden = tabs.minimumSizeHint()
        assert hidden.height() <= 100 + 4 and hidden.height() < shown.height()
        assert hidden.width() >= 300  # (every page's width still counts)
        tabs.setCurrentWidget(tall)
        assert tabs.minimumSizeHint().height() >= 260
    finally:
        tabs.deleteLater()


def test_a_wrapped_toolbar_asks_for_its_rows_while_it_shows(qapp):
    """A toolbar that wraps needs the rows it wraps into: before, its minimum
    was one row, and what was under it was pushed off the page."""
    from adbcentral.gui.flowlayout import ToolbarFlowLayout

    host = QWidget()
    column = QVBoxLayout(host)
    bar = QWidget()
    row = ToolbarFlowLayout(bar, hspacing=6, vspacing=4)
    for number in range(10):
        row.addWidget(QPushButton(f"Action {number}"))
    column.addWidget(bar)
    body = QLabel("the page")
    body.setMinimumHeight(100)
    column.addWidget(body, 1)
    try:
        host.resize(2000, 400)
        host.show()
        _wait(100)
        one_row = host.minimumSizeHint().height()
        host.resize(300, 400)
        _wait(150)
        wrapped = host.minimumSizeHint().height()
        assert wrapped > one_row
        assert bar.height() >= row.heightForWidth(bar.width())  # nothing of it cut
        bar.hide()
        _wait(100)
        assert row.minimumSize().height() < wrapped  # hidden: no rows asked for
    finally:
        host.deleteLater()


def _page_bar(pages=7):
    from adbcentral.gui import icons, page_bar

    bar = page_bar.PageBar()
    bar.set_device(icons.icon("smartphone", "green"), "Nordic IVI Head Unit")
    names = ["Terminal", "Logcat", "File Transfer", "Remote Control", "Apps", "Phone",
             "IVI Displays"]
    bar.set_pages([(f"p{i}", QIcon(), name, "blue") for i, name in enumerate(names[:pages])],
                  "p0")
    for label in ("Split", "More"):
        bar.add_footer(QToolButton(), label)
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(bar)
    return host, bar


def test_a_low_page_list_shows_its_icons_and_scrolls(qapp):
    """Too low for the pages with their names: icons alone; too low for the
    icons too: a slim scroll bar.  Before, the last pages were cut off with
    no way to them."""
    from adbcentral.gui import page_bar

    host, bar = _page_bar()
    scroll = bar.findChild(QScrollArea, "pageBarScroll")
    try:
        host.resize(page_bar.STANDARD_WIDTH, 900)
        host.show()
        _wait(100)
        assert not bar.icons_only()
        assert not scroll.verticalScrollBar().isVisible()
        assert bar.button_for("p6").toolButtonStyle() == Qt.ToolButtonTextUnderIcon
        host.resize(page_bar.STANDARD_WIDTH, 380)
        _wait(100)
        assert bar.icons_only()
        assert bar.button_for("p6").toolButtonStyle() == Qt.ToolButtonIconOnly
        host.resize(page_bar.STANDARD_WIDTH, 220)
        _wait(100)
        assert scroll.verticalScrollBar().isVisible()  # the rest scrolls into view
        assert not cutcheck.cut_widgets(host), cutcheck.describe(cutcheck.cut_widgets(host))
        host.resize(page_bar.STANDARD_WIDTH, 900)
        _wait(100)
        assert not bar.icons_only()  # the names come back with the room
        assert bar.minimumSizeHint().width() == page_bar.COMPACT_WIDTH
    finally:
        host.deleteLater()


def test_the_target_dialog_fits_a_short_screen(qapp, tmp_path, monkeypatch):
    """Its three cards are taller than 1366 x 768 at 125 % leaves: they
    scroll and OK / Cancel stay on the screen; on a tall screen it opens as
    tall as before, nothing to scroll."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    from adbcentral.gui import session_dialog

    screen = qapp.primaryScreen().availableGeometry()
    dialog = session_dialog.SessionDialog()
    try:
        need = dialog._body.sizeHint().height() + dialog._footer.sizeHint().height()
        assert dialog.height() == min(need, screen.height() - 60)
        assert dialog.minimumSizeHint().height() < need  # it may be lower than its fields
        dialog.resize(dialog.width(), 300)
        dialog.show()
        _wait(100)
        assert dialog._scroll.verticalScrollBar().isVisible()
        footer = dialog._footer
        assert footer.geometry().bottom() <= dialog.height()
        assert not cutcheck.cut_widgets(dialog), cutcheck.describe(cutcheck.cut_widgets(dialog))
    finally:
        dialog.deleteLater()


def test_an_ampersand_in_a_label_shows(qapp, tmp_path, monkeypatch):
    """A lone "&" marks the next letter as a shortcut and shows as none:
    Settings › Tools showed "adb  scrcpy"."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    from adbcentral.gui.settings_dialog import SettingsDialog

    dialog = SettingsDialog()
    try:
        texts = [w.text() for w in dialog.findChildren(QPushButton)]
        texts += [w.text() for w in dialog.findChildren(QLabel) if w.buddy() is not None]
        assert not [t for t in texts if cutcheck._eaten_ampersand(t)]
        assert dialog.btn_tools_window.text().replace("&&", "&").startswith("adb & scrcpy")
    finally:
        dialog.deleteLater()


def test_the_checker_finds_what_is_cut(qapp):
    """tests/cutcheck.py itself: a label cut mid-word, a button narrower than
    its text, a squeezed layout and a lone "&" are found; a label that wraps
    or ends in "…" is not."""
    host = QWidget()
    host.resize(200, 100)
    cut = QLabel("A label far wider than its room", host)
    cut.setGeometry(0, 0, 60, 20)
    elided = QLabel("A label far wider…", host)
    elided.setGeometry(0, 20, 60, 20)
    button = QPushButton("A button with a long text", host)
    button.setGeometry(0, 40, 50, 30)
    amp = QPushButton("Save & Close", host)
    amp.setGeometry(0, 70, 190, 30)
    box = QWidget(host)
    inner = QVBoxLayout(box)
    for _ in range(4):
        filler = QWidget()
        filler.setMinimumHeight(40)
        inner.addWidget(filler)
    box.setGeometry(100, 0, 80, 60)
    try:
        host.show()
        _wait(50)
        kinds = {(issue["kind"], issue["object"]) for issue in cutcheck.cut_widgets(host)}
        assert ("text", cut) in kinds and ("button", button) in kinds
        assert ("button", amp) in kinds and ("squeezed", box) in kinds
        assert not [k for k in kinds if k[1] is elided]
    finally:
        host.deleteLater()


def test_remote_control_shows_whole_at_every_width(qapp, window):
    """Remote Control in a small area, at its minimum, and once its controls
    have folded away and come back (the screen toolbar kept the room it had
    made for the floating actions, and needed more width than its card had)."""
    problem = _remote_control_cut(window)
    del window  # (a failure's traceback must not keep the window past its teardown)
    assert not problem, problem


def _remote_control_cut(window) -> str:
    window.phone.show_subtab("controls")
    _wait(300)
    for slot in (SLOTS["125%"], SLOTS["100%"], (1100, 600), SLOTS["125%"]):
        _in_slot(window, slot)
        names = slot != (1100, 600)  # (see _cut)
        if _cut(window, page_list=names):
            return f"{slot}: " + _cut(window, page_list=names)
        report = embedding.minimum_report(window)
        window.resize(report["min_width"], report["min_height"])
        _settle(window)
        if _cut(window, page_list=names):
            return f"at its minimum after {slot}: " + _cut(window, page_list=names)
    return ""


def test_a_head_units_displays_show_whole_in_a_small_area(qapp, window):
    problem = _head_unit_cut(window)
    del window  # (a failure's traceback must not keep the window past its teardown)
    assert not problem, problem


def _head_unit_cut(window) -> str:
    car = window.phone
    car._automotive = True
    car.mirror_tab._displays = [
        {"id": 0, "size": "1920x720", "name": "Built-in Screen"},
        {"id": 2, "size": "1920x720", "name": "Instrument cluster"},
        {"id": 3, "size": "1280x720", "name": "Passenger"},
    ]
    car._add_ivi_tab()
    car.show_subtab("ivi")
    _wait(300)
    _in_slot(window, SLOTS["125%"])
    return _cut(window)

