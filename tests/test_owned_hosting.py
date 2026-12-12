"""``--hosting owned``: ADB Central as a window of its own over the host's area.

Where the window goes is plain arithmetic, tested everywhere.  That Windows
really keeps the two programs' input apart, and how fast the window follows,
needs real windows: those tests open two tiny ones far off the screen, and run
only with ``ADBCENTRAL_REAL_SCREEN=1``.
"""
import json
import os
import subprocess
import sys
import threading
import time


import pytest

pytest.importorskip("PySide6")

from adbcentral import embed  # noqa: E402
from adbcentral.gui import embedding, owned_window  # noqa: E402
from adbcentral.gui.owned_window import Area, empty, intersect, layout  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _area(rect, seen=None):
    return Area(1, rect, seen or rect, True, True, (2, 1))


def test_it_fills_the_area():
    assert layout(_area((100, 50, 900, 650)), (600, 400)) == ((100, 50, 900, 650), None)


def test_an_area_smaller_than_the_minimum_cuts_the_rest_off():
    place, clip = layout(_area((100, 50, 400, 650)), (600, 400))
    assert place == (100, 50, 700, 650) and clip == (0, 0, 300, 600)


def test_what_the_hosts_window_cuts_off_is_not_shown():
    # scrolled: 80 px of the area are above its parent's edge
    place, clip = layout(_area((0, -80, 800, 520), (0, 0, 800, 520)), (1, 1))
    assert place == (0, -80, 800, 520) and clip == (0, 80, 800, 600)


def test_a_part_that_is_scrolled_away_is_empty():
    assert empty(intersect((0, 0, 10, 10), (20, 0, 30, 10)))
    assert intersect((0, 0, 10, 10), (5, -5, 30, 8)) == (5, 0, 10, 8)


def test_the_option_and_what_says_it(monkeypatch):
    options = embedding.parse(["--embed-into", "77", "--hosting", "owned"])
    assert options.hosting == "owned" and embedding.parse([]).hosting == "child"
    monkeypatch.setattr(embedding, "_ACTIVE", options)
    assert embedding.hosting() == "owned"
    monkeypatch.setattr(embedding, "_ACTIVE", embedding.EmbedOptions(hosting="owned"))
    assert embedding.hosting() == ""  # not in anybody's window
    with pytest.raises(SystemExit):
        embedding.parse(["--hosting", "other"])


def test_launch_passes_it_on_and_leaves_the_default_out(monkeypatch):
    started = []

    def popen(args, **kw):
        started.append(args)
        raise OSError("no")

    monkeypatch.setattr(embed.subprocess, "Popen", popen)
    for how in ({}, {"hosting": "child"}, {"hosting": "owned"}):
        with pytest.raises(embed.ADBCentralError):
            embed.launch(5, exe="x.exe", **how)
    assert ["--hosting" in args for args in started] == [False, False, True]
    assert started[2][started[2].index("--hosting") + 1] == "owned"
    with pytest.raises(ValueError):
        embed.launch(5, hosting="float")


# ---- real windows ----------------------------------------------------------------------
real = pytest.mark.skipif(
    os.name != "nt" or os.environ.get("ADBCENTRAL_REAL_SCREEN") != "1",
    reason="opens real (tiny, off-screen) windows: set ADBCENTRAL_REAL_SCREEN=1")

GUEST = """
import ctypes, sys, threading, time
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from adbcentral.gui import embedding

embedding.match_host_dpi(int(sys.argv[1]))  # (as app.main does)
app = QApplication([])
options = embedding.EmbedOptions(parent=int(sys.argv[1]), hosting=sys.argv[2])
window = QWidget()
window.setMinimumSize(20, 20)
holder = embedding.embedder(window, options)
holder.host_closed.connect(lambda: (print("host closed", flush=True), app.exit(0)))
assert holder.attach()
dialogs = []

class Relay(QObject):
    said = Signal(str)

def do(line):
    word, _, value = line.partition(" ")
    if word == "focus":
        ctypes.windll.user32.SetFocus(int(window.winId()))
    elif word == "dialog":
        dialogs.append(QDialog(window)); dialogs[-1].move(-4000, -4000); dialogs[-1].show()
    print("ok", flush=True)
    if word == "hang":
        time.sleep(float(value))

relay = Relay()
relay.said.connect(do)
def read():
    for line in sys.stdin:
        relay.said.emit(line.strip())
threading.Thread(target=read, daemon=True).start()
print(int(window.winId()), flush=True)
app.exec()
"""


