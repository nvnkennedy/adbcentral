"""``--hosting owned``: ADB Central as a window of its own, laid exactly over
the host's area.

As a child window (``--hosting child``, the default) ADB Central can freeze
its host: raising, activating or restoring the host's window waits for a child
window whose program takes no messages, for as long as it hangs (measured).

An owned window stays in front of its host, goes with it when it is minimised
and has no taskbar button.  By itself it is no better, for two reasons, both
measured on Windows 11:

* Windows joins the input queues of a window's thread and its owner's, so a
  focus change of the host waits for both.  :func:`separate_input` parts them
  again; the window stays owned.  Nothing here may join them again: ADB
  Central's dialogs belong to its own window and not to the host's, and every
  look parts them once more.
* Raising, activating or restoring the host moves its owned windows along, and
  waits for each to take that.

For the second a guard thread asks ADB
Central's window a few times a second, and while it does not answer, the
window has no owner (:class:`_Guard`).  What is left is the first moment of a
hang: a host raised within about half a second of it waits.

A window that hangs cannot be moved or hidden either, and without its owner it
stays where it is, over other programs, when the host is minimised, moves or
shows another page.  The compositor can still leave it out ("cloak" it, from
any thread of its process): the guard does that while the area is not where
the window was laid.  With the host gone there is nothing left to hang for:
the guard ends the process after some seconds.

All calls here read the host's windows (Windows answers those itself) or
change ADB Central's own: none waits for the host's thread.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import NamedTuple, Optional, Tuple

_log = logging.getLogger("adbcentral.gui")

Rect = Tuple[int, int, int, int]  # left, top, right, bottom in screen pixels

_GWL_STYLE, _GWL_EXSTYLE, _GWLP_HWNDPARENT = -16, -20, -8
_WS_CHILD = 0x40000000
_WS_EX_TOOLWINDOW, _WS_EX_APPWINDOW = 0x00000080, 0x00040000
_WS_EX_TOPMOST = 0x00000008
_HWND_TOPMOST, _HWND_NOTOPMOST = -1, -2
_SWP_ORDER = 0x0001 | 0x0002 | 0x0010 | 0x0200  # NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER
_DWMWA_CLOAK = 13
_SWP_QUIET = 0x0004 | 0x0010 | 0x0200  # NOZORDER | NOACTIVATE | NOOWNERZORDER
_EVENT_DESTROY, _EVENT_LOCATIONCHANGE = 0x8001, 0x800B
_EVENT_MINIMIZE_START, _EVENT_MINIMIZE_END = 0x0016, 0x0017


class Area(NamedTuple):
    """The host's area as it is now."""

    root: int  # the host's top-level window
    rect: Rect  # the area's client rectangle
    seen: Rect  # the part of it its parents do not cut off (may be empty)
    shown: bool  # visible, in a host that is not minimised
    enabled: bool  # the host takes input (False under a modal dialog of its own)
    chain: tuple  # the area and its parents, up to the root


def intersect(a: Rect, b: Rect) -> Rect:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    return left, top, max(left, min(a[2], b[2])), max(top, min(a[3], b[3]))


def empty(rect: Rect) -> bool:
    return rect[2] <= rect[0] or rect[3] <= rect[1]


def layout(area: Area, minimum: Tuple[int, int]) -> Tuple[Rect, Optional[Rect]]:
    """Where the window goes, and the part of it to show (relative to it; None:
    all of it).  It is as large as the area, and never smaller than *minimum*
    (device pixels): what does not fit is cut off, as a child window's is."""
    left, top, right, bottom = area.rect
    width = max(1, right - left, minimum[0])
    height = max(1, bottom - top, minimum[1])
    place = (left, top, left + width, top + height)
    if area.seen == place:
        return place, None
    seen = area.seen
    return place, (seen[0] - left, seen[1] - top, seen[2] - left, seen[3] - top)


_API = []


