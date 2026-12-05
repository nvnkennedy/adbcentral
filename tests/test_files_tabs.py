"""More than one Files tab on the same device connection.

Headless (Qt offscreen); the fake device from test_adb_processes stands in for
adb, so no device, adb or network is used."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QLabel, QMessageBox, QTabBar  # noqa: E402

from test_adb_processes import _Device, _close, _connect, _pump, _tab  # noqa: E402
from adbcentral.gui import device_tab as dt  # noqa: E402
from adbcentral.gui.file_browser import FileBrowser  # noqa: E402


@pytest.fixture
def tab(qapp):
    widget = _tab(qapp)
    _connect(widget, _Device())
    widget.show()
    qapp.processEvents()
    yield widget
    _close(qapp, widget)


def _labels(tab):
    return [tab.inner.tabText(index) for index in range(tab.inner.count())]


def _close_button(tab, widget):
    return tab.inner.tabBar().tabButton(tab.inner.indexOf(widget), QTabBar.RightSide)


def _middle_click(tab, widget):
    bar = tab.inner.tabBar()
    centre = bar.tabRect(tab.inner.indexOf(widget)).center()
    event = QMouseEvent(QEvent.MouseButtonRelease, QPointF(centre), Qt.MiddleButton,
                        Qt.MiddleButton, Qt.NoModifier)
    return tab.eventFilter(bar, event)


# --------------------------------------------------------------------------- #
# opening
# --------------------------------------------------------------------------- #
def test_a_second_files_tab_opens_next_to_the_first(tab):
    page = tab.open_files_tab("/sdcard/DCIM")
    assert isinstance(page, FileBrowser)
    assert _labels(tab) == ["Terminal", "Logcat", "File Transfer", "Transfer 2", "Remote Control",
                            "Apps", "Phone"]
    assert tab.inner.currentWidget() is page
    assert page.remote_cwd == "/sdcard/DCIM"
    assert page.handler is tab.handler  # the same device session


def test_new_tab_from_a_files_page_starts_in_its_folders(tab, qapp, tmp_path):
    tab.show_subtab("files")
    assert _pump(qapp, lambda: tab._lazy_pages["files"].page is not None)
    first = tab.files
    first.remote_cwd = "/sdcard/Download"
    first.local_cwd = str(tmp_path)
    first._request_new_tab()  # the New tab button / Ctrl+Shift+T
    second = tab._extra_files["files-2"]
    assert (second.remote_cwd, second.local_cwd) == ("/sdcard/Download", str(tmp_path))


def test_each_files_tab_is_independent(tab):
    second = tab.open_files_tab()
    third = tab.open_files_tab()
    assert second is not third
    assert second.transfers is not third.transfers  # its own queue and history
    assert _labels(tab)[2:5] == ["File Transfer", "Transfer 2", "Transfer 3"]


def test_extra_files_tabs_can_open_more_tabs_too(tab):
    second = tab.open_files_tab("/sdcard/Music")
    second._request_new_tab()
    assert tab._extra_files["files-3"].remote_cwd == "/sdcard/Music"


def test_numbers_are_reused_after_a_tab_closes(tab):
    second = tab.open_files_tab()
    tab.open_files_tab()
    assert tab.close_files_tab(second)
    again = tab.open_files_tab()
    assert tab._subtab_meta[again][1] == "Transfer 2"
    assert _labels(tab)[2:5] == ["File Transfer", "Transfer 3", "Transfer 2"]


def test_there_is_a_ceiling_on_files_tabs(tab, monkeypatch):
    told = []
    monkeypatch.setattr(dt.QMessageBox, "information",
                        staticmethod(lambda *a, **k: told.append(a[2])))
    for _ in range(tab.MAX_FILES_TABS - 1):
        assert tab.open_files_tab() is not None
    assert tab.open_files_tab() is None
    assert told and f"{tab.MAX_FILES_TABS} Transfer tabs" in told[0]


def test_extra_files_tabs_get_the_files_icon_and_a_close_button(tab):
    page = tab.open_files_tab()
    assert _close_button(tab, page) is not None
    assert _close_button(tab, tab._lazy_pages["files"]) is None  # the first one stays
    files_icon = tab.inner.tabIcon(tab.inner.indexOf(tab._lazy_pages["files"]))
    assert not tab.inner.tabIcon(tab.inner.indexOf(page)).isNull()
    assert not files_icon.isNull()


def test_nothing_opens_before_connecting_or_on_a_terminal_only_tab(qapp):
    unconnected = _tab(qapp)
    try:
        assert unconnected.open_files_tab() is None
    finally:
        _close(qapp, unconnected)
    terminal = _tab(qapp, terminal_only=True)
    try:
        _connect(terminal, _Device())
        assert terminal.open_files_tab() is None
    finally:
        _close(qapp, terminal)


# --------------------------------------------------------------------------- #
# closing
# --------------------------------------------------------------------------- #
def test_the_close_button_closes_the_tab_and_its_workers(tab):
    page = tab.open_files_tab()
    _close_button(tab, page).click()
    assert "Transfer 2" not in _labels(tab)
    assert page._closing  # its workers and transfers were stopped
    assert "files-2" not in tab._extra_files and "files-2" not in tab._subtabs


def test_the_first_files_tab_cannot_be_closed(tab):
    assert tab.close_files_tab(tab._lazy_pages["files"]) is False
    assert "File Transfer" in _labels(tab)


def test_middle_click_closes_only_extra_files_tabs(tab):
    page = tab.open_files_tab()
    assert _middle_click(tab, tab._lazy_pages["files"]) is False
    assert "File Transfer" in _labels(tab)
    assert _middle_click(tab, page) is True
    assert "Transfer 2" not in _labels(tab)


def test_closing_a_tab_that_is_copying_asks_first(tab, monkeypatch):
    page = tab.open_files_tab()
    page.transfers.add([("/sdcard/a.mp4", "C:/a.mp4", "pull")])  # still queued
    answers = [QMessageBox.No, QMessageBox.Yes]
    asked = []

    def question(parent, title, text, *args):
        asked.append(text)
        return answers.pop(0)

    monkeypatch.setattr(dt.QMessageBox, "question", staticmethod(question))
    assert tab.close_files_tab(page) is False  # "No": it stays open
    assert "Transfer 2" in _labels(tab) and not page._closing
    assert "still copying (1 transfer running or queued)" in asked[0]
    assert tab.close_files_tab(page) is True  # "Yes": closed, transfers cancelled
    assert page._closing


def test_closing_the_session_closes_every_files_tab(qapp):
    widget = _tab(qapp)
    _connect(widget, _Device())
    second = widget.open_files_tab()
    third = widget.open_files_tab()
    _close(qapp, widget)
    assert second._closing and third._closing


# --------------------------------------------------------------------------- #
# menus
# --------------------------------------------------------------------------- #
def _menu_labels(tab, widget, monkeypatch):
    shown = []
    monkeypatch.setattr(dt.QMenu, "exec",
                        lambda menu, *a: shown.append([x.text() for x in menu.actions()]))
    bar = tab.inner.tabBar()
    index = tab.inner.indexOf(widget)
    tab._tab_context_menu(bar.tabRect(index).center() if index >= 0 else QPoint(-5, -5))
    return shown[0] if shown else None


def test_files_tabs_have_a_right_click_menu(tab, monkeypatch):
    page = tab.open_files_tab()
    assert _menu_labels(tab, tab._lazy_pages["files"], monkeypatch) == ["New Transfer tab here"]
    assert _menu_labels(tab, page, monkeypatch) == ["New Transfer tab here",
                                                     "Close this Transfer tab"]


def test_other_tabs_get_no_menu(tab, monkeypatch):
    # (the Terminal tab has its own: see test_terminal_session.py)
    assert _menu_labels(tab, tab.combo_view, monkeypatch) is None


def test_more_menu_opens_a_files_tab_from_the_one_on_screen(tab):
    page = tab.open_files_tab("/sdcard/Pictures")
    tab.inner.setCurrentWidget(page)
    tab._new_files_tab_here()
    assert tab._extra_files["files-3"].remote_cwd == "/sdcard/Pictures"


# --------------------------------------------------------------------------- #
# split view: two Files panes side by side
# --------------------------------------------------------------------------- #
def test_two_files_tabs_can_share_a_split_view(tab, qapp):
    page = tab.open_files_tab("/sdcard/DCIM")
    keys = [key for key, _icon, _label in tab._split_choices()]
    assert keys[-1] == "files-2" and "files" in keys
    tab._activate_split(["files", "files-2"], Qt.Horizontal)
    assert tab._split_panes["files-2"].layout().itemAt(1).widget() is page
    from PySide6.QtWidgets import QLabel

    title = tab._split_panes["files-2"].findChild(QLabel, "splitPaneTitle").text()
    assert "Transfer 2" in title
    tab._leave_split()
    # the strip comes back in order, the close button with it
    assert _labels(tab)[2:4] == ["File Transfer", "Transfer 2"]
    assert _close_button(tab, page) is not None


def test_leaving_a_split_keeps_extra_files_tabs_in_their_place(tab):
    tab.open_files_tab()
    tab.open_files_tab()
    before = _labels(tab)
    tab._activate_split(["shell", "logcat"], Qt.Horizontal)
    tab._leave_split()
    assert _labels(tab) == before


def test_opening_a_tab_during_a_split_returns_to_the_tabs(tab):
    tab._activate_split(["shell", "logcat"], Qt.Horizontal)
    page = tab.open_files_tab()
    assert not tab._split_keys
    assert tab._content_stack.currentWidget() is tab.inner
    assert tab.inner.currentWidget() is page


def test_closing_a_files_tab_that_is_in_a_split(tab):
    page = tab.open_files_tab()
    tab._activate_split(["files", "files-2"], Qt.Horizontal)
    assert tab.close_files_tab(page)
    assert not tab._split_keys and "Transfer 2" not in _labels(tab)


def test_show_subtab_focuses_an_extra_files_pane_in_a_split(tab):
    page = tab.open_files_tab()
    tab._activate_split(["files", "files-2"], Qt.Horizontal)
    tab.show_subtab("files-2")  # already on screen: the split stays
    assert tab._split_keys == ("files", "files-2")
    assert page.isVisible()


# --------------------------------------------------------------------------- #
# device-wide actions reach every Files tab
# --------------------------------------------------------------------------- #
def test_files_pages_lists_every_built_files_tab(tab, qapp):
    assert tab._files_pages() == []  # the first one was never shown
    second = tab.open_files_tab()
    assert tab._files_pages() == [second]
    tab.show_subtab("files")
    assert _pump(qapp, lambda: tab._lazy_pages["files"].page is not None)
    assert tab._files_pages() == [tab.files, second]


# --------------------------------------------------------------------------- #
# split view: every page of the device can take a pane
# --------------------------------------------------------------------------- #
def test_apps_and_phone_can_take_a_pane_of_the_four(tab, qapp):
    """Only Terminal, Device Control, Files and Logcat were offered, so the
    four-pane grid had no choice: Apps and Phone never showed in a split."""
    keys = [key for key, _icon, _label in tab._split_choices()]
    assert {"apps", "phone"} <= set(keys)
    tab._activate_split(["controls", "files", "apps", "phone"])
    assert set(tab._split_panes) == {"controls", "files", "apps", "phone"}
    from PySide6.QtWidgets import QLabel

    titles = [p.findChild(QLabel, "splitPaneTitle").text() for p in tab._split_panes.values()]
    assert any("Apps" in t for t in titles) and any("Phone" in t for t in titles)
    tab._leave_split()
    assert "Apps" in _labels(tab) and "Phone" in _labels(tab)


def test_the_device_actions_sit_in_a_pane_header_not_a_row_of_their_own(tab, qapp):
    from PySide6.QtCore import Qt

    tab._activate_split(["shell", "files"], Qt.Horizontal)
    header = tab._split_panes["files"].findChild(QLabel, "splitPaneTitle").parentWidget()
    assert tab._device_actions.parentWidget() is header
    assert tab._split_layout.indexOf(tab._device_actions) < 0
    tab._leave_split()
    assert tab._device_actions.parentWidget() is tab._content_stack  # back beside the tabs
    # and shown: a widget given a new parent is hidden, and they stayed so
    assert not tab._device_actions.isHidden()
    from PySide6.QtWidgets import QToolButton

    assert any(b.toolButtonStyle() != Qt.ToolButtonIconOnly
               for b in tab._device_actions.findChildren(QToolButton) if not b.icon().isNull())


@pytest.mark.parametrize("size", [(1468, 760), (788, 793)])
def test_the_device_actions_never_cover_the_files_device_header(tab, qapp, size):
    """Files has no page toolbar since 1.1.0: Screen, Screenshot and Reboot
    float over its device pane's header.  Only the header's first row makes
    room for them (a right margin on the whole header squeezed it into five
    rows in a half window); where not even the title fits beside them, the
    header starts under them."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QWidget

    tab.resize(*size)
    tab.inner.setCurrentWidget(tab._subtabs["files"])
    for _ in range(3):
        tab._place_device_actions()
        _pump(qapp, lambda: False, 0.05)
    page = tab._subtabs["files"]
    page = getattr(page, "page", None) or page
    stack, actions = tab._content_stack, tab._device_actions
    assert actions.isVisible() and actions.parentWidget() is stack
    covered = actions.geometry()
    head = page.remote_path.parentWidget()
    shown = [w for w in head.findChildren(QWidget) if w.parentWidget() is head and w.isVisible()]
    assert page.remote_path in shown
    rows = set()
    for widget in shown:
        box = QRect(widget.mapTo(stack, QPoint(0, 0)), widget.size())
        assert not box.intersects(covered), (widget.objectName() or widget.accessibleName(), box)
        rows.add(box.center().y())
    assert len(rows) <= 4  # not a column of single icons
    # the rows under the first get the header's whole width
    if size[0] < 1000:
        assert page.remote_path.width() > head.width() - covered.width()


def test_the_room_for_the_actions_is_given_back_in_a_split(tab, qapp):
    """The Files header kept the room made for the floating actions inside a
    split pane, where they sit in the pane's header: its first row stayed
    short (or blank)."""
    from PySide6.QtCore import Qt

    tab.resize(788, 793)
    tab.inner.setCurrentWidget(tab._subtabs["files"])
    for _ in range(3):
        tab._place_device_actions()
        _pump(qapp, lambda: False, 0.05)
    page = tab._subtabs["files"]
    page = getattr(page, "page", None) or page
    header = page.remote_path.parentWidget().layout()
    assert header.first_row_inset() > 0  # floating over it: room made
    tab._activate_split(["shell", "files"], Qt.Horizontal)
    _pump(qapp, lambda: False, 0.1)
    assert header.first_row_inset() == 0  # in a pane: given back
    tab._leave_split()
    tab.inner.setCurrentWidget(tab._subtabs["files"])  # back on Files: room again
    for _ in range(3):
        tab._place_device_actions()
        _pump(qapp, lambda: False, 0.05)
    assert header.first_row_inset() > 0 and not tab._device_actions.isHidden()
