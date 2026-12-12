"""Split view across sessions: panes from different open device sessions (the
phone's Logcat beside the head unit's Device Control) in a Split tab of their
own; a page lives in one place (a placeholder holds its place at home), and
everything goes home when the split tab or a session closes.

Headless (Qt offscreen); fake devices from test_adb_processes stand in for
adb, so no device, adb, scrcpy or network is used."""

import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QDialog, QLabel, QMenu, QPushButton,  # noqa: E402
                               QSplitter, QToolButton, QVBoxLayout, QWidget)

from test_adb_processes import _Device, _connect, _pump  # noqa: E402
from adbcentral.gui import device_tab as dt  # noqa: E402
from adbcentral.gui import split_workspace as sw  # noqa: E402
from adbcentral.gui.qtutil import AnimatedTabWidget  # noqa: E402


class _HeadUnit(_Device):
    serial = "HU456"


class _Window(QWidget):
    """The main window as the split tab sees it: ``tabs``, and ``_close_tab``
    doing what MainWindow._close_tab does (close_session, remove, delete)."""

    def __init__(self):
        super().__init__()
        self.tabs = AnimatedTabWidget(transition_ms=0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)
        self.closed = []

    def _close_tab(self, index):
        widget = self.tabs.widget(index)
        self.closed.append(self.tabs.tabText(index))
        widget.close_session()
        self.tabs.removeTab(index)
        widget.deleteLater()


def _session(win, name, device, **kwargs):
    tab = dt.DeviceTab({"name": name, "serial": device.serial}, **kwargs)
    tab._started_connect = True  # never the real connect
    _connect(tab, device)
    win.tabs.addTab(tab, name)
    return tab


@pytest.fixture
def win(qapp):
    window = _Window()
    window.resize(1468, 709)
    window.phone = _session(window, "vivo V2318", _Device())
    window.head_unit = _session(window, "Head unit", _HeadUnit())
    window.show()
    qapp.processEvents()
    yield window
    for index in reversed(range(window.tabs.count())):
        window._close_tab(index)
    _pump(qapp, lambda: False, timeout=0.05)
    window.close()
    window.deleteLater()
    qapp.processEvents()


def _labels(tab):
    return [tab.inner.tabText(index) for index in range(tab.inner.count())]


def _split_tab(win):
    found = [win.tabs.widget(i) for i in range(win.tabs.count())
             if isinstance(win.tabs.widget(i), sw.SplitWorkspace)]
    return found[0] if found else None


def _title(pane):
    return pane.findChild(QLabel, "splitPaneTitle").text().strip()


def _choose(monkeypatch, wanted):
    """Answer the split dialog: pick *wanted* (item texts, one per pane), OK."""
    seen = {}

    def exec_(dialog):
        combos = dialog.findChildren(QComboBox)
        seen["items"] = [[c.itemText(i) for i in range(c.count())] for c in combos]
        seen["current"] = [c.currentText() for c in combos]
        if wanted is None:
            return QDialog.Rejected
        for combo, text in zip(combos, wanted):
            index = next(i for i in range(combo.count()) if text in combo.itemText(i))
            combo.setCurrentIndex(index)
        return QDialog.Accepted

    monkeypatch.setattr(dt.QDialog, "exec", exec_)
    return seen


# --------------------------------------------------------------------------- #
# the dialog
# --------------------------------------------------------------------------- #
def test_the_dialog_lists_every_page_of_every_session_grouped_by_device(win, monkeypatch):
    seen = _choose(monkeypatch, None)
    win.phone._configure_split(2, Qt.Horizontal)
    items = seen["items"][0]
    mine = [text for text in items if "vivo V2318 · " in text]
    theirs = [text for text in items if "Head unit · " in text]
    assert mine and theirs
    # this device's pages first, then the other session's (after a separator)
    assert items.index(mine[-1]) < items.index(theirs[0])
    assert "" in items[items.index(mine[-1]):items.index(theirs[0])]
    assert any(text.endswith("Head unit · Remote Control") for text in theirs)
    assert any(text.endswith("vivo V2318 · Logcat") for text in mine)
    # the panes start with this device's pages, as before
    assert seen["current"][0].endswith("vivo V2318 · Terminal")
    assert seen["current"][1].endswith("vivo V2318 · Remote Control")


