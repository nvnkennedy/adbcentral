"""A tab whose device went away tries again in short steps for as long as it is
open, is back the moment the device answers, and Shift+R asks at once, in every
state and whatever has the keyboard."""
import socket
import threading
import time
import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from adbcentral.gui import device_tab as dt  # noqa: E402
from adbcentral.results import CommandResult, OperationResult  # noqa: E402
from test_session_grid import _make_window, _open, _wait  # noqa: E402


class _Unit:
    """A device in the network: off (its port is closed) until :meth:`on`."""

    def __init__(self, state="device"):
        held = socket.create_server(("127.0.0.1", 0))
        self.port = held.getsockname()[1]
        held.close()
        self.state, self.server, self.said = state, None, []
        self.config = types.SimpleNamespace(host="127.0.0.1", port=self.port, adb_server_host=None)
        self.stale = False

    def on(self):
        self.server = socket.create_server(("127.0.0.1", self.port))

    def off(self):
        if self.server is not None:
            self.server.close()

    def _adb_connect(self, target, timeout, *, cancel=None, **_k):
        self.said.append(("connect", timeout))
        return "already" if self.stale else "connected"

    def _run_global(self, args, **_k):
        self.said.append(tuple(args[:1]))
        self.stale = False

    def get_state(self):
        return "offline" if self.stale else self.state

    def shell(self, command, timeout=None, safe=None):
        return OperationResult(True, "shell", CommandResult(command, 0, "1", "", 0.0))


_MADE = []


@pytest.fixture(autouse=True)
def _ended():
    """(a wait has no end of its own: a failed test must not leave one)"""
    yield
    while _MADE:
        waiting = _MADE.pop()
        waiting.cancel()
        waiting.wait(15000)


def _thread(unit, **kwargs):
    kwargs = {"timeout": 60, "initial_delay": 0, "poll_interval": 0.05, **kwargs}
    made = dt._ReconnectThread(unit, **kwargs)
    _MADE.append(made)
    made.heard = []
    made.done.connect(lambda ok: made.heard.append(ok), Qt.DirectConnection)
    made.long.connect(lambda: made.heard.append("long"), Qt.DirectConnection)
    return made


def _until(done, seconds=10):
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    return done()


def test_a_unit_that_is_off_is_not_asked_by_adb_and_is_back_at_once(qapp):
    unit = _Unit()
    waiting = _thread(unit)
    waiting.start()
    time.sleep(0.4)
    assert unit.said == []  # (adb would hold on for 20 s)
    unit.on()
    began = time.monotonic()
    assert _until(lambda: waiting.heard == [True])
    assert time.monotonic() - began < 2.5 and unit.said == [("connect", waiting.CONNECT_S)]
    waiting.wait(3000)
    unit.off()


def test_a_connection_adb_still_holds_is_dropped_first(qapp):
    unit = _Unit()
    unit.stale = True
    unit.on()
    waiting = _thread(unit)
    waiting.start()
    assert _until(lambda: waiting.heard == [True])
    assert [said[0] for said in unit.said] == ["connect", "disconnect", "connect"]
    waiting.wait(3000)
    unit.off()


def test_the_wait_has_no_end_and_says_once_that_it_is_long(qapp):
    unit = _Unit()
    waiting = _thread(unit, timeout=0.2)
    waiting.start()
    assert _until(lambda: waiting.heard == ["long"])
    time.sleep(0.4)
    assert waiting.heard == ["long"] and waiting.isRunning()
    unit.on()
    assert _until(lambda: waiting.heard == ["long", True])
    waiting.wait(3000)
    unit.off()


def test_asked_to_it_tries_at_once_and_ends_when_cancelled(qapp):
    unit = _Unit()
    waiting = _thread(unit, poll_interval=30)
    waiting.start()
    time.sleep(0.2)
    unit.on()
    began = time.monotonic()
    waiting.try_now()
    assert _until(lambda: waiting.heard == [True]) and time.monotonic() - began < 3
    waiting.wait(3000)
    unit.off()
    other = _thread(_Unit(), poll_interval=30)
    other.start()
    time.sleep(0.1)
    other.cancel()
    assert other.wait(3000) and other.heard == []


def test_behind_another_pcs_adb_server_adb_itself_is_asked(qapp):
    unit = _Unit()
    unit.config.adb_server_host = "10.0.0.9"
    waiting = _thread(unit)
    waiting.start()
    assert _until(lambda: waiting.heard == [True])
    waiting.wait(3000)


# ---- Shift+R ---------------------------------------------------------------------------
@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    class _Waiting(dt._ReconnectThread):
        made = []

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.asked = 0
            self.made.append(self)

        def start(self):
            pass

        def try_now(self):
            self.asked += 1

    _Waiting.made = []
    monkeypatch.setattr(dt, "_ReconnectThread", _Waiting)
    # (the made-up device has no shell: that is no device that went away)
    monkeypatch.setattr(dt.DeviceTab, "_on_shell_lost", lambda self: None)
    win = _make_window(tmp_path, monkeypatch)
    win.waits = _Waiting.made
    yield win
    win.close()
    win.deleteLater()
    _wait()


@pytest.mark.parametrize("keyboard", ["terminal", "screen", "tree", "button"])
def test_shift_r_asks_at_once_while_the_tab_waits(window, keyboard):
    tab = _open(window, "Head unit", "HU0001")
    tab.show_subtab("controls" if keyboard == "screen" else "shell")
    _wait(60)
    tab._wait_and_reconnect()
    (waiting,) = window.waits
    assert not tab.btn_reconnect.isHidden()
    term = tab.shell.android_widget.term
    target = {"terminal": term, "screen": tab.mirror_tab.container if keyboard == "screen" else None,
              "tree": window.session_list, "button": tab.btn_reconnect}[keyboard]
    window.activateWindow()
    target.setFocus()
    _wait(30)
    term.set_alive(False)  # (its shell went with the device)
    QTest.keyClick(target, Qt.Key_R, Qt.ShiftModifier)
    assert waiting.asked == 1 and window.waits == [waiting]
    waiting.long.emit()  # (after minutes: still the same wait)
    assert "Still waiting" in tab.status.text() and tab._reconnecting
    QTest.keyClick(target, Qt.Key_R, Qt.ShiftModifier)
    assert waiting.asked == 2
    waiting.done.emit(True)
    assert not tab._reconnecting and tab.btn_reconnect.isHidden()


@pytest.mark.parametrize("which", ["android", "powershell"])
def test_a_line_being_typed_keeps_the_letter(window, which):
    """An open shell takes it; so does a PC's own, which starts with its first command."""
    tab = _open(window, "Head unit", "HU0001")
    shell = tab.shell.android_widget if which == "android" else tab.shell.ps_widget
    tab.shell.subtabs.setCurrentWidget(shell)
    _wait(30)
    shell.term.setFocus()
    shell.term.set_alive(which == "android", show_disconnect_notice=False)
    tab._wait_and_reconnect()
    QTest.keyClick(shell.term, Qt.Key_R, Qt.ShiftModifier)
    assert window.waits[0].asked == 0


def test_a_reboot_leaves_the_device_a_moment(window):
    tab = _open(window, "Head unit", "HU0001")
    tab._wait_and_reconnect(rebooting=True)
    assert window.waits[0].initial_delay == 3.0
    assert threading.active_count() >= 1
