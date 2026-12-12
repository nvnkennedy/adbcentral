"""A host that closes, or hangs, and the screens it is told about.

Closing ends ADB Central whatever is open in it, and not before a recording
is saved; a host whose window hangs never makes ADB Central wait for it."""
import os
import sys
import threading
import time
import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QDialog, QWidget  # noqa: E402

from adbcentral import embed  # noqa: E402
from adbcentral.gui import control_api, device_tab, embedding, screen_registry  # noqa: E402
from adbcentral.results import OperationResult  # noqa: E402

from test_control_api import _ask, _Tab, _Window  # noqa: E402
from test_embedding_process import _env  # noqa: E402


class _Stubborn(QDialog):
    """A dialog that does not let itself be closed (a running task's)."""

    def closeEvent(self, event):  # noqa: N802
        event.ignore()

    def reject(self):
        pass


def _run(qapp, limit_ms=8000):
    """Run the event loop; 99 when nothing ended it in time.  (A timer of its
    own, stopped again: left over, it ended the loop of a later test.)"""
    limit = QTimer()
    limit.setSingleShot(True)
    limit.timeout.connect(lambda: qapp.exit(99))
    limit.start(limit_ms)
    try:
        return qapp.exec()
    finally:
        limit.stop()


class _Main(QWidget):
    def __init__(self):
        super().__init__()
        self.closes = 0

    def closeEvent(self, event):  # noqa: N802
        self.closes += 1
        self._closing = True
        event.accept()


def test_a_vanished_host_ends_it_with_a_modal_dialog_open(qapp):
    from adbcentral.gui.app import _close_for_host

    window = _Main()
    window.show()
    dialog = _Stubborn(window)
    QTimer.singleShot(50, lambda: _close_for_host(window))
    result = []
    QTimer.singleShot(0, lambda: result.append(dialog.exec()))
    assert _run(qapp) == 0  # (99: the dialog had called the quit off)
    assert result and window.closes == 1 and window._close_reason == "host_closed"
    dialog.deleteLater()
    window.deleteLater()


def test_the_end_waits_for_a_window_that_is_saving(qapp):
    """The host quits ADB Central, then destroys its area while a recording
    is still being saved: that must not cut the recording short."""
    window = _Main()
    window._closing = window._tearing_down = True  # inside its closeEvent
    started = time.monotonic()
    embedding.close_window(window, "host_closed")
    QTimer.singleShot(400, lambda: setattr(window, "_tearing_down", False))
    assert _run(qapp) == 0
    # (a Qt timer may fire up to 5 % early)
    assert time.monotonic() - started >= 0.37 and window.closes == 0
    window.deleteLater()


def _without_adb(monkeypatch):
    """No adb for the process to find: not on PATH, not in an Android SDK."""
    monkeypatch.setenv("PATH", "")
    for name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        monkeypatch.delenv(name, raising=False)


def test_the_real_process_pauses_resumes_and_quits_while_paused(tmp_path, monkeypatch):
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(embed, "command",
                        lambda exe=None: [sys.executable, "-m", "adbcentral.gui.app"])
    # a port of its own: never this PC's real adb server
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "59371")
    _without_adb(monkeypatch)
    tadb = embed.launch(None, timeout=120)
    try:
        answer = tadb.pause("replacing adb", timeout_s=60)
        assert answer["paused"] is True and answer["server"] == "none"
        assert tadb.info()["paused"] is True and tadb.info()["screens"] == []
        assert tadb.resume()["paused"] is False
        assert tadb.info()["paused"] is False
        tadb.pause()
        seen = []
        last = tadb.info()["events"]
        waiting = threading.Thread(target=lambda: seen.extend(tadb.poll_events(last, 30)[0]))
        waiting.start()
        time.sleep(0.3)
    finally:
        tadb.close(timeout=60)
    waiting.join(10)
    assert [e["reason"] for e in seen if e["type"] == "closing"] == ["quit"]
    assert tadb.process.wait(timeout=60) == 0