def test_a_session_without_a_screen_offers_no_device_control(win, qapp):
    second = _session(win, "vivo V2318 (2)", _Device(), screenless=True)
    options = [(session, key) for session, key, _i, _l in win.phone._split_options()]
    assert (second, "logcat") in options and (second, "controls") not in options
    assert (win.phone, "controls") in options and (win.head_unit, "controls") in options


# --------------------------------------------------------------------------- #
# a split of one device stays in its tab; of several, a tab of its own
# --------------------------------------------------------------------------- #
def test_pages_of_one_device_split_its_own_tab_as_before(win, monkeypatch):
    _choose(monkeypatch, ["vivo V2318 · Terminal", "vivo V2318 · Logcat"])
    win.phone._configure_split(2, Qt.Horizontal)
    assert win.phone._split_keys == ("shell", "logcat")
    assert _split_tab(win) is None and win.tabs.count() == 2


def test_pages_of_two_sessions_open_a_split_tab_of_their_own(win, qapp, monkeypatch):
    logcat = win.phone._subtabs["logcat"]
    control = win.head_unit._subtabs["controls"]
    _choose(monkeypatch, ["vivo V2318 · Logcat", "Head unit · Remote Control"])
    win.phone._configure_split(2, Qt.Horizontal)
    split = _split_tab(win)
    assert split is not None and win.tabs.currentWidget() is split
    title = win.tabs.tabText(win.tabs.indexOf(split))
    assert title.startswith("⊞ Split") and "vivo V2318" in title and "Head unit" in title
    # the same persistent pages, moved: nothing was built twice
    assert split.pane(win.phone, "logcat").layout().itemAt(1).widget() is logcat
    assert split.pane(win.head_unit, "controls").layout().itemAt(1).widget() is control
    assert _title(split.pane(win.phone, "logcat")).endswith("vivo V2318 · Logcat")
    assert _title(split.pane(win.head_unit, "controls")).endswith("Head unit · Remote Control")
    assert isinstance(split._root, QSplitter) and split._root.orientation() == Qt.Horizontal
    # neither session is split itself
    assert not win.phone._split_keys and not win.head_unit._split_keys


def test_a_lent_page_leaves_a_placeholder_that_goes_to_the_split_tab(win, qapp):
    before = _labels(win.phone)
    win.phone.show_subtab("logcat")
    win.phone._open_split([(win.phone, "logcat"), (win.head_unit, "controls")], Qt.Horizontal)
    split = _split_tab(win)
    assert _labels(win.phone) == before  # Logcat keeps its place in the list
    index = before.index("Logcat")
    stand_in = win.phone.inner.widget(index)
    assert stand_in is not win.phone._subtabs["logcat"]
    texts = [label.text() for label in stand_in.findChildren(QLabel)]
    assert "Shown in the Split tab" in texts
    assert win.phone.inner.currentWidget() is stand_in  # it was the open page
    win.tabs.setCurrentWidget(win.phone)
    button = [b for b in stand_in.findChildren(QPushButton) if b.text() == "Go to the Split tab"]
    button[0].click()
    assert win.tabs.currentWidget() is split
    # asking the session for the page (the ribbon, a host program) goes there too
    win.tabs.setCurrentWidget(win.phone)
    win.phone.show_subtab("logcat")
    assert win.tabs.currentWidget() is split


