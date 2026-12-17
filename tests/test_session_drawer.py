"""The session tree as a drawer (gui/session_drawer.py): its handle shows or
hides it, and it stays as the user left it.  Device tabs, a starting screen, a
narrow window and a host program change nothing of that.

The real window on made-up devices; headless, no adb, scrcpy or device."""
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

from adbcentral.gui import embedding, settings as settings_mod, settings_api  # noqa: E402
from adbcentral.gui.control_api import ControlApi  # noqa: E402
from adbcentral.gui.session_drawer import SessionDrawer  # noqa: E402
from test_session_grid import _make_window, _open, _pin, _size, _wait  # noqa: E402


def _until(done, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        _wait(10)
        if done():
            return True
    return False


@pytest.fixture
def make(qapp, tmp_path, monkeypatch):
    made = []

    def window(size=(1366, 768), **kwargs):
        win = _make_window(tmp_path, monkeypatch, **kwargs)
        made.append(win)
        win.resize(*size)
        _wait()
        return win

    yield window
    for win in made:
        win.close()
        win.deleteLater()
    _wait()


def _beside(win):
    """The tree, its handle and the page, next to each other without a gap."""
    tree, handle, page = win._sidebar_dock, win._sidebar_handle, win.tabs
    assert not handle.isHidden() and handle.width() == 22
    assert handle.height() == page.height() == win.centralWidget().height()
    assert page.geometry().right() == win.centralWidget().width() - 1
    if tree.isHidden():
        assert handle.x() == 0 and page.x() == 22
        return False
    assert tree.x() == 0 and handle.x() == tree.width() and page.x() == tree.width() + 22
    assert tree.height() == handle.height()
    return True


def test_the_tree_is_there_in_the_first_frame(qapp):
    drawer = SessionDrawer(QLabel("tree"), QLabel("page"))
    drawer.tree.setFixedWidth(200)
    try:
        drawer.resize(900, 300)
        drawer.show()  # (no size changes after this)
        assert drawer.is_open() and not drawer.is_over()
        assert drawer.handle.geometry().getRect() == (200, 0, 22, 300)
    finally:
        drawer.deleteLater()


def test_a_click_on_the_handle_hides_and_shows_the_tree_at_once(make):
    win = make()
    handle = win._sidebar_handle
    assert _beside(win)
    assert (handle.toolTip(), handle.accessibleName()) == ("Hide sessions (Ctrl+B)", "Hide sessions")
    win.quick.setFocus()
    had = win.focusWidget()
    for at in (handle.rect().center(), handle.rect().topLeft()):  # (anywhere on it)
        before = handle.grab().toImage()
        QTest.mouseClick(handle, Qt.LeftButton, Qt.NoModifier, at)
        assert handle.grab().toImage() != before  # the arrow points the other way
    assert _beside(win) and win.focusWidget() is had  # (the keyboard stays where it was)
    handle.click()
    assert not _beside(win)  # no turn of the event loop needed
    assert (handle.toolTip(), handle.accessibleName()) == ("Show sessions (Ctrl+B)", "Show sessions")
    assert not QAccessible.queryAccessibleInterface(handle).state().checked
    win._toggle_devices()  # Ctrl+B
    assert _beside(win) and QAccessible.queryAccessibleInterface(handle).state().checked
    win._sync_sessions_action()
    assert win._sessions_action.isChecked()  # View > Sessions


def test_the_handle_takes_no_keyboard_by_itself(make):
    """(It would stand there framed, as if chosen.)"""
    win = make()
    win.pinned_list.setFocus()
    win._toggle_devices()
    assert win.focusWidget() is not None and win.focusWidget() is not win._sidebar_handle
    win.close()
    win = make()
    assert not win._sessions_open() and win.focusWidget() is not win._sidebar_handle


@pytest.mark.parametrize("key", [Qt.Key_Space, Qt.Key_Return])
def test_the_keyboard_reaches_the_handle(make, key):
    win = make()
    handle = win._sidebar_handle
    assert handle.focusPolicy() == Qt.TabFocus
    QTest.keyClick(handle, key)
    assert not win._sessions_open()


@pytest.mark.parametrize("shown", [True, False])
def test_the_tree_stays_as_the_user_left_it(make, shown):
    win = make()
    if not shown:
        win._sidebar_handle.click()
    tab = _open(win, "Pixel", "R5CT30ABCDE")
    _wait()
    assert _beside(win) == shown
    tab.screen_active.emit(True)
    assert _beside(win) == shown
    tab.screen_active.emit(False)
    _open(win, "Head unit", "HU0001")
    win.close_pages(win.all_pages())
    _wait()
    assert _beside(win) == shown and win.tabs.count() == 0
    win.toggle_work_area(True)
    assert win._sidebar_handle.isHidden() and not win._sessions_open()
    assert win.tabs.x() == 0  # (no strip is left over)
    win._toggle_devices()  # (nothing to show it beside)
    win.toggle_work_area(False)
    assert _beside(win) == shown
    win.close()
    for embedded in (False, True):  # the next start, also inside a host program
        assert _beside(make(embedded=embedded)) == shown


def test_the_setting_of_earlier_releases_is_ignored_and_left(make):
    win = make()
    settings_mod.update({"tree_pinned": False})
    win.close()
    win = make()
    assert _beside(win)
    win._sidebar_handle.click()
    assert settings_mod.load()["tree_pinned"] is False
    assert settings_mod.get("sessions_shown") is False
    # a host that still sends it is not refused
    result = settings_api.apply_settings({"tree_pinned": True, "term_font_size": 12},
                                         live=win.apply_settings_live)
    assert result["ok"] and result["applied"] == ["term_font_size"]
    assert not win._sessions_open()


NARROW = (700, 700)  # room for the page, not for the tree beside it


def test_without_room_the_tree_lies_over_the_page_and_the_choice_comes_back(make):
    win = make()
    tab = _open(win, "Pixel", "R5CT30ABCDE")
    tab.show_subtab("controls")  # (the page that needs the most)
    _wait(300)
    least = win.minimumSizeHint().width()
    win.resize(*NARROW)
    _wait()
    assert win.minimumSizeHint().width() <= least
    assert not _beside(win)
    page = win.tabs.geometry()
    win._sidebar_handle.click()
    tree, handle = win._sidebar_dock, win._sidebar_handle
    assert win._drawer.is_over() and win.tabs.geometry() == page
    assert handle.x() == tree.width() and tree.x() == 0
    # it is the one on top, its handle too
    middle = win.centralWidget()
    for widget in (tree, handle):
        top = middle.childAt(widget.geometry().center())
        assert top is widget or widget.isAncestorOf(top)
    # Esc in the tree: the keyboard to the page, the tree stays
    QTest.keyClick(win.live_list, Qt.Key_Escape)
    assert win._sessions_open()
    win._sidebar_handle.click()
    assert not win._sessions_open() and tab is not None
    assert settings_mod.get("sessions_shown") is True
    win.resize(1366, 700)
    _wait()
    assert _beside(win)
    # and the other way round: hidden by the user, laid over, room again
    win._sidebar_handle.click()
    win.resize(*NARROW)
    _wait()
    win._sidebar_handle.click()
    assert win._drawer.is_over()
    win.resize(1366, 700)
    _wait()
    assert not _beside(win) and settings_mod.get("sessions_shown") is False


def _settled_minimum(win):
    """The smallest width once the window is laid out: it is larger for a moment
    after a tab opens (how long depends on the machine)."""
    seen = []

    def same_for_a_while():
        seen.append(embedding.minimum_report(win)["min_width"])
        return len(seen) > 50 and len(set(seen[-50:])) == 1

    assert _until(same_for_a_while)
    return seen[-1]


def test_the_tree_never_counts_in_the_windows_minimum(make):
    win = make(embedded=True)
    _open(win, "Pixel", "R5CT30ABCDE")
    assert win._sessions_open()
    beside = _settled_minimum(win)
    assert beside <= 617  # (an area a host gives it)
    win._sidebar_handle.click()
    assert not win._sessions_open()
    assert _settled_minimum(win) == beside
    win._sidebar_handle.click()
    assert win._sessions_open() and _settled_minimum(win) == beside


def test_typing_in_quick_connect_shows_the_tree_for_as_long(make):
    win = make()
    win._sidebar_handle.click()
    QTest.keyClicks(win.quick, "he")
    assert _beside(win) and settings_mod.get("sessions_shown") is False
    win.quick.clear()
    assert not _beside(win)
    QTest.keyClicks(win.quick, "he")
    win._sidebar_handle.click()  # (put away while there is text)
    assert not _beside(win) and settings_mod.get("sessions_shown") is False


def test_a_host_that_leaves_the_tree_out_leaves_its_handle_out(make):
    win = make(embedded=True)
    assert win._sidebar_handle.toolTip() == "Hide sessions (Ctrl+Shift+B)"
    parts = win.set_ui_parts(sidebar=False)
    assert parts["sidebar"] is False and win._sidebar_handle.isHidden()
    assert win._sidebar_dock.isHidden() and win.tabs.x() == 0
    win._toggle_devices()
    assert not win._sessions_open()
    assert "Click" not in win._status_devices.toolTip()
    assert settings_mod.get("sessions_shown") is True  # (not the user's choice)
    assert win.set_ui_parts(sidebar=True)["sidebar"] is True and _beside(win)
    assert "Click" in win._status_devices.toolTip()


def test_a_host_hears_when_the_tree_shows_or_is_hidden(make):
    win = make(embedded=True)
    api = ControlApi(win, token="secret")
    api.start()
    api._watch.stop()  # (said by itself, not found at the next look)

    def told():
        return [e["shown"] for e in api.events.after(0)[0] if e["type"] == "sidebar"]

    try:
        assert told() == [] and api._info()["sidebar"] is True
        win._sidebar_handle.click()
        assert _until(lambda: told() == [False])
        assert api._info()["sidebar"] is False and api._ui()["sidebar"] is False
        win._sidebar_handle.click()
        assert _until(lambda: told() == [False, True])
        api._set_ui({"sidebar": False})
        assert _until(lambda: told() == [False, True, False])
        # hidden and shown again in one go: nothing to tell
        win._sidebar_handle.show()
        win._sidebar_handle.hide()
        _wait(50)
        assert told() == [False, True, False]
    finally:
        api.stop()


def test_sessions_side_by_side_come_before_the_tree(make):
    """1500 x 820 is enough for them, as the setting says: the tree makes
    room, and is back when they are tabs again."""
    win = make(size=(1500, 920))
    tabs = [_open(win, name, serial) for name, serial in (("Head unit", "HU0001"),
                                                          ("Pixel", "R5CT30ABCDE"))]
    assert _beside(win)
    _pin(win, *tabs)
    assert win.side_by_side.grid is not None and not _beside(win)
    _size(win, (1800, 920))
    assert win.side_by_side.grid is not None and _beside(win)
    _size(win, (1500, 920))
    win.side_by_side.unpin_all()
    _wait()
    assert win.side_by_side.grid is None and _beside(win)


def test_a_maximized_screen_hides_the_drawer_and_gives_it_back(make):
    win = make()
    tab = _open(win, "Pixel", "R5CT30ABCDE")
    tab.show_subtab("controls")
    _wait()
    assert _beside(win)
    tab.mirror_tab.act_max.setChecked(True)
    _wait()
    assert win._sidebar_handle.isHidden() and not win._sessions_open()
    tab.mirror_tab.act_max.setChecked(False)
    _wait()
    assert _beside(win)


def test_a_running_screen_leaves_the_tree_its_place(make):
    """scrcpy's window lies over everything of ours: in a narrow window the
    tree opened behind the picture."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    win = make(size=(700, 560))
    tab = _open(win, "Pixel", "R58M12345")
    tab.show_subtab("mirror")
    _wait()
    panel = tab.mirror_tab
    host = QWidget(win)
    panel._video_host, panel._child_hwnd = host, 1  # as if scrcpy were embedded
    panel._fit = panel._place_video_host  # (the rest moves scrcpy's own window)
    panel._place_timer.timeout.disconnect()
    panel._place_timer.timeout.connect(panel._place_video_host)
    try:
        host.show()
        panel._place_video_host()
        assert not win._drawer.is_open() and host.mask().isEmpty()
        win._sidebar_handle.click()
        assert win._drawer.is_over()
        edge = win._sidebar_handle.mapTo(win, QPoint(22, 0)).x()
        assert _until(lambda: host.isHidden() or not host.mask().isEmpty())
        if not host.isHidden():
            assert host.x() + host.mask().boundingRect().left() == edge
        win._sidebar_handle.click()
        assert _until(lambda: not host.isHidden() and host.mask().isEmpty())
    finally:
        panel._video_host, panel._child_hwnd = None, 0
        host.deleteLater()


def test_the_tree_over_the_page_gives_way_to_the_next_page(make):
    win = make(size=(700, 560))
    _open(win, "Pixel", "R58M12345")
    win._sidebar_handle.click()
    assert win._drawer.is_over()
    _open(win, "Head unit", "HU0001")
    assert _until(lambda: not win._drawer.is_open())
    assert win._drawer.wanted  # (beside the page, with room: the user's choice stays)


def test_a_resize_while_the_window_is_built_is_no_error(make, monkeypatch):
    """On a small or highly scaled screen the window gets its size before its
    parts are there, and the first resize looked for them."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QResizeEvent

    from adbcentral.gui import main_window as mw

    real, sized = mw.MainWindow._build_menubar, []

    def build(window):
        window.resizeEvent(QResizeEvent(QSize(900, 500), QSize(1200, 700)))
        sized.append(hasattr(window, "_drawer"))
        real(window)

    monkeypatch.setattr(mw.MainWindow, "_build_menubar", build)
    assert make()._sessions_open() and sized == [False]