def _api():
    if _API:
        return _API[0]
    import ctypes
    from ctypes import wintypes as w

    u = ctypes.WinDLL("user32", use_last_error=True)  # (argument types of its own)
    g = ctypes.WinDLL("gdi32")
    k = ctypes.WinDLL("kernel32")
    d = ctypes.WinDLL("dwmapi")
    long_ptr = ctypes.c_ssize_t
    hook = ctypes.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
    for lib, name, args, result in (
        (u, "IsWindow", (w.HWND,), w.BOOL),
        (u, "IsWindowVisible", (w.HWND,), w.BOOL),
        (u, "IsWindowEnabled", (w.HWND,), w.BOOL),
        (u, "IsIconic", (w.HWND,), w.BOOL),
        (u, "GetAncestor", (w.HWND, w.UINT), w.HWND),
        (u, "GetWindow", (w.HWND, w.UINT), w.HWND),
        (u, "GetClientRect", (w.HWND, ctypes.POINTER(w.RECT)), w.BOOL),
        (u, "GetWindowRect", (w.HWND, ctypes.POINTER(w.RECT)), w.BOOL),
        (u, "ClientToScreen", (w.HWND, ctypes.POINTER(w.POINT)), w.BOOL),
        (u, "GetWindowThreadProcessId", (w.HWND, ctypes.POINTER(w.DWORD)), w.DWORD),
        (u, "AttachThreadInput", (w.DWORD, w.DWORD, w.BOOL), w.BOOL),
        (u, "GetWindowLongPtrW", (w.HWND, ctypes.c_int), long_ptr),
        (u, "SetWindowLongPtrW", (w.HWND, ctypes.c_int, long_ptr), long_ptr),
        (u, "SetWindowPos", (w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, w.UINT), w.BOOL),
        (u, "ShowWindow", (w.HWND, ctypes.c_int), w.BOOL),
        (u, "EnableWindow", (w.HWND, w.BOOL), w.BOOL),
        (u, "SetWindowRgn", (w.HWND, w.HANDLE, w.BOOL), ctypes.c_int),
        (u, "GetForegroundWindow", (), w.HWND),
        (u, "SendMessageTimeoutW", (w.HWND, w.UINT, ctypes.c_size_t, long_ptr, w.UINT, w.UINT,
                                    ctypes.POINTER(ctypes.c_size_t)), long_ptr),
        (u, "DisableProcessWindowsGhosting", (), None),
        (u, "SetWinEventHook", (w.DWORD, w.DWORD, w.HMODULE, hook, w.DWORD, w.DWORD, w.DWORD),
         w.HANDLE),
        (u, "UnhookWinEvent", (w.HANDLE,), w.BOOL),
        (g, "CreateRectRgn", (ctypes.c_int,) * 4, w.HANDLE),
        (g, "DeleteObject", (w.HANDLE,), w.BOOL),
        (k, "GetCurrentThreadId", (), w.DWORD),
        (d, "DwmSetWindowAttribute", (w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD), ctypes.c_long),
    ):
        function = getattr(lib, name, None)
        if function is None and name.endswith("LongPtrW"):  # (32-bit Windows)
            function = getattr(lib, name.replace("Ptr", ""))
            setattr(lib, name, function)
        function.argtypes, function.restype = args, result
    u.ctypes, u.w, u.hook_type, u.gdi, u.kernel, u.dwm = ctypes, w, hook, g, k, d
    _API.append(u)
    return u


def _client_rect(u, hwnd) -> Optional[Rect]:
    rect, at = u.w.RECT(), u.w.POINT(0, 0)
    if not u.GetClientRect(hwnd, u.ctypes.byref(rect)) or not u.ClientToScreen(
            hwnd, u.ctypes.byref(at)):
        return None
    return at.x, at.y, at.x + rect.right, at.y + rect.bottom


def read_area(hwnd: int) -> Optional[Area]:
    """The host's area *hwnd*, or None when it is gone.  Asks Windows only."""
    u = _api()
    root = int(u.GetAncestor(hwnd, 2) or 0)  # GA_ROOT
    rect = _client_rect(u, hwnd)
    if not root or rect is None:
        return None
    chain, seen, window = [int(hwnd)], rect, int(hwnd)
    while window != root and len(chain) < 64:
        window = int(u.GetAncestor(window, 1) or 0)  # GA_PARENT
        around = _client_rect(u, window) if window else None
        if around is None:
            break
        chain.append(window)
        seen = intersect(seen, around)
    return Area(root, rect, seen, bool(u.IsWindowVisible(hwnd)) and not u.IsIconic(root),
                bool(u.IsWindowEnabled(root)), tuple(chain))


def separate_input(hwnd: int, root: int) -> bool:
    """Part this thread's input queue from the host's, which Windows joined
    when *hwnd* became *root*'s owned window.  True when they were joined."""
    u = _api()
    host = u.GetWindowThreadProcessId(root, None)
    mine = u.GetWindowThreadProcessId(hwnd, None)
    return bool(host and mine and host != mine and u.AttachThreadInput(mine, host, False))


