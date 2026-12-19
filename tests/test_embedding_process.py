"""ADB Central started for another program: the real process, and the Qt widget.

The process runs off screen (Qt's offscreen platform) with downloads turned
off; it needs no device.  The widget is shown an ADB Central that only pretends.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("PySide6")

from adbcentral import embed  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _AdbServerOfThisPC:
    """A stand-in for the adb server this PC's environment names: it counts
    who connects (a real one would show them the developer's own phone)."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.reached = 0
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.reached += 1
            conn.close()

    def close(self):
        self.sock.close()


def _adb_of_this_pc(tmp_path, monkeypatch):
    """What a developer's PC, or GitHub's runner, has: an adb in its Android
    SDK (ANDROID_HOME) and an adb server on the port its environment names.
    Returns the file the stand-in adb writes its calls to (None where it can't
    be made: Windows without pip's launcher) and the stand-in server."""
    import fakeadb

    sdk = tmp_path / "android-sdk"
    calls = None
    try:
        fakeadb.build(str(sdk / "platform-tools"))
    except RuntimeError:
        pass
    else:
        scenario = sdk / "scenario.json"
        scenario.write_text("[]", encoding="utf-8")
        calls = sdk / "calls.jsonl"
        monkeypatch.setenv("ADBCENTRAL_FAKE_ADB", str(scenario))
        monkeypatch.setenv("ANDROID_HOME", str(sdk))
    server = _AdbServerOfThisPC()
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", str(server.port))
    return calls, server


# The adb server port of the process this file starts: no adb server listens
# there (the process finds no adb to start one).
NO_ADB_SERVER_PORT = "59379"


def _env(home):
    """The process's environment, with a profile of its own in *home*.  Its
    settings neither ask GitHub for a newer version nor write the Desktop and
    Start-menu shortcuts: Windows finds those folders without the profile, and
    a test run pointed the developer's own shortcut at the copy under test.

    It has no adb and no adb server of this PC either: ``ADBCENTRAL_ADB``
    names a file that is not there, so no other adb is taken (not the
    Android SDK's, PATH's or winget's), and the adb server port is one of its
    own.  This suite's guards (conftest) hold only in pytest's own process."""
    folder = os.path.join(str(home), ".adbcentral")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as fh:
        json.dump({"auto_update": False, "make_shortcut_first_run": False}, fh)
    no_adb = os.path.join(str(home), "no-adb", "adb.exe" if os.name == "nt" else "adb")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ADBCENTRAL_AUTO_FETCH="0",
               HOME=str(home), USERPROFILE=str(home),
               ADBCENTRAL_ADB=no_adb, ANDROID_ADB_SERVER_PORT=NO_ADB_SERVER_PORT)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (ROOT, env.get("PYTHONPATH")) if p)
    return env


def test_a_real_adbcentral_answers_its_api_and_closes(tmp_path, monkeypatch):
    """... and reaches neither the adb nor the adb server of the PC it runs on:
    this suite's guards (conftest) hold only in pytest's own process.  GitHub's
    runner kept the adb server such a copy started; on a developer's PC it
    used the one there, with the developer's phone."""
    calls, server = _adb_of_this_pc(tmp_path, monkeypatch)
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(embed, "command", lambda exe=None: [sys.executable, "-m", "adbcentral.gui.app"])
    try:
        tadb = embed.launch(None, hide=("menubar", "log"), timeout=120)
        try:
            info = tadb.info()
            assert info["api_version"] == 1 and info["embedded"] is False and info["pid"] == tadb.pid
            assert tadb.ui()["menubar"] is False and tadb.set_ui(sidebar=False)["sidebar"] is False
            assert tadb.tabs() == []
            found, _last = tadb.poll_events(0, 0)
            assert found[0]["type"] == "ready"
        finally:
            tadb.close(timeout=60)
        assert tadb.process.wait(timeout=60) == 0 and not tadb.running()
    finally:
        server.close()
    assert server.reached == 0, "it reached the adb server this PC's environment names"
    if calls is not None:
        ran = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
        assert ran == [], "it ran this PC's adb"


