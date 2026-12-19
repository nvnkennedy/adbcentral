"""ADB Central inside another program's window.

``adbcentral gui --embed-into <window handle>`` (``ADBCentral.exe --embed-into``
for the standalone app) puts the whole app into a window of another program:
PyQt5, PySide6, Delphi, C#, anything that has a window handle.  It fills that
window's client area, follows its size, and closes when that window goes.

``--api-port`` starts the control API (:mod:`adbcentral.gui.control_api`), and
``--handshake-file`` says where ADB Central writes how to reach it, once its
window is up.  The API's token comes from ``ADBCENTRAL_API_TOKEN`` when the
host chose one, else ADB Central makes one and the handshake file holds it.

The host side, in Python, is :mod:`adbcentral.embed` (and
:mod:`adbcentral.embed_qt`, a Qt widget); EMBEDDING.md describes the rest.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from dataclasses import dataclass
from typing import Optional, Tuple

TOKEN_ENV = "ADBCENTRAL_API_TOKEN"

# Parts of the window a host may leave out (--hide, and the API's /v1/ui).
# "settings" (1.1.0) is ADB Central's own ways to its settings (Tools ›
# Settings…, the Themes menu, View › Toggle dark / light theme) for a host
# that shows them on its own page (settings_api); POST /v1/dialog still opens
# the Settings dialog.
# "toasts": ADB Central's own toasts and progress popups, for a host that shows
# them itself from the toast and progress events (notices).
HIDE_PARTS = ("menubar", "ribbon", "sidebar", "statusbar", "log", "toolbar", "tree", "settings",
              "toasts")
# 7.0.0 names the ribbon the toolbar and the sidebar the session tree: either
# name works, for --hide, the control API and set_ui_parts.
PART_ALIASES = {"toolbar": "ribbon", "tree": "sidebar"}


@dataclass
class EmbedOptions:
    """What the command line asked for."""

    parent: Optional[int] = None  # the window handle to live in
    api_port: Optional[int] = None  # None: no control API; 0: any free port
    handshake: Optional[str] = None  # where the API's address and token go
    hide: Tuple[str, ...] = ()  # parts of the window to leave out
    token: Optional[str] = None  # the API's token, when the host chose it
    layout: Optional[str] = None  # View > Layout for this run: "standard" or "compact"
    theme: Optional[str] = None  # the theme for this run (a theme key)
    window_ties: bool = True  # --window-ties off: gui/window_ties does nothing
    hosting: str = "child"  # how it lives there: "child" or "owned" (see owned_window)
    host_name: Optional[str] = None  # the host program's name, for what ADB Central says of it

    @property
    def embedded(self) -> bool:
        return self.parent is not None

    @property
    def api(self) -> bool:
        return self.api_port is not None or self.handshake is not None


# The options of this process, once main() has read them.
_ACTIVE = EmbedOptions()


def active() -> EmbedOptions:
    return _ACTIVE


def hosting() -> str:
    """"child" or "owned" inside another program's window, else ""."""
    return _ACTIVE.hosting if _ACTIVE.embedded else ""


def is_embedded() -> bool:
    """Whether this ADB Central lives inside another program's window."""
    return _ACTIVE.embedded


def _window_handle(text: str) -> int:
    try:
        value = int(str(text).strip(), 0)  # 1234, or 0x4D2 as Spy++ shows it
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a window handle: {text!r}")
    if value <= 0:
        raise argparse.ArgumentTypeError(f"not a window handle: {text!r}")
    return value