def own(hwnd: int, root: int) -> None:
    """Make *hwnd* the host's owned window, with no taskbar button and an
    input queue of its own.  Nothing to do when it is that already."""
    u = _api()
    if int(u.GetWindow(hwnd, 4) or 0) != root:  # GW_OWNER
        u.SetWindowLongPtrW(hwnd, _GWLP_HWNDPARENT, root)
    # a host that is always on top lies over every window that is not
    on_top = bool(u.GetWindowLongPtrW(root, _GWL_EXSTYLE) & _WS_EX_TOPMOST)
    if bool(u.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOPMOST) != on_top:
        u.SetWindowPos(hwnd, _HWND_TOPMOST if on_top else _HWND_NOTOPMOST, 0, 0, 0, 0, _SWP_ORDER)
    # Directly in front of the host, so behind every dialog of it, as a child
    # window is.  (Windows opens a dialog of a host that is not the active
    # program just in front of that host: behind this window.  And the host
    # may have been raised over it while it had no owner.)
    before = int(u.GetWindow(root, 3) or 0)  # GW_HWNDPREV
    if before != hwnd:
        u.SetWindowPos(hwnd, before or None, 0, 0, 0, 0, _SWP_ORDER)
    extra = u.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
    wanted = (extra | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
    if wanted != extra:
        u.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, wanted)
    separate_input(hwnd, root)


def is_foreground(hwnd: int) -> bool:
    try:
        return int(_api().GetForegroundWindow() or 0) == int(hwnd)
    except Exception:
        return False


class _Guard:
    """Takes the owner from ADB Central's window while its thread hangs, so
    that the host never waits for it (see the module's notes).  The window's
    next look (:meth:`Overlay.follow`) gives it back.  Meanwhile it leaves the
    window out of the picture where the area has gone from under it, and calls
    *orphaned* once the host is gone and the hang has lasted
    :data:`ORPHANED_S`."""

    EVERY_S = 0.2
    HUNG_EVERY_S = 0.05
    ANSWER_MS = 250
    ORPHANED_S = 5.0

    def __init__(self, overlay, orphaned):
        self._overlay = overlay
        self._orphaned = orphaned
        self._end = threading.Event()
        self._thread = threading.Thread(target=self._run, name="adbcentral-host-guard",
                                        daemon=True)
        self._thread.start()

    def _run(self) -> None:
        u = _api()
        answer = u.ctypes.c_size_t()
        since = None  # when the hang began
        while not self._end.wait(self.EVERY_S if since is None else self.HUNG_EVERY_S):
            hwnd = self._overlay.hwnd
            if u.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x0002,  # WM_NULL, ABORTIFHUNG
                                     self.ANSWER_MS if since is None else 20,
                                     u.ctypes.byref(answer)):
                since = None
                continue
            if self._end.is_set():
                return
            if since is None:
                since = time.monotonic()
            # (its owner may have ended, and the window with it: then only
            # the thread is left hanging)
            if u.IsWindow(hwnd):
                if u.GetWindow(hwnd, 4):
                    u.SetWindowLongPtrW(hwnd, _GWLP_HWNDPARENT, 0)
                self._overlay.cloak_if_left()
            if not u.IsWindow(self._overlay.area) and (
                    time.monotonic() - since >= self.ORPHANED_S):
                self._orphaned()
                return

    def close(self) -> None:
        self._end.set()