_BUSY_AT_EXIT = """
import sys, time
from PySide6.QtCore import QThread
import adbcentral.gui.main_window as mw
from adbcentral.gui.qtutil import park_thread

class Busy(QThread):
    def run(self):
        time.sleep(30)

made = mw.MainWindow.__init__
def init(self, *args, **kwargs):
    made(self, *args, **kwargs)
    busy = Busy()
    park_thread(busy)  # as a closing window keeps its running workers
    busy.start()
mw.MainWindow.__init__ = init
import adbcentral.gui.app as app
raise SystemExit(app.main(sys.argv[1:]))
"""


def test_quitting_with_a_worker_still_running_ends_with_exit_code_0(tmp_path, monkeypatch):
    """Python's finalization ran PySide6's clean-up, which destroyed a QThread
    still running (adb starting, an update check), and Qt aborted the process
    (SIGABRT, 0xC0000409) instead of ending it with 0."""
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(embed, "command", lambda exe=None: [sys.executable, "-c", _BUSY_AT_EXIT])
    tadb = embed.launch(None, timeout=120)
    tadb.close(timeout=60)
    assert tadb.process.wait(timeout=60) == 0


# A save the user asked for just before quitting: it starts as the window
# closes and takes a moment, on a worker that outlives the window.
_SAVING_AT_EXIT = """
import os, sys, time
from PySide6.QtCore import QThread
import adbcentral.gui.main_window as mw
from adbcentral.gui.qtutil import park_thread

class Saving(QThread):
    def run(self):
        time.sleep(1.5)
        with open(os.environ["ADBCENTRAL_TEST_SAVED"], "w") as fh:
            fh.write("saved")

closing = mw.MainWindow.closeEvent
def close_event(self, event):
    saving = Saving()
    park_thread(saving)  # as write_file_async keeps its save
    saving.start()
    closing(self, event)
mw.MainWindow.closeEvent = close_event
import adbcentral.gui.app as app
raise SystemExit(app.main(sys.argv[1:]))
"""


def test_a_save_still_running_at_quit_is_finished_first(tmp_path, monkeypatch):
    """The process ended as soon as the window was gone, cutting off a save,
    a file transfer or a screenshot still being written; a worker that
    outlived the window now gets a few seconds to finish."""
    saved = tmp_path / "saved.txt"
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("ADBCENTRAL_TEST_SAVED", str(saved))
    monkeypatch.setattr(embed, "command", lambda exe=None: [sys.executable, "-c", _SAVING_AT_EXIT])
    tadb = embed.launch(None, timeout=120)
    tadb.close(timeout=60)
    assert tadb.process.wait(timeout=60) == 0
    assert saved.read_text(encoding="utf-8") == "saved"


@pytest.mark.skipif(os.name != "nt", reason="window handles are Windows'")
def test_a_window_that_is_not_there_is_said_in_the_handshake(tmp_path):
    handshake = tmp_path / "handshake.json"
    done = subprocess.run(
        [sys.executable, "-m", "adbcentral.gui.app", "--embed-into", "0x7FFFFFF0",
         "--api-port", "0", "--handshake-file", str(handshake)],
        env=_env(tmp_path), capture_output=True, timeout=120)
    assert done.returncode == 4
    said = json.loads(handshake.read_text(encoding="utf-8"))
    assert said["error"] == f"there is no window {0x7FFFFFF0} to go into"


def test_bad_options_end_before_any_window(qapp):
    from adbcentral.gui import app

    assert app.main(["--embed-into", "zero"]) == 2
    assert app.main(["--hide", "taskbar"]) == 2  # (toolbar and tree are parts since 7.0.0)


# ---- the Qt widget ------------------------------------------------------------------------
class _Pretend:
    """What launch() gives: an ADB Central that only pretends."""

    pid, window = 4242, 99

    def __init__(self):
        self.closed = False
        self.quit_asked = False

    def events(self):
        yield {"id": 1, "type": "device", "serial": "R58M1", "state": "device"}
        yield {"id": 2, "type": "closing"}

    def close(self, timeout=15.0):
        self.closed = True

    def quit(self):
        self.quit_asked = True


