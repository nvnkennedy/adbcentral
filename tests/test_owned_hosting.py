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
import types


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


# ---- Windows, pretended ------------------------------------------------------------------
class _Win:
    """A window of :class:`_Windows`."""

    def __init__(self, rect, parent=0, thread=1, ex=0):
        self.rect, self.parent, self.thread, self.ex = rect, parent, thread, ex
        self.owner, self.visible, self.enabled, self.iconic, self.region = 0, True, True, False, None
        self.cloaked, self.alive = False, True


class _Windows:
    """The calls owned_window makes, on windows that are only numbers: 1 the
    host's, 2 its area, 9 ADB Central's.  :attr:`order` is front to back."""

    import ctypes
    from ctypes import wintypes as w

    def __init__(self):
        self.win = {1: _Win((0, 0, 1000, 800)), 2: _Win((100, 50, 900, 750), parent=1),
                    9: _Win((0, 0, 10, 10), thread=2)}
        self.order, self.hung, self.joined = [9, 1], False, set()
        self.gdi = types.SimpleNamespace(CreateRectRgn=lambda *r: r, DeleteObject=lambda r: 1)
        self.dwm = types.SimpleNamespace(DwmSetWindowAttribute=self._cloak)

    def _cloak(self, hwnd, what, value, size):
        assert (what, size) == (13, 4)
        self.win[hwnd].cloaked = bool(value._obj.value)
        return 0

    def _put(self, at, rect):
        at._obj.left, at._obj.top, at._obj.right, at._obj.bottom = rect
        return 1

    def IsWindow(self, h):
        return h in self.win and self.win[h].alive

    def GetAncestor(self, h, how):
        if not self.IsWindow(h):
            return 0
        if how == 1:
            return self.win[h].parent
        while self.win[h].parent:
            h = self.win[h].parent
        return h

    def GetClientRect(self, h, at):
        if not self.IsWindow(h):
            return 0
        left, top, right, bottom = self.win[h].rect
        return self._put(at, (0, 0, right - left, bottom - top))

    def ClientToScreen(self, h, at):
        at._obj.x, at._obj.y = self.win[h].rect[:2]
        return 1

    def GetWindowRect(self, h, at):
        return self._put(at, self.win[h].rect)

    def IsWindowVisible(self, h):
        while h:
            if not self.win[h].visible:
                return 0
            h = self.win[h].parent
        return 1

    def IsWindowEnabled(self, h):
        return self.win[h].enabled

    def IsIconic(self, h):
        return self.win[h].iconic

    def GetWindowThreadProcessId(self, h, _pid):
        return self.win[h].thread

    def AttachThreadInput(self, *_a):
        return 0

    def GetWindow(self, h, how):
        if how == 4:
            return self.win[h].owner
        at = self.order.index(h)
        return self.order[at - 1] if at else 0

    def GetWindowLongPtrW(self, h, index):
        return self.win[h].ex if index == -20 else 0

    def SetWindowLongPtrW(self, h, index, value):
        if index == -8:
            self.win[h].owner = value
        else:
            assert index == -20 and not (value ^ self.win[h].ex) & 8, "WS_EX_TOPMOST is SetWindowPos's"
            self.win[h].ex = value

    def _must_answer(self, h):
        assert not self.hung or h != 9, "this would wait for the thread that hangs"

    def SetWindowPos(self, h, after, x, y, width, height, flags):
        self._must_answer(h)
        if not flags & 0x3:
            self.win[h].rect = (x, y, x + width, y + height)
        if flags & 0x4:  # NOZORDER
            return 1
        top = after == -1 or (after != -2 and self.win[h].ex & 8)
        self.win[h].ex = self.win[h].ex | 8 if top else self.win[h].ex & ~8
        self.order.remove(h)
        if after in (None, 0, -1, -2):
            # the front of its band: the windows that are always on top
            # (those of the host's, its dialog 5 say) lie before the others
            ahead = 0 if top else sum(bool(self.win[o].ex & 8) for o in self.order)
            self.order.insert(ahead, h)
        else:
            self.order.insert(self.order.index(after) + 1, h)
        return 1

    def ShowWindow(self, h, how):
        self._must_answer(h)
        self.win[h].visible = how != 0

    def EnableWindow(self, h, on):
        self.win[h].enabled = bool(on)

    def SetWindowRgn(self, h, region, _draw):
        self.win[h].region = region
        return 1

    def SendMessageTimeoutW(self, h, *_a):
        return 0 if self.hung or not self.IsWindow(h) else 1

    def DisableProcessWindowsGhosting(self):
        pass

    def UnhookWinEvent(self, _hook):
        pass


