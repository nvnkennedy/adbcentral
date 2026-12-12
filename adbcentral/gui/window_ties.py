"""The hidden ties between the windows of ADB Central, its host and a scrcpy.

Windows takes the windows a window owns along when that window is minimised,
maximised, restored or raised, and waits for the thread of each.  Two kinds
of owned windows tie one program to another that way, so that one that hangs
freezes the other for as long as it does (measured, 12.12.2026), and a third
tie does the same:

* the hidden ``IME`` window every thread with a window has.  Once the keyboard
  was in a window inside another program's, Windows makes that program's
  top-level window its owner: ADB Central's belongs to the host then, and a
  scrcpy's to the host, or to ADB Central on its own.  Nobody needs that: it
  is taken back at every look (Windows does it again when the keyboard moves
  in again).  The input method itself goes on working.
* ADB Central's dialogs and menus, which belong to the host's window so that
  they stay in front of it (``embedding.own_by``).  They are let go only while
  ADB Central does not answer, and given back after.
* the input queue the threads share (an embedded scrcpy's with ADB Central's;
  with the host's, where the host joined them to give ADB Central the
  keyboard).  While the keyboard is in a window that hangs, whatever moves it
  away waits for that window: a minimise, a click elsewhere.  A thread that
  does not answer is parted from the others, and joined to them again once it
  answers.

Taking an owner away has a side effect: Windows parts the input queues of the
two threads, where they were one.  Keys typed into an embedded scrcpy went to
ADB Central then.  So they are joined again, if they were.

A thread of its own does both, a few times a second: the window's thread may be
the one that hangs.  Nothing it does waits for another program: which windows
there are and who owns them Windows answers itself, and taking an owner away
sends no message.  Only windows of this process and of the scrcpy windows
inside it are touched.  No Qt here.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import NamedTuple

from . import scrcpy_watch

_log = logging.getLogger("adbcentral.gui")

# The hidden windows of the input method: one of each a thread.
_INPUT_WINDOWS = ("IME", "MSCTFIME UI")
_GWLP_HWNDPARENT, _GWL_EXSTYLE = -8, -20
_GW_HWNDPREV, _GW_OWNER, _GA_ROOT = 3, 4, 2
_WS_EX_TOPMOST = 0x00000008
# NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER | ASYNCWINDOWPOS
_SWP = 0x0001 | 0x0002 | 0x0010 | 0x0200 | 0x4000


class Tie(NamedTuple):
    """A top-level window of one thread that a window of another thread owns."""

    hwnd: int
    owner: int
    hidden: bool  # an input method's


_API = []


def _api():
    if _API:
        return _API[0]
    import ctypes
    from ctypes import wintypes as w

    u = ctypes.WinDLL("user32", use_last_error=True)  # (argument types of its own)
    each = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    long_ptr = ctypes.c_ssize_t
    for name, args, result in (
        ("IsWindow", (w.HWND,), w.BOOL),
        ("GetWindow", (w.HWND, w.UINT), w.HWND),
        ("GetAncestor", (w.HWND, w.UINT), w.HWND),
        ("GetClassNameW", (w.HWND, w.LPWSTR, ctypes.c_int), ctypes.c_int),
        ("GetWindowThreadProcessId", (w.HWND, ctypes.POINTER(w.DWORD)), w.DWORD),
        ("EnumThreadWindows", (w.DWORD, each, w.LPARAM), w.BOOL),
        ("GetWindowLongPtrW", (w.HWND, ctypes.c_int), long_ptr),
        ("SetWindowLongPtrW", (w.HWND, ctypes.c_int, long_ptr), long_ptr),
        ("SetWindowPos", (w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          w.UINT), w.BOOL),
        ("SendMessageTimeoutW", (w.HWND, w.UINT, ctypes.c_size_t, long_ptr, w.UINT, w.UINT,
                                 ctypes.POINTER(ctypes.c_size_t)), long_ptr),
        ("AttachThreadInput", (w.DWORD, w.DWORD, w.BOOL), w.BOOL),
        ("GetGUIThreadInfo", (w.DWORD, ctypes.c_void_p), w.BOOL),
    ):
        function = getattr(u, name, None)
        if function is None:  # (32-bit Windows)
            function = getattr(u, name.replace("Ptr", ""))
            setattr(u, name, function)
        function.argtypes, function.restype = args, result

    class ThreadInfo(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), ("hwndActive", w.HWND),
                    ("hwndFocus", w.HWND), ("hwndCapture", w.HWND), ("hwndMenuOwner", w.HWND),
                    ("hwndMoveSize", w.HWND), ("hwndCaret", w.HWND), ("rcCaret", w.RECT)]

    u.ctypes, u.w, u.each, u.ThreadInfo = ctypes, w, each, ThreadInfo
    _API.append(u)
    return u


def ties(thread: int) -> list:
    """The :class:`Tie` of every window of *thread* that belongs to a window
    of another one.  Asks Windows only, never the windows."""
    u = _api()
    found, name = [], u.ctypes.create_unicode_buffer(32)

    def look(hwnd, _param):
        owner = u.GetWindow(hwnd, _GW_OWNER)
        if owner:
            # (a window inside another program's counts as that one's: a
            # scrcpy's IME window belongs to scrcpy's own window, which lies
            # in ADB Central's, and that in the host's)
            root = u.GetAncestor(owner, _GA_ROOT) or owner
            if u.GetWindowThreadProcessId(root, None) not in (0, thread):
                u.GetClassNameW(hwnd, name, 32)
                found.append(Tie(int(hwnd), int(owner), name.value in _INPUT_WINDOWS))
        return True

    u.EnumThreadWindows(thread, u.each(look), 0)
    return found


def _active(thread: int) -> int:
    """The active window of *thread*'s input queue (0: none)."""
    u = _api()
    info = u.ThreadInfo()
    info.cbSize = u.ctypes.sizeof(info)
    if not u.GetGUIThreadInfo(thread, u.ctypes.byref(info)):
        return 0
    return int(info.hwndActive or 0)