def _api_port(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a port: {text!r}")
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("the port must be 0 (any free one) to 65535")
    return value


def _hide_parts(text: str) -> Tuple[str, ...]:
    parts = tuple(p.strip().lower() for p in str(text).split(",") if p.strip())
    unknown = [p for p in parts if p not in HIDE_PARTS]
    if unknown:
        raise argparse.ArgumentTypeError(
            f"cannot hide {', '.join(unknown)}: the parts are {', '.join(HIDE_PARTS)}")
    return parts


LAYOUTS = ("standard", "compact")
HOSTINGS = ("child", "owned")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """The embedding options, on *parser* (``adbcentral gui`` has them too)."""
    parser.add_argument(
        "--embed-into", dest="parent", type=_window_handle, metavar="HWND",
        help="live inside this window of another program (its handle, decimal or 0x hex)")
    parser.add_argument(
        "--hosting", choices=HOSTINGS, type=str.lower, default="child", metavar="HOW",
        help="how to live there: child (a child window, the default) or owned (a window of its "
             "own laid over that one, so that neither program can freeze the other)")
    parser.add_argument(
        "--host-name", dest="host_name", metavar="NAME",
        help="the name of the program ADB Central lives in, for what it says of that program "
             "(\"<NAME> updates ADB Central\")")
    parser.add_argument(
        "--window-ties", dest="window_ties", choices=("on", "off"), type=str.lower,
        default="on", metavar="ON|OFF",
        help="off: leave the hidden ties between this program's windows and the host's as "
             "Windows makes them (one that hangs may then freeze the other)")
    parser.add_argument(
        "--api-port", type=_api_port, metavar="PORT",
        help="start the control API on 127.0.0.1 at this port (0: any free one)")
    parser.add_argument(
        "--handshake-file", dest="handshake", metavar="FILE",
        help="write the control API's address and token to FILE once the window is up")
    parser.add_argument(
        "--hide", type=_hide_parts, default=(), metavar="PARTS",
        help="leave out parts of the window, comma separated: " + ", ".join(HIDE_PARTS))
    parser.add_argument(
        "--layout", choices=LAYOUTS, type=str.lower, metavar="LAYOUT",
        help="View > Layout for this run, from the first paint (not saved): " + " or ".join(LAYOUTS))
    parser.add_argument(
        "--theme", metavar="NAME",
        help="the theme for this run, from the first paint (not saved): a theme's key or "
             "name (GET /v1/settings/schema lists them)")


def parse(argv) -> EmbedOptions:
    """The embedding options in *argv*; anything else in it is left alone.
    Raises SystemExit (argparse's usage error) for a bad value."""
    parser = argparse.ArgumentParser(prog="adbcentral gui", add_help=False)
    add_arguments(parser)
    known, _rest = parser.parse_known_args([str(a) for a in (argv or [])])
    return EmbedOptions(parent=known.parent, api_port=known.api_port,
                        handshake=known.handshake, hide=tuple(known.hide or ()),
                        layout=known.layout, theme=known.theme, hosting=known.hosting,
                        window_ties=known.window_ties != "off",
                        host_name=(known.host_name or "").strip() or None)


def take_token(environ=None) -> Optional[str]:
    """The token the host chose, taken out of the environment so nothing
    ADB Central starts (a terminal, scrcpy) inherits it."""
    environ = os.environ if environ is None else environ
    token = (environ.pop(TOKEN_ENV, "") or "").strip()
    return token or None


def activate(options: EmbedOptions) -> None:
    global _ACTIVE
    _ACTIVE = options


# ---- Windows: the host's window -------------------------------------------------
def _user32():
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.IsWindow.argtypes = (wintypes.HWND,)
    u.IsWindow.restype = wintypes.BOOL
    u.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    u.GetClientRect.restype = wintypes.BOOL
    return ctypes, wintypes, u


def host_alive(hwnd: int) -> bool:
    """Whether the window *hwnd* still exists (always True off Windows)."""
    if os.name != "nt":
        return True
    try:
        _c, _w, u = _user32()
        return bool(u.IsWindow(hwnd))
    except Exception:
        return True


# How long a host's window may take to answer, and how long one that did not
# is not asked again (a host that hangs costs one short wait a second).
_HOST_ANSWER_MS = 200
_HOST_SILENT_S = 1.0
_silent_until = {}


def host_answers(hwnd: int) -> bool:
    """Whether the thread of the host's window *hwnd* takes messages now
    (True off Windows, and for a window that is gone: nothing waits on it).

    Anything that moves the keyboard or the order of windows between the two
    programs waits for both.  Ask this first."""
    if os.name != "nt" or not hwnd:
        return True
    try:
        import ctypes
        import threading
        import time
        from ctypes import wintypes

        u = ctypes.WinDLL("user32")  # (argument types of its own)
        u.IsWindow.argtypes = (wintypes.HWND,)
        u.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.c_void_p)
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.SendMessageTimeoutW.argtypes = (
            wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t, wintypes.UINT,
            wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
        u.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        if not u.IsWindow(hwnd):
            return True
        if int(u.GetWindowThreadProcessId(hwnd, None) or 0) == threading.get_native_id():
            return True
        now = time.monotonic()
        if _silent_until.get(hwnd, 0.0) > now:
            return False
        answer = ctypes.c_size_t()
        if u.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x0002,  # WM_NULL, SMTO_ABORTIFHUNG
                                 _HOST_ANSWER_MS, ctypes.byref(answer)):
            _silent_until.pop(hwnd, None)
            return True
        _silent_until[hwnd] = time.monotonic() + _HOST_SILENT_S
        return False
    except Exception:
        return True