def _pump(qapp, until, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not until():
        qapp.processEvents()
        time.sleep(0.005)
    return until()


def test_the_widget_starts_adbcentral_inside_itself(qapp, monkeypatch):
    from adbcentral import embed_qt

    pretend = _Pretend()
    asked = []
    monkeypatch.setattr(embed_qt, "launch", lambda parent, **kw: asked.append((parent, kw)) or pretend)
    view = embed_qt.ADBCentralWidget(hide=("menubar",), autostart=False)
    seen = []
    view.started.connect(lambda: seen.append("started"))
    view.event_received.connect(lambda e: seen.append(e["type"]))
    view.finished.connect(lambda: seen.append("finished"))
    try:
        view.start()
        assert _pump(qapp, lambda: "finished" in seen)
        assert seen == ["started", "device", "closing", "finished"]
        assert asked == [(int(view.winId()), {"exe": None, "hide": ("menubar",), "timeout": 90.0,
                                              "layout": None, "theme": None, "hosting": "child"})]
        assert view.client is None  # it has closed
    finally:
        view.deleteLater()
        qapp.processEvents()


def test_the_widget_says_why_it_did_not_start(qapp, monkeypatch):
    from adbcentral import embed_qt

    def refuse(parent, **kw):
        raise embed.ADBCentralError("ADB Central was not up within 90 s")

    monkeypatch.setattr(embed_qt, "launch", refuse)
    view = embed_qt.ADBCentralWidget(autostart=False)
    failed = []
    view.failed.connect(failed.append)
    try:
        view.start()
        assert _pump(qapp, lambda: failed)
        assert failed == ["ADB Central was not up within 90 s"]
    finally:
        view.deleteLater()
        qapp.processEvents()


def test_the_widget_is_a_window_of_its_own_for_adbcentral(qapp):
    from PySide6.QtCore import Qt
    from adbcentral import embed_qt

    view = embed_qt.ADBCentralWidget(autostart=False)
    try:
        assert view.testAttribute(Qt.WA_NativeWindow)
        assert view.testAttribute(Qt.WA_DontCreateNativeAncestors)
        # (a signal called "event" hid QWidget.event and crashed the widget)
        assert callable(view.event) and not hasattr(type(view).event, "emit")
    finally:
        view.deleteLater()
        qapp.processEvents()


def test_the_widget_closes_adbcentral_when_the_program_quits(qapp, monkeypatch):
    from adbcentral import embed_qt

    pretend = _Pretend()
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.client = pretend
    try:
        view._on_quit()
        assert pretend.quit_asked and view._closed
    finally:
        view.client = None
        view.deleteLater()
        qapp.processEvents()


def test_the_widget_uses_the_qt_the_program_has():
    from adbcentral import embed_qt

    assert embed_qt.BINDING == "PySide6"  # imported by these tests already
    assert embed_qt.QtWidgets.__name__ == "PySide6.QtWidgets"


# ---- inside a host: ADB Central's own windows ------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="window owners are Windows'")
def test_a_dialog_gets_the_host_as_owner_and_adbcentral_keeps_its_notices():
    """A dialog with no owner went behind the host's window; a window made inside
    ADB Central told the host, and waited for it.  (Real windows: Qt's offscreen
    platform has no handles.)"""
    import ctypes
    from ctypes import wintypes

    from adbcentral.gui import embedding

    u = ctypes.windll.user32
    u.CreateWindowExW.restype = wintypes.HWND
    u.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
    u.GetWindow.restype = wintypes.HWND
    u.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    u.DestroyWindow.argtypes = (wintypes.HWND,)
    popup = 0x80000000  # WS_POPUP, never shown
    host = u.CreateWindowExW(0, "STATIC", "host", popup, 0, 0, 10, 10, None, None, None, None)
    box = u.CreateWindowExW(0, "STATIC", "box", popup, 0, 0, 10, 10, None, None, None, None)
    try:
        assert embedding.own_by(box, host) is True
        assert int(u.GetWindow(box, 4) or 0) == host  # GW_OWNER
        assert embedding.own_by(box, host) is False  # it has one now
        assert embedding.host_root(host) == host
        assert embedding.keep_to_itself(host) is True
        assert embedding.keep_to_itself(host) is False  # set already
    finally:
        u.DestroyWindow(box)
        u.DestroyWindow(host)


def test_detaching_a_signal_with_nothing_connected_writes_nothing(qapp):
    """Each worker detached before it was parked wrote "Failed to disconnect"
    to the output, though nothing had gone wrong."""
    import warnings

    from PySide6.QtCore import QObject, Signal

    from adbcentral.gui import app

    class Job(QObject):
        done = Signal()

    job = Job()
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        job.done.disconnect()
        assert any("Failed to disconnect" in str(w.message) for w in seen)  # PySide6 says it
        seen.clear()
        app._quiet_known_warnings()
        job.done.disconnect()
    assert not seen