class Host:
    """The host: a top-level window, a frame in it and the area in that."""

    def __init__(self):
        self.u = u = owned_window._api()
        w, c = u.w, u.ctypes
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = (
            w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int,
            w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        u.DestroyWindow.argtypes = (w.HWND,)
        u.SetFocus.argtypes, u.SetFocus.restype = (w.HWND,), w.HWND
        u.GetFocus.restype = w.HWND
        self.root = self._make(0x80000000, None, (-4000, -4000, 300, 200))
        self.frame = self._make(0x50000000, self.root, (10, 10, 280, 180))
        self.area = self._make(0x50000000, self.frame, (0, 0, 200, 150))
        u.ShowWindow(self.root, 4)  # SW_SHOWNOACTIVATE
        self.guest = None

    def _make(self, style, parent, at):
        return self.u.CreateWindowExW(0x80, "STATIC", "host", style, *at, parent, None, None, None)

    def start(self, hosting):
        env = dict(os.environ, PYTHONPATH=ROOT)
        env.pop("QT_QPA_PLATFORM", None)
        self.guest = subprocess.Popen(
            [sys.executable, "-c", GUEST, str(self.area), hosting], env=env, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.lines = []
        threading.Thread(target=lambda: self.lines.extend(iter(self.guest.stdout.readline, "")),
                         daemon=True).start()
        self.hwnd = int(self.line(30))
        self.pump(0.3)

    def line(self, timeout=10):
        assert self.until(lambda: self.lines, timeout), "the guest said nothing"
        return self.lines.pop(0).strip()

    def say(self, text):
        self.guest.stdin.write(text + "\n")
        self.guest.stdin.flush()
        assert self.line() == "ok"

    def pump(self, seconds):
        self.until(lambda: False, seconds)

    def until(self, done, timeout=3.0):
        u, msg = self.u, self.u.w.MSG()
        end = time.monotonic() + timeout
        while True:
            while u.PeekMessageW(u.ctypes.byref(msg), None, 0, 0, 1):
                u.TranslateMessage(u.ctypes.byref(msg))
                u.DispatchMessageW(u.ctypes.byref(msg))
            if done():
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.001)

    def rect(self):
        rect = self.u.w.RECT()
        self.u.GetWindowRect(self.hwnd, self.u.ctypes.byref(rect))
        return rect.left, rect.top, rect.right, rect.bottom

    def in_place(self):
        return self.rect() == owned_window.read_area(self.area).rect

    def above(self, hwnd):
        """The windows in front of *hwnd*."""
        found = []
        while len(found) < 2000:
            hwnd = int(self.u.GetWindow(hwnd, 3) or 0)  # GW_HWNDPREV
            if not hwnd:
                break
            found.append(hwnd)
        return found

    def move(self, hwnd, x, y, width, height):
        self.u.SetWindowPos(hwnd, None, x, y, width, height, 0x0014)

    def close(self):
        for hwnd in (self.root,):
            self.u.DestroyWindow(hwnd)
        if self.guest is not None:
            try:
                self.guest.wait(10)
            except subprocess.TimeoutExpired:
                self.guest.kill()
                self.guest.wait(10)


@pytest.fixture
def host():
    made = Host()
    yield made
    made.close()


def _timed(action):
    started = time.monotonic()
    action()
    return time.monotonic() - started


@real
def test_an_owned_one_has_an_input_queue_of_its_own(host):
    u = host.u
    host.start("owned")
    mine = u.kernel.GetCurrentThreadId()
    its = u.GetWindowThreadProcessId(host.hwnd, None)
    assert int(u.GetWindow(host.hwnd, 4) or 0) == host.root
    # parting two queues succeeds only where they are one
    assert not u.AttachThreadInput(its, mine, False)
    assert u.AttachThreadInput(its, mine, True)
    # ... and joined by something else, the next look parts them
    host.pump(0.4)
    assert not u.AttachThreadInput(its, mine, False)


@real
@pytest.mark.parametrize("hosting, freezes", [("child", True), ("owned", False)])
def test_a_window_that_hangs_freezes_its_host_only_as_a_child(host, hosting, freezes):
    """What a click on the host's title bar does: it is raised and activated."""
    u = host.u
    other = host._make(0x80000000, None, (-4000, -4000, 50, 50))
    u.SetActiveWindow.argtypes = (u.w.HWND,)
    try:
        u.ShowWindow(other, 4)
        host.start(hosting)

        def raise_host():
            u.SetActiveWindow(other)
            u.SetWindowPos(other, None, 0, 0, 0, 0, 0x0013)
            u.SetWindowPos(host.root, None, 0, 0, 0, 0, 0x0013)
            u.SetActiveWindow(host.root)

        host.say("hang 4")
        time.sleep(1.0)  # (a hang a user notices, and clicks at)
        took = _timed(raise_host)
        print(f"{hosting}: raising the host took {took:.3f} s")
        assert took > 2.0 if freezes else took < 0.3
        if not freezes:
            assert _timed(lambda: (u.ShowWindow(host.root, 7), u.ShowWindow(host.root, 4))) < 0.3
            assert _timed(lambda: u.SetFocus(host.area)) < 0.3
            # and once it answers again it is the host's, and in front of it
            assert host.until(lambda: int(u.GetWindow(host.hwnd, 4) or 0) == host.root, 8)
            assert host.until(lambda: host.hwnd in host.above(host.root))
            assert host.until(lambda: bool(u.IsWindowVisible(host.hwnd))
                              and host.in_place())
            assert not u.AttachThreadInput(
                u.GetWindowThreadProcessId(host.hwnd, None), u.kernel.GetCurrentThreadId(), False)
    finally:
        u.DestroyWindow(other)


@real
def test_a_dialog_of_the_host_stays_in_front(host):
    u = host.u
    host.start("owned")
    dialog = host._make(0x80000000, host.root, (-3990, -3990, 80, 60))
    u.ShowWindow(dialog, 4)
    host.move(host.root, -3980, -3980, 300, 200)
    assert host.until(host.in_place)
    assert dialog in host.above(host.hwnd)


@real
def test_dialogs_of_an_owned_one_do_not_join_the_queues_again(host):
    host.start("owned")
    host.say("dialog")
    host.pump(0.4)
    host.u.SetFocus(host.root)
    host.say("focus")
    mine = host.u.kernel.GetCurrentThreadId()
    assert not host.u.AttachThreadInput(
        host.u.GetWindowThreadProcessId(host.hwnd, None), mine, False)
    host.say("hang 2")
    time.sleep(1.0)
    assert _timed(lambda: host.u.SetFocus(host.area)) < 0.3


@real
def test_an_owned_one_follows_the_area(host):
    u = host.u
    host.start("owned")
    assert host.until(host.in_place)
    assert int(u.GetWindow(host.hwnd, 4) or 0) == host.root  # its owner
    assert u.GetWindowLongPtrW(host.hwnd, -20) & 0x80  # no taskbar button
    assert not u.GetWindowLongPtrW(host.hwnd, -16) & 0x40000000  # no child
    lags = []
    for step in range(40):  # the host is dragged
        host.move(host.root, -4000 + step * 3, -4000 + step, 300, 200)
        started = time.perf_counter()
        assert host.until(host.in_place)
        lags.append((time.perf_counter() - started) * 1000)
    lags.sort()
    print("lag ms: " + json.dumps({"median": round(lags[20], 1), "max": round(lags[-1], 1)}))
    assert lags[20] < 60  # (the poll alone would be 120)
    host.move(host.area, 5, 5, 150, 100)
    assert host.until(host.in_place)

    def shown():
        return bool(u.IsWindowVisible(host.hwnd))

    u.ShowWindow(host.frame, 0)  # another tab page of the host
    assert host.until(lambda: not shown())
    u.ShowWindow(host.frame, 8)
    assert host.until(shown)
    u.ShowWindow(host.root, 7)  # minimised, without activating anything
    assert host.until(lambda: not shown())
    u.ShowWindow(host.root, 4)
    assert host.until(shown) and host.until(host.in_place)
    u.EnableWindow(host.root, False)  # under a modal dialog of the host
    assert host.until(lambda: not u.IsWindowEnabled(host.hwnd))
    u.EnableWindow(host.root, True)
    assert host.until(lambda: u.IsWindowEnabled(host.hwnd))
    # partly scrolled out of its frame: cut at the frame's edge
    host.move(host.area, 5, -40, 150, 100)
    assert host.until(host.in_place)
    box = u.w.RECT()
    assert host.until(lambda: u.GetWindowRgnBox(host.hwnd, u.ctypes.byref(box)) and box.top == 40)
    assert (box.left, box.right, box.bottom) == (0, 150, 100)


@real
def test_an_owned_one_ends_calmly_with_its_host(host):
    host.start("owned")
    host.u.DestroyWindow(host.root)
    started = time.monotonic()
    assert host.until(lambda: host.guest.poll() is not None, 10)
    print(f"ended {time.monotonic() - started:.2f} s after the host, code {host.guest.returncode}")
    assert host.guest.returncode == 0 and "host closed\n" in host.lines


@real
def test_the_whole_app_lives_in_it_and_ends_with_the_host(host, tmp_path, monkeypatch):
    from test_embedding_process import _env

    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("QT_QPA_PLATFORM")
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "59371")  # never this PC's adb server
    monkeypatch.setenv("PATH", os.path.join(os.environ["SystemRoot"], "System32"))
    monkeypatch.setattr(embed, "command",
                        lambda exe=None: [sys.executable, "-m", "adbcentral.gui.app"])
    host.move(host.root, -9000, -9000, 1200, 800)
    host.move(host.frame, 0, 0, 1200, 800)
    host.move(host.area, 0, 0, 1100, 700)
    box = []
    thread = threading.Thread(target=lambda: box.append(
        embed.launch(host.area, hosting="owned", timeout=90)))
    thread.start()
    assert host.until(lambda: not thread.is_alive(), 90)
    central = box[0]
    try:
        host.hwnd = central.window
        info = []
        asked = threading.Thread(target=lambda: info.append(central.info()))
        asked.start()
        assert host.until(lambda: not asked.is_alive(), 20)
        assert info[0]["hosting"] == "owned" and info[0]["embedded"] is True
        assert host.until(host.in_place, 5)
        host.move(host.root, -9100, -9050, 1200, 800)
        assert host.until(host.in_place)
        host.u.DestroyWindow(host.root)
        assert host.until(lambda: central.process.poll() is not None, 30)
        assert central.process.returncode == 0
    finally:
        if central.process.poll() is None:
            central.process.kill()
            central.process.wait(10)