def test_two_real_ones_pause_and_go_on_together(tmp_path, monkeypatch):
    """The user's own window beside the one in a host program."""
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(embed, "command",
                        lambda exe=None: [sys.executable, "-m", "adbcentral.gui.app"])
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "59372")  # never this PC's adb server
    _without_adb(monkeypatch)
    made = []

    def reason(central):
        info = central.info()
        return info["pause_reason"] if info["paused"] else None

    def becomes(central, wanted):
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if reason(central) == wanted:
                return True
            time.sleep(0.1)
        return False

    try:
        for _ in range(2):
            made.append(embed.launch(None, timeout=120))
        one, two = made
        assert one.pause("replacing adb")["paused"] is True
        assert becomes(two, "replacing adb")
        with pytest.raises(embed.ADBCentralError, match="another ADB Central") as caught:
            two.resume()
        assert caught.value.status == 409 and reason(two) == "replacing adb"
        one.resume()
        assert becomes(two, None) and reason(one) is None
        # the one that paused crashes: the other one goes on all the same
        one.pause("again")
        assert becomes(two, "again")
        os.kill(one.pid, 9 if os.name != "nt" else 15)
        assert becomes(two, None)
    finally:
        for central in made:
            central.close(timeout=60)


# ---- a host that hangs ---------------------------------------------------------------
class _Hidden:
    """A window that is never shown, on a thread that takes no messages."""

    def __init__(self):
        self.ready, self.leave = threading.Event(), threading.Event()
        self.hwnd = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        assert self.ready.wait(5) and self.hwnd

    def _run(self):
        import ctypes
        from ctypes import wintypes

        u = ctypes.WinDLL("user32")
        u.CreateWindowExW.restype = wintypes.HWND
        u.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID)
        u.DestroyWindow.argtypes = (wintypes.HWND,)
        self.hwnd = u.CreateWindowExW(0, "STATIC", "host", 0x80000000, 0, 0, 10, 10,
                                      None, None, None, None)
        self.ready.set()
        self.leave.wait(30)
        u.DestroyWindow(self.hwnd)

    def close(self):
        self.leave.set()
        self.thread.join(5)


@pytest.fixture
def hung():
    made = _Hidden()
    yield made
    made.close()


@pytest.mark.skipif(os.name != "nt", reason="window handles are Windows'")
def test_a_hung_host_is_noticed_in_a_moment_and_not_asked_again_at_once(hung, monkeypatch):
    assert embedding.host_answers(hung.hwnd) is False
    assert embedding._silent_until[hung.hwnd] > 0
    monkeypatch.setitem(embedding._silent_until, hung.hwnd, time.monotonic() + 600)
    monkeypatch.setattr(embedding, "_HOST_ANSWER_MS", 60_000)
    started = time.monotonic()
    assert embedding.host_answers(hung.hwnd) is False  # known: not asked
    assert time.monotonic() - started < 30
    hung.close()
    assert embedding.host_answers(hung.hwnd) is True  # gone: nothing waits on it


@pytest.mark.skipif(os.name != "nt", reason="window handles are Windows'")
def test_a_dialog_gets_a_hung_host_as_owner_without_waiting_for_it(qapp, hung):
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32")
    u.CreateWindowExW.restype = wintypes.HWND
    u.DestroyWindow.argtypes = (wintypes.HWND,)
    box = u.CreateWindowExW(0, "STATIC", "box", 0x80000000, 0, 0, 10, 10, None, None, None, None)
    done = []
    try:
        started = time.monotonic()
        done.append(embedding.own_by(box, hung.hwnd))
        assert embedding.host_client_size(hung.hwnd) == (10, 10)
        assert time.monotonic() - started < 15
    finally:
        u.DestroyWindow(box)
    assert done == [True]


@pytest.fixture
def api(qapp, monkeypatch):
    monkeypatch.setattr(device_tab, "DeviceTab", _Tab)
    window = _Window()
    made = control_api.ControlApi(window, token="secret")
    made.start()
    yield made
    made.stop()
    window.deleteLater()


def test_the_keyboard_is_not_taken_from_a_host_that_hangs(qapp, api, monkeypatch):
    monkeypatch.setattr(embedding, "_ACTIVE", embedding.EmbedOptions(parent=77))
    monkeypatch.setattr(embedding, "host_answers", lambda hwnd: hwnd != 77)
    taken = []
    monkeypatch.setattr(api.window, "activateWindow", lambda: taken.append(1), raising=False)
    status, body = _ask(qapp, api, "POST", "/v1/focus", {})
    assert status == 200 and body["result"]["focused"] is False and taken == []


