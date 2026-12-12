"""A host program pauses ADB Central while it replaces adb or scrcpy.

The pause answers only once everything has really stopped, says what runs all
the same, fails loudly (and puts everything back) when it cannot, and always
ends: by a resume, by its time limit, or with the window."""
import json
import os
import threading
import time
import types
import urllib.request

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, QThread, Signal  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

import adbcentral.gui.main_window as mw  # noqa: E402
from adbcentral import adbproc, embed, scrcpy, tools  # noqa: E402
from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import control_api, host_pause  # noqa: E402


def _pump(qapp, until, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return False


class _Tracker(QThread):
    result, lost = Signal(list), Signal()
    made = []

    def __init__(self, adb_path=None, parent=None):
        super().__init__(parent)
        self.stopped = False
        _Tracker.made.append(self)

    def stop(self):
        self.stopped = True

    def run(self):
        pass


class _Poll(QThread):
    result, failed = Signal(list), Signal(str)
    made = []

    def __init__(self, adb_path=None, *, socket_only=False, parent=None):
        super().__init__(parent)
        _Poll.made.append(socket_only)

    def run(self):
        pass


class _Init(QThread):
    """The server's startup check; the test says how it ends."""

    ready, note = Signal(bool, str), Signal(str)
    made = []
    answer = (True, "up")

    def __init__(self, adb_path=None, parent=None):
        super().__init__(parent)
        _Init.made.append(self)

    def run(self):
        if _Init.answer is not None:
            self.ready.emit(*_Init.answer)


class _Files:
    def __init__(self, calls):
        self.calls = calls

    def cancel_transfers(self):
        self.calls.append("cancel")


class _Tab(QWidget):
    _screenless = _terminal_only = False

    def __init__(self, serial="S1"):
        super().__init__()
        self.calls = []
        self.session = {"serial": serial}
        self.handler = types.SimpleNamespace(
            serial=serial, config=types.SimpleNamespace(
                target=serial, adb_server_host=None, adb_server_port=5037))

    def _files_pages(self):
        return [_Files(self.calls)]

    def prepare_for_adb_restart(self, why=""):
        self.calls.append(f"hold: {why}")

    def finish_adb_restart(self, up):
        self.calls.append(f"go on: {up}")

    def close_session(self):
        self.calls.append("closed")


class _Panel(QObject):
    """A screen: it closes (or saves its recording) when the test says so."""

    _closing = False

    def __init__(self, parent, serial="S1", display=0, recording=False, embed=True):
        super().__init__(parent)
        self.handler = types.SimpleNamespace(serial=serial, config=None)
        self.display, self._recording, self._embed_on = display, recording, embed
        self._launch_spec = {"display_id": display, "embed": None, "record": "x.mp4"}
        self.on, self.closes_at_once, self.calls = True, True, []
        self.busy = False

    def screen_key(self):
        return (self.handler.serial, self.display) if self.on else None

    def _screen_wanted(self):
        return self.on

    def _screen_display(self):
        return self.display

    def screencap_view(self):
        return None

    def is_active(self):  # (MirrorPanel: while it is closing, too)
        return self.on or self.busy

    def still_closing(self):
        return self.busy

    def _stop_record(self, *, restore_view=True):
        assert restore_view is False
        self._recording = False
        self.calls.append("recording finished")

    def stop(self):
        self.on, self.busy = False, not self.closes_at_once
        self.calls.append("stop")

    def start(self, **spec):
        self.on = True
        self.calls.append(("start", spec))


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    """A main window with inert workers, on a PC whose adb server and
    processes are pretended."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    _Tracker.made, _Poll.made, _Init.made, _Init.answer = [], [], [], (True, "up")
    monkeypatch.setattr(mw, "_DeviceTracker", _Tracker)
    monkeypatch.setattr(mw, "_DevicesPoll", _Poll)
    monkeypatch.setattr(mw, "_AdbInitThread", _Init)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self: None)
    w = types.SimpleNamespace(
        alive=True, shared=False, owned="C:/t/adb.exe", exe="C:/t/adb.exe", kills=[],
        others=[], tabs=[], panels=[], logged=[], sessions=[], order=[])
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: w.logged.append(text))
    monkeypatch.setattr(mw.MainWindow, "_device_tabs", lambda self: list(w.tabs))
    monkeypatch.setattr(host_pause.HostPause, "_panels", lambda self: list(w.panels))
    monkeypatch.setattr(tools, "is_adb_server_alive", lambda *a, **k: w.alive)
    monkeypatch.setattr(tools, "adb_server_status", lambda *a, **k: {"executable": w.exe})
    monkeypatch.setattr(tools, "owned_adb_server", lambda *a, **k: w.owned)
    monkeypatch.setattr("adbcentral.devices.server_is_shared", lambda *a, **k: w.shared)

    def kill(adb=None, port=None, **kw):
        assert adbproc.paused() is None  # the pause's own thread may
        w.kills.append(adb)
        w.order.append("server")
        w.alive = False

    monkeypatch.setattr(tools, "kill_adb_server", kill)
    monkeypatch.setattr(tools, "running_tools", lambda folders: w.others)
    monkeypatch.setattr(scrcpy, "stop_all", lambda **k: w.order.append("scrcpy"))
    monkeypatch.setattr(host_pause, "_WATCH_S", 0.1)
    w.window = mw.MainWindow()
    w.pause = w.window.host_pause
    w.pause.QUIET_S = 3.0
    yield w
    w.window.close()
    w.window.deleteLater()
    adbproc.resume()


def _paused(qapp, world, *args, **kw):
    ticket = world.pause.pause(*args, **kw)
    assert _pump(qapp, lambda: ticket.done)
    assert ticket.error == "", ticket.error
    return ticket.result


def _resumed(qapp, world):
    ticket = world.pause.resume()
    assert _pump(qapp, lambda: ticket.done)
    return ticket.result


# ---- what it stops, and what it says ----------------------------------------------
def test_it_stops_everything_then_says_so(qapp, world):
    tab = _Tab()
    world.tabs = [tab]
    tracker, polls = world.window._tracker, len(_Poll.made)
    answer = _paused(qapp, world, "replacing adb", 120)
    assert answer == {"paused": True, "reason": "replacing adb", "timeout_s": 120.0,
                      "server": "stopped", "running": []}
    assert tab.calls == ["cancel", "hold: ADB Central is paused"]
    assert tracker.stopped and world.window._tracker is None
    assert world.kills == ["C:/t/adb.exe"] and world.order == ["scrcpy", "server"]
    assert adbproc.paused() == "ADB Central is paused: replacing adb"
    assert world.window._adb_state == "paused"
    assert "ADB Central is paused: replacing adb" in world.window.live_list.item(0).text()
    # nothing the window does by itself asks adb meanwhile
    world.window._poll_devices()
    world.window._start_poll_timer()
    world.window._start_device_tracker()
    world.window._begin_adb_startup()
    world.window._auto_update_tools()
    assert len(_Poll.made) == polls and world.window._tracker is None
    assert world.window._adb_init is None and not world.window._timer.isActive()
    # ... and what the user asks for is refused with the reason
    world.window.restart_adb_server()
    assert getattr(world.window, "_as", None) is None
    assert "paused: replacing adb" in world.logged[-1]


def test_resuming_brings_everything_back(qapp, world):
    tab = _Tab()
    world.tabs = [tab]
    back = []
    world.pause.resumed.connect(back.append)
    _paused(qapp, world)
    starts = len(_Init.made)
    assert _resumed(qapp, world) == {"paused": False, "server": True, "error": ""}
    assert back == [{"why": "request", "error": ""}]
    assert adbproc.paused() is None and not world.pause.active
    assert len(_Init.made) == starts + 1  # one start, through the startup check
    assert tab.calls[-1] == "go on: True" and tab.calls.count("go on: True") == 1
    assert world.window._adb_state == "ready" and world.window._timer.isActive()
    assert world.window._tracker is not None and not world.window._tracker.stopped


def test_a_resume_says_when_the_server_does_not_start(qapp, world):
    tab = _Tab()
    world.tabs = [tab]
    _paused(qapp, world)
    starts = len(_Init.made)
    world.window._ADB_RETRY_MS = 20
    _Init.answer = (False, "adb.exe is damaged")
    assert _resumed(qapp, world) == {"paused": False, "server": False,
                                     "error": "adb.exe is damaged"}
    assert len(_Init.made) == starts + 1 + world.window._ADB_RETRIES  # every try was made
    assert tab.calls[-1] == "go on: False"  # the tab offers Reconnect
    assert tab.calls.count("go on: False") == 1
    # from here on nothing starts a server by itself: the poll only listens
    world.window._poll = None
    world.window._poll_devices()
    assert _Poll.made[-1] is True


def test_a_first_start_that_fails_keeps_the_tabs_for_the_next_one(qapp, world):
    """The retry that worked 5 s later found no tab to bring back."""
    tab = _Tab()
    world.tabs = [tab]
    _paused(qapp, world)
    world.window._ADB_RETRY_MS = 200
    _Init.answer = (False, "not yet")
    ticket = world.pause.resume()
    assert _pump(qapp, lambda: world.window._adb_state == "unavailable")
    assert not ticket.done and not tab.calls[-1].startswith("go on")
    _Init.answer = (True, "up")
    assert _pump(qapp, lambda: ticket.done)
    assert ticket.result["server"] is True and tab.calls[-1] == "go on: True"


def test_a_server_somebody_else_started_releases_the_tabs_too(qapp, world):
    tab = _Tab()
    world.tabs = [tab]
    _paused(qapp, world)
    world.window._ADB_RETRY_MS = 60_000
    _Init.answer = (False, "not yet")
    ticket = world.pause.resume()
    assert _pump(qapp, lambda: world.window._adb_state == "unavailable")
    world.window._on_devices([])  # the tracker hears a server
    assert ticket.done and ticket.result["server"] is True
    assert tab.calls[-1] == "go on: True"


@pytest.mark.parametrize("shared, owned, exe, said", [
    (True, "C:/t/adb.exe", "C:/t/adb.exe", "shared"),
    (False, None, "C:/other/adb.exe", "other"),
])
def test_a_server_that_is_not_ours_to_stop_is_reported(qapp, world, shared, owned, exe, said):
    world.shared, world.owned, world.exe = shared, owned, exe
    world.others = [{"pid": 41, "name": "adb.exe", "path": exe}]
    answer = _paused(qapp, world)
    assert answer["server"] == said and answer["running"] == world.others
    assert world.kills == [] and answer["paused"] is True
    assert "adb.exe (41)" in world.logged[-1]


def test_a_server_an_earlier_adbcentral_left_running_is_stopped(qapp, world):
    """Settings › Startup leaves the server running on exit (the default): the
    next ADB Central did not start it, yet it runs from its tools folder."""
    world.owned = None
    world.exe = os.path.join(tools.managed_tools_dir(), "platform-tools", "adb.exe")
    assert _paused(qapp, world)["server"] == "stopped"
    assert world.kills == [world.exe]


def test_twice_is_fine_and_reads_what_runs_again(qapp, world):
    world.others = [{"pid": 9, "name": "scrcpy.exe", "path": "x"}]
    said = []
    world.pause.paused.connect(said.append)
    host_pause._GONE_S, gone = 0.1, host_pause._GONE_S
    try:
        assert len(_paused(qapp, world, "one")["running"]) == 1
    finally:
        host_pause._GONE_S = gone
    world.others = []
    again = _paused(qapp, world, "two", 50)
    assert again["running"] == [] and again["reason"] == "two" and again["timeout_s"] == 50
    assert len(world.kills) == 1 and len(said) == 1
    assert adbproc.paused() == "ADB Central is paused: two"


def test_two_requests_at_once_get_the_same_pause(qapp, world):
    first, second = world.pause.pause("a"), world.pause.pause("b")
    assert _pump(qapp, lambda: first.done and second.done)
    assert first.result == second.result and first.result["reason"] == "b"
    assert len(world.kills) == 1


def test_resuming_without_a_pause_is_fine(qapp, world):
    assert _pump(qapp, lambda: world.window._adb_state == "ready")
    starts = len(_Init.made)
    assert _resumed(qapp, world) == {"paused": False, "server": True, "error": ""}
    assert len(_Init.made) == starts


# ---- recordings and screens --------------------------------------------------------
def test_a_recording_is_finished_before_anything_is_cut(qapp, world):
    panel = _Panel(world.window, recording=True)
    panel.closes_at_once = False
    world.panels, world.tabs = [panel], [_Tab()]
    ticket = world.pause.pause("x")
    _pump(qapp, lambda: False, 0.4)
    assert panel.calls == ["recording finished", "stop"]
    # the server and the tab's connection are still there: the file is pulled
    assert not ticket.done and world.kills == [] and adbproc.paused() is None
    assert world.tabs[0].calls == ["cancel"]
    panel.busy = False
    assert _pump(qapp, lambda: ticket.done)
    assert ticket.result["paused"] and len(world.kills) == 1


def test_a_recording_that_takes_too_long_fails_the_pause_and_nothing_is_lost(qapp, world):
    world.pause.QUIET_S = 0.3
    panel = _Panel(world.window, recording=True)
    panel.closes_at_once = False
    world.panels, world.tabs = [panel], [_Tab()]
    said = []
    world.pause.paused.connect(said.append)
    ticket = world.pause.pause("x")
    assert _pump(qapp, lambda: ticket.done)
    assert "could not pause: a screen or a recording is still being closed" in ticket.error
    assert world.kills == [] and said == [] and adbproc.paused() is None
    assert not world.pause.active
    assert _pump(qapp, lambda: world.window._adb_state == "ready")
    assert world.window._timer.isActive()


def test_embedded_screens_start_again_once_their_device_is_back(qapp, world):
    world.pause._screens_timer.setInterval(10)
    inside = _Panel(world.window, display=2)
    separate = _Panel(world.window, serial="S2", embed=False)
    world.panels = [inside, separate]
    _paused(qapp, world)
    _resumed(qapp, world)
    world.window._live_devices = []
    _pump(qapp, lambda: False, 0.2)
    assert inside.calls == ["stop"]  # its device is not there yet
    world.window._live_devices = [Device(serial="S1", state="device"),
                                  Device(serial="S2", state="device")]
    assert _pump(qapp, lambda: len(inside.calls) == 2)
    assert inside.calls[1] == ("start", {"display_id": 2, "embed": None})  # not as a recording
    _pump(qapp, lambda: False, 0.1)
    assert separate.calls == ["stop"]
    assert not world.pause._screens_timer.isActive()


def test_a_screen_still_closing_when_the_pause_ends_starts_again(qapp, world):
    """It was dropped: active, as MirrorPanel is while its scrcpy closes."""
    world.pause._screens_timer.setInterval(10)
    panel = _Panel(world.window)
    world.panels = [panel]
    _paused(qapp, world)
    panel.busy = True  # (a pause given up early: its scrcpy has yet to go)
    _resumed(qapp, world)
    world.window._live_devices = [Device(serial="S1", state="device")]
    _pump(qapp, lambda: False, 0.1)
    assert panel.calls == ["stop"] and world.pause._screens
    panel.busy = False
    assert _pump(qapp, lambda: len(panel.calls) == 2)
    assert panel.calls[1][0] == "start"


def test_it_waits_for_the_hourly_update_but_not_for_ever(qapp, world):
    leave = threading.Event()
    worker = mw.FunctionThread(lambda: leave.wait(20))
    world.window._tools_auto = worker
    world.pause.QUIET_S = 0.6
    worker.start()
    try:
        ticket = world.pause.pause("x")
        _pump(qapp, lambda: False, 0.3)
        assert not ticket.done and world.kills == []
        assert _pump(qapp, lambda: ticket.done)
        assert ticket.result["paused"]  # (the shut gate keeps it from replacing a file)
    finally:
        leave.set()
        worker.wait(5000)


def test_servers_it_started_on_other_ports_stop_and_come_back(qapp, world, monkeypatch):
    stopped, started = [], []
    real_kill = tools.kill_adb_server
    monkeypatch.setattr(tools, "started_ports", lambda: [5037, 5040, 5041])
    monkeypatch.setattr("adbcentral.devices.server_is_shared", lambda port=5037, *a: port == 5041)
    monkeypatch.setattr(tools, "is_adb_server_alive",
                        lambda *a, port=5037, **k: port not in stopped)
    monkeypatch.setattr(tools, "kill_adb_server",
                        lambda adb, port: (stopped.append(port), real_kill(adb, port)))
    monkeypatch.setattr(tools, "ensure_adb_server",
                        lambda adb=None, timeout=15, port=5037: started.append(port) or True)
    assert _paused(qapp, world)["server"] == "stopped"
    assert stopped == [5037, 5040]  # the shared one is left alone
    _resumed(qapp, world)
    assert _pump(qapp, lambda: started == [5040])


def test_a_server_another_program_starts_again_is_said(qapp, world, monkeypatch):
    """An ADB Central before 1.3.0 knows nothing of the pause."""
    monkeypatch.setattr(host_pause, "_WATCH_S", 3.0)
    threading.Timer(0.8, lambda: setattr(world, "alive", True)).start()
    world.others = []
    ticket = world.pause.pause("x")
    assert _pump(qapp, lambda: world.kills)
    world.others = [{"pid": 12, "name": "adb.exe", "path": "C:/t/adb.exe"}]
    assert _pump(qapp, lambda: ticket.done)
    assert ticket.result["server"] == "other" and ticket.result["running"] == world.others
    assert len(world.kills) == 1


def test_closing_in_the_middle_of_a_pause_still_stops_the_server(monkeypatch):
    import logging

    from adbcentral.gui import app

    ran = []
    monkeypatch.setattr(app, "_stop_owned_adb_server", lambda log: ran.append(adbproc.paused()))
    adbproc.pause("x", wait=0)
    try:
        app._stop_adb_server(logging.getLogger("test"))
    finally:
        adbproc.resume()
    assert ran == [None]  # its kill-server may run


# ---- it always ends ----------------------------------------------------------------
def test_a_pause_nobody_ends_ends_by_itself(qapp, world):
    back = []
    world.pause.resumed.connect(back.append)
    _paused(qapp, world, "x", 0.2)
    assert _pump(qapp, lambda: back)
    assert back[0]["why"] == "timeout" and adbproc.paused() is None
    assert _pump(qapp, lambda: world.window._adb_state == "ready")


@pytest.mark.parametrize("broken", ["running_tools", "kill_adb_server"])
def test_a_step_that_fails_fails_the_pause_and_puts_everything_back(
        qapp, world, monkeypatch, broken):
    tab = _Tab()
    world.tabs = [tab]

    def fail(*_a, **_k):
        raise OSError("no such luck")

    monkeypatch.setattr(tools, broken, fail)
    ticket = world.pause.pause("x")
    assert _pump(qapp, lambda: ticket.done)
    assert ticket.result is None and "could not pause: no such luck" in ticket.error
    assert adbproc.paused() is None and not world.pause.active
    assert _pump(qapp, lambda: tab.calls[-1] == "go on: True")


def test_processes_that_cannot_be_read_are_not_reported_as_none(qapp, world):
    world.others = None
    ticket = world.pause.pause("x")
    assert _pump(qapp, lambda: ticket.done)
    assert "did not say which processes run" in ticket.error and not world.pause.active


def test_a_worker_that_never_comes_back_does_not_leave_the_window_paused(
        qapp, world, monkeypatch):
    leave = threading.Event()
    monkeypatch.setattr(scrcpy, "stop_all", lambda **k: leave.wait(20))
    world.pause._watchdog.setInterval(300)
    ticket = world.pause.pause("x")
    try:
        assert _pump(qapp, lambda: ticket.done)
        assert "did not stop in time" in ticket.error
        assert adbproc.paused() is None and not world.pause.active
    finally:
        leave.set()
    _pump(qapp, lambda: False, 0.4)
    # back after all, long after the pause was given up: it stops no server
    assert world.kills == [] and not world.pause.active and adbproc.paused() is None


def test_a_resume_in_the_middle_of_a_pause_wins(qapp, world, monkeypatch):
    inside, leave = threading.Event(), threading.Event()

    def stop_all(**_k):
        inside.set()
        leave.wait(20)

    monkeypatch.setattr(scrcpy, "stop_all", stop_all)
    ticket = world.pause.pause("x")
    assert _pump(qapp, inside.is_set)
    resume = world.pause.resume()
    _pump(qapp, lambda: False, 0.1)
    assert not resume.done  # the worker is still ending things
    leave.set()
    assert _pump(qapp, lambda: resume.done and ticket.done)
    assert "resumed before" in ticket.error and resume.result["paused"] is False
    assert world.kills == [] and adbproc.paused() is None and not world.pause.active


def test_a_pause_after_such_a_resume_pauses_after_all(qapp, world, monkeypatch):
    inside, leave = threading.Event(), threading.Event()

    def stop_all(**_k):
        inside.set()
        leave.wait(20)

    monkeypatch.setattr(scrcpy, "stop_all", stop_all)
    first = world.pause.pause("one")
    assert _pump(qapp, inside.is_set)
    resume = world.pause.resume()
    second = world.pause.pause("two")
    leave.set()
    assert _pump(qapp, lambda: first.done and second.done and resume.done)
    assert second.result["paused"] is True and second.result["reason"] == "two"
    assert "paused again" in resume.error and world.pause.state == "paused"


def test_a_request_that_gave_up_leaves_no_pause_behind(qapp, world):
    ticket = world.pause.pause("x")
    assert _pump(qapp, lambda: ticket.done)
    world.pause.give_up(ticket)
    assert not world.pause.active and adbproc.paused() is None


def test_it_waits_for_a_restart_under_way(qapp, world, monkeypatch):
    busy = [True]
    monkeypatch.setattr(mw.MainWindow, "_server_worker_running", lambda self: busy[0])
    ticket = world.pause.pause("x")
    _pump(qapp, lambda: False, 0.3)
    assert not ticket.done and world.kills == []
    busy[0] = False
    assert _pump(qapp, lambda: ticket.done) and ticket.result["paused"]


def test_the_window_closes_while_paused(qapp, world):
    _paused(qapp, world)
    late = world.pause.pause("again")
    world.window.close()
    assert late.done and "closing" in late.error
    assert world.pause.resume().error == "ADB Central is closing"
    assert not world.pause._expiry.isActive()
    with pytest.raises(OSError):  # and the way out starts no adb
        adbproc.popen(["adb", "devices"])


# ---- through the API -----------------------------------------------------------------
@pytest.fixture
def api(qapp, world, monkeypatch):
    from adbcentral.gui import device_tab

    monkeypatch.setattr(device_tab, "DeviceTab", _Tab)
    made = control_api.ControlApi(world.window, token="secret")
    made.start()
    yield made
    made.stop()


def _do(qapp, fn):
    """*fn* on another thread, as the host's, while the window's runs."""
    box = {}

    def go():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc

    thread = threading.Thread(target=go)
    thread.start()
    assert _pump(qapp, lambda: not thread.is_alive(), 30)
    if "error" in box:
        raise box["error"]
    return box["value"]


def test_a_host_pauses_and_resumes_over_the_api(qapp, world, api):
    client = embed.Client(api.port, "secret")
    assert _do(qapp, client.info)["paused"] is False
    answer = _do(qapp, lambda: client.pause("replacing scrcpy", timeout_s=90))
    assert answer["paused"] is True and answer["running"] == [] and answer["timeout_s"] == 90
    info = _do(qapp, client.info)
    assert info["paused"] is True and info["pause_reason"] == "replacing scrcpy"
    for ask in (lambda: client.call("S1", "shell", "ls"), lambda: client.open("S9")):
        with pytest.raises(embed.ADBCentralError, match="paused: replacing scrcpy") as caught:
            _do(qapp, ask)
        assert caught.value.status == 409
    assert _do(qapp, client.resume) == {"paused": False, "server": True, "error": ""}
    info = _do(qapp, client.info)
    assert info["paused"] is False and info["pause_reason"] == ""
    events = [e for e in _do(qapp, lambda: client.poll_events(0, 0))[0]
              if e["type"] in ("paused", "resumed")]
    assert [e["type"] for e in events] == ["paused", "resumed"]
    assert events[0]["reason"] == "replacing scrcpy" and events[0]["server"] == "stopped"
    assert events[1]["why"] == "request"


@pytest.mark.parametrize("body", [{"timeout_s": 0}, {"timeout_s": "9"}, {"timeout_s": True},
                                  {"reason": 5}, {"why": "x"}, {"timeout_s": 1e9}])
def test_a_wrong_pause_is_a_400(qapp, world, api, body):
    client = embed.Client(api.port, "secret")
    with pytest.raises(embed.ADBCentralError) as caught:
        _do(qapp, lambda: client.request("POST", "/pause", body))
    assert caught.value.status == 400 and not world.pause.active


def test_a_request_that_runs_out_of_time_takes_its_pause_along(qapp, world, api):
    panel = _Panel(world.window)
    panel.closes_at_once = False
    world.panels = [panel]
    api.PAUSE_WAIT_S = 0.3
    client = embed.Client(api.port, "secret")
    with pytest.raises(embed.ADBCentralError) as caught:
        _do(qapp, lambda: client.pause("x"))
    assert caught.value.status == 504
    assert _pump(qapp, lambda: not world.pause.active) and adbproc.paused() is None


def test_a_window_too_busy_to_hear_the_request_does_not_pause_later(qapp, world, api):
    api.UI_TIMEOUT_S = 0.2
    box = {}

    def go():
        try:
            embed.Client(api.port, "secret").pause("x")
        except embed.ADBCentralError as exc:
            box["status"] = exc.status

    thread = threading.Thread(target=go)
    thread.start()
    thread.join(10)  # the window's thread runs nothing meanwhile
    assert box["status"] == 504
    _pump(qapp, lambda: False, 0.3)
    assert not world.pause.active and world.kills == []


def test_a_waiting_host_hears_why_the_window_closes(qapp, world, api):
    client = embed.Client(api.port, "secret")
    last = _do(qapp, client.info)["events"]
    box = {}
    thread = threading.Thread(target=lambda: box.update(events=client.poll_events(last, 20)[0]))
    thread.start()
    time.sleep(0.2)
    world.window._close_reason = "update"
    world.window.close()
    api.stop()  # the process ends right after this: the answer has gone by then
    thread.join(0.5)
    assert not thread.is_alive()
    said = [e for e in box["events"] if e["type"] == "closing"]
    assert len(said) == 1 and said[0]["reason"] == "update"


def test_plain_http_pauses_too(qapp, world, api):
    """Any language: plain HTTP, no Python client."""
    def ask():
        req = urllib.request.Request(
            f"http://127.0.0.1:{api.port}/v1/pause", method="POST",
            data=json.dumps({"reason": "raw"}).encode(),
            headers={"Authorization": "Bearer secret", "Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=20) as resp:
            return json.loads(resp.read())

    answer = _do(qapp, ask)
    assert answer["ok"] is True and answer["result"]["paused"] is True