def host_client_size(hwnd: int) -> Optional[Tuple[int, int]]:
    """``(width, height)`` of *hwnd*'s client area in device pixels, or None."""
    if os.name != "nt":
        return None
    try:
        ctypes, wintypes, u = _user32()
        rect = wintypes.RECT()
        if not u.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        return max(0, rect.right - rect.left), max(0, rect.bottom - rect.top)
    except Exception:
        return None


def match_host_dpi(hwnd: int, environ=None) -> Optional[int]:
    """Make this process as DPI aware as the host's window, before Qt starts.

    Windows does not let a window of one DPI awareness hold a child of
    another one well: a Delphi or WinForms program that is not per-monitor
    aware showed ADB Central scaled wrongly or not at all.  Returns the value
    given to Qt's ``dpiawareness`` (0 unaware, 1 system, 2 per monitor V1,
    3 per monitor V2), or None when it was left alone: off Windows, on a
    Windows before 10 1607, or when QT_QPA_PLATFORM was set on purpose (a host
    that passes ``windows:dpiawareness=3`` itself keeps it).

    Windows reports both per-monitor kinds as awareness 2, but Qt 6 reads
    ``dpiawareness=2`` as V1: a V2 host (the usual one, Qt 6's own default)
    had ADB Central run V1 inside it, V2 on its own, and its screen mirror
    looked blurry only when embedded.  The host's context is compared with
    V2 itself, so a V2 host gets 3."""
    environ = os.environ if environ is None else environ
    if os.name != "nt" or environ.get("QT_QPA_PLATFORM"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        u.GetWindowDpiAwarenessContext.argtypes = (wintypes.HWND,)
        u.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        u.GetAwarenessFromDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        u.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
        context = u.GetWindowDpiAwarenessContext(hwnd)
        if not context:
            return None
        awareness = int(u.GetAwarenessFromDpiAwarenessContext(context))
        if awareness == 2 and _is_per_monitor_v2(u, context):
            awareness = 3
    except Exception:
        return None
    if awareness not in (0, 1, 2, 3):
        return None
    environ["QT_QPA_PLATFORM"] = f"windows:dpiawareness={awareness}"
    return awareness


#: DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_PER_MONITOR_V2 = -4


def _is_per_monitor_v2(user32, context) -> bool:
    """Whether the DPI awareness *context* is per monitor V2 (Windows 10 1703
    and later; False where Windows cannot tell)."""
    import ctypes

    try:
        equal = user32.AreDpiAwarenessContextsEqual
        equal.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        equal.restype = ctypes.c_int
        return bool(equal(context, ctypes.c_void_p(_PER_MONITOR_V2)))
    except Exception:
        return False


_WS_EX_NOPARENTNOTIFY = 0x00000004
_GWL_EXSTYLE = -20
_GWLP_HWNDPARENT = -8


def host_root(hwnd: int) -> int:
    """The top-level window of the host window *hwnd* (0 when unknown)."""
    if os.name != "nt" or not hwnd:
        return 0
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        u.GetAncestor.restype = wintypes.HWND
        u.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        return int(u.GetAncestor(hwnd, 2) or 0)  # GA_ROOT
    except Exception:
        return 0


def own_by(hwnd: int, owner: int) -> bool:
    """Make the host's top-level window *owner* the owner of ADB Central's
    top-level window *hwnd* (a dialog, a menu, a message box) when it has
    none.  An owned window stays in front of its owner: without one, a
    dialog of ADB Central inside a host went behind the host's window, where
    nobody could see it.  Returns True when the owner was set."""
    if os.name != "nt" or not hwnd or not owner:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        u.GetWindow.restype = wintypes.HWND
        u.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        put = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        put.restype = ctypes.c_ssize_t
        put.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
        if u.GetWindow(hwnd, 4):  # GW_OWNER: it has one already
            return False
        put(hwnd, _GWLP_HWNDPARENT, owner)
        # In front of its owner now, not only from the next change of order:
        # in the always-on-top band too when the host's window is in it
        get = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        get.restype = ctypes.c_ssize_t
        get.argtypes = (wintypes.HWND, ctypes.c_int)
        u.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT)
        on_top = bool(get(owner, _GWL_EXSTYLE) & 0x00000008)  # WS_EX_TOPMOST
        # (NOOWNERZORDER: without it Windows moves the owner along, and waits
        # for the host's thread to take that)
        u.SetWindowPos(hwnd, wintypes.HWND(-1 if on_top else 0), 0, 0, 0, 0,
                       0x0001 | 0x0002 | 0x0010 | 0x0200)  # NOSIZE | NOMOVE | NOACTIVATE
        return True
    except Exception:
        return False