@pytest.fixture
def windows(monkeypatch):
    made = _Windows()
    monkeypatch.setattr(owned_window, "_api", lambda: made)
    monkeypatch.setattr(owned_window._Guard, "EVERY_S", 0.01)
    monkeypatch.setattr(owned_window._Guard, "HUNG_EVERY_S", 0.01)
    monkeypatch.setattr(owned_window._Guard, "ORPHANED_S", 0.3)
    return made


def _soon(done, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.005)
    return False


def test_it_is_laid_hidden_and_shown_with_the_area(windows):
    ours, over = windows.win[9], owned_window.Overlay(9, 2)
    ours.visible = False
    over.follow((1, 1))
    assert ours.rect == (100, 50, 900, 750) and ours.visible and ours.owner == 1
    windows.win[2].rect = (100, -50, 900, 650)  # scrolled under its parent's edge
    over.follow((1, 1))
    assert ours.rect == (100, -50, 900, 650) and ours.region == (0, 50, 800, 700)
    windows.win[2].visible = False
    over.follow((1, 1))
    assert not ours.visible
    windows.win[2].visible, windows.win[1].iconic = True, True
    over.follow((1, 1))
    assert not ours.visible
    windows.win[1].iconic = False
    windows.win[1].enabled = False
    over.follow((1, 1))
    assert ours.visible and not ours.enabled
    windows.win[1].enabled = True
    over.follow((1, 1))
    assert ours.enabled


def test_a_host_that_is_always_on_top_does_not_cover_it(windows):
    ours, over = windows.win[9], owned_window.Overlay(9, 2)
    over.follow((1, 1))
    assert windows.order == [9, 1] and not ours.ex & 8
    windows.win[5] = _Win((0, 0, 5, 5), ex=8)  # a dialog of the host
    windows.win[1].ex |= 8
    windows.order = [5, 1, 9]
    over.follow((1, 1))
    assert ours.ex & 8 and windows.order == [5, 9, 1]  # over the host, under its dialog
    windows.win[1].ex &= ~8
    windows.win[5].ex &= ~8
    over.follow((1, 1))
    assert not ours.ex & 8 and windows.order == [5, 9, 1]


def test_a_dialog_the_host_opens_in_the_background_is_not_behind_it(windows):
    over = owned_window.Overlay(9, 2)
    over.follow((1, 1))
    windows.win[5] = _Win((0, 0, 5, 5))
    windows.order = [9, 5, 1]  # where Windows puts it
    over.follow((1, 1))
    assert windows.order == [5, 9, 1]


@pytest.mark.parametrize("what", ["minimised", "another page", "moved", "scrolled"])
def test_while_it_hangs_it_is_not_left_lying_about(windows, what):
    ours, host, area = windows.win[9], windows.win[1], windows.win[2]
    over = owned_window.Overlay(9, 2)
    over.follow((1, 1))
    over.guard(lambda: None)
    try:
        windows.hung = True
        assert _soon(lambda: ours.owner == 0)  # the host is free of it
        time.sleep(0.05)
        assert not ours.cloaked  # the area is still where it was
        before = host.rect, area.rect
        if what == "minimised":
            host.iconic = True
        elif what == "another page":
            area.visible = False
        elif what == "moved":
            host.rect, area.rect = (50, 0, 1050, 800), (150, 50, 950, 750)
        else:
            host.rect = (0, 0, 1000, 400)
        assert _soon(lambda: ours.cloaked)
        # back where it was, still hanging: its last picture may show again
        host.iconic, area.visible = False, True
        host.rect, area.rect = before
        assert _soon(lambda: not ours.cloaked)
        host.iconic = True
        assert _soon(lambda: ours.cloaked)
        # it answers again: laid anew, the host's again, in the picture
        host.iconic, windows.hung = False, False
        over.follow((1, 1))
        assert not ours.cloaked and ours.owner == 1 and ours.visible
    finally:
        over.close()


