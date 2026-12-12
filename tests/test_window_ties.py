"""The hidden ties that let one program freeze another (gui/window_ties).

Windows makes the hidden IME window of a program's thread an owned window of
the program around it once the keyboard was inside, and waits for every owned
window at a minimise, maximise, restore or raise.  A scrcpy that hung froze
ADB Central and its host that way, and an ADB Central that hung its host.

The rules are tested on pretended windows everywhere; what Windows really does
(and that the keys still arrive) with real ones, only with
``ADBCENTRAL_REAL_SCREEN=1``.
"""
import os
import types

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui import scrcpy_watch, window_ties  # noqa: E402

HOST, TOOL, SCRCPY = 1, 2, 3  # threads


class _Win:
    def __init__(self, thread, name="", owner=0, parent=0):
        self.thread, self.name, self.owner, self.parent = thread, name, owner, parent


class _Windows:
    """The calls window_ties makes.  10 the host's window, 20 ADB Central's
    in it, 30 scrcpy's in that."""

    import ctypes
    from ctypes import wintypes as w

    each = staticmethod(lambda look: look)

    class ThreadInfo(ctypes.Structure):
        import ctypes as _c
        from ctypes import wintypes as _w

        _fields_ = [("cbSize", _w.DWORD), ("hwndActive", _c.c_void_p)]

    def __init__(self):
        self.win = {
            10: _Win(HOST), 20: _Win(TOOL, parent=10), 30: _Win(SCRCPY, parent=20),
            11: _Win(HOST, "IME", owner=10), 21: _Win(TOOL, "IME", owner=10),
            31: _Win(SCRCPY, "IME", owner=30), 32: _Win(SCRCPY, "MSCTFIME UI", owner=31)}
        self.hung, self.placed = set(), []
        self.queues = [{HOST, TOOL, SCRCPY}]  # the threads that share an input queue
        self.pairs = {(SCRCPY, TOOL), (TOOL, HOST)}  # the joins that can be undone, and how

    def _queue(self, thread):
        return next((q for q in self.queues if thread in q), {thread})

    def IsWindow(self, h):
        return h in self.win

    def GetWindow(self, h, how):
        assert how == 4
        return self.win[h].owner

    def GetAncestor(self, h, _how):
        while self.win[h].parent:
            h = self.win[h].parent
        return h

    def GetClassNameW(self, h, into, _size):
        into.value = self.win[h].name

    def GetWindowThreadProcessId(self, h, _pid):
        return self.win[h].thread if h in self.win else 0

    def EnumThreadWindows(self, thread, look, param):
        for h, win in list(self.win.items()):
            if win.thread == thread and not win.parent:
                look(h, param)

    def GetGUIThreadInfo(self, thread, at):
        at._obj.hwndActive = 10 * min(self._queue(thread))
        return 1

    def SetWindowLongPtrW(self, h, index, value):
        assert index == -8
        owner, win = self.win[h].owner, self.win[h]
        if owner and not value:  # (measured: it parts the two threads' queues)
            root = self.win[self.GetAncestor(owner, 2)].thread
            for queue in [q for q in self.queues if win.thread in q and root in q]:
                self.queues.remove(queue)
                self.queues += [{win.thread}, queue - {win.thread}]
        win.owner = value

    def AttachThreadInput(self, thread, other, on):
        one, two = self._queue(thread), self._queue(other)
        if not on:
            if one != two or (thread, other) not in self.pairs:
                return 0
            self.queues.remove(one)
            self.queues += [{thread}, one - {thread}]
            return 1
        self.queues = [q for q in self.queues if q not in (one, two)] + [one | two]
        return 1

    def GetWindowLongPtrW(self, _h, _index):
        return 0

    def SetWindowPos(self, h, after, *rest):
        assert rest[-1] & 0x4000, "another thread's window: never waited for"
        self.placed.append((h, after))

    def SendMessageTimeoutW(self, h, *_rest):
        return 0 if self.win[h].thread in self.hung else 1


@pytest.fixture
def windows(monkeypatch):
    made = _Windows()
    monkeypatch.setattr(window_ties.Ties, "PART_S", 0.0)
    monkeypatch.setattr(window_ties, "_api", lambda: made)
    monkeypatch.setattr(scrcpy_watch, "windows", lambda: [30])
    return made