def keep_to_itself(hwnd: int) -> bool:
    """Stop Windows telling the host about ADB Central's own windows.

    A window that is created, destroyed or clicked inside another one sends
    WM_PARENTNOTIFY up the chain of its parents, and waits for each to take
    it.  Inside a host that meant every window ADB Central made (a device tab,
    the phone's screen) waited for the host's own thread: a host waiting on
    the control API at that moment, as a button's handler does, and
    ADB Central waiting on the host, both stood still until the request gave
    up.  With WS_EX_NOPARENTNOTIFY on ADB Central's window the notices end
    there.  Returns True when the style had to be set."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        get = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        put = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        get.restype = put.restype = ctypes.c_ssize_t
        get.argtypes = (wintypes.HWND, ctypes.c_int)
        put.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
        style = get(hwnd, _GWL_EXSTYLE)
        if style & _WS_EX_NOPARENTNOTIFY:
            return False
        put(hwnd, _GWL_EXSTYLE, style | _WS_EX_NOPARENTNOTIFY)
        return True
    except Exception:
        return False


# ---- the handshake -----------------------------------------------------------------
def write_handshake(path: str, info: dict) -> None:
    """Write *info* to *path* as JSON, whole or not at all: a host polling for
    the file never reads half of it."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    temp = f"{path}.{os.getpid()}.tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    os.replace(temp, path)


# ---- the window inside the host ----------------------------------------------------
try:
    from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
except ImportError:  # the host side imports this module's helpers without Qt
    QObject = object
    Signal = None