# ---- the screens a host is told about ------------------------------------------------------
class _Session:
    def __init__(self, pid, code=None, error=None):
        self.pid, self.code, self.error = pid, code, error

    @property
    def running(self):
        return self.code is None

    def outcome(self):
        return {"exit_code": self.code, "error": self.error, "kind": None, "output": ""}


class _Panel(QWidget):
    def __init__(self, parent, serial, session):
        super().__init__(parent)
        self.handler = types.SimpleNamespace(serial=serial)
        self._scrcpy, self._screencap = session, None
        self._child_hwnd = self._separate_hwnd = None
        self._embed_on = True

    def holds_screen(self):
        return self._scrcpy is not None


@pytest.fixture
def registry(qapp, monkeypatch):
    made = screen_registry.ScreenRegistry()
    monkeypatch.setattr(screen_registry, "_REGISTRY", made)
    return made


def _screen_events(api):
    return [e for e in api.events.after(0)[0] if e["type"].startswith("screen_")]


def _facts(event):
    return {k: v for k, v in event.items() if k not in ("id", "time", "type")}


def test_a_screen_is_told_from_its_window_to_its_end(qapp, api, registry):
    tab = _Tab("S1")
    tab.inner.setParent(tab)
    api.window.add_tab(tab, "S1")
    session = _Session(4711)
    panel = _Panel(tab._subtabs["controls"], "S1", session)
    registry.hold(("S1", 2), panel)
    api._notice()
    if os.name == "nt":
        assert _screen_events(api) == []  # scrcpy's window is not up yet
    panel._child_hwnd = 990
    api._notice()
    api._notice()
    record = {"serial": "S1", "display": 2, "pid": 4711, "window": 990, "embedded": True,
              "page": "controls"}
    _status, body = _ask(qapp, api, "GET", "/v1/info")
    assert body["result"]["screens"] == [record]
    assert body["result"]["api_version"] == 1
    if os.name == "nt":
        assert [_facts(e) for e in _screen_events(api)] == [record]
    # stopped: told once scrcpy has really ended
    panel._scrcpy = None
    api._notice()
    assert len(_screen_events(api)) == 1
    session.code = 0
    api._notice()
    ended = _screen_events(api)[-1]
    assert ended["type"] == "screen_ended"
    assert _facts(ended) == dict(record, exit_code=0, reason="stopped")
    api._notice()
    assert len(_screen_events(api)) == 2


def test_a_screen_that_failed_says_why(qapp, api, registry):
    session = _Session(5)
    panel = _Panel(api.window, "S2", session)
    panel._embed_on, panel._separate_hwnd = False, 31
    registry.hold(("S2", 0), panel)
    api._notice()
    started = _screen_events(api)[0]
    assert started["window"] == 31 and started["embedded"] is False
    assert started["page"] == "screens"
    session.code, session.error, panel._scrcpy = 2, "Device disconnected", None
    api._notice()
    ended = _screen_events(api)[-1]
    assert ended["exit_code"] == 2 and ended["reason"] == "Device disconnected"


# ---- the tab leaves a dead server to the window ---------------------------------------------
def test_a_lost_shell_starts_no_adb_server_of_its_own(monkeypatch):
    from adbcentral import tools

    asked = []
    handler = types.SimpleNamespace(config=types.SimpleNamespace(adb_server_port=5037),
                                    get_state=lambda: asked.append(1) or "device")
    monkeypatch.setattr(tools, "is_adb_server_alive", lambda **kw: False)
    assert device_tab._state_if_served(handler) is None and asked == []
    monkeypatch.setattr(tools, "is_adb_server_alive", lambda **kw: True)
    assert device_tab._state_if_served(handler) == "device"


def test_a_device_command_a_pause_ended_is_a_409(qapp, api, monkeypatch):
    api.window.host_pause = types.SimpleNamespace(
        active=False, state="running", reason="x", text="ADB Central is paused: x")

    class Handler:
        config = types.SimpleNamespace(target="S1")

        def shell(self, command, *, safe=None):
            api.window.host_pause.active = True  # the pause came meanwhile
            return OperationResult(success=False, action="shell", error=OSError("killed"))

    tab = _Tab("S1")
    tab.handler = Handler()
    api.window.add_tab(tab, "S1")
    status, body = _ask(qapp, api, "POST", "/v1/device",
                        {"serial": "S1", "method": "shell", "args": ["ls"]})
    assert status == 409 and "paused: x" in body["error"]
