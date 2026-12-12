"""Sessions side by side (gui/session_grid.py): device tabs chosen for the
Pinned tab share it in cells while the window has room, and are ordinary tabs
in less.  A session moves as it is: nothing in it starts again or is lost.

The real window and device tabs on made-up devices; headless, no adb, scrcpy,
device or network."""
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QToolButton  # noqa: E402

import cutcheck  # noqa: E402
from test_small_slot import _Handler, _NoAdb, _Quiet  # noqa: E402
from adbcentral.gui import embedding, screen_registry, session_grid as sg  # noqa: E402
from adbcentral.gui import settings as settings_mod, split_workspace as sw  # noqa: E402
from adbcentral.gui.control_api import ControlApi  # noqa: E402

BIG, SMALL = (1920, 1000), (1366, 700)
in_windows_fonts = pytest.mark.skipif(sys.platform != "win32",
                                      reason="what fits is measured in Windows' fonts")


def _wait(ms=30):
    loop = QEventLoop()
    QTimer.singleShot(int(ms), loop.quit)
    loop.exec()


def _make_window(tmp_path, monkeypatch, *, embedded=False):
    import adbcentral.gui.main_window as mw

    for name, value in (("HOME", tmp_path), ("USERPROFILE", tmp_path),
                        ("LOCALAPPDATA", tmp_path / "local"), ("APPDATA", tmp_path / "roaming")):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(subprocess, "Popen", _NoAdb)
    monkeypatch.setattr(embedding, "_ACTIVE",
                        embedding.EmbedOptions(parent=1) if embedded else embedding.EmbedOptions())
    for name in ("_DeviceTracker", "_DevicesPoll", "_AdbInitThread"):
        monkeypatch.setattr(mw, name, _Quiet)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools", "_download_adb_first", "_begin_adb_startup"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    monkeypatch.setattr(mw, "user_path", lambda name: str(tmp_path / name))
    monkeypatch.setattr(mw.MainWindow, "toasts_muted", lambda self: True)
    monkeypatch.setattr(mw.DeviceTab, "start_connect", lambda self, *a, **k: None)
    monkeypatch.setattr(mw.DeviceTab, "_auto_start_connect", lambda self, *a, **k: None)
    win = mw.MainWindow()
    win.setWindowState(Qt.WindowNoState)
    win.resize(*BIG)
    win.show()
    _wait()
    win.resize(*BIG)
    _wait()
    return win


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    yield win
    win.close()
    win.deleteLater()
    _wait()


def _open(win, name, serial, **kwargs):
    win._add_device_tab({"name": name, "type": "usb", "serial": serial}, name, **kwargs)
    tab = win.current_page()
    tab._started_connect = True
    tab._on_connected(_Handler(serial), {"_probe_pending": True, "_quick_identity": True,
                                         "manufacturer": "Google", "model": name})
    tab.title_changed.emit(name)
    tab.state_changed.emit("ok")
    return tab


NAMES = (("Head unit", "HU0001"), ("Pixel 8 Pro", "R58M12345"), ("Cluster", "CL0003"),
         ("Bench phone", "BP0004"), ("Passenger", "PA0005"))


def _open_some(win, count):
    return [_open(win, name, serial) for name, serial in NAMES[:count]]


def _pin(win, *tabs):
    for tab in tabs:
        win.side_by_side.pin(tab)
    _wait()


def _size(win, size):
    win.resize(*size)
    _wait(sg._LOOK_MS + 120)


def _row(win):
    return [win.tabs.tabText(i) for i in range(win.tabs.count())]


