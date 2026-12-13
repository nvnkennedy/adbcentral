"""The session panel: pinned sessions first (one click opens them), the other
saved ones, connected devices, recent sessions; with nothing saved, the prompt
for the first session.  Headless, a profile of its own, no adb."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QShortcut  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import main_window as mw  # noqa: E402
from adbcentral.gui.qtutil import SECOND_LINE  # noqa: E402
from test_pinned_sessions import (  # noqa: E402,F401
    CLUSTER, HU, PASSENGER, PIXEL, _written, sessions_json,
)
from test_new_look import window  # noqa: E402,F401  (its window: made-up tabs, no adb)


@pytest.fixture
def win(sessions_json, window, qapp):  # noqa: F811
    window.opened = []
    window._add_device_tab = (
        lambda session, name, **_k: window.opened.append((name, dict(session))))
    window.store.load()
    window.refresh_sessions()
    return window


def _fill(win, *targets, devices=()):
    for target in targets:
        win.store.save(target)
    win._on_devices(list(devices))
    win.refresh_sessions()


def _shown(rows):
    return [rows.item(i).text() for i in range(rows.count()) if not rows.item(i).isHidden()]


def _seconds(rows):
    return {rows.item(i).text(): rows.item(i).data(SECOND_LINE) for i in range(rows.count())}


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _click(rows, row, *, on_pin=False, kind="click"):
    item = rows.item(row)
    at = rows.pin_rect(item).center() if on_pin else rows.visualItemRect(item).center()
    (QTest.mouseDClick if kind == "double" else QTest.mouseClick)(
        rows.viewport(), Qt.LeftButton, Qt.NoModifier, at)


DEVICES = (Device(serial="192.168.1.40:5555", state="device", model="HU"),
           Device(serial="R58M12345", state="device", model="Pixel_8_Pro"))


def test_the_panel_lists_pinned_then_other_saved_then_connected(win, qapp):
    _fill(win, PASSENGER, dict(HU, pinned=True), dict(PIXEL, pinned=True),
          dict(CLUSTER, pinned=True),
          devices=DEVICES + (Device(serial="NEW1", state="device", model="Tablet"),))
    _settle(qapp)
    assert _shown(win.pinned_list) == ["Head unit, bench 2", "Pixel 8 Pro", "Cluster"]
    assert _shown(win.session_list) == ["Passenger screen"]
    tops = [card.y() for card in (win._pinned_card, win._saved_card, win._live_card)]
    assert tops == sorted(tops) and len(set(tops)) == 3
    assert win._saved_branch.title() == "Other saved"
    # a connected device that a saved row shows is not listed a second time
    assert _shown(win.live_list) == ["Tablet"] and win._device_count.text() == "1"


def test_each_saved_row_says_where_it_is_and_whether_it_is_connected(win):
    _fill(win, PASSENGER, dict(HU, pinned=True), dict(PIXEL, pinned=True),
          dict(CLUSTER, pinned=True),
          {"name": "Lab PC", "type": "remote", "adb_host": "lab-pc", "adb_port": 5037,
           "serial": "X1"},
          devices=DEVICES)
    assert _seconds(win.pinned_list) == {
        "Head unit, bench 2": "192.168.1.40:5555 · connected",
        "Pixel 8 Pro": "R58M12345 · USB · connected",
        "Cluster": "7d2f91c0 · USB · not connected"}
    # this PC's adb knows nothing of a device on another PC: no word about it
    assert _seconds(win.session_list) == {
        "Passenger screen": "192.168.1.41:5555 · not connected",
        "Lab PC": "lab-pc:5037 → X1"}
    win._on_devices([Device(serial="R58M12345", state="unauthorized", model="Pixel_8_Pro")])
    assert _seconds(win.pinned_list)["Pixel 8 Pro"] == "R58M12345 · USB · unauthorized"
    assert _seconds(win.pinned_list)["Head unit, bench 2"].endswith("not connected")


def test_a_device_on_another_pc_is_connected_while_its_tab_is(win):
    from PySide6.QtWidgets import QWidget

    lab = {"name": "Lab PC", "type": "remote", "adb_host": "lab-pc", "adb_port": 5037,
           "serial": "X1"}
    _fill(win, lab)
    tab = QWidget()
    tab.session = dict(lab)
    win.tabs.addTab(tab, "Lab PC")
    win._device_tabs = lambda: [tab]
    win._on_tab_state(tab, "ok")
    assert _seconds(win.session_list) == {"Lab PC": "lab-pc:5037 → X1 · connected"}
    win._on_tab_state(tab, "error")
    assert _seconds(win.session_list) == {"Lab PC": "lab-pc:5037 → X1"}


def test_the_panel_is_wider_in_a_wide_window_only(win):
    """A host's small area keeps the narrow panel (its minimum counts it)."""
    panel = win._sidebar_dock.widget()
    for width, want in ((1366, mw._SESSIONS_WIDTH + mw._SESSIONS_ROOMY_EXTRA),
                        (930, mw._SESSIONS_WIDTH)):
        win._fit_sessions_width(width)
        assert panel.minimumWidth() == panel.maximumWidth() == want
        assert win._sessions_popup.minimumWidth() == want