def test_each_pane_header_has_its_sessions_actions_as_icons(win, qapp):
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                          Qt.Horizontal)
    qapp.processEvents()
    for session, key in ((win.phone, "logcat"), (win.head_unit, "controls")):
        header = split.pane(session, key).findChild(QLabel, "splitPaneTitle").parentWidget()
        actions = header.findChild(QWidget, "deviceActions")
        assert actions is not None
        buttons = actions.findChildren(QToolButton)
        assert buttons and all(b.toolButtonStyle() == Qt.ToolButtonIconOnly for b in buttons)
        menus = {b.menu() for b in buttons if b.menu() is not None}
        assert session.btn_reboot.menu() in menus
        # a click is the session's own button's click
        clicked = []
        session.btn_mirror.clicked.disconnect()  # (no real screen)
        session.btn_mirror.clicked.connect(lambda *_a: clicked.append(True))
        screen = next(b for b in buttons if b.text() == session.btn_mirror.text())
        screen.click()
        assert clicked == [True]
    # they follow the session's own buttons (Reconnect shows when it fails)
    header = split.pane(win.phone, "logcat").findChild(QLabel, "splitPaneTitle").parentWidget()
    reconnect = next(b for b in header.findChildren(QToolButton)
                     if b.text() == win.phone.btn_reconnect.text())
    assert reconnect.isHidden()
    win.phone.btn_reconnect.show()
    assert not reconnect.isHidden()
    # Return to tabs at the end of the top right pane's header
    right = split.pane(win.head_unit, "controls")
    assert split.btn_return.parentWidget() is _title_row(right)
    # the session's own actions stayed in its own strip
    assert win.phone.btn_mirror in win.phone._page_bar.actions_shown()


def _screen_button(split, session, key):
    header = split.pane(session, key).findChild(QLabel, "splitPaneTitle").parentWidget()
    return next(b for b in header.findChildren(QToolButton)
                if b.text() == session.btn_mirror.text())


def test_screen_in_a_pane_brings_its_screen_into_sight(win, qapp, monkeypatch):
    """Screen in a pane started the screen in the session's own tab, behind the
    split tab, where nobody saw it."""
    started = []
    for session in (win.phone, win.head_unit):
        monkeypatch.setattr(session.mirror_tab, "start",
                            lambda s=session, **_k: started.append(s))
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                          Qt.Horizontal)
    qapp.processEvents()
    # its Remote Control is a pane here: it starts in sight, this tab stays
    _screen_button(split, win.head_unit, "controls").click()
    assert started == [win.head_unit] and win.tabs.currentWidget() is split
    # the phone's is in its own tab: that tab comes forward, on Remote Control
    _screen_button(split, win.phone, "logcat").click()
    assert started[1:] == [win.phone] and win.tabs.currentWidget() is win.phone
    assert win.phone.inner.currentWidget() is win.phone.combo_view
    # and so it does for a screen that runs already
    win.tabs.setCurrentWidget(split)
    monkeypatch.setattr(win.phone.mirror_tab, "is_active", lambda: True)
    _screen_button(split, win.phone, "logcat").click()
    assert len(started) == 2 and win.tabs.currentWidget() is win.phone


def _title_row(pane):
    return pane.findChild(QLabel, "splitPaneTitle").parentWidget()


# --------------------------------------------------------------------------- #
# going home
# --------------------------------------------------------------------------- #
def test_closing_the_split_tab_gives_every_page_back_in_its_order(win, qapp):
    phone_before, unit_before = _labels(win.phone), _labels(win.head_unit)
    pages = {key: win.phone._subtabs[key] for key in ("logcat", "files", "apps")}
    control = win.head_unit._subtabs["controls"]
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls"),
                                      (win.phone, "files"), (win.phone, "apps")])
    assert split._root.count() == 2 and split._root.widget(0).count() == 2
    win._close_tab(win.tabs.indexOf(split))
    qapp.processEvents()
    assert _labels(win.phone) == phone_before and _labels(win.head_unit) == unit_before
    for page in pages.values():  # the same pages, each in its own place
        assert win.phone.inner.indexOf(page) == phone_before.index(win.phone._subtab_meta[page][1])
    assert win.head_unit.inner.indexOf(control) >= 0
    assert not win.phone._lent and not win.head_unit._lent
    assert not win.phone.findChildren(sw.LentPage)  # the placeholders went