# ---- the rule ------------------------------------------------------------------------
def test_the_rule_goes_by_size_with_hysteresis():
    big, page = QSize(1500, 820), QSize(1500, 760)
    assert sg.side_by_side("auto", 4, big, page, False)
    for area in (QSize(1499, 900), QSize(1900, 819)):
        assert not sg.side_by_side("auto", 4, area, page, False)
        assert sg.side_by_side("auto", 4, area, page, True)  # (it holds on a little longer)
    assert not sg.side_by_side("auto", 4, QSize(1450, 900), page, True)
    assert not sg.side_by_side("compact", 2, QSize(3000, 2000), QSize(3000, 1900), True)
    # "Always" needs no big window, but every cell its room; so does Automatic
    small = QSize(1366, 690)
    assert sg.side_by_side("pinned", 2, small, QSize(1366, 640), False)
    assert not sg.side_by_side("pinned", 4, small, QSize(1366, 640), False)
    assert not sg.side_by_side("auto", 4, big, QSize(1500, 500), False)
    assert not sg.side_by_side("auto", 0, big, page, True)


# ---- into the grid and back ------------------------------------------------------------
def test_pinned_sessions_share_one_tab_at_the_left(window):
    a, b, c = _open_some(window, 3)
    assert _row(window) == ["Head unit", "Pixel 8 Pro", "Cluster"]
    _pin(window, b, a)
    grid = window.side_by_side.grid
    assert _row(window) == ["Pinned (2)", "Cluster"]
    assert window.tabs.currentWidget() is grid and grid.sessions() == [b, a]
    assert a.isVisible() and b.isVisible() and not c.isVisible()
    assert window._device_tabs() == [b, a, c]  # every session is still listed
    window.side_by_side.unpin(b)
    _wait()
    assert _row(window) == ["Pinned (1)", "Pixel 8 Pro", "Cluster"]
    assert window.tabs.currentWidget() is grid
    window.side_by_side.unpin(a)
    _wait()
    assert _row(window) == ["Head unit", "Pixel 8 Pro", "Cluster"]
    assert window.side_by_side.grid is None and window.tabs.currentWidget() is a
    assert not any(tab._session_closed for tab in (a, b, c))