def test_the_hidden_windows_belong_to_nobody_else(windows):
    keeper = window_ties.Ties(20, dialogs=True)
    keeper.look()
    assert windows.win[21].owner == 0 and windows.win[31].owner == 0
    assert windows.win[11].owner == 10  # the host's own is the host's
    assert windows.win[32].owner == 31  # it belongs to a window of its own thread
    assert keeper.freed == 2
    # the keyboard goes in again: Windows ties it again, the next look unties
    windows.win[21].owner = 10
    keeper.look()
    assert windows.win[21].owner == 0


def test_on_its_own_a_scrcpy_is_untied_from_adbcentral(windows):
    del windows.win[10], windows.win[11]
    windows.win[20].parent, windows.win[21].owner = 0, 20
    windows.queues = [{TOOL, SCRCPY}]
    window_ties.Ties(20, dialogs=False).look()
    assert windows.win[31].owner == 0
    assert windows.win[21].owner == 20  # its own window's: nobody waits for another


def test_the_keyboard_stays_where_it_was(windows):
    """Taking the owner away parts the threads' input: keys for scrcpy went
    to ADB Central."""
    window_ties.Ties(20, dialogs=True).look()
    assert windows._queue(SCRCPY) == windows._queue(HOST) == {HOST, TOOL, SCRCPY}


def test_queues_that_were_apart_are_not_joined(windows):
    """A host parts them while one of the programs hangs."""
    windows.queues = [{HOST}, {TOOL}, {SCRCPY}]
    window_ties.Ties(20, dialogs=True).look()
    assert windows.win[21].owner == 0
    assert sorted(map(sorted, windows.queues)) == [[HOST], [TOOL], [SCRCPY]]


@pytest.mark.parametrize("who, window", [(SCRCPY, 30), (TOOL, 20)])
def test_the_input_of_one_that_hangs_is_its_own_until_it_answers(windows, who, window):
    keeper = window_ties.Ties(20, dialogs=True)
    keeper.look()
    windows.hung.add(who)
    keeper.look()
    assert HOST not in windows._queue(who) and len(windows._queue(who)) == 1
    keeper.look()
    windows.hung.clear()
    keeper.look()
    assert windows._queue(HOST) == {HOST, TOOL, SCRCPY} and keeper.parted == {}


def test_one_that_is_only_busy_keeps_the_keyboard(windows, monkeypatch):
    """Keys typed while it opens a tab would go to the host."""
    monkeypatch.setattr(window_ties.Ties, "PART_S", 0.4)
    windows.win[25] = _Win(TOOL, "Qt6QWindowIcon", owner=10)
    keeper = window_ties.Ties(20, dialogs=True)
    keeper.look()
    windows.hung.add(TOOL)
    keeper.look()
    assert windows.win[25].owner == 0  # (a dialog is let go at once: nobody notices)
    assert windows._queue(TOOL) == {HOST, TOOL, SCRCPY} and not keeper.parted
    keeper.silent[TOOL] -= 0.5
    keeper.look()
    assert windows._queue(TOOL) == {TOOL}


def test_a_scrcpy_that_ended_while_parted_is_forgotten(windows, monkeypatch):
    keeper = window_ties.Ties(20, dialogs=True)
    windows.hung.add(SCRCPY)
    keeper.look()
    assert SCRCPY in keeper.parted
    monkeypatch.setattr(scrcpy_watch, "windows", lambda: [])
    keeper.look()
    assert keeper.parted == {}


def test_dialogs_are_the_hosts_only_while_adbcentral_answers(windows):
    windows.win[25] = _Win(TOOL, "Qt6QWindowIcon", owner=10)  # a dialog
    windows.win[26] = _Win(TOOL, "Qt6QWindowIcon", owner=25)  # a menu of it
    keeper = window_ties.Ties(20, dialogs=True)
    keeper.look()
    assert windows.win[25].owner == 10
    windows.hung.add(TOOL)
    keeper.look()
    assert windows.win[25].owner == 0 and windows.win[26].owner == 25
    keeper.look()
    assert windows.win[25].owner == 0
    windows.hung.clear()
    keeper.look()
    assert windows.win[25].owner == 10 and (25, 0) in windows.placed  # in front of the host


def test_a_dialog_or_a_host_that_has_gone_meanwhile_is_left_alone(windows):
    windows.win[25] = _Win(TOOL, "Qt6QWindowIcon", owner=10)
    windows.win[27] = _Win(TOOL, "Qt6QWindowIcon", owner=10)
    keeper = window_ties.Ties(20, dialogs=True)
    windows.hung.add(TOOL)
    keeper.look()
    del windows.win[25]
    windows.win[27].owner = 20  # (Qt gave it another one)
    windows.hung.clear()
    keeper.look()
    assert windows.win[27].owner == 20 and keeper.lent == {}


