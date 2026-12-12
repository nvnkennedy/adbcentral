"""The adb server dies under an open ADB Central (adb.exe crashed ten times on
one PC).  The window notices it by its device tracker, starts it again once,
for everybody, and stops doing so when the server keeps dying."""
import socket
import threading
import time
import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QThread, Signal  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

import adbcentral.gui.main_window as mw  # noqa: E402
from adbcentral import adbproc, tools  # noqa: E402
from adbcentral.devices import Device  # noqa: E402


class Server:
    """An adb server's device stream on a port of its own; :meth:`die` closes
    the port with every connection, as a crash does."""

    def __init__(self, port=0):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.conns, self.dead = [], False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
                self.conns.append(conn)
                if self.dead:  # (accepted as it died: a process takes it along)
                    conn.close()
                    return
                conn.recv(int(conn.recv(4), 16))
                payload = b"R58M1\tdevice model:Pixel\n"
                conn.sendall(b"OKAY" + b"%04x" % len(payload) + payload)
            except (OSError, ValueError):
                return

    def reset_streams(self):
        conns, self.conns = self.conns, []
        for conn in conns:
            conn.close()

    def die(self):
        self.dead = True
        try:  # (wakes the accept, so the port really closes)
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
        self.reset_streams()


def _pump(qapp, until, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return False


class _Inert(QThread):
    result, failed = Signal(list), Signal(str)
    ready, note = Signal(bool, str), Signal(str)

    def __init__(self, adb_path=None, *, socket_only=False, parent=None):
        super().__init__(parent)

    def run(self):
        pass


class _Tab(QWidget):
    """An open device tab on this PC's server."""

    def __init__(self, serial):
        super().__init__()
        self.session = {"serial": serial}
        self.handler = types.SimpleNamespace(
            serial=serial, config=types.SimpleNamespace(adb_server_host=None, adb_server_port=5037))
        self.calls = []

    def prepare_for_adb_restart(self, why=""):
        self.calls.append("hold")

    def finish_adb_restart(self, up):
        self.calls.append(up)

    def close_session(self):
        pass


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    """A window with a real tracker on a fake server; ensure_adb_server
    brings a new server up on the same port."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(mw, "_DevicesPoll", _Inert)
    monkeypatch.setattr(mw, "_AdbInitThread", _Inert)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self: None)
    w = types.SimpleNamespace(server=Server(), starts=[], works=True, adb=[], logged=[])
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: w.logged.append(text))
    monkeypatch.setattr(tools, "local_adb_port", lambda *_a: w.server.port)

    def ensure(adb_path=None, timeout=15.0, port=None):
        w.starts.append(threading.current_thread() is threading.main_thread())
        if w.works:
            w.server.die()  # (Linux gives the port away only then)
            w.server = Server(w.server.port)
        return w.works

    monkeypatch.setattr(tools, "ensure_adb_server", ensure)
    monkeypatch.setattr(tools, "find_adb", lambda path=None: "adb")
    monkeypatch.setattr(tools, "last_adb_server_error", lambda: "adb.exe crashed")
    monkeypatch.setattr(
        adbproc, "run",
        lambda cmd, **kw: w.adb.append(cmd[1:]) or adbproc.Finished(0, b"", b"", ""))
    w.window = mw.MainWindow()
    monkeypatch.setattr(w.window, "_device_tabs", lambda: w.tabs)
    w.tabs = []
    assert _pump(qapp, lambda: w.window._tracker_reports)
    yield w
    tracker = w.window._tracker
    w.window.close()
    if tracker is not None:
        tracker.wait(8000)
    w.server.die()
    w.window.deleteLater()


def _lines(world):
    return [line for line in world.logged if "adb server stopped" in line]


def test_a_dead_server_is_started_again_once_for_everybody(qapp, world):
    usb, net, away = _Tab("R58M1"), _Tab("10.0.0.5:5555"), _Tab("10.0.0.9:5555")
    world.tabs = [usb, net, away]
    world.window._live_devices = [
        Device(serial="R58M1", state="device"), Device(serial="10.0.0.5:5555", state="device"),
        Device(serial="10.0.0.7:5555", state="device"),  # (no tab open)
        Device(serial="10.0.0.9:5555", state="offline")]
    reports = world.window._tracker_reports
    world.server.die()
    assert _pump(qapp, lambda: _lines(world)), "nobody noticed that the server had gone"
    assert world.starts == [False]  # one start, off the window's thread
    assert _lines(world) == ["[WARNING] The adb server stopped; it was started again."]
    assert world.adb == [["connect", "10.0.0.5:5555"]]  # connected before, with a tab
    assert [tab.calls for tab in world.tabs] == [["hold", True]] * 3
    assert world.window._adb_state == "ready"
    assert _pump(qapp, lambda: world.window._tracker_reports > reports)  # the stream is back
    assert len(world.starts) == 1


def test_a_stream_that_is_only_reset_starts_nothing(qapp, world):
    reports = world.window._tracker_reports
    world.server.reset_streams()
    assert _pump(qapp, lambda: world.window._tracker_reports > reports)
    _pump(qapp, lambda: False, 0.3)
    assert world.starts == [] and _lines(world) == []


def test_a_server_stopped_by_a_restart_is_left_to_the_restart(qapp, world, monkeypatch):
    monkeypatch.setattr(mw.MainWindow, "_server_worker_running", lambda self: True)
    world.server.die()
    _pump(qapp, lambda: False, 4.0)
    assert world.starts == [] and _lines(world) == []


def test_a_server_that_keeps_dying_is_not_started_for_ever(qapp, world):
    tab = _Tab("R58M1")
    world.tabs = [tab]
    window = world.window
    for death in range(window._SERVER_RESTARTS):
        window._on_server_lost()
        assert _pump(qapp, lambda n=death: len(_lines(world)) == n + 1)
    assert len(world.starts) == window._SERVER_RESTARTS
    window._on_server_lost()
    _pump(qapp, lambda: False, 0.3)
    assert len(world.starts) == window._SERVER_RESTARTS  # no loop
    said = world.logged[-1]
    assert said.startswith("[ERROR]") and "Restart ADB server" in said and "adb path" in said
    assert tab.calls[-2:] == ["hold", False]  # the tab offers Reconnect
    assert window._adb_state == "unavailable"
    # the 15 s poll only listens: it starts no server either
    polls = []
    window._poll = None
    mw_poll = mw._DevicesPoll

    class Seen(mw_poll):
        def __init__(self, adb_path=None, *, socket_only=False, parent=None):
            polls.append(socket_only)
            super().__init__(adb_path, socket_only=socket_only, parent=parent)

    mw._DevicesPoll = Seen
    try:
        window._poll_devices()
    finally:
        mw._DevicesPoll = mw_poll
    assert polls == [True]


@pytest.mark.parametrize("lives", [0.1, 1.0])
def test_the_limit_holds_for_a_server_that_dies_at_once(qapp, world, lives):
    """Through the tracker itself: a server that died before a stream had
    opened was never reported, and the polls started it for ever."""
    window, real = world.window, tools.ensure_adb_server

    def ensure(*args, **kw):
        ok = real(*args, **kw)
        threading.Timer(lives, world.server.die).start()
        return ok

    tools.ensure_adb_server = ensure  # (the fixture's patch is undone later)
    try:
        world.server.die()
        assert _pump(qapp, lambda: window._adb_server_given_up, 60), (
            f"started {len(world.starts)} times, deaths seen {window._adb_server_deaths}")
        _pump(qapp, lambda: False, 3.0)
    finally:
        tools.ensure_adb_server = real
    assert len(world.starts) == window._SERVER_RESTARTS


def test_the_poll_starts_no_server_while_the_tracker_watches(qapp, world, monkeypatch):
    polls = []

    class Seen(_Inert):
        def __init__(self, adb_path=None, *, socket_only=False, parent=None):
            polls.append(socket_only)
            super().__init__(adb_path, socket_only=socket_only, parent=parent)

    monkeypatch.setattr(mw, "_DevicesPoll", Seen)
    world.window._poll = None
    world.window._adb_state = "ready"
    world.window._poll_devices()
    assert polls == [True]


def test_a_tab_waiting_for_its_device_asks_only_a_server_that_runs(qapp):
    from adbcentral.gui.device_tab import _ReconnectThread

    asked, runs = [], [False]
    handler = types.SimpleNamespace(config=types.SimpleNamespace(host=None),
                                    get_state=lambda: asked.append(1) or "offline")
    wait = _ReconnectThread(handler, timeout=20, initial_delay=0, poll_interval=0.02)
    wait.served = lambda: runs[0]
    wait.start()
    try:
        _pump(qapp, lambda: False, 0.3)
        assert asked == []
        runs[0] = True
        assert _pump(qapp, lambda: asked)
    finally:
        wait.cancel()
        assert wait.wait(5000)


def test_a_shared_server_that_comes_back_for_this_pc_only_is_said(qapp, world, monkeypatch):
    monkeypatch.setattr("adbcentral.devices.recorded_shared_ports", lambda: [world.server.port])
    monkeypatch.setattr("adbcentral.devices.server_is_shared", lambda *a, **k: False)
    monkeypatch.setattr(tools, "local_adb_port", lambda port=None: port or world.server.port)
    world.window._on_server_lost()
    assert _pump(qapp, lambda: _lines(world))
    assert "serves this PC only" in _lines(world)[0] and "shares it again" in _lines(world)[0]


def test_deaths_far_apart_do_not_add_up(qapp, world):
    window = world.window
    for n in range(window._SERVER_RESTARTS + 2):
        window._on_server_lost()
        assert _pump(qapp, lambda n=n: len(_lines(world)) == n + 1)
        window._adb_server_back -= window._SERVER_LIVED_S + 1  # it ran for over a minute
    assert len(world.starts) == window._SERVER_RESTARTS + 2


def test_a_server_that_does_not_come_back_is_said(qapp, world):
    tab = _Tab("R58M1")
    world.tabs, world.works = [tab], False
    world.window._ADB_RETRIES = 0
    world.window._on_server_lost()
    assert _pump(qapp, lambda: tab.calls == ["hold", False])
    assert any("did not start again: adb.exe crashed" in line for line in world.logged)
    assert world.window._adb_state == "unavailable"
