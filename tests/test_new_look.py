"""7.x's layout in the window: the menu bar and the toolbar on rows of their own,
the session tree (folders, Recent) that folds to the rail while a device tab
is open, device tabs with their kind and state, the F11 work area, and the
6.x part names a host program uses (``ribbon``, ``sidebar``) beside the new
ones (``toolbar``, ``tree``).  Headless; no adb, device or network."""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QThread, Qt, Signal  # noqa: E402

import adbcentral.gui.main_window as mw  # noqa: E402
from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import embedding, icons, theme  # noqa: E402
from adbcentral.gui.qtutil import BRANCH_OPEN, INDENT  # noqa: E402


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


def _stand_in_tab_class():
    from PySide6.QtWidgets import QWidget

    class Tab(QWidget):
        log = Signal(str)
        trace = Signal(str)
        title_changed = Signal(str)
        screen_active = Signal(bool)
        connected = Signal()
        terminal_session_requested = Signal()
        kind_changed = Signal(str)
        state_changed = Signal(str)

        def __init__(self, session, parent=None, *, terminal_only=False, screenless=False):
            super().__init__(parent)
            self.session = session
            self._terminal_only = terminal_only
            self._screenless = screenless
            self.handler = None

        def start_connect(self):
            pass

        def close_session(self):
            pass

        def set_workspace_active(self, _active):
            pass

    return Tab


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name in ("_DeviceTracker", "_DevicesPoll", "_AdbInitThread"):
        monkeypatch.setattr(mw, name, _Quiet)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools", "_download_adb_first", "_begin_adb_startup"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    monkeypatch.setattr(mw, "DeviceTab", _stand_in_tab_class())
    monkeypatch.setattr(mw, "user_path", lambda name: str(tmp_path / name))
    monkeypatch.setattr(mw.settings_mod, "update", lambda changes: None)
    pinned = {"tree_pinned": False}
    real_get = mw.settings_mod.get
    monkeypatch.setattr(mw.settings_mod, "get",
                        lambda key, default=None: pinned[key] if key in pinned
                        else real_get(key, default))
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: None)
    win = mw.MainWindow()
    win._pinned = pinned
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    win.deleteLater()


# ---- the parts a host program shows and hides ---------------------------------------
def test_the_new_part_names_are_aliases_of_the_old_ones(window):
    assert embedding.PART_ALIASES == {"toolbar": "ribbon", "tree": "sidebar"}
    assert set(embedding.HIDE_PARTS) >= {"menubar", "ribbon", "sidebar", "statusbar", "log",
                                         "toolbar", "tree"}
    parts = window.set_ui_parts(toolbar=False)
    assert window._ribbon.isHidden() and parts["ribbon"] is False and parts["toolbar"] is False
    parts = window.set_ui_parts(ribbon=True, tree=False)
    assert not window._ribbon.isHidden() and parts["toolbar"] is True
    assert window._sidebar_dock.isHidden() and parts["sidebar"] is False and parts["tree"] is False
    parts = window.set_ui_parts(sidebar=True)
    assert parts["tree"] is True and not window._sidebar_dock.isHidden()
    with pytest.raises(ValueError):
        window.set_ui_parts(taskbar=False)


def test_the_menu_bar_and_the_tab_row_hold_everything(window):
    """1.0.0: the menu bar on its row, then one tab row: Sessions, the device
    tabs, New ▾, Quick connect and the work area.  No toolbar row; its part
    name (ribbon / toolbar) now names the tab row's commands."""
    assert window.menuWidget() is window.menuBar()
    from PySide6.QtWidgets import QToolBar

    assert window.findChildren(QToolBar) == []  # no toolbar row
    tabs = window.tabs
    assert tabs.cornerWidget(Qt.TopLeftCorner) is window._sessions_btn
    assert tabs.cornerWidget(Qt.TopRightCorner) is window._ribbon
    # the row keeps its height with no tab open (the start page has the commands too)
    assert tabs.count() == 0 and tabs.tabBar().sizeHint().height() >= 20
    # a host that hides only the menu bar keeps the commands, and the other way round
    window.set_ui_parts(menubar=False)
    assert window.menuBar().isHidden() and not window._ribbon.isHidden()
    window.set_ui_parts(menubar=True, ribbon=False)
    assert not window.menuBar().isHidden() and window._ribbon.isHidden()
    window.set_ui_parts(ribbon=True)