def test_return_to_tabs_closes_the_split_tab(win, qapp):
    logcat = win.phone._subtabs["logcat"]
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                          Qt.Horizontal)
    split.btn_return.click()
    assert _pump(qapp, lambda: _split_tab(win) is None)
    assert win.phone.inner.indexOf(logcat) >= 0 and not win.phone._lent
    assert win.tabs.count() == 2


def test_closing_a_session_closes_its_panes_and_the_split_rearranges(win, qapp):
    phone = win.phone
    split = sw.open_split(phone, [(phone, "logcat"), (win.head_unit, "controls"),
                                  (phone, "files"), (phone, "apps")])
    win._close_tab(win.tabs.indexOf(win.head_unit))
    qapp.processEvents()
    assert _split_tab(win) is split  # three panes left: still a split
    assert split.entries() == [(phone, "logcat"), (phone, "files"), (phone, "apps")]
    root = split._root
    assert root.orientation() == Qt.Vertical and isinstance(root.widget(0), QSplitter)
    assert root.widget(0).count() == 2 and root.widget(1) is split.pane(phone, "apps")
    assert "Head unit" not in win.tabs.tabText(win.tabs.indexOf(split))
    # two panes: a two-pane split
    split.release_page(phone, "apps")
    assert split._root.count() == 2 and not isinstance(split._root.widget(0), QSplitter)
    assert phone.inner.indexOf(phone._subtabs["apps"]) >= 0


def test_one_pane_left_closes_the_split_tab_and_the_page_goes_home(win, qapp):
    logcat = win.phone._subtabs["logcat"]
    sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                  Qt.Horizontal)
    win._close_tab(win.tabs.indexOf(win.head_unit))
    assert win.phone.inner.indexOf(logcat) >= 0 and not win.phone._lent  # home at once
    assert _pump(qapp, lambda: _split_tab(win) is None)
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == ["vivo V2318"]


def test_device_control_is_in_one_split_at_a_time(win, qapp, monkeypatch):
    unit = win.head_unit
    first = sw.open_split(win.phone, [(win.phone, "logcat"), (unit, "controls")],
                          Qt.Horizontal)
    seen = _choose(monkeypatch, ["vivo V2318 · File Transfer", "Head unit · Remote Control"])
    win.phone._configure_split(2, Qt.Horizontal)
    # the dialog said where it is now
    assert any(t.endswith("Head unit · Remote Control  (in a split tab)")
               for t in seen["items"][0])
    second = next(win.tabs.widget(i) for i in range(win.tabs.count())
                  if isinstance(win.tabs.widget(i), sw.SplitWorkspace) and win.tabs.widget(i)
                  is not first)
    assert second.holds(unit, "controls") and not first.holds(unit, "controls")
    assert unit._lent_to("controls") is second
    # the first one had a single pane left: it closed, its Logcat went home
    assert _pump(qapp, lambda: win.tabs.indexOf(first) < 0)
    assert win.phone.inner.indexOf(win.phone._subtabs["logcat"]) >= 0


def test_device_control_leaves_its_own_tabs_split_for_a_split_tab(win, qapp):
    unit = win.head_unit
    unit._activate_split(["shell", "controls"], Qt.Horizontal)
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (unit, "controls")],
                          Qt.Horizontal)
    assert split.holds(unit, "controls") and not unit._split_keys
    assert unit._content_stack.currentWidget() is unit.inner  # back to its tabs
    assert unit.inner.indexOf(unit._subtabs["shell"]) >= 0