class Overlay:
    """ADB Central's window *hwnd* kept over the host's area.  No Qt here."""

    def __init__(self, hwnd: int, area: int):
        self.hwnd, self.area = int(hwnd), int(area)
        self.chain = ()
        self._clip = None  # the region set now
        self._asked = None  # (where it was put, where it went): not asked again
        self._disabled = False  # by us, for the host's modal dialog
        self._hooks, self._callback = [], None
        self._guard = None
        self._laid = None  # the area's rectangles the window was laid over
        self._cloaked = False
        self._cloak_lock = threading.Lock()  # (the guard's thread cloaks, too)

    def cloak(self, on: bool) -> None:
        """Leave the window out of the picture, or show it again, as it is.
        Works on a window that hangs, from any thread."""
        with self._cloak_lock:
            if on == self._cloaked:
                return
            u = _api()
            value = u.w.BOOL(on)
            if u.dwm.DwmSetWindowAttribute(self.hwnd, _DWMWA_CLOAK, u.ctypes.byref(value), 4) == 0:
                self._cloaked = on

    def cloak_if_left(self) -> None:
        """The window hangs where it is: shown only while the area is still
        there, as it was."""
        area = read_area(self.area)
        self.cloak(area is None or not area.shown or (area.rect, area.seen) != self._laid)

    def guard(self, orphaned) -> None:
        """Keep the host free of this window while it hangs.  Windows'
        "(Not responding)" stand-in, a framed window of its own, would jump up
        over the host's area: none is made."""
        _api().DisableProcessWindowsGhosting()
        self._guard = _Guard(self, orphaned)

    def follow(self, minimum: Tuple[int, int]) -> Optional[Area]:
        """Lay the window over the area as it is now; None when that is gone."""
        u = _api()
        area = read_area(self.area)
        if area is None:
            return None
        self.chain = area.chain
        own(self.hwnd, area.root)
        self._follow_enabled(u, area.enabled)
        if not area.shown or empty(area.seen):
            self._laid = None
            if u.IsWindowVisible(self.hwnd):
                u.ShowWindow(self.hwnd, 0)  # SW_HIDE
            self.cloak(False)
            return area
        place, clip = layout(area, minimum)
        now = u.w.RECT()
        u.GetWindowRect(self.hwnd, u.ctypes.byref(now))
        current = (now.left, now.top, now.right, now.bottom)
        if current != place and self._asked != (place, current):
            u.SetWindowPos(self.hwnd, None, place[0], place[1], place[2] - place[0],
                           place[3] - place[1], _SWP_QUIET)
            u.GetWindowRect(self.hwnd, u.ctypes.byref(now))
            self._asked = (place, (now.left, now.top, now.right, now.bottom))
        if clip != self._clip:
            region = u.gdi.CreateRectRgn(*clip) if clip is not None else None
            if u.SetWindowRgn(self.hwnd, region, True):
                self._clip = clip  # (the region is Windows' now)
            elif region:
                u.gdi.DeleteObject(region)
        if not u.IsWindowVisible(self.hwnd):
            u.ShowWindow(self.hwnd, 8)  # SW_SHOWNA: the host keeps the keyboard
        self._laid = (area.rect, area.seen)
        self.cloak(False)  # (the guard may have, while this thread hung)
        return area

    def _follow_enabled(self, u, enabled: bool) -> None:
        """Under a modal dialog of the host its windows take no input, nor
        does a child window: this one would, and a click would bring it in
        front of that dialog."""
        if not enabled and not self._disabled and u.IsWindowEnabled(self.hwnd):
            u.EnableWindow(self.hwnd, False)
            self._disabled = True
        elif enabled and self._disabled:
            self._disabled = False
            u.EnableWindow(self.hwnd, True)

    def listen(self, moved) -> bool:
        """Call *moved* when the area or a window around it moves, shows,
        hides, is enabled or goes.  Windows reports that to this thread's
        message loop, without the host taking part."""
        u = _api()
        pid = u.w.DWORD()
        u.GetWindowThreadProcessId(self.area, u.ctypes.byref(pid))

        def event(_hook, _event, hwnd, what, _child, _thread, _time):
            try:
                if what == 0 and hwnd in self.chain:  # OBJID_WINDOW
                    moved()
            except Exception:
                _log.exception("following the host's window failed")

        self._callback = u.hook_type(event)  # (kept: Windows calls it)
        for first, last in ((_EVENT_DESTROY, _EVENT_LOCATIONCHANGE),
                            (_EVENT_MINIMIZE_START, _EVENT_MINIMIZE_END)):
            hook = u.SetWinEventHook(first, last, None, self._callback, pid.value, 0, 0)
            if hook:
                self._hooks.append(hook)
        return len(self._hooks) == 2

    def close(self) -> None:
        if self._guard is not None:
            self._guard.close()
        hooks, self._hooks = self._hooks, []
        for hook in hooks:
            _api().UnhookWinEvent(hook)


def device_minimum(size, ratio: float) -> Tuple[int, int]:
    """A minimum size in logical pixels as device pixels."""
    return (math.ceil(round(size.width() * ratio, 6)), math.ceil(round(size.height() * ratio, 6)))
