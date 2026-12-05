"""Opening a device that is open already: another session with every page but
Device Control (a second screen would make the device encode its video twice,
and some refuse a second one), opened without asking; the setting can still
make it terminal only, or go to the open tab."""
import pytest

pytest.importorskip("PySide6")

from test_adb_processes import _close, _connect, _Device, _tab  # noqa: E402


def _labels(tab):
    return [tab.inner.tabText(i) for i in range(tab.inner.count())]


def test_another_session_has_every_page_but_the_screen(qapp):
    tab = _tab(qapp, screenless=True)
    try:
        _connect(tab, _Device())
        qapp.processEvents()
        labels = _labels(tab)
        assert "Remote Control" not in labels
        for page in ("Terminal", "Logcat", "File Transfer", "Apps"):
            assert page in labels
        assert "controls" not in tab._subtabs and tab.btn_mirror.isHidden()
        tab._on_displays_found([{"id": 0}, {"id": 2}])  # a head unit's displays
        assert "ivi" not in tab._subtabs
        assert "controls" not in [key for key, _i, _l in tab._split_choices()]
    finally:
        _close(qapp, tab)


def test_the_first_session_keeps_device_control(qapp):
    tab = _tab(qapp)
    try:
        _connect(tab, _Device())
        qapp.processEvents()
        assert "Remote Control" in _labels(tab) and "controls" in tab._subtabs
    finally:
        _close(qapp, tab)


@pytest.fixture
def window(qapp, monkeypatch):
    from adbcentral.gui import main_window as mw
    from adbcentral.gui import settings as settings_mod

    monkeypatch.setattr(settings_mod, "get", lambda key, default=None: {
        "duplicate_device_action": "ask"}.get(key, default))
    win = mw.MainWindow.__new__(mw.MainWindow)
    win.opened = []
    win._add_device_tab = lambda session, name, **kw: win.opened.append((name, kw))
    win._log = lambda *_a: None
    return win


def test_a_second_open_opens_another_session_without_asking(window, monkeypatch):
    from adbcentral.gui import main_window as mw

    asked = []
    monkeypatch.setattr(mw.QMessageBox, "question", lambda *a, **k: asked.append(a))
    mw.MainWindow._open_duplicate_device(window, {"name": "phone"}, "phone", 0)
    assert window.opened == [("phone", {"screenless": True})] and asked == []


# ---- Shift+R: reconnect what has dropped ----------------------------------------
def test_shift_r_reconnects_a_dropped_shell_and_nothing_that_works(qapp, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from test_adb_processes import _Device, _close, _connect, _tab

    tab = _tab(qapp)
    try:
        _connect(tab, _Device())
        tab.show()
        qapp.processEvents()
        calls = []
        monkeypatch.setattr(tab.shell, "reconnect", lambda: calls.append("shell"))
        monkeypatch.setattr(tab, "reconnect_device", lambda: calls.append("device"))
        term = tab.shell.android_widget.term
        tab.shell.android_widget._started = True
        term._alive = True
        assert tab.reconnect_key() is False and calls == []  # all connected: nothing cut
        # a live line takes Shift+R as a letter (the shortcut never sees it)
        override = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_R, Qt.ShiftModifier, "R")
        assert term._claims_key(override)
        term._alive = False  # "[shell disconnected]"
        assert not term._claims_key(override)
        assert tab.reconnect_key() is True and calls == ["shell"]
        tab.btn_reconnect.show()  # the device's connection failed
        assert tab.reconnect_key() is True and calls == ["shell", "device"]
    finally:
        _close(qapp, tab)


def test_another_session_never_starts_the_screen(qapp, monkeypatch):
    """Device › Mirror on the "(2)" tab, or a program's `screen start` aimed at
    it, started a second scrcpy: the device encoded its video twice."""
    tab = _tab(qapp, screenless=True)
    try:
        _connect(tab, _Device())
        qapp.processEvents()
        started = []
        panel = getattr(tab, "mirror_tab", None)
        if panel is not None:
            monkeypatch.setattr(panel, "start", lambda *a, **k: started.append(1))
            monkeypatch.setattr(panel, "_show_display_manager", lambda: started.append(2))
        tab.mirror()
        tab.mirror_choose_display()
        assert started == []
    finally:
        _close(qapp, tab)


def test_a_program_naming_the_device_gets_its_full_tab_and_no_screen_from_the_other():
    from adbcentral.gui.control_api import ApiError, ControlApi

    class Tab:
        def __init__(self, screenless):
            self._screenless, self.mirror_tab = screenless, object()

    full, other = Tab(False), Tab(True)
    api = ControlApi.__new__(ControlApi)
    api._device_tabs = lambda: [(0, other), (1, full)]  # the "(2)" tab first in the row
    api.tab_serial = lambda tab: "S1"
    api._tab_ids = {other: "t2", full: "t1"}
    assert api._find_tab({"serial": "S1"}) == (1, full)
    with pytest.raises(ApiError) as error:
        api._screen({"tab": "t2", "action": "start"})
    assert error.value.status == 409
