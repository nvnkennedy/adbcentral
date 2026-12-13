"""The session panel after its review: which tab a session is, what a menu acts
on, the second press of a double-click, scrolling, focus, wireless devices.
Headless, a profile of its own, no adb."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QObject, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QContextMenuEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import icons, main_window as mw  # noqa: E402
from test_new_look import window  # noqa: E402,F401
from test_pinned_sessions import HU, PASSENGER, PIXEL, sessions_json  # noqa: E402,F401
from test_session_panel import _click, _fill, _seconds, _settle, _shown, win  # noqa: E402,F401

ONLY = {"name": "Phone", "type": "usb", "serial": "", "pinned": True}
X1 = Device(serial="X1", state="device", model="P")
MDNS = "adb-R58M12345-abcdef._adb-tls-connect._tcp"


def _many(count, **more):
    return [dict(HU, name=f"HU {i}", host=f"10.0.{i // 200}.{i % 200 + 1}", **more)
            for i in range(count)]


# ---- 1: the tab of "the only device" ---------------------------------------------
@pytest.mark.parametrize("devices,words", [
    ([X1, Device(serial="Y", state="device", model="Q")], "USB · connected"),
    ([Device(serial="X1", state="offline", model="P")], "USB · offline"),
    ([], "USB · not connected"),
], ids=["a second device", "rebooting", "unplugged"])
def test_the_only_devices_session_keeps_its_tab(sessions_json, window, qapp,  # noqa: F811
                                                devices, words):
    window.store.load()
    _fill(window, ONLY, devices=[X1])
    window.pinned_list.setCurrentRow(0)
    window.open_selected()
    window.tabs.widget(0).handler = SimpleNamespace(serial="X1")
    window._on_devices(devices)
    window._on_devices(devices)  # (an empty list counts the second time)
    assert _seconds(window.pinned_list) == {"Phone": words}
    window.open_selected()
    assert window.tabs.count() == 1


def test_the_only_device_over_wifi_keeps_its_tab(sessions_json, window, qapp):  # noqa: F811
    window.store.load()
    _fill(window, ONLY, devices=[Device(serial="10.0.0.9:5555", state="device", model="P")])
    window.pinned_list.setCurrentRow(0)
    for _ in range(3):
        window.open_selected()
        window.tabs.widget(0).handler = SimpleNamespace(serial="10.0.0.9:5555")
        assert window.tabs.count() == 1
    window._refresh_session_states()
    assert _seconds(window.pinned_list)["Phone"].endswith("connected")
    assert "not" not in _seconds(window.pinned_list)["Phone"]


# ---- 2: a menu acts on the session it was opened for --------------------------------
def _menu(win, rows, row, monkeypatch):  # noqa: F811
    menus = []
    monkeypatch.setattr(mw, "exec_menu", lambda menu, _at: menus.append(menu))
    rows.customContextMenuRequested.emit(rows.visualItemRect(rows.item(row)).center())
    return {a.text(): a for a in menus[-1].actions() if a.text()}


@pytest.mark.parametrize("entry", ["Open / Connect", "Edit…", "Duplicate…", "Delete"])
def test_a_menu_open_during_a_refresh_acts_on_its_own_session(win, qapp, monkeypatch,  # noqa: F811
                                                              entry):
    _fill(win, dict(HU, pinned=True), dict(PIXEL, pinned=True), PASSENGER)
    _settle(qapp)
    asked, said, edited = [], [], []
    monkeypatch.setattr(mw.QMessageBox, "question",
                        lambda *a: (asked.append(a[2]), mw.QMessageBox.Yes)[1])
    monkeypatch.setattr(mw.QMessageBox, "information", lambda *a: said.append(a[2]))

    class Dialog:
        def __init__(self, _parent, existing=None, copy_of=None):
            edited.append((existing or copy_of)["name"])

        def exec(self):
            return mw.QDialog.Rejected

    monkeypatch.setattr(mw, "SessionDialog", Dialog)
    actions = _menu(win, win.pinned_list, 1, monkeypatch)
    win.pinned_list.setCurrentRow(0)  # what is chosen changes under the menu
    names = win.store.names()
    actions[entry].trigger()
    assert {"Open / Connect": [n for n, _s in win.opened], "Edit…": edited,
            "Duplicate…": edited,
            "Delete": [n for n in names if n not in win.store.names()]}[entry] in (
        ["Pixel 8 Pro"], ["Pixel 8 Pro (copy)"])
    if entry == "Delete":
        assert "Pixel 8 Pro" in asked[0] and "R58M12345" in asked[0]
    # gone meanwhile: it says so and touches nothing
    actions = _menu(win, win.pinned_list, 0, monkeypatch)
    win.store.delete(HU["name"])
    win.refresh_sessions()
    opened, names, count = len(win.opened), win.store.names(), len(asked)
    actions[entry].trigger()
    assert said and HU["name"] in said[-1]
    assert len(win.opened) == opened and win.store.names() == names and len(asked) == count


# ---- 3: the second press of a double-click ------------------------------------------
class _Presses(QObject):
    """The presses that reach *page*."""

    def __init__(self, page):
        super().__init__()
        self.page, self.seen = page, []

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick,
                            QEvent.MouseButtonRelease) and isinstance(watched, QWidget):
            if watched is self.page or self.page.isAncestorOf(watched):
                self.seen.append(event.type())
        return False


@pytest.mark.parametrize("docked", [False, True])
def test_the_second_press_of_a_double_click_reaches_nothing(sessions_json, window, qapp,  # noqa: F811
                                                            docked):
    window.store.load()
    window._pinned["tree_pinned"] = docked
    _fill(window, dict(HU, pinned=True))
    _settle(qapp)
    rows, handle = window.pinned_list, window.windowHandle()
    at = rows.viewport().mapTo(window, rows.visualItemRect(rows.item(0)).center())
    QTest.mouseClick(handle, Qt.LeftButton, Qt.NoModifier, at)
    _settle(qapp)
    assert window.tabs.count() == 1
    presses = _Presses(window.tabs)
    qapp.installEventFilter(presses)
    try:
        QTest.mouseDClick(handle, Qt.LeftButton, Qt.NoModifier, at)  # (more than a person does)
        _settle(qapp)
        assert presses.seen == [] and window.tabs.count() == 1
        # a click somewhere else counts at once
        page = window.tabs.currentWidget()
        other = page.mapTo(window, QPoint(page.width() - 60, page.height() - 60))
        QTest.mouseClick(handle, Qt.LeftButton, Qt.NoModifier, other)
        assert {QEvent.MouseButtonPress, QEvent.MouseButtonRelease} <= set(presses.seen)
        # and one at the same place, when the double-click is over
        if not docked:
            QTest.qWait(QApplication.doubleClickInterval() + 50)
            presses.seen.clear()
            QTest.mouseClick(handle, Qt.LeftButton, Qt.NoModifier, at)
            assert {QEvent.MouseButtonPress, QEvent.MouseButtonRelease} <= set(presses.seen)
    finally:
        qapp.removeEventFilter(presses)


# ---- 4: the panel does not jump ------------------------------------------------------
def test_pinning_and_refreshing_leave_the_panel_where_it_is(win, qapp):  # noqa: F811
    win.resize(1000, 600)
    _fill(win, *_many(60))
    win.activateWindow()
    _settle(qapp)
    _click(win.session_list, 0)  # (it has the focus, its first row is chosen)
    bar = win._tree_scroll.verticalScrollBar()
    bar.setValue(bar.maximum() * 2 // 3)
    _settle(qapp)
    before = bar.value()
    win.refresh_sessions()
    _settle(qapp)
    assert bar.value() == before > 0
    _click(win.session_list, 42, on_pin=True)
    _settle(qapp)
    assert _shown(win.pinned_list) == ["HU 42"] and bar.value() == before
    # the arrow keys bring the chosen row into view
    win.session_list.setFocus()
    bar.setValue(0)
    win.session_list.setCurrentRow(30)
    assert bar.value() == 0
    QTest.keyClick(win.session_list, Qt.Key_Down)
    _settle(qapp)
    row = win.session_list.visualItemRect(win.session_list.item(31))
    top = win.session_list.viewport().mapTo(win._tree_scroll.viewport(), row.topLeft()).y()
    assert 0 <= top and top + row.height() <= win._tree_scroll.viewport().height()


# ---- 6: the keyboard's place --------------------------------------------------------
def test_tabbing_into_a_list_shows_and_chooses_its_row(win, qapp):  # noqa: F811
    _fill(win, dict(HU, pinned=True), dict(PIXEL, pinned=True), PASSENGER)
    win.activateWindow()
    win.quick.setFocus()
    _settle(qapp)
    plain = win.pinned_list.grab().toImage()
    win.pinned_list.setFocus(Qt.TabFocusReason)
    _settle(qapp)
    assert [i.text() for i in win.pinned_list.selectedItems()] == [HU["name"]]
    assert win._selected_name() == HU["name"]
    focused = win.pinned_list.grab().toImage()
    win.quick.setFocus()
    _settle(qapp)
    chosen = win.pinned_list.grab().toImage()
    assert plain != chosen != focused  # chosen, and with the focus more than that


def test_focus_that_comes_back_by_itself_chooses_nothing(win, qapp):  # noqa: F811
    """The window is activated, a menu closes: no Tab was pressed."""
    _fill(win, dict(HU, pinned=True), PASSENGER)
    win.activateWindow()
    win.quick.setFocus()
    win.session_list.setCurrentRow(0)
    win.pinned_list.setFocus(Qt.ActiveWindowFocusReason)
    _settle(qapp)
    assert win._selected_name() == PASSENGER["name"]


# ---- 7: wireless devices -------------------------------------------------------------
def test_usb_is_said_of_usb_devices_only(win):  # noqa: F811
    _fill(win, {"name": "By address", "type": "usb", "serial": "192.168.1.40:5555"},
          {"name": "Paired", "type": "usb", "serial": MDNS}, PIXEL,
          devices=[Device(serial="192.168.1.40:5555", state="device", model="HU"),
                   Device(serial=MDNS, state="device", model="P")])
    assert _seconds(win.session_list) == {
        "By address": "192.168.1.40:5555 · connected", "Paired": "Wi-Fi · connected",
        "Pixel 8 Pro": "R58M12345 · USB · not connected"}


def test_no_claim_about_an_address_while_a_paired_device_hides_its_own(win):  # noqa: F811
    """adb names a paired device by its service, not by host:port: it may be
    the one a saved address means."""
    _fill(win, HU, PIXEL, devices=[Device(serial=MDNS, state="device", model="HU")])
    assert _seconds(win.session_list) == {HU["name"]: "192.168.1.40:5555",
                                          "Pixel 8 Pro": "R58M12345 · USB · not connected"}
    win._on_devices([Device(serial="Z", state="device", model="Z")])
    assert _seconds(win.session_list)[HU["name"]] == "192.168.1.40:5555 · not connected"


# ---- 8: learning a device's kind says nothing of the others ----------------------------
def test_a_tab_that_learns_its_kind_leaves_the_states(win):  # noqa: F811
    _fill(win, dict(PIXEL, pinned=True))
    win._on_devices([])
    win._on_devices([])
    tab = QWidget()
    tab.session = dict(PIXEL)
    win.tabs.addTab(tab, "x")
    for kind in list(icons.DEVICE_KINDS)[:3]:
        win._on_tab_kind(tab, kind)
        win._on_tab_state(tab, "ok")
        assert _seconds(win.pinned_list) == {"Pixel 8 Pro": "R58M12345 · USB · not connected"}


# ---- 9: Connected knows what is pinned, and has a menu ----------------------------------
def test_connected_shows_the_pin_of_a_session_in_a_closed_branch(win, qapp):  # noqa: F811
    _fill(win, dict(PIXEL, pinned=True), devices=[Device(serial="R58M12345", state="device",
                                                         model="P")])
    win._pinned_branch.set_open(False)
    _settle(qapp)
    assert _shown(win.live_list) == ["P"] and win.live_list.item(0).data(mw.PINNED) is True
    _click(win.live_list, 0, on_pin=True)  # unpins it
    assert win.store.sessions == [PIXEL]


def test_a_connected_devices_menu(win, qapp, monkeypatch):  # noqa: F811
    _fill(win, devices=[X1])
    win.activateWindow()
    win.live_list.setFocus(Qt.TabFocusReason)
    _settle(qapp)
    menus = []
    monkeypatch.setattr(mw, "exec_menu", lambda menu, _at: menus.append(menu))
    QTest.keyClick(win.windowHandle(), Qt.Key_Menu)
    _settle(qapp)
    if not menus:  # (where the platform turns the key into this event itself)
        at = win.live_list.visualItemRect(win.live_list.item(0)).center()
        qapp.sendEvent(win.live_list.viewport(), QContextMenuEvent(
            QContextMenuEvent.Keyboard, at, win.live_list.viewport().mapToGlobal(at)))
    assert len(menus) == 1
    actions = {a.text(): a for a in menus[0].actions() if a.text()}
    assert list(actions) == ["Open", "Save and pin"]
    win.live_list.clear()  # (the menu keeps its own device)
    actions["Open"].trigger()
    assert [s["serial"] for _n, s in win.opened] == ["X1"]
    actions["Save and pin"].trigger()
    assert win.store.sessions == [{"name": "P", "type": "usb", "serial": "X1", "pinned": True}]


# ---- 10: many targets ---------------------------------------------------------------
def test_a_device_change_touches_only_its_own_rows(win, qapp):  # noqa: F811
    _fill(win, *_many(100, pinned=True),
          *[dict(PIXEL, name=f"Phone {i}", serial=f"S{i}") for i in range(100)],
          devices=[Device(serial="Z", state="device", model="Z")])
    _settle(qapp)
    changed, wrapped = [], []
    for rows in (win.pinned_list, win.session_list):
        rows.model().dataChanged.connect(lambda first, *_: changed.append(first.row()))
        delegate = rows.itemDelegate()
        real = delegate._lines
        delegate._lines = lambda *a, _real=real, **k: wrapped.append(a[0]) or _real(*a, **k)
    win._on_devices([Device(serial="S7", state="device", model="P")])
    _settle(qapp)
    assert set(changed) == {7} and len(changed) <= 4
    assert len([text for text in wrapped if "Phone" not in text]) <= 12  # (its painting)