if Signal is not None:

    def settable_size(window, wanted):
        """The size Qt gives *window* when asked for *wanted* (a QSize): each
        side within the window's maximum and then at least its minimum, as
        QWidget.setGeometry makes it."""
        return wanted.boundedTo(window.maximumSize()).expandedTo(window.minimumSize())

    def minimum_report(window) -> dict:
        """The smallest size *window* takes, for a host that wants to give it
        room: ``min_width`` / ``min_height`` in ADB Central's logical pixels,
        ``min_width_px`` / ``min_height_px`` in device pixels (what the host's
        area must measure, as GetClientRect counts it), and ``pixel_ratio``
        (device pixels per logical one; ADB Central's and the host's logical
        pixels differ when their DPI scaling does).

        It is the page's on screen (1.1.0): its height counts the rows its
        toolbars wrap into at the width the window has now, so a narrower
        area may ask for more height (another ``min_size`` event).  The
        layout's own minimum counts too while Qt has yet to apply it."""
        size = window.minimumSize()
        hint = getattr(window, "minimumSizeHint", None)
        if hint is not None:
            try:
                size = size.expandedTo(hint())
            except RuntimeError:  # the window is being destroyed
                pass
        try:
            ratio = float(window.devicePixelRatioF() or 1.0)
        except RuntimeError:  # the window is being destroyed
            ratio = 1.0
        width, height = max(0, size.width()), max(0, size.height())
        return {
            "min_width": width, "min_height": height,
            # an area this big in device pixels is at least the minimum in
            # logical ones (see Embedder._follow's rounding)
            "min_width_px": math.ceil(round(width * ratio, 6)),
            "min_height_px": math.ceil(round(height * ratio, 6)),
            "pixel_ratio": round(ratio, 4),
        }

    def close_window(window, reason: str) -> None:
        """Close ADB Central's *window* as File > Exit does, and end the event
        loop whatever else is open.  *reason* goes into the control API's
        ``closing`` event.

        ``QApplication.quit()`` asks every window first, and a modal dialog
        that does not close (one that waits for an answer, one that shows
        progress) calls it off: the main window had gone by then, and the
        process stayed without one.  ``exit`` ends every loop, the dialogs'
        own too."""
        from PySide6.QtWidgets import QApplication

        if getattr(window, "_tearing_down", False):
            # It is closing already, and may be saving a recording: ending the
            # loops now would cut that.  Looked at again until it has closed.
            QTimer.singleShot(100, lambda: close_window(window, reason))
            return
        try:
            if not getattr(window, "_closing", False):
                window._close_reason = reason
                window.close()
        finally:
            QApplication.exit(0)

    class _Owners(QObject):
        """Gives every window ADB Central shows besides its own (dialogs,
        menus, message boxes) the host's top-level window as owner.

        Qt makes a dialog's parent window its owner, but refuses one that
        lives inside another window ("transient parent must be a top level
        window") and, as the dialog shows, sets no owner at all: the owner is
        set here, and once more just after Qt has shown the window."""

        def __init__(self, main_window, owner: int):
            super().__init__(main_window)
            self._main = main_window
            self._owner = owner

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Show:
                try:
                    if obj.isWidgetType() and obj.isWindow() and obj is not self._main:
                        hwnd = int(obj.winId())
                        own_by(hwnd, self._owner)
                        QTimer.singleShot(0, lambda h=hwnd: own_by(h, self._owner))
                except RuntimeError:
                    pass
            return False

    class Embedder(QObject):
        """Keeps *window* inside the host window *parent*: as its child, the
        size of its client area, until it goes (then :attr:`host_closed`).

        An area smaller than the window's minimum size (a page that needs more
        room) leaves the window at its minimum, sticking out of the area: the
        host learns the minimum from the control API (``GET /v1/ui``, the
        ``min_size`` event) and can make room."""

        host_closed = Signal()
        POLL_MS = 120

        def __init__(self, window, parent: int):
            super().__init__(window)
            self._window = window
            self._parent = int(parent)
            self._host = None
            # (what was asked for, the geometry Qt made of it): not asked again
            # while both stay the same
            self._asked = None
            self._timer = QTimer(self)
            self._timer.setInterval(self.POLL_MS)
            self._timer.timeout.connect(self._follow)
            self._closed = False

        def window_closed(self) -> None:
            """The window has closed (File > Exit): it is not laid or shown
            again.  Only the host's end is still waited for."""
            self._closed = True

        @property
        def parent_handle(self) -> int:
            return self._parent

        def attach(self) -> bool:
            """Put the window inside the host's; False when there is no such
            window (the host gave a wrong handle, or has closed already)."""
            from PySide6.QtGui import QWindow

            if not host_alive(self._parent):
                return False
            host = QWindow.fromWinId(self._parent)
            if host is None:
                return False
            self._host = host
            window = self._window
            # no frame or title bar: the host's window is the frame
            window.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
            window.winId()  # the native window, to be given its parent
            window.windowHandle().setParent(host)
            keep_to_itself(int(window.winId()))
            root = host_root(self._parent)
            if root:
                from PySide6.QtWidgets import QApplication

                self._owners = _Owners(window, root)
                QApplication.instance().installEventFilter(self._owners)
            self._follow()
            window.show()
            self._timer.start()
            return True

        def detach(self) -> None:
            self._timer.stop()

        def _follow(self) -> None:
            if not host_alive(self._parent):
                self._timer.stop()
                self.host_closed.emit()
                return
            if self._closed:
                return
            window = self._window
            keep_to_itself(int(window.winId()))  # (Qt may set the styles again)
            size = host_client_size(self._parent)
            if size is None:
                return
            ratio = float(window.devicePixelRatioF() or 1.0)
            area = QSize(max(1, round(size[0] / ratio)), max(1, round(size[1] / ratio)))
            fit = getattr(window, "fit_host_area", None)
            if callable(fit):
                fit(area)  # (the sessions side by side go by it, see MainWindow)
            # What Qt can set: never smaller than the window's minimum.  Asked
            # for the area itself, a window clamped to its minimum never
            # equalled it, and was resized again every POLL_MS, for ever.
            wanted = QRect(QPoint(0, 0), settable_size(window, area))
            current = window.geometry()
            if current == wanted:
                self._asked = None
                return
            if self._asked == (wanted, current):
                return  # asked for already, and this is what came of it
            window.setGeometry(wanted)
            self._asked = (wanted, window.geometry())

    def end_orphaned() -> None:
        """The host has gone while ADB Central hangs: nobody sees a window of
        it, and nobody could close it.  (On a guard's thread, this one's or
        window_ties'; the adb clients end with the process.)"""
        import logging

        logging.getLogger("adbcentral.gui").error(
            "the host program has gone while ADB Central did not answer: ending it")
        from ..proctree import end_this_process
        from . import scrcpy_watch

        try:
            from ..scrcpy import stop_all

            # (a recording gets its time to write the MP4's index)
            stop_all(timeout=15.0 if scrcpy_watch.recording() else 1.0)
        finally:
            end_this_process(1)

    class OwnedEmbedder(Embedder):
        """Keeps *window* over the host window *parent*, as a window of its
        own with an input queue of its own (see :mod:`.owned_window`)."""

        def attach(self) -> bool:
            from .owned_window import Overlay

            if not host_alive(self._parent):
                return False
            window = self._window
            window.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
            # shown without taking the keyboard from the host
            window.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self._overlay = Overlay(int(window.winId()), self._parent)
            self._busy = False
            self._follow()  # its place and its owner before it is first seen
            window.show()
            self._follow()
            self._overlay.listen(self._follow)
            self._overlay.guard(end_orphaned)
            self._timer.start()  # (what no event tells, and a lost one)
            return True

        def detach(self) -> None:
            super().detach()
            self._overlay.close()

        def window_closed(self) -> None:
            super().window_closed()
            self._overlay.close()  # (no event of the host, and no guard)

        def _follow(self) -> None:
            if self._busy:
                return  # (Qt ran an event inside the one before)
            self._busy = True
            try:
                self._lay_over()
            finally:
                self._busy = False

        def _lay_over(self) -> None:
            from .owned_window import device_minimum, read_area

            area = read_area(self._parent) if host_alive(self._parent) else None
            if area is None:
                self.detach()
                self.host_closed.emit()
                return
            if self._closed:
                return  # (following it once more would show it again)
            window = self._window
            ratio = float(window.devicePixelRatioF() or 1.0)
            fit = getattr(window, "fit_host_area", None)
            if callable(fit):
                fit(QSize(max(1, round((area.rect[2] - area.rect[0]) / ratio)),
                          max(1, round((area.rect[3] - area.rect[1]) / ratio))))
            self._overlay.hwnd = int(window.winId())
            self._overlay.follow(device_minimum(window.minimumSize(), ratio))

    def embedder(window, options: EmbedOptions) -> Embedder:
        """What keeps *window* in the host's, as *options* ask."""
        owned = options.hosting == "owned" and os.name == "nt"
        return (OwnedEmbedder if owned else Embedder)(window, options.parent)