def test_new_has_what_connect_and_new_target_had(window):
    """One New ▾ button instead of 7.x's Connect ▾ and New target."""
    from PySide6.QtWidgets import QToolButton

    assert window._dev_btn.text() == "New ▾"
    assert window._dev_btn.popupMode() == QToolButton.InstantPopup
    assert [a.text() for a in window._dev_btn.menu().actions() if a.text()] == [
        "Connect to a device…\tCtrl+T", "Save a target (without connecting)…\tCtrl+N", "Screens",
        "Discover Wi-Fi devices (Android 11+)…", "Pair device (Android 11+)…",
        "Restart ADB server"]
    assert window.quick.placeholderText() == "Quick connect…"
    # the toolbar's menus live on: the ADB chip opens the server's
    assert "Share THIS PC's devices…" in [a.text() for a in window._server_menu.actions()]
    assert "Check for updates…" in [a.text() for a in window._tools_menu.actions()]


def test_the_device_menu_arranges_the_open_device(window, qapp):
    menu = window._split_menu_bar
    menu.aboutToShow.emit()
    assert [a.isEnabled() for a in menu.actions()] == [False]  # no device open
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    tab = window.tabs.currentWidget()
    calls = []
    tab._configure_split = lambda count, orientation=None: calls.append((count, orientation))
    tab._leave_split = lambda *_: calls.append("back")
    tab._even_split_sizes = lambda: calls.append("even")
    tab._split_keys = ("shell", "controls")
    menu.aboutToShow.emit()
    actions = [a for a in menu.actions() if a.text()]
    for action in actions:
        action.trigger()
    assert calls == [(2, Qt.Horizontal), (2, Qt.Vertical), (4, None), "even", "back"]


def test_view_layout_switches_standard_and_compact(window, qapp):
    assert window.layout_mode() == "standard"
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    seen = []
    tab = window.tabs.currentWidget()
    tab.set_compact = seen.append
    window._layout_actions["compact"].trigger()
    assert window.layout_mode() == "compact" and seen == [True]
    assert window.property("compact") == "true"
    window.set_layout_mode("standard", persist=False)
    assert seen == [True, False] and window.property("compact") == "false"
    with pytest.raises(ValueError):
        window.set_layout_mode("tiny")


# ---- the session tree ------------------------------------------------------------------
def test_the_tree_stands_beside_the_start_page_and_folds_for_a_device(window, qapp):
    assert not window._sidebar_dock.isHidden()  # the start page: docked
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    qapp.processEvents()
    assert window._sidebar_dock.isHidden() and window._sessions_popup.isHidden()
    assert not window._sessions_btn.isHidden()  # Sessions brings it back
    window._close_tab(window.tabs.indexOf(window.tabs.widget(0)))
    qapp.processEvents()
    assert not window._sidebar_dock.isHidden()


