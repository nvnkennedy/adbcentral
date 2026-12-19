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
        for colour in (edge, ticked.get("border-color", edge), off["border-color"]):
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
        if first > left + window._tab_inset.LEAST:  # (more than "+" needs: every tab shows whole, and so do the commands)
            assert bar.width() >= bar.sizeHint().width()
            assert window._ribbon.width() >= window._ribbon.minimumSizeHint().width()
    assert window.minimumSizeHint().width() <= least


def _whole(window):
    """New session is there, whole, with its name or as "+" alone."""
    new, inset = window._dev_btn, window._tab_inset
    assert new.isVisible() and inset.rect().contains(new.geometry())
    at = new.mapTo(window, QPoint(0, 0))
    assert window.rect().contains(new.rect().translated(at))
    assert window.childAt(at + new.rect().center()) is new  # (nothing lies over it)
    assert new.width() >= 28 and new.height() >= 20
    assert new.accessibleName() == "New session" and new.toolTip()
    assert new.text() == ("New session" if new.width() >= new.full_width() else "")
    return new


@pytest.mark.parametrize("embedded", [True, False])
def test_new_session_is_always_at_its_spot(qapp, tmp_path, monkeypatch, embedded):
    win = _make_window(tmp_path, monkeypatch, embedded=embedded)
    try:
        for count in (0, 1, 3):
            if count:
                _open_some(win, count)
            for layout in ("standard", "compact"):
                win.set_layout_mode(layout, persist=False)
                for tree in (True, False):
                    for width in (1600, 1000, 760, 640):
                        win._toggle_devices(tree)
                        win.resize(width, 700)
                        _wait(60)
                        if tree and win.tabs.mapTo(win, QPoint(0, 0)).x() < 100:
                            continue  # (too narrow for both: the open tree lies over the page)
                        new = _whole(win)
                        left = win.tabs.mapTo(win, QPoint(0, 0)).x()
                        assert new.mapTo(win, QPoint(0, 0)).x() == left + 5
            win.resize(1600, 700)
            win.set_layout_mode("standard", persist=False)
            _wait(60)
            # (its name wherever the place above the strip is wide enough for it: not over a
            #  strip of icons alone, nor with a wide font, as Linux has)
            inset = win._tab_inset
            place = (inset.strip.width() if count else inset.full_width()) - 10
            assert (_whole(win).text() == "New session") is (place >= win._dev_btn.full_width())
        for _ in range(win.tabs.count()):
            win.tabs.tabCloseRequested.emit(0)
        _wait(200)
        assert _whole(win).text() == "New session"
    finally:
        win.close()
        win.deleteLater()
        _wait()


def test_new_session_goes_with_the_commands_a_host_hides(window):
    _open_some(window, 1)
    window.set_ui_parts(ribbon=False)
    _wait(60)
    assert window._dev_btn.isHidden()
    assert _edges(window)[0] == _edges(window)[1]  # (the tabs stay over the page)
    window.toggle_work_area(True)
    window.toggle_work_area(False)
    assert window._dev_btn.isHidden()
    window.set_ui_parts(ribbon=True)
    _wait(60)
    _whole(window)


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


def test_nothing_shows_as_a_window_of_its_own_while_a_session_opens(window, qapp):
    """A part shown before it is in its page is a window for a moment, and the
    keyboard goes with it."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtGui import QWindow

    class Shown(QObject):
        names = []

        def eventFilter(self, obj, event):  # noqa: N802 (Qt's name)
            if event.type() == QEvent.Show and isinstance(obj, QWindow) and obj.parent() is None:
                self.names.append(obj.objectName())
            return False

    seen = Shown()
    qapp.installEventFilter(seen)
    try:
        _open_some(window, 2)
        tab = window.current_page()
        for page in ("shell", "logcat", "files", "controls", "apps", "phone", "shell"):
            tab.show_subtab(page)
            _wait(60)
    finally:
        qapp.removeEventFilter(seen)
    assert seen.names == []


def test_new_session_is_never_styled_from_its_own_resize(window, monkeypatch):
    """Themes change and the row's width with them, again and again: the button
    asks for no styling of its own meanwhile."""
    from adbcentral.gui.main_window import _NewButton

    def refuse(self, *_args):
        raise AssertionError("styled itself")

    for name in ("ensurePolished", "setStyleSheet"):
        monkeypatch.setattr(_NewButton, name, refuse, raising=False)
    _open_some(window, 1)
    for turn in range(6):
        window._apply_theme(theme.theme_names()[turn % 2])
        window.resize((1600, 640, 900)[turn % 3], 700)
        window.set_layout_mode(("compact", "standard")[turn % 2], persist=False)
        _wait(30)
    _whole(window)
    new = window._dev_btn
    needs = new.fontMetrics().horizontalAdvance(new.LABEL) + new.iconSize().width() + 18
    assert abs(new.full_width() - needs) <= 2  # (the font measured is the one it has)


def test_what_can_be_shown_or_hidden_has_a_box_that_is_right(window):
    view = next(a.menu() for a in window.menuBar().actions() if "View" in a.text())
    log, work, tree = window._log_action, window._work_action, window._sessions_action
    for action in (log, work, tree):
        assert action in view.actions() and action.isCheckable() and action.icon().isNull()
    window._toggle_devices(True)
    view.aboutToShow.emit()
    assert (log.isChecked(), work.isChecked(), tree.isChecked()) == (False, False, True)
    log.trigger()
    view.aboutToShow.emit()
    assert log.isChecked() and not window._log_dock.isHidden()
    work.trigger()
    view.aboutToShow.emit()
    assert work.isChecked() and not log.isChecked()
    work.trigger()
    view.aboutToShow.emit()
    assert log.isChecked() and not work.isChecked()


@pytest.mark.parametrize("name", theme.theme_names())
def test_a_menus_boxes_are_large_and_strong(qapp, name):
    box, colours = _rule(theme.stylesheet(name), "QMenu::indicator"), theme.palette(name)
    assert int(box["width"][:-2]) + 2 * int(box["border"].split("px")[0]) >= 20
    for ground in ("raised", "sel"):  # (also on the row under the pointer)
        assert theme._contrast(box["border"].split()[-1], colours[ground]) >= 4.5


@pytest.mark.parametrize("pinned", [False, True])
def test_enter_on_a_session_opens_it_once_and_the_next_enters_go_to_it(window, pinned):
    """(Found in other programs on the bench, 17.12.: Enter on a session, then
    Enter again, opened five.)  Enter on a row opens one; the Enters after it
    reach the session that opened, while it connects and once it has, never
    the tree: a device opened again is another session ("full")."""
    window.store.save({"name": "One", "type": "usb", "serial": "AAA1", "pinned": pinned})
    window.refresh_sessions()
    window._toggle_devices(True)
    _wait()
    rows = window.pinned_list if pinned else window.session_list
    row = next(i for i in range(rows.count()) if rows.item(i).data(Qt.UserRole) == "One")
    rows.setCurrentRow(row)
    rows.setFocus()
    _wait(30)
    QTest.keyClick(rows, Qt.Key_Return)
    _wait(60)
    assert len(window.all_pages()) == 1
    for press in range(4):
        if press == 2:
            _connect(window.current_page())
            _wait(150)
        QTest.keyClick(QApplication.focusWidget() or rows, Qt.Key_Return)
        _wait(QApplication.doubleClickInterval() + 100)  # (past the double click: each a press of its own)
    assert len(window.all_pages()) == 1, [window.page_title(p) for p in window.all_pages()]