def test_while_the_devices_are_unknown_no_row_claims_a_state(win):
    _fill(win, dict(HU, pinned=True), devices=DEVICES)
    win._set_live_message("Starting…")
    assert _seconds(win.pinned_list) == {"Head unit, bench 2": "192.168.1.40:5555"}


def test_a_device_in_a_closed_folder_stays_under_connected(win):
    _fill(win, dict(PIXEL, folder="Phones"), devices=DEVICES[1:])
    assert win._live_card.isHidden()
    win._session_clicked(win.session_list.item(0))  # the folder closes
    assert not win._live_card.isHidden() and len(_shown(win.live_list)) == 1


def test_one_click_opens_a_pinned_session_and_a_double_click_opens_it_once(win, qapp):
    _fill(win, dict(HU, pinned=True), PASSENGER)
    _settle(qapp)
    _click(win.pinned_list, 0)
    assert [name for name, _s in win.opened] == ["Head unit, bench 2"]
    assert win.opened[0][1]["host"] == "192.168.1.40"
    _click(win.pinned_list, 0, kind="double")  # (the second press of a double-click)
    assert len(win.opened) == 1
    # the others are chosen with a click and open with a double-click
    _click(win.session_list, 0)
    assert len(win.opened) == 1 and win._selected_name() == "Passenger screen"
    _click(win.session_list, 0, kind="double")
    assert [name for name, _s in win.opened][1:] == ["Passenger screen"]


@pytest.fixture
def tabs(sessions_json, window, qapp):  # noqa: F811
    """The window with its made-up device tabs: a pinned session and another
    saved one, both open, the other's tab in front."""
    window.store.load()
    _fill(window, dict(HU, pinned=True), PASSENGER)
    for target in (HU, PASSENGER):
        window._open_session(window.store.get(target["name"]), target["name"])
    _settle(qapp)
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == [
        "Head unit, bench 2", "Passenger screen"] and window.tabs.currentIndex() == 1
    return window


def _as_set(monkeypatch, action):
    """Settings: what opening an open device again does."""
    real = mw.settings_mod.get
    monkeypatch.setattr(mw.settings_mod, "get", lambda key, default=None: action
                        if key == "duplicate_device_action" else real(key, default))


@pytest.mark.parametrize("action", ["full", "terminal", "focus"])
@pytest.mark.parametrize("how", ["click", "enter", "ctrl+return", "quick connect"])
def test_a_pinned_session_that_is_open_comes_to_the_front(tabs, qapp, monkeypatch, how, action):
    _as_set(monkeypatch, action)
    tabs._toggle_devices(True)
    _settle(qapp)
    if how == "click":
        _click(tabs.pinned_list, 0)
    elif how == "enter":
        tabs.pinned_list.setCurrentRow(0)
        QTest.keyClick(tabs.pinned_list, Qt.Key_Return)
    elif how == "ctrl+return":
        tabs.pinned_list.setCurrentRow(0)
        next(s for s in tabs.findChildren(QShortcut)
             if s.key().toString() == "Ctrl+Return").activated.emit()
    else:
        tabs.quick.setText("bench 2")
        tabs._quick_enter()
    assert tabs.tabs.count() == 2 and tabs.tabs.currentIndex() == 0
    assert tabs._sessions_popup.isHidden()  # the floating tree closes on a pick


def test_another_session_that_is_not_pinned_follows_the_setting(tabs, monkeypatch):
    _as_set(monkeypatch, "full")
    tabs.session_list.setCurrentRow(0)
    tabs.open_selected()
    assert tabs.tabs.count() == 3 and tabs.tabs.widget(2)._screenless