def test_sessions_floats_over_a_device_and_closes_on_esc(window, qapp):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent

    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    qapp.processEvents()
    window._sessions_btn.click()
    qapp.processEvents()
    popup = window._sessions_popup
    assert not popup.isHidden() and window._sidebar_dock.isHidden()
    assert window._sessions_btn.isChecked() and window.ui_parts()["sidebar"] is True
    assert window._sessions_view.parentWidget() is popup
    assert popup.width() == mw._SESSIONS_WIDTH
    qapp.sendEvent(window.live_list, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert popup.isHidden() and not window._sessions_btn.isChecked()


def test_a_pinned_tree_stays_beside_the_pages(window, qapp):
    window._pinned["tree_pinned"] = True
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    qapp.processEvents()
    assert not window._sidebar_dock.isHidden() and window._sessions_popup.isHidden()
    window._toggle_devices(False)
    window._toggle_devices(True)  # pinned: docked, not floating
    assert not window._sidebar_dock.isHidden()


def test_the_tree_header_is_level_with_the_tabs(window, qapp):
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    window._toggle_devices(True)
    for _ in range(5):
        qapp.processEvents()
    window._sync_session_header()
    assert window._session_header.height() == max(window.tabs.tabBar().height(), 24)


def test_sessions_tells_how_many_devices_are_connected(window, qapp):
    window._on_devices([Device(serial="R58M123", state="device", model="Pixel"),
                        Device(serial="HU77", state="unauthorized", model="HU")])
    assert "2 devices connected" in window._sessions_btn.toolTip()


def test_a_narrow_area_keeps_the_minimum_the_page_list_shows_icons(qapp, monkeypatch):
    """1.0.0's page list does not raise the minimum a host must give (676 px
    with a phone's tab in 7.1.1): with too little room it narrows to its icons,
    and the pages beside it ask for no more than their minimum."""
    from adbcentral.gui import page_bar

    monkeypatch.setattr(page_bar.PageBar, "_names_fit", lambda self: True)  # (the room, not the names' widths)
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon, QResizeEvent
    from PySide6.QtWidgets import QWidget

    from adbcentral.gui import device_tab, page_bar

    bar = page_bar.PageBar()
    bar.set_pages([("shell", QIcon(), "Terminal", "green"),
                   ("controls", QIcon(), "Remote Control", "blue")], "shell")
    assert bar.minimumSizeHint().width() == page_bar.COMPACT_WIDTH
    assert bar.sizeHint().width() == page_bar.STANDARD_WIDTH and not bar.icons_only()

    def give(width):
        old = bar.size()
        bar.resize(width, 400)
        bar.resizeEvent(QResizeEvent(QSize(width, 400), old))

    give(48)
    first = bar.button_for("shell")
    assert bar.icons_only() and first.toolButtonStyle() == Qt.ToolButtonIconOnly
    give(page_bar.STANDARD_WIDTH)
    assert not bar.icons_only() and first.toolButtonStyle() == Qt.ToolButtonTextBesideIcon
    bar.set_compact(True)
    assert bar.icons_only() and bar.width() == page_bar.COMPACT_WIDTH
    bar.deleteLater()

    content = device_tab._DeviceContent()
    page = QWidget()
    page.setMinimumSize(632, 300)
    content.addWidget(page)
    assert content.sizeHint() == content.minimumSizeHint() == QSize(632, 300)
    content.deleteLater()


def test_saved_targets_in_folders(window, qapp):
    store = window.store
    store.save({"name": "Bench HU", "type": "network", "host": "192.168.1.50", "port": 5555})
    store.save({"name": "Phone", "type": "usb", "serial": "AAAA"})
    store.set_folder("Bench HU", "Bench")
    assert store.get("Bench HU")["folder"] == "Bench" and "folder" not in store.get("Phone")
    window.refresh_sessions()
    rows = [(window.session_list.item(i).text(), window.session_list.item(i).data(mw.FOLDER_NAME))
            for i in range(window.session_list.count())]
    assert rows == [("Bench", "Bench"), ("Bench HU", None), ("Phone", None)]
    head = window.session_list.item(0)
    assert head.data(BRANCH_OPEN) is True and head.data(INDENT) == mw._TREE_INDENT
    assert window.session_list.item(1).data(INDENT) == mw._TREE_INDENT  # (a card)
    # a click closes the folder, another opens it
    window._session_clicked(head)
    assert window.session_list.item(1).isHidden() and head.data(BRANCH_OPEN) is False
    window._session_clicked(head)
    assert not window.session_list.item(1).isHidden()
    # the filter finds a target inside a closed folder, and shows its folder
    window._session_clicked(head)
    window._filter_sessions("192.168")
    assert not head.isHidden() and not window.session_list.item(1).isHidden()
    assert window.session_list.item(2).isHidden()
    # Enter opens the first target, never a folder
    opened = []
    window._open_session = lambda s, name: opened.append(name)
    window.quick.setText("192.168")
    window._quick_enter()
    assert opened == ["Bench HU"]
    # renaming and removing a folder keep its targets
    store.rename_folder("Bench", "Lab")
    assert store.get("Bench HU")["folder"] == "Lab"
    store.rename_folder("Lab", "")
    assert "folder" not in store.get("Bench HU") and len(store.sessions) == 2


def test_a_folder_survives_normalising_export_and_import(tmp_path):
    from adbcentral.gui.sessions import normalize_session

    assert normalize_session({"name": "A", "serial": "1", "folder": " Bench "})["folder"] == "Bench"
    assert "folder" not in normalize_session({"name": "A", "serial": "1", "folder": ""})
    with pytest.raises(ValueError):
        normalize_session({"name": "A", "serial": "1", "folder": 5})


def test_recent_sessions(window, qapp, tmp_path):
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel",
                           terminal_only=True)
    window._add_device_tab({"name": "Bench", "type": "network", "host": "10.0.0.2",
                            "port": 5555}, "Bench")
    saved = json.loads((tmp_path / "recent-sessions.json").read_text(encoding="utf-8"))
    assert [(e["name"], e["terminal"]) for e in saved] == [
        ("Bench", False), ("Pixel", True), ("Pixel", False)]
    assert window.recent_list.count() == 3 and not window._recent_card.isHidden()
    assert window.recent_list.item(1).text() == "Pixel · Terminal"
    # opening it again puts it first, once
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    names = [window.recent_list.item(i).text() for i in range(window.recent_list.count())]
    assert names == ["Pixel", "Bench", "Pixel · Terminal"]
    opened = []
    window._open_session = lambda s, name: opened.append((s["serial"], name))
    window._open_recent(window.recent_list.item(0))
    assert opened == [("S1", "Pixel")]


