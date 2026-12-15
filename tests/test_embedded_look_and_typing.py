"""In a host's window: the log's close button and every tick box can be seen, the
tabs start where the page does, and a session opened from the tree takes the typing."""
import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from adbcentral.gui import theme  # noqa: E402
from adbcentral.gui.console import AnsiConsole  # noqa: E402
from test_session_grid import _Handler, _make_window, _open_some, _wait  # noqa: E402


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch, embedded=True)
    yield win
    win.close()
    win.deleteLater()
    _wait()


@pytest.mark.parametrize("name", theme.theme_names())
def test_the_logs_close_button_is_seen_and_closes_it(window, name):
    window._apply_theme(name)
    window.toggle_log()
    _wait()
    dock = window._log_dock
    button = dock.close_button
    assert button.isVisible() and button.width() >= 24 and button.height() >= 24
    shot = button.grab().toImage()
    ground = theme.palette(name)["chrome"]
    best = max(theme._contrast(shot.pixelColor(x, y).name(), ground)
               for x in range(shot.width()) for y in range(shot.height()))
    assert best >= 4.5
    QTest.mouseClick(button, Qt.LeftButton)
    assert dock.isHidden()


def _rule(sheet, selector):
    """The properties *selector* ends up with (later rules win)."""
    found = {}
    for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)):
        if selector in [n.strip() for n in names.split(",")]:
            found.update(re.findall(r"([a-z-]+):\s*([^;]+);", body))
    return found


@pytest.mark.parametrize("name", theme.theme_names())
@pytest.mark.parametrize("kind", ["QCheckBox", "QRadioButton", "QMenu"])
def test_every_box_has_an_edge_that_is_seen(qapp, name, kind):
    """3:1 and more against what it lies on, ticked or not, also when it can't be changed."""
    sheet, colours = theme.stylesheet(name), theme.palette(name)
    grounds = [colours[g] for g in (("raised",) if kind == "QMenu" else ("win", "panel", "raised"))]
    plain = _rule(sheet, f"{kind}::indicator")
    edge = plain["border"].split()[-1]
    ticked = _rule(sheet, f"{kind}::indicator:checked")
    off = _rule(sheet, f"{kind}::indicator:disabled")
    for ground in grounds:
        for colour in (edge, ticked["border-color"], off["border-color"]):
            assert theme._contrast(colour, ground) >= 3, (kind, colour, ground)
    assert "url(" in ticked.get("image", "") or kind == "QRadioButton"
    assert ticked["background"] != plain["background"]


def _edges(win):
    """Where the first tab and the open session's page start."""
    bar, page = win.tabs.tabBar(), win.tabs.currentWidget()
    return (bar.mapTo(win, bar.tabRect(0).topLeft()).x(),
            page._content_stack.mapTo(win, QPoint(0, 0)).x())


@pytest.mark.parametrize("embedded", [True, False])
def test_the_tabs_start_where_the_page_does(qapp, tmp_path, monkeypatch, embedded):
    """Right of the strip with Pages and Actions, whatever its width is."""
    win = _make_window(tmp_path, monkeypatch, embedded=embedded)
    try:
        _open_some(win, 2)
        win.resize(1600, 800)
        for layout in ("standard", "compact", "standard"):
            win.set_layout_mode(layout, persist=False)
            for tree in (False, True):
                win._toggle_devices(tree)
                _wait(120)
                first, page = _edges(win)
                assert first == page, (layout, tree)
        win.tabs.setCurrentIndex(0)
        _wait(60)
        assert _edges(win)[0] == _edges(win)[1]
    finally:
        win.close()
        win.deleteLater()
        _wait()


def test_in_a_narrow_window_the_gap_gives_way_before_a_tab_does(window):
    _open_some(window, 3)
    window._toggle_devices(False)
    least = window.minimumSizeHint().width()
    for width in (1400, 1100, 900, 780, 700, 640):
        window.resize(width, 700)
        _wait(120)
        page, bar = _edges(window)[1], window.tabs.tabBar()
        first = bar.mapTo(window, QPoint(0, 0)).x()  # (where more tabs than fit scroll under)
        left = window.tabs.mapTo(window, QPoint(0, 0)).x()
        assert left <= first <= page
        if first > left:  # (a gap is left: every tab shows whole, and so do the commands)
            assert bar.width() >= bar.sizeHint().width()
            assert window._ribbon.width() >= window._ribbon.minimumSizeHint().width()
    assert window.minimumSizeHint().width() <= least


def test_the_start_page_has_no_gap(window):
    _open_some(window, 1)
    _wait(60)
    window.tabs.tabCloseRequested.emit(0)
    _wait(200)
    assert window.tabs.count() == 0 and window._tab_inset.sizeHint().width() == 0


def _click(rows, row=0):
    QTest.mouseClick(rows.viewport(), Qt.LeftButton, Qt.NoModifier,
                     rows.visualItemRect(rows.item(row)).center())


def _connect(tab):
    tab._started_connect = True
    serial = tab.session["serial"]
    tab._on_connected(_Handler(serial), {"_probe_pending": True, "_quick_identity": True,
                                         "manufacturer": "Google", "model": "Pixel"})


def test_a_session_opened_from_the_tree_takes_the_typing(window):
    for name, serial in (("One", "AAA1"), ("Two", "BBB2")):
        window.store.save({"name": name, "type": "usb", "serial": serial, "pinned": True})
    window.refresh_sessions()
    window._toggle_devices(True)
    _wait()
    pinned = window.pinned_list
    for row in (0, 1):
        _click(pinned, row)
        _wait(60)
        tab = window.current_page()
        assert not pinned.hasFocus()  # (connecting: no key goes to the tree)
        _connect(tab)
        _wait(150)
        assert isinstance(QApplication.focusWidget(), AnsiConsole)
        assert tab.isAncestorOf(QApplication.focusWidget())
    # back to the first, which is open: its terminal, in one click
    window._session_opened = (None, 0.0)
    _click(pinned, 0)
    _wait(60)
    first = window.current_page()
    assert first is not tab and first.isAncestorOf(QApplication.focusWidget())
    # and by its tab, with the keyboard in the tree before
    pinned.setFocus()
    bar = window.tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(1).center())
    _wait(60)
    assert isinstance(QApplication.focusWidget(), AnsiConsole)
    assert tab.isAncestorOf(QApplication.focusWidget())
