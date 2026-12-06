"""ADB Central inside a host's window takes the host's DPI awareness, in the
value Qt 6 reads: per monitor V2 is ``dpiawareness=3``.

Windows reports V1 and V2 both as awareness 2, and Qt 6 reads
``dpiawareness=2`` as V1: inside a V2 host (Qt 6's own default) ADB Central ran
V1, on its own V2, and its screen mirror looked blurry only when embedded.
The hosts here are real windows, made in each awareness on this thread."""
import sys

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui import embedding  # noqa: E402

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' DPI awareness")

# DPI_AWARENESS_CONTEXT_* values
_UNAWARE, _SYSTEM, _PER_MONITOR, _PER_MONITOR_V2 = -1, -2, -3, -4


def _host_window(context):
    """A plain window made while this thread is in the awareness *context*
    (a window keeps the awareness it was made in), and how to destroy it."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
    u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                  wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                  wintypes.HINSTANCE, wintypes.LPVOID)
    u.CreateWindowExW.restype = wintypes.HWND
    u.DestroyWindow.argtypes = (wintypes.HWND,)
    before = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(context))
    if not before:
        pytest.skip("this Windows cannot set a thread's DPI awareness")
    try:
        hwnd = u.CreateWindowExW(0, "STATIC", "host", 0, 0, 0, 100, 100,
                                 None, None, None, None)
    finally:
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
    assert hwnd, "could not make the host window"
    return hwnd, lambda: u.DestroyWindow(hwnd)


@windows
@pytest.mark.parametrize("context, value", [
    (_UNAWARE, 0), (_SYSTEM, 1), (_PER_MONITOR, 2), (_PER_MONITOR_V2, 3),
])
def test_adbcentral_takes_the_hosts_dpi_awareness(context, value):
    hwnd, destroy = _host_window(context)
    try:
        environ = {}
        assert embedding.match_host_dpi(hwnd, environ) == value
        assert environ == {"QT_QPA_PLATFORM": f"windows:dpiawareness={value}"}
    finally:
        destroy()


@windows
def test_a_hosts_own_dpiawareness_3_is_kept():
    """A host that passes per monitor V2 itself keeps it."""
    hwnd, destroy = _host_window(_PER_MONITOR)
    try:
        environ = {"QT_QPA_PLATFORM": "windows:dpiawareness=3"}
        assert embedding.match_host_dpi(hwnd, environ) is None
        assert environ == {"QT_QPA_PLATFORM": "windows:dpiawareness=3"}
    finally:
        destroy()


def test_an_unknown_awareness_is_left_alone(monkeypatch):
    """Where Windows answers something else, Qt chooses (its default, V2)."""
    if sys.platform != "win32":
        assert embedding.match_host_dpi(1, {}) is None  # (off Windows: nothing to match)
        return
    import ctypes

    class _Call:
        def __init__(self, answer):
            self.answer = answer

        def __call__(self, *_args):
            return self.answer

    user32 = type("user32", (), {
        "GetWindowDpiAwarenessContext": _Call(1234),
        "GetAwarenessFromDpiAwarenessContext": _Call(7),
        "AreDpiAwarenessContextsEqual": _Call(0),
    })()
    monkeypatch.setattr(ctypes, "windll", type("windll", (), {"user32": user32})())
    environ = {}
    assert embedding.match_host_dpi(1, environ) is None
    assert environ == {}