# ---- device tabs ------------------------------------------------------------------------
def test_a_device_tab_shows_its_kind_and_state(window, qapp, tmp_path):
    window._add_device_tab({"name": "HU", "type": "usb", "serial": "HU77"}, "HU")
    tab = window.tabs.widget(0)
    assert tab._tab_kind == "phone" and tab._tab_state == "warn"
    assert window.tabs.tab_tone(tab) == "green"
    tab.kind_changed.emit("car")
    tab.state_changed.emit("ok")
    assert tab._tab_kind == "car" and tab._tab_state == "ok"
    assert window.tabs.tab_tone(tab) == "pink"
    # remembered: the next tab of this device is a car at once
    kinds = json.loads((tmp_path / "device-kinds.json").read_text(encoding="utf-8"))
    assert kinds == {"HU77": "car"}
    window._add_device_tab({"name": "HU", "type": "usb", "serial": "HU77"}, "HU (2)")
    assert window.tabs.widget(1)._tab_kind == "car"


def test_the_device_icon_draws_its_state_dot_in_the_themes_colour(qapp):
    try:
        for name in ("dark", "light"):
            theme.apply_to_app(qapp, name)
            image = icons.device_icon("car", "ok").pixmap(16, 16).toImage()
            assert image.pixelColor(13, 13).name() == theme.palette(name)["ok_text"]
            image = icons.device_icon("car", "warn").pixmap(16, 16).toImage()
            assert image.pixelColor(13, 13).name() == theme.palette(name)["warn_text"]
    finally:
        theme.apply_to_app(qapp, "dark")
    assert icons.device_kind("automotive") == "car"
    assert icons.device_kind("tablet") == "tablet"
    assert icons.device_kind("tv,nosdcard") == "tv"
    assert icons.device_kind("nosdcard", "emulator-5554") == "emulator"
    assert icons.device_kind("default", "R58M123") == "phone"


def test_icons_are_two_tone():
    assert 'fill-opacity="0.3"' in icons.svg("smartphone", "#ffffff")
    assert 'fill-opacity="0.3"' in icons.svg("terminal", "#ffffff")
    # a shape with its own fill keeps it
    assert icons.svg("record", "#ffffff").count('fill="#ffffff"') >= 1


# ---- the F11 work area ---------------------------------------------------------------------
def test_the_work_area_hides_everything_but_the_tabs_and_brings_it_back(window, qapp):
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    before = window.ui_parts()
    window.toggle_work_area()
    assert window.menuBar().isHidden() and window.statusBar().isHidden()
    assert window._dev_btn.isHidden() and window.quick.isHidden() and window._sessions_btn.isHidden()
    assert not window._work_button.isHidden()  # ⛶ brings it all back
    assert window._sidebar_dock.isHidden() and window._sessions_popup.isHidden()
    assert window._work_button.isChecked()
    window.toggle_work_area()
    assert window.ui_parts() == before and not window._work_button.isChecked()
    assert not window._sessions_btn.isHidden() and not window._dev_btn.isHidden()


def test_a_host_asking_for_parts_leaves_the_work_area(window, qapp):
    window.toggle_work_area(True)
    parts = window.set_ui_parts(statusbar=False)
    assert window._work_area_saved is None and parts["statusbar"] is False
    assert not window.menuBar().isHidden() and not window._ribbon.isHidden()