def one_queue(thread: int, other: int) -> bool:
    """Whether the two threads share one input queue: they have the same
    active window then, and never otherwise (each queue's is a window of its
    own threads)."""
    active = _active(thread)
    return bool(active) and active == _active(other)


def part(thread: int, other: int) -> list:
    """Give the two threads an input queue each; returns what joined them,
    for :func:`join` ([]: they had one each)."""
    u = _api()
    undone = []
    while one_queue(thread, other) and len(undone) < 16:
        for pair in ((thread, other), (other, thread)):
            if u.AttachThreadInput(*pair, False):
                undone.append(pair)
                break
        else:
            break  # (joined through a third thread)
    return undone


def join(undone) -> None:
    """The threads share one input queue again (unless they do already: the
    host may have joined them)."""
    if undone and not one_queue(*undone[0]):
        _api().AttachThreadInput(*undone[0], True)


def _let_go(tie: Tie) -> None:
    """Take the owner of *tie*'s window away, and nothing else."""
    u = _api()
    thread = u.GetWindowThreadProcessId(tie.hwnd, None)
    # (the thread of the window around the owner: see ties)
    other = u.GetWindowThreadProcessId(u.GetAncestor(tie.owner, _GA_ROOT) or tie.owner, None)
    joined = bool(thread and other and thread != other) and one_queue(thread, other)
    u.SetWindowLongPtrW(tie.hwnd, _GWLP_HWNDPARENT, 0)
    if joined and not one_queue(thread, other):
        u.AttachThreadInput(thread, other, True)