@pytest.mark.parametrize("action,terminal", [("full", False), ("focus", False), ("terminal", True)])
def test_the_context_menu_opens_another_session_of_an_open_pinned_one(tabs, monkeypatch, action,
                                                                     terminal):
    _as_set(monkeypatch, action)
    menus = []
    monkeypatch.setattr(mw, "exec_menu", lambda menu, _at: menus.append(menu))

    def entries():
        rows = tabs.pinned_list
        rows.customContextMenuRequested.emit(rows.visualItemRect(rows.item(0)).center())
        return {a.text(): a for a in menus[-1].actions() if a.text()}

    entries()["Open another session"].trigger()
    assert tabs.tabs.count() == 3
    other = tabs.tabs.widget(2)
    assert (other._terminal_only, other._screenless) == (terminal, not terminal)
    for _ in range(3):
        tabs._close_tab(0)
    assert tabs.tabs.count() == 0 and "Open another session" not in entries()  # nothing is open


def test_enter_opens_the_chosen_session(win, qapp):
    _fill(win, dict(HU, pinned=True))
    win.pinned_list.setCurrentRow(0)
    QTest.keyClick(win.pinned_list, Qt.Key_Return)
    assert [name for name, _s in win.opened] == ["Head unit, bench 2"]


def test_a_rows_pin_pins_and_unpins_without_opening_it(win, qapp, sessions_json):
    _fill(win, HU, PASSENGER)
    _settle(qapp)
    assert win._pinned_card.isHidden() and win._saved_branch.title() == "Saved"
    _click(win.session_list, 0, on_pin=True)
    _settle(qapp)
    assert win.opened == [] and _shown(win.pinned_list) == ["Head unit, bench 2"]
    assert _written(sessions_json)[0]["pinned"] is True
    _click(win.pinned_list, 0, on_pin=True)
    _settle(qapp)
    assert win.opened == [] and _shown(win.session_list) == ["Head unit, bench 2",
                                                             "Passenger screen"]
    assert _written(sessions_json) == [HU, PASSENGER]


def test_a_connected_devices_pin_saves_and_pins_it(win, qapp):
    win._on_devices(list(DEVICES[1:]))
    _settle(qapp)
    _click(win.live_list, 0, on_pin=True)
    assert _shown(win.pinned_list) == ["Pixel_8_Pro"]
    assert win.store.sessions == [dict(PIXEL, name="Pixel_8_Pro", pinned=True)]
    assert win._live_card.isHidden() and win.opened == []


def test_the_context_menu_pins_and_the_other_commands_reach_pinned_rows(win, monkeypatch, qapp):
    _fill(win, HU, dict(PIXEL, pinned=True))
    _settle(qapp)
    menus = []
    monkeypatch.setattr(mw, "exec_menu", lambda menu, _at: menus.append(menu))

    def menu_of(rows):
        rows.customContextMenuRequested.emit(rows.visualItemRect(rows.item(0)).center())
        return {a.text(): a for a in menus[-1].actions() if a.text()}

    menu_of(win.session_list)["Pin"].trigger()
    assert _shown(win.pinned_list) == ["Head unit, bench 2", "Pixel 8 Pro"]
    actions = menu_of(win.pinned_list)
    assert win._selected_name() == "Head unit, bench 2"
    assert {"Open / Connect", "Edit…", "Duplicate…", "Move to folder", "Delete"} <= set(actions)

    def another(dialog):
        dialog.host.setText("192.168.1.77")
        return mw.QDialog.Accepted

    monkeypatch.setattr(mw.SessionDialog, "exec", another)
    actions["Duplicate…"].trigger()
    assert "pinned" not in win.store.get("Head unit, bench 2 (copy)")  # (its copy is not pinned)
    menu_of(win.pinned_list)["Unpin"].trigger()
    assert _shown(win.pinned_list) == ["Pixel 8 Pro"]


def test_only_one_row_is_chosen_in_both_lists(win):
    _fill(win, HU, dict(PIXEL, pinned=True))
    win.session_list.setCurrentRow(0)
    win.pinned_list.setCurrentRow(0)
    assert win._selected_name() == "Pixel 8 Pro" and win.session_list.currentItem() is None
    win.session_list.setCurrentRow(0)
    assert win._selected_name() == "Head unit, bench 2"