def test_hanging_with_its_host_gone_it_ends(windows):
    over, ended = owned_window.Overlay(9, 2), []
    over.follow((1, 1))
    over.guard(lambda: ended.append(1))
    try:
        windows.hung = True
        time.sleep(0.5)
        assert ended == []  # the host is there: the hang may pass
        windows.win[1].alive = windows.win[2].alive = False
        assert _soon(lambda: ended == [1])
    finally:
        over.close()


def test_a_closed_window_is_not_shown_again(qapp, windows, monkeypatch):
    """File > Exit: the next look, 120 ms later, found it hidden and showed it."""
    from PySide6.QtWidgets import QWidget

    monkeypatch.setattr(embedding, "host_alive", lambda hwnd: windows.IsWindow(hwnd))
    monkeypatch.setattr(owned_window.Overlay, "listen", lambda self, moved: True)
    window = QWidget()
    monkeypatch.setattr(window, "winId", lambda: 9, raising=False)
    holder = embedding.OwnedEmbedder(window, 2)
    gone = []
    holder.host_closed.connect(lambda: gone.append(1))
    assert holder.attach() and windows.win[9].visible
    try:
        windows.win[9].visible = False
        holder.window_closed()
        holder._follow()
        assert not windows.win[9].visible
        assert holder._overlay._guard._end.is_set()
        windows.win[1].alive = windows.win[2].alive = False
        holder._follow()
        assert gone == [1]  # the host's end still ends it
    finally:
        holder.detach()
        window.deleteLater()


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
    assert host.until(lambda: dialog in host.above(host.hwnd))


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


def _cloaked(host):
    value = host.u.w.DWORD()
    host.u.ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
        host.u.w.HWND(host.hwnd), 14, host.u.ctypes.byref(value), 4)
    return bool(value.value)


@real
@pytest.mark.parametrize("how", ["minimised", "page", "moved"])
def test_hanging_it_leaves_the_picture_with_the_area(host, how):
    host.start("owned")
    host.say("hang 3")
    time.sleep(0.8)
    assert not _cloaked(host)
    if how == "minimised":
        host.u.ShowWindow(host.root, 7)
    elif how == "page":
        host.u.ShowWindow(host.frame, 0)
    else:
        host.move(host.root, -3900, -3900, 300, 200)
    started = time.perf_counter()
    assert host.until(lambda: _cloaked(host), 1.5)
    print(f"{how}: out of the picture after {(time.perf_counter() - started) * 1000:.0f} ms")
    if how == "moved":
        assert host.until(lambda: not _cloaked(host) and host.in_place(), 6)


@real
def test_hanging_without_a_host_it_ends(host):
    host.start("owned")
    host.say("hang 60")
    time.sleep(0.8)
    host.u.DestroyWindow(host.root)
    started = time.monotonic()
    assert host.until(lambda: host.guest.poll() is not None, 12)
    print(f"ended {time.monotonic() - started:.1f} s after the host")


@real
def test_an_always_on_top_host_is_under_it(host):
    host.u.SetWindowPos(host.root, -1, 0, 0, 0, 0, 0x0013)
    host.start("owned")
    assert host.until(lambda: host.hwnd in host.above(host.root))
    host.u.SetWindowPos(host.root, -2, 0, 0, 0, 0, 0x0013)
    assert host.until(lambda: not host.u.GetWindowLongPtrW(host.hwnd, -20) & 8
                      and host.hwnd in host.above(host.root))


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