class Ties:
    """Keeps ADB Central's window *hwnd* (a window of the calling thread), its
    host and the scrcpy windows inside free of each other."""

    EVERY_S = 0.1
    ANSWER_MS = 200
    HUNG_ANSWER_MS = 50  # ... of a thread that has not answered before
    # The input is parted only from a thread silent for this long: one that is
    # merely busy (it opens a tab) would lose the keys typed meanwhile to the
    # other program.
    PART_S = 0.4

    def __init__(self, hwnd: int, dialogs: bool):
        u = _api()
        self.hwnd = int(hwnd)
        self.thread = int(u.GetWindowThreadProcessId(self.hwnd, None))
        self.dialogs = dialogs  # the host owns ADB Central's (a child window's)
        self.lent = {}  # dialog -> the host's window that owned it
        self.freed = 0  # hidden windows taken back so far
        self.silent = {}  # a thread that does not answer -> since when
        self.parted = {}  # a thread that does not answer -> what joined it (part)
        self._end = threading.Event()
        self._looker = threading.Thread(target=self._run, name="adbcentral-window-ties",
                                        daemon=True)

    def start(self) -> "Ties":
        self._looker.start()
        return self

    def close(self) -> None:
        self._end.set()

    def _run(self) -> None:
        said = False
        while not self._end.wait(self.EVERY_S):
            try:
                self.look()
            except Exception:
                if not said:
                    said = True
                    _log.exception("the ties between the windows could not be looked at")

    def look(self) -> None:
        u = _api()
        mine = self._untie(self.thread)
        root = u.GetAncestor(self.hwnd, _GA_ROOT) if u.IsWindow(self.hwnd) else 0
        host = u.GetWindowThreadProcessId(root, None) if root else 0
        inside = {}
        for hwnd in scrcpy_watch.windows():
            # (its own thread id each time: 0 when the window has gone)
            thread = u.GetWindowThreadProcessId(hwnd, None)
            if thread and thread != self.thread:
                inside[thread] = hwnd
                self._untie(thread)
        for thread, hwnd in inside.items():
            self._hold_input(thread, hwnd, (self.thread, host))
        for known in (self.silent, self.parted):
            for thread in set(known) - set(inside) - {self.thread}:
                del known[thread]  # it has ended, and its queue with it
        answers = self._hold_input(self.thread, self.hwnd, (host,))
        if self.dialogs and (mine or self.lent):
            self._hold_dialogs(mine, answers)

    def _hold_input(self, thread: int, hwnd: int, others) -> bool:
        """*thread* shares its input with *others* while its window *hwnd*
        answers; whether it does."""
        asked = time.monotonic()
        if self._answers(hwnd, thread in self.silent):
            self.silent.pop(thread, None)
            for undone in self.parted.pop(thread, []):
                join(undone)
            return True
        if time.monotonic() - self.silent.setdefault(thread, asked) < self.PART_S:
            return False
        kept = self.parted.setdefault(thread, [])
        for other in others:
            if other and other != thread:
                undone = part(thread, other)
                if undone:
                    kept.append(undone)
        return False

    def _untie(self, thread: int) -> list:
        """Free the hidden windows of *thread*; returns its other ties."""
        others = []
        for tie in ties(thread):
            if tie.hidden:
                _let_go(tie)
                self.freed += 1
            else:
                others.append(tie)
        return others

    def _hold_dialogs(self, mine, answers: bool) -> None:
        """The dialogs belong to the host while ADB Central answers."""
        if answers:
            lent, self.lent = self.lent, {}
            for hwnd, owner in lent.items():
                give_back(hwnd, owner)
            return
        for tie in mine:
            self.lent[tie.hwnd] = tie.owner
            _let_go(tie)

    def _answers(self, hwnd: int, silent: bool) -> bool:
        u = _api()
        if not u.IsWindow(hwnd):
            return False  # (gone with its host: nothing is given back to that)
        answer = u.ctypes.c_size_t()
        return bool(u.SendMessageTimeoutW(
            hwnd, 0, 0, 0, 0x0002,  # WM_NULL, ABORTIFHUNG
            self.HUNG_ANSWER_MS if silent else self.ANSWER_MS, u.ctypes.byref(answer)))


def give_back(hwnd: int, owner: int) -> None:
    """*hwnd* is a dialog of the host's window *owner* again, in front of it
    (the host may have been raised over it meanwhile)."""
    u = _api()
    if not (u.IsWindow(hwnd) and u.IsWindow(owner)) or u.GetWindow(hwnd, _GW_OWNER):
        return
    u.SetWindowLongPtrW(hwnd, _GWLP_HWNDPARENT, owner)
    on_top = bool(u.GetWindowLongPtrW(owner, _GWL_EXSTYLE) & _WS_EX_TOPMOST)
    u.SetWindowPos(hwnd, -1 if on_top else 0, 0, 0, 0, 0, _SWP)


def start(window) -> "Ties | None":
    """Keep *window* (ADB Central's main window, shown) free; None off Windows."""
    from . import embedding

    if os.name != "nt":
        return None
    try:
        return Ties(int(window.winId()), embedding.hosting() == "child").start()
    except Exception:
        _log.exception("the ties between the windows are not watched")
        return None