def test_split_view_gives_device_control_the_width_it_needs(qapp):
    """7.1.0: in a split, Device Control's pane gets the width its screen and
    controls need when the pane beside it keeps 300 px; else it stays even."""
    import types

    from PySide6.QtWidgets import QWidget
    from adbcentral.gui.device_tab import DeviceTab

    tab = DeviceTab({"name": "mock", "serial": "123"})
    try:
        tab.resize(1300, 800)
        tab.show()
        qapp.processEvents()
        pages = {key: QWidget() for key in ("shell", "logcat", "files", "controls")}
        tab.handler = object()
        tab._subtabs = dict(pages)
        for key, label in (("shell", "Terminal"), ("logcat", "Logcat"), ("files", "File Transfer"),
                           ("controls", "Remote Control")):
            tab._add_subtab(pages[key], "", label)
        tab._control_view = types.SimpleNamespace(needed_width=lambda: 760)
        tab._activate_split(["shell", "controls"], Qt.Horizontal)
        tab._even_split_sizes()
        qapp.processEvents()
        pane = tab._split_panes["controls"]
        sizes = tab._split_root.sizes()
        assert sizes[1] == 760 + 2 * pane.frameWidth() and sizes[0] >= tab.SPLIT_OTHER_MIN
        # four panes: the row holding Device Control gives it the width too
        tab._activate_split(["shell", "controls", "files", "logcat"])
        tab._even_split_sizes()
        qapp.processEvents()
        top = tab._split_root.widget(0)
        assert top.sizes()[1] == 760 + 2 * pane.frameWidth()
        bottom = tab._split_root.widget(1).sizes()
        assert abs(bottom[0] - bottom[1]) <= 8  # the other row stays even
        # too narrow a window: the panes stay even (the controls fold instead)
        tab._control_view = types.SimpleNamespace(needed_width=lambda: 1200)
        tab._activate_split(["shell", "controls"], Qt.Horizontal)
        tab._even_split_sizes()
        qapp.processEvents()
        even = tab._split_root.sizes()
        assert abs(even[0] - even[1]) <= 8
    finally:
        tab.close_session()
        tab.close()


def test_the_start_page_follows_every_resize_before_anything_paints(window, qapp):
    """The start page is placed over the tab widget by hand.  It followed a
    resize on the next turn of the event loop, so the first frame at the new
    size showed it at the old one (the card off to one side, for as long as
    the loop stayed busy).  It follows in the resize itself now: no event is
    processed between the resize and the check."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    welcome, tabs = window.welcome, window.tabs
    card = welcome.findChild(QWidget, "welcomeCard")
    for size in ((1240, 800), (1536, 793), (1366, 700), (1920, 1017)):
        window.resize(*size)
        window.layout().activate()  # the resize itself, no event loop turn
        assert welcome.width() == tabs.width(), size
        assert welcome.geometry().top() == tabs.tabBar().geometry().bottom() + 1
        middle = card.mapTo(welcome, QPoint(card.width() // 2, 0)).x()
        # (a scroll bar the old size needed goes on the next turn: half its width)
        slack = welcome.verticalScrollBar().sizeHint().width() // 2 + 1
        assert abs(middle - welcome.viewport().width() // 2) <= slack, size
        qapp.processEvents()
        middle = card.mapTo(welcome, QPoint(card.width() // 2, 0)).x()
        assert abs(middle - welcome.viewport().width() // 2) <= 1, size
    window._toggle_devices(False)  # the tree goes: the page area gets wider
    window.layout().activate()
    assert welcome.width() == tabs.width() and not window._sidebar_dock.isVisible()


def test_another_session_takes_the_lowest_free_number(window, qapp):
    """1 + the sessions open: closing "(2)" of three and opening again gave a
    second "(3)"."""
    session = {"name": "Pixel", "type": "usb", "serial": "S1"}
    window._add_device_tab(dict(session), "Pixel")
    for _ in range(2):
        window._add_device_tab(dict(session), "Pixel", screenless=True)
    qapp.processEvents()
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert titles == ["Pixel", "Pixel (2)", "Pixel (3)"]
    window._close_tab(1)
    qapp.processEvents()
    window._add_device_tab(dict(session), "Pixel", screenless=True)
    qapp.processEvents()
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert sorted(titles) == ["Pixel", "Pixel (2)", "Pixel (3)"]