def test_quick_connect_finds_pinned_sessions_by_name_address_and_serial(win):
    _fill(win, dict(HU, pinned=True), dict(PIXEL, pinned=True), PASSENGER)
    win.quick.setText("r58m")
    assert _shown(win.pinned_list) == ["Pixel 8 Pro"] and _shown(win.session_list) == []
    win.quick.setText("192.168")
    win._quick_enter()
    assert [name for name, _s in win.opened] == ["Head unit, bench 2"]


def test_a_pin_that_cannot_be_written_says_so(win, monkeypatch):
    _fill(win, HU)
    said = []
    monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a: said.append(a[-1]))
    monkeypatch.setattr(win.store, "set_pinned",
                        lambda *_a: (_ for _ in ()).throw(OSError("read-only")))
    win._set_session_pinned("Head unit, bench 2", True)
    assert said and "read-only" in said[0] and _shown(win.pinned_list) == []


def test_a_device_saved_when_it_connects_is_listed(win):
    from types import SimpleNamespace

    tab = SimpleNamespace(session=dict(PIXEL), handler=SimpleNamespace(serial="R58M12345"),
                          title_label=SimpleNamespace(text=lambda: "Google Pixel 8 Pro"),
                          _session_closed=False)
    win._auto_save_target(tab)
    assert _shown(win.session_list) == ["Google Pixel 8 Pro"]
    assert win.session_list.item(0).data(Qt.UserRole) == "Google Pixel 8 Pro"


# ---- nothing saved ----------------------------------------------------------------
def test_with_nothing_saved_the_panel_asks_for_the_first_session(win, monkeypatch, qapp):
    _settle(qapp)
    assert win._saved_empty.isVisible()
    assert win._pinned_card.isHidden() and win._saved_card.isHidden()
    asked = []

    class Dialog:
        def __init__(self, _parent, existing=None):
            asked.append(existing)

        def exec(self):
            return mw.QDialog.Accepted

        def result_session(self):
            return dict(PIXEL)

    monkeypatch.setattr(mw, "SessionDialog", Dialog)
    win._first_session_btn.click()
    assert asked == [None]
    # "open it here with one click": the first one is pinned
    assert win.store.sessions == [dict(PIXEL, pinned=True)]
    assert _shown(win.pinned_list) == ["Pixel 8 Pro"] and win._saved_empty.isHidden()


def test_a_screen_reader_hears_the_whole_row(win):
    _fill(win, dict(HU, pinned=True), devices=DEVICES)
    said = win.pinned_list.item(0).data(Qt.AccessibleTextRole)
    assert said == "Head unit, bench 2, 192.168.1.40:5555 · connected, pinned"


@pytest.mark.parametrize("layout", ["standard", "compact"])
def test_long_names_and_addresses_wrap_inside_the_row(win, qapp, layout):
    win.set_layout_mode(layout, persist=False)
    _fill(win, dict(HU, name="Instrument cluster and passenger screen", pinned=True),
          dict(PIXEL, name="HU", pinned=True))
    _settle(qapp)
    rows = win.pinned_list
    tall, short = (rows.visualItemRect(rows.item(i)).height() for i in (0, 1))
    assert tall > short  # (a second line for what does not fit the first)
    assert rows.visualItemRect(rows.item(1)).bottom() <= rows.viewport().height()  # all shown
    assert rows.verticalScrollBar().maximum() == 0


def test_the_hover_hint_of_a_pin(win, qapp):
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QToolTip

    _fill(win, dict(HU, pinned=True))
    _settle(qapp)
    rows = win.pinned_list
    at = rows.pin_rect(rows.item(0)).center()
    qapp.sendEvent(rows.viewport(), QHelpEvent(QEvent.ToolTip, at,
                                               rows.viewport().mapToGlobal(QPoint(at))))
    assert QToolTip.text() == "Unpin"
    QToolTip.hideText()


def test_ctrl_t_opens_connect_a_device(win, monkeypatch):
    """The start page names Ctrl+T New session and Ctrl+N Save a target; both
    opened the Save a target dialog."""
    from adbcentral.gui import connect_dialog

    shown = []

    class Dialog:
        def __init__(self, *_a, **_k):
            shown.append("connect")

        def exec(self):
            return mw.QDialog.Rejected

        def deleteLater(self):
            pass

    monkeypatch.setattr(connect_dialog, "ConnectDialog", Dialog)
    key = next(s for s in win.findChildren(QShortcut) if s.key().toString() == "Ctrl+T")
    key.activated.emit()
    assert shown == ["connect"]