def test_a_tab_split_takes_its_page_back_from_a_split_tab(win, qapp):
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                          Qt.Horizontal)
    win.phone._activate_split(["shell", "logcat"], Qt.Horizontal)
    assert win.phone._split_keys == ("shell", "logcat") and not win.phone._lent
    assert win.phone._split_panes["logcat"].layout().itemAt(1).widget() is \
        win.phone._subtabs["logcat"]
    assert _pump(qapp, lambda: win.tabs.indexOf(split) < 0)


def test_closing_a_lent_files_tab(win, qapp):
    page = win.phone.open_files_tab()
    split = sw.open_split(win.phone, [(win.phone, "files-2"), (win.head_unit, "logcat"),
                                      (win.head_unit, "files")])
    assert split.holds(win.phone, "files-2")
    assert win.phone.close_files_tab(page)
    assert page._closing and not split.holds(win.phone, "files-2")
    assert "Transfer 2" not in _labels(win.phone)
    assert len(split.entries()) == 2


# --------------------------------------------------------------------------- #
# Device Control in a split tab
# --------------------------------------------------------------------------- #
def test_device_control_keeps_its_max_view_while_the_split_tab_shows(win, qapp, monkeypatch):
    unit = win.head_unit
    calls = []
    monkeypatch.setattr(unit.mirror_tab, "_resume_max", lambda: calls.append("resume"))
    monkeypatch.setattr(unit.mirror_tab, "_suspend_max", lambda: calls.append("suspend"))
    sw.open_split(win.phone, [(win.phone, "logcat"), (unit, "controls")], Qt.Horizontal)
    qapp.processEvents()
    calls.clear()
    # the main window tells every device tab but the current one: not active
    unit.set_workspace_active(False)
    assert calls == ["resume"]
    win.tabs.setCurrentWidget(win.phone)
    calls.clear()
    unit.set_workspace_active(False)
    assert calls == ["suspend"]


def test_device_control_gets_the_width_it_needs_in_a_split_tab(win, qapp):
    unit = win.head_unit
    unit._control_view = types.SimpleNamespace(needed_width=lambda: 760)
    split = sw.open_split(win.phone, [(win.phone, "logcat"), (unit, "controls")],
                          Qt.Horizontal)
    qapp.processEvents()
    split.even_sizes()
    pane = split.pane(unit, "controls")
    sizes = split._root.sizes()
    assert sizes[1] == 760 + 2 * pane.frameWidth() and sizes[0] >= sw.OTHER_MIN
    # two Device Controls side by side: both get theirs when they fit
    win.phone._control_view = types.SimpleNamespace(needed_width=lambda: 500)
    split.set_entries([(win.phone, "controls"), (unit, "controls")], Qt.Horizontal)
    qapp.processEvents()
    split.even_sizes()
    first, second = split._root.sizes()
    assert first >= 500 and second >= 760


# --------------------------------------------------------------------------- #
# the main window's Split menu on a split tab
# --------------------------------------------------------------------------- #
def test_the_toolbar_split_menu_arranges_a_split_tab(win, qapp, monkeypatch):
    from adbcentral.gui import main_window as mw

    split = sw.open_split(win.phone, [(win.phone, "logcat"), (win.head_unit, "controls")],
                          Qt.Horizontal)
    fake = types.SimpleNamespace(_current_tab=lambda: None, tabs=win.tabs)
    menu = QMenu()
    mw.MainWindow._fill_split_menu(fake, menu)
    actions = {a.text(): a for a in menu.actions() if a.text()}
    assert "Back to one page (tabs)" in actions and actions["Back to one page (tabs)"].isEnabled()
    # another arrangement starts from the split tab's own pages
    seen = _choose(monkeypatch, None)
    actions["Two pages side by side…"].trigger()
    assert seen["current"][0].endswith("vivo V2318 · Logcat")
    assert seen["current"][1].endswith("Head unit · Remote Control")
    actions["Back to one page (tabs)"].trigger()
    assert _pump(qapp, lambda: win.tabs.indexOf(split) < 0)
    menu.deleteLater()