def test_the_watch_lists_its_windows(monkeypatch):
    monkeypatch.setattr(scrcpy_watch, "_entries", [types.SimpleNamespace(hwnd=7)])
    assert scrcpy_watch.windows() == [7]


# ---- real windows ------------------------------------------------------------------------
real = pytest.mark.skipif(
    os.name != "nt" or os.environ.get("ADBCENTRAL_REAL_SCREEN") != "1",
    reason="opens real windows: set ADBCENTRAL_REAL_SCREEN=1")


@pytest.fixture
def make():
    import real_windows

    made = []

    def build(hosting, scrcpy=True):
        made.append(real_windows.Host(hosting))
        made[-1].start(scrcpy)
        return made[-1]

    yield build
    for host in made:
        host.close()


@real
@pytest.mark.parametrize("inside", [False, True], ids=["keyboard back", "keyboard inside"])
@pytest.mark.parametrize("who", ["tool", "scrcpy"])
@pytest.mark.parametrize("hosting", ["child", "owned"])
def test_no_program_waits_for_one_that_hangs(make, hosting, who, inside):
    import time

    from real_windows import timed

    host = make(hosting)
    host.use()
    host.pump(0.5)
    if not inside:
        host.back()
    assert not [tie for tie in host.owned() if tie[0] in ("IME", "MSCTFIME UI")]
    getattr(host, who).ask("hang 4")
    time.sleep(1.0)
    took = {name: round(timed(action), 2) for name, action in host.actions().items()}
    assert max(took.values()) < 0.5, took


@real
@pytest.mark.parametrize("who", ["tool", "scrcpy"])
def test_the_keys_arrive_again_after_a_hang(make, who):
    """The input that was parted is joined again."""
    host = make("child")
    if not host.show_on_screen(idle=20):
        pytest.skip("somebody uses this PC")
    host.use_by_click(who)
    getattr(host, who).ask("hang 1.5")
    host.pump(2.2)
    assert host.come_to_front()
    host.use_by_click(who)
    before = len(getattr(host, who).ask("text"))
    if not host.type("xy"):
        pytest.skip("another window came to the front")
    assert len(getattr(host, who).ask("text")) == before + 2


@real
def test_an_open_dialog_does_not_hold_the_host(make):
    import time

    from real_windows import timed

    host = make("child", scrcpy=False)
    host.use()
    dialog = int(host.tool.ask("dialog"))
    host.pump(0.4)
    assert int(host.u.GetWindow(dialog, 4) or 0) == host.root
    host.tool.ask("hang 4")
    time.sleep(1.0)
    took = {name: round(timed(action), 2) for name, action in host.actions().items()}
    assert max(took.values()) < 0.5, took
    # it answers again: the dialog is the host's again, in front of it
    assert host.until(lambda: int(host.u.GetWindow(dialog, 4) or 0) == host.root, 8)


@real
def test_adbcentral_on_its_own_does_not_wait_for_its_scrcpy():
    import time

    from real_windows import SCRCPY as CODE, TOOL as ADB, Program

    tool, scrcpy = Program(ADB, 0, "child"), Program(CODE)
    try:
        tool.ask(f"mirror {scrcpy.hwnd}")
        tool.ask("focus")
        time.sleep(0.2)
        tool.ask("focusmirror")
        time.sleep(0.6)
        tool.ask("focus")
        time.sleep(0.4)
        scrcpy.ask("hang 4")
        time.sleep(1.0)
        took = {state: float(tool.ask(f"state {state}")) for state in ("min", "normal", "max")}
        assert max(took.values()) < 0.5, took
    finally:
        scrcpy.end()
        tool.end()


@real
@pytest.mark.parametrize("hosting", ["child", "owned"])
def test_the_keys_arrive_where_the_keyboard_is(make, hosting):
    """With clicks and keys as a user's: nobody may be using the PC."""
    host = make(hosting)
    if not host.show_on_screen(idle=20):
        pytest.skip("somebody uses this PC")
    for n, wait in enumerate((0.02, 0.25, 0.8)):  # before, at and after a look
        for who in ("tool", "scrcpy"):
            assert host.come_to_front()
            host.use_by_click(who)
            host.pump(wait)
            before = len(getattr(host, who).ask("text"))
            if not host.type("xy"):
                pytest.skip("another window came to the front")
            assert len(getattr(host, who).ask("text")) == before + 2, (who, wait, n)
