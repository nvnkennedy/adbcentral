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


@pytest.mark.parametrize("tree", [True, False])
def test_the_tabs_start_at_the_left_edge_of_the_session_area(window, tree):
    _open_some(window, 2)
    window._toggle_devices(tree)
    _wait(60)
    bar, page = window.tabs.tabBar(), window.tabs.currentWidget()
    left = bar.mapTo(window, bar.tabRect(0).topLeft()).x()
    assert left == page.mapTo(window, QPoint(0, 0)).x()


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