def test_one_to_four_cells_and_no_fifth(window):
    tabs = _open_some(window, 5)
    cells = {}
    for count in range(1, 5):
        _pin(window, tabs[count - 1])
        grid = window.side_by_side.grid
        cells[count] = [(p.x(), p.y(), grid.cell(s).width(), grid.cell(s).height())
                        for s in grid.sessions()
                        for p in [grid.cell(s).mapTo(grid, QPoint(0, 0))]]
    wide, high = grid.width() - 2 * sg.GAP, grid.height() - 2 * sg.GAP
    assert cells[1] == [(sg.GAP, sg.GAP, wide, high)]
    (ax, ay, aw, ah), (bx, by, bw, bh) = cells[2]
    assert ay == by and ah == bh == high and abs(aw - bw) <= 1 and bx == ax + aw + sg.GAP
    assert cells[3][2][0] == sg.GAP and cells[3][2][2] == wide  # the third: wide, below
    assert len({(w // 2, h // 2) for _x, _y, w, h in cells[4]}) <= 2
    assert {x for x, *_ in cells[4]} == {sg.GAP, cells[4][1][0]}
    assert not window.side_by_side.pin(tabs[4])
    assert "4 sessions are side by side already" in window.statusBar().currentMessage()
    assert window.side_by_side.sessions == tabs[:4] and _row(window)[-1] == "Passenger"
    window.close_page(tabs[0])  # the others move up
    _wait()
    grid = window.side_by_side.grid
    assert _row(window) == ["Pinned (3)", "Passenger"] and grid.sessions() == tabs[1:4]
    assert [grid.top.indexOf(grid.cell(tab)) for tab in tabs[1:4]] == [0, 1, -1]
    assert grid.cell(tabs[3]).width() == wide and all(tab.isVisible() for tab in tabs[1:4])


def test_nothing_in_a_session_starts_again_or_is_lost(window, monkeypatch):
    """The same pages, shells and captures through every move and arrangement."""
    from adbcentral.gui import device_tab as dt

    a, b, c = _open_some(window, 3)
    for tab in (a, b, c):
        tab.show_subtab("logcat")
        tab.show_subtab("files")
        tab.show_subtab("shell")
    _wait(80)
    b.open_files_tab("/data")
    for tab in (a, b, c):
        tab.shell.android_widget._started = True  # (its shell is open)
    seen = []
    for cls, names in ((type(a.shell.android_widget),
                        ("_open", "reconnect", "close_panel")),
                       (dt.LogcatPanel, ("start", "stop", "close_panel")),
                       (dt.FileBrowser, ("close_panel", "cancel_transfers")),
                       (dt.MirrorPanel, ("start", "stop", "close_panel"))):
        for name in names:
            if hasattr(cls, name):
                monkeypatch.setattr(cls, name, lambda self, *a, n=name, **k: seen.append(n))

    def what(tab):
        shell = tab.shell.android_widget
        return ([id(tab.inner.widget(i)) for i in range(tab.inner.count())],
                [tab.inner.tabText(i) for i in range(tab.inner.count())], id(shell),
                id(shell.term), shell.term.toPlainText(), id(tab.handler), id(tab.mirror_tab),
                id(tab.logcat), tab.files.remote_cwd, tab._session_closed)

    before = [what(tab) for tab in (a, b, c)]
    _pin(window, a, b, c)
    assert [what(tab) for tab in (a, b, c)] == before
    window.side_by_side.grid.maximize(b)
    _wait()
    window.side_by_side.grid.maximize(None)
    _size(window, SMALL)
    assert window.side_by_side.grid is None
    _size(window, BIG)
    assert window.side_by_side.grid is not None
    window.side_by_side.unpin(a)
    window.set_layout_mode("compact", persist=False)
    _wait()
    assert [what(tab) for tab in (a, b, c)] == before
    assert seen == []


def test_no_other_tab_shows_while_sessions_move(window):
    """A page shown for a moment would build itself and start its shell."""
    a, b, c = _open_some(window, 3)
    shown = []

    class Watch(sg.QObject):
        def eventFilter(self, watched, event):  # noqa: N802
            if event.type() == QEvent.Show:
                shown.append(watched)
            return False

    watch = Watch()
    window.show_page(b)
    for tab in (a, c):
        tab.installEventFilter(watch)
    _pin(window, b)
    _size(window, SMALL)
    _size(window, BIG)
    assert shown == [] and window.current_page() is b


# ---- a running screen --------------------------------------------------------------------
def test_a_screen_stays_on_the_window_and_is_placed_again(window, monkeypatch):
    """scrcpy's window hangs on ADB Central's window, over the panel's place:
    the move must leave it there and put it over the cell."""
    a, b = _open_some(window, 2)
    a.show_subtab("controls")
    _wait(60)
    panel = a.mirror_tab
    monkeypatch.setattr(type(panel), "still_closing", lambda self: False)
    host = panel._ensure_video_host()
    number = int(host.winId())
    panel._child_hwnd = 4242  # (a made-up window)
    embedded = []
    monkeypatch.setattr(type(panel), "ensure_embedded", lambda self: embedded.append(self))
    try:
        _pin(window, a, b)
        _wait(120)
        panel._place_video_host()
        assert panel._ensure_video_host() is host and int(host.winId()) == number
        assert host.parentWidget() is window and embedded and set(embedded) <= {panel, b.mirror_tab}
        cell = window.side_by_side.grid.cell(a)
        inside = cell.rect().translated(cell.mapTo(window, QPoint(0, 0)))
        assert inside.contains(host.geometry())
        assert window.side_by_side.grid.cell(a) in panel._watched_parents
    finally:
        panel._child_hwnd = None


def test_maximize_above_the_screen_gives_its_cell_the_tab(window):
    a, b = _open_some(window, 2)
    a.show_subtab("controls")
    a.mirror_tab.act_max.setChecked(True)
    assert window.menuBar().isHidden() or not window.menuBar().isVisible()
    _pin(window, a, b)  # beside another one it has no window to itself
    assert not a.mirror_tab.is_maximized() and window.menuBar().isVisible()
    grid = window.side_by_side.grid
    a.mirror_tab.act_max.setChecked(True)
    _wait()
    assert grid.maximized() is a and not b.isVisible() and not window.menuBar().isVisible()
    assert grid is window.side_by_side.grid  # (the hidden rows move no session)
    a.mirror_tab.act_max.setChecked(False)
    _wait()
    assert grid.maximized() is None and b.isVisible() and window.menuBar().isVisible()
    # restored by the cell's own button: the window's rows come back too
    a.mirror_tab.act_max.setChecked(True)
    grid.cell(a).btn_maximize.click()
    assert grid.maximized() is None and not a.mirror_tab.is_maximized()
    assert window.menuBar().isVisible()


# ---- the active cell -----------------------------------------------------------------------
def test_the_cell_with_the_keyboard_is_the_current_session(window, qapp):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    grid = window.side_by_side.grid
    window.activateWindow()
    a.setFocus()
    qapp.processEvents()
    assert grid.active() is a and window._current_tab() is a
    assert grid.cell(a).property("active") == "true"
    assert grid.cell(b).property("active") == "false"
    QTest.keyClick(window, Qt.Key_2, Qt.ControlModifier)
    assert window._current_tab() is b and b.isAncestorOf(QApplication.focusWidget())
    QTest.mouseClick(grid.cell(a).head, Qt.LeftButton, pos=QPoint(60, 10))
    assert window._current_tab() is a and a.isAncestorOf(QApplication.focusWidget())
    # the menus and Quick connect leave it as it is
    window.quick.setFocus()
    assert window._current_tab() is a
    window._close_current_tab()  # Ctrl+W: that session, not the Pinned tab
    _wait()
    assert a._session_closed and not b._session_closed
    assert _row(window) == ["Pinned (1)"] and window._current_tab() is b


def test_back_to_a_tab_the_keyboard_goes_to_a_session_still_in_sight(window, qapp):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    grid = window.side_by_side.grid
    grid.give_keyboard(b)
    moves = []
    window.tabs.currentChanged.connect(moves.append)
    _size(window, (1900, 980))
    assert moves == []  # (nothing to do for a size that changes nothing)
    grid.cell(b).btn_back.click()
    _wait()
    assert window._current_tab() is a and a.isAncestorOf(QApplication.focusWidget())
    assert _row(window) == ["Pinned (1)", "Pixel 8 Pro"]


def test_the_pinned_tab_stays_at_the_left(window):
    a, b = _open_some(window, 2)
    _pin(window, b)
    window.tabs.tabBar().moveTab(1, 0)
    _wait()
    assert _row(window) == ["Pinned (1)", "Head unit"]


def test_a_shell_that_comes_back_leaves_the_keyboard_where_it_is(window, qapp):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    a.focus_page()
    window.side_by_side.focus_cell(1)
    typing = a.shell.android_widget.term
    assert QApplication.focusWidget() is typing
    b.shell.reconnect()
    b.shell.focus_terminal()
    _wait()
    assert QApplication.focusWidget() is typing and window._current_tab() is a
    # a click in the other cell, on a button that takes no keyboard, makes it the active one
    b.show_subtab("logcat")
    _wait()
    button = next(x for x in b._page_row.findChildren(QToolButton) if x.isVisible())
    QTest.mouseClick(window.windowHandle(), Qt.LeftButton, Qt.NoModifier,
                     button.mapTo(window, button.rect().center()))
    _wait()
    assert window._current_tab() is b
    assert QApplication.focusWidget() is b.shell.android_widget.term  # (Terminal: its button)


def test_a_cell_is_maximized_and_esc_brings_the_others_back(window, qapp):
    a, b, c = _open_some(window, 3)
    _pin(window, a, b, c)
    grid = window.side_by_side.grid
    QTest.mouseClick(grid.cell(c).btn_maximize, Qt.LeftButton)
    _wait()
    assert grid.maximized() is c and c.isVisible() and not a.isVisible() and not b.isVisible()
    assert grid.cell(c).width() == grid.width() - 2 * sg.GAP
    assert grid.cell(c).height() == grid.height() - 2 * sg.GAP
    QTest.keyClick(grid.cell(c).btn_maximize, Qt.Key_Escape)
    _wait()
    assert grid.maximized() is None and a.isVisible() and b.isVisible()
    # asked for another session, its cell comes into sight
    grid.maximize(a)
    window.show_page(b)
    assert b.isVisible() and window.current_page() is b
    # in the terminal Esc belongs to the terminal
    grid.maximize(a)
    a.focus_page()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Escape)
    assert grid.maximized() is a


def test_the_dividers_keep_their_place_and_even_out(window):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    grid = window.side_by_side.grid
    grid.top.setSizes([1100, 700])
    grid.top._on_moved()
    share = grid.top.share
    _size(window, (2400, 1200))
    assert abs(grid.cell(a).width() / (grid.top.width() - sg.GAP) - share) < 0.01
    _size(window, SMALL)
    _size(window, BIG)
    grid = window.side_by_side.grid
    assert abs(grid.cell(a).width() / (grid.top.width() - sg.GAP) - share) < 0.01
    settings_mod.flush_pending()
    assert abs(float(settings_mod.get("grid_shares")[1]) - share) < 0.001
    QTest.mouseDClick(grid.top.handle(1), Qt.LeftButton)
    assert abs(grid.cell(a).width() - grid.cell(b).width()) <= 1


# ---- room ------------------------------------------------------------------------------------
def test_in_less_room_they_are_tabs_and_come_back(window):
    a, b, c = _open_some(window, 3)
    _pin(window, c, a)
    window.show_page(b)
    _size(window, SMALL)
    assert _row(window) == ["Cluster", "Head unit", "Pixel 8 Pro"]
    assert window.current_page() is b
    assert a._page_bar.isVisibleTo(a) and not a._page_row.isVisibleTo(a)
    _size(window, BIG)
    assert _row(window) == ["Pinned (2)", "Pixel 8 Pro"] and window.current_page() is b
    assert a._page_row.isVisibleTo(a) and not a._page_bar.isVisibleTo(a)


def test_pinned_in_a_small_window_it_says_why_it_is_a_tab(window):
    a, b = _open_some(window, 2)
    _size(window, SMALL)
    _pin(window, a)
    assert _row(window) == ["Head unit", "Pixel 8 Pro"]
    assert "1500 x 820" in window.statusBar().currentMessage()
    _size(window, BIG)
    assert _row(window) == ["Pinned (1)", "Pixel 8 Pro"]


def test_the_setting_never_and_always(window):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    window._sessions_layout_actions["compact"].trigger()
    assert window.side_by_side.grid is None and settings_mod.get("sessions_layout") == "compact"
    window._sessions_layout_actions["pinned"].trigger()
    _size(window, SMALL)
    assert window.side_by_side.grid is not None
    _size(window, (1250, 700))  # no room for two whole pages: nothing is shown cut
    assert window.side_by_side.grid is None
    # a host program previews and saves it through the control API
    window.resize(*BIG)
    assert "sessions_layout" in window.apply_settings_live({"sessions_layout": "compact"})
    _wait(sg._LOOK_MS + 60)
    assert window.side_by_side.grid is None
    window.apply_settings_live({"sessions_layout": "pinned"})
    assert window.side_by_side.grid is not None


def test_work_area_theme_and_layout_switches_keep_the_grid(window):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    grid = window.side_by_side.grid
    _size(window, (1520, 900))
    assert window.side_by_side.grid is grid
    window.toggle_work_area(True)
    _wait(sg._LOOK_MS + 60)
    assert window.side_by_side.grid is grid and a.isVisible()
    window.toggle_work_area(False)
    window._apply_theme("light", persist=False, announce=False)
    window.set_layout_mode("compact", persist=False)
    _wait(sg._LOOK_MS + 60)
    window._apply_theme("dark", persist=False, announce=False)
    assert window.side_by_side.grid is grid and grid.sessions() == [a, b]


@in_windows_fonts
def test_the_minimum_a_host_is_told_does_not_grow(qapp, tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch, embedded=True)
    try:
        tabs = _open_some(win, 4)
        win.fit_host_area(QSize(*BIG))
        _wait(80)
        before = embedding.minimum_report(win)
        _pin(win, *tabs)
        _wait(200)
        assert win.side_by_side.grid is not None
        after = embedding.minimum_report(win)
        assert after["min_width"] <= before["min_width"]
        # (a cell is narrower than the tab, so a page's toolbar may wrap once more)
        assert after["min_height"] <= before["min_height"] + 40
        # the host's area decides, not the size of ADB Central's window in it
        win.fit_host_area(QSize(1366, 700))
        _wait(sg._LOOK_MS + 60)
        assert win.side_by_side.grid is None and len(win._device_tabs()) == 4
        win.fit_host_area(QSize(1500, 820))
        _size(win, (1500, 820))
        assert win.side_by_side.grid is not None
        for tab in tabs:
            tab.show_subtab("controls")
        _wait(sg._LOOK_MS + 200)
        assert win.side_by_side.grid is not None  # (another page moves no session)
    finally:
        win.close()
        win.deleteLater()
        _wait()


# ---- remembered --------------------------------------------------------------------------------
def test_opened_again_a_session_goes_back_to_the_grid(window):
    a, b, c = _open_some(window, 3)
    _pin(window, a, b)
    window.close_page(a)
    _wait()
    assert a._session_closed and _row(window) == ["Pinned (1)", "Cluster"]
    again = _open(window, "Renamed", "HU0001")
    assert window.side_by_side.grid.sessions() == [again, b]  # in its old place
    # another session of the device is another one
    second = _open(window, "Head unit", "HU0001", screenless=True)
    assert not window.side_by_side.is_pinned(second)
    # back to a tab: forgotten
    window.side_by_side.unpin(b)
    window.close_page(b)
    later = _open(window, "Pixel 8 Pro", "R58M12345")
    assert not window.side_by_side.is_pinned(later)


# ---- the menus ---------------------------------------------------------------------------------
def test_the_tabs_menu_moves_a_session(window, monkeypatch):
    import adbcentral.gui.main_window as mw

    a, b = _open_some(window, 2)
    asked = []

    def choose(menu, _pos):
        action = next(x for x in menu.actions() if x.text().startswith(asked[-1]))
        asked.append(action.toolTip())
        if action.receivers("2triggered(bool)"):
            action.trigger()
        return action

    monkeypatch.setattr(mw, "exec_menu", choose)
    bar = window.tabs.tabBar()
    asked.append("Show side by side")
    window._tab_context_menu(bar.tabRect(0).center())
    assert window.side_by_side.sessions == [a] and "favourite" in asked[-1]
    asked.append("All back to tabs")
    window._tab_context_menu(bar.tabRect(0).center())
    assert window.side_by_side.sessions == [] and _row(window) == ["Head unit", "Pixel 8 Pro"]
    # Close other tabs leaves the sessions side by side alone
    _pin(window, a)
    c = _open(window, *NAMES[2])
    asked.append("Close other tabs")
    window._tab_context_menu(bar.tabRect(2).center())
    assert b._session_closed and not a._session_closed and not c._session_closed


def test_a_cells_pages_and_its_more_menu(window):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    row = a._page_row
    assert row.keys() == a._page_bar.keys()
    row.button_for("logcat").click()
    assert row.button_for("logcat").isChecked() and a.inner.currentWidget() is a._subtabs["logcat"]
    menu = row.btn_more.menu()
    for _ in range(2):
        menu.aboutToShow.emit()
    texts = [action.text().split("\t")[0] for action in menu.actions() if action.text()]
    for wanted in ("Screen", "Split pages", "Reboot", "Screenshot", "Device health…",
                   "Back to a tab", "Close this session"):
        assert wanted in texts
    assert texts.count("Device health…") == 1
    # a dropped connection: Reconnect shows in the row as in the strip
    assert not row.btn_reconnect.isVisible()
    a.btn_reconnect.show()
    assert row.btn_reconnect.isVisible()
    next(x for x in menu.actions() if x.text() == "Back to a tab").trigger()
    _wait()
    assert window.side_by_side.sessions == [b]


def test_the_two_ways_side_by_side_have_names_of_their_own(window):
    texts = [action.text() for menu in window.menuBar().findChildren(QMenu)
             for action in menu.actions()]
    assert "Sessions side by side" in texts and "Split pages" in texts
    assert "Split view" not in texts


# ---- split pages, screens elsewhere, the control API ----------------------------------------------
def test_pages_of_a_session_in_a_cell_can_be_split(window):
    a, b, c = _open_some(window, 3)
    _pin(window, a, b)
    assert sw.session_name(a) == "Head unit" and sw.open_sessions(a) == [a, b, c]
    split = sw.open_split(a, [(a, "logcat"), (c, "files")], Qt.Horizontal)
    assert split is not None and window.tabs.currentWidget() is split
    a.show_subtab("logcat")
    assert window.tabs.currentWidget() is split
    split.dissolve()
    _wait(60)
    assert window.side_by_side.grid.sessions() == [a, b]
    assert a.inner.indexOf(a._subtabs["logcat"]) >= 0


def test_where_a_screen_runs_is_said_by_its_session(window):
    a, b = _open_some(window, 2)
    _pin(window, a, b)
    assert screen_registry.place_name(a.mirror_tab, b.mirror_tab) == (
        "Head unit, side by side in the Pinned tab")
    assert screen_registry.place_name(a.mirror_tab, a.logcat) == "the Remote Control page"
    window.side_by_side.grid.maximize(b)
    screen_registry.reveal(a.mirror_tab)
    assert a.isVisible() and window.current_page() is a


def test_the_control_api_lists_every_session(window):
    a, b, c = _open_some(window, 3)
    api = ControlApi(window, token="secret")
    numbers = {tab: api._tab_id(tab) for tab in (a, b, c)}
    api._notice()
    _pin(window, b, a)
    api._notice()
    listed = api._tabs()
    assert [(r["tab"], r["index"], r["title"], r["grid"]) for r in listed] == [
        (numbers[b], 0, "Pixel 8 Pro", True), (numbers[a], 1, "Head unit", True),
        (numbers[c], 2, "Cluster", False)]
    assert [r["current"] for r in listed] == [False, True, False]
    events, _last = api.events.after(0, 0)
    assert events and "tab_closed" not in str(events)
    assert api._show({"serial": "CL0003"})["current"]
    shown = api._show({"tab": numbers[b], "page": "logcat"})
    assert shown["current"] and shown["page"] == "logcat" and shown["grid"]
    assert window.tabs.currentWidget() is window.side_by_side.grid
    assert api._open({"serial": "HU0001"})["tab"] == numbers[a]
    assert api._close({"tab": numbers[b]}) == {"closed": numbers[b]}
    assert b._session_closed and [r["tab"] for r in api._tabs()] == [numbers[a], numbers[c]]
    assert api._close({"serial": "CL0003"}) == {"closed": numbers[c]} and c._session_closed


# ---- nothing cut -------------------------------------------------------------------------------------
@in_windows_fonts
@pytest.mark.parametrize("size", [(1500, 900), (1920, 1000), (2560, 1400)])
def test_no_page_is_cut_in_a_cell(window, size):
    tabs = _open_some(window, 4)
    _pin(window, *tabs)
    _size(window, size)
    grid = window.side_by_side.grid
    assert grid is not None
    for page in ("shell", "logcat", "files", "controls", "apps", "phone"):
        for tab in tabs:
            tab.show_subtab(page)
        _wait(150)
        for tab in tabs:
            cell = grid.cell(tab)
            assert cell.width() >= cell.minimumSizeHint().width(), page
            assert cell.height() >= cell.minimumSizeHint().height(), page
            issues = cutcheck.cut_widgets(tab._page_row)
            assert not issues, cutcheck.describe(issues)
            labels = cell.head.findChildren(QLabel) + cell.head.findChildren(QToolButton)
            assert all(cell.head.rect().contains(label.geometry()) for label in labels)
