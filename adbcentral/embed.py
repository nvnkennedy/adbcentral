"""Put ADB Central inside your own program's window, and drive it.

    from adbcentral.embed import launch

    tadb = launch(parent=int(my_widget.winId()))   # ADB Central fills that window
    tadb.devices()                                 # what adb reports
    tadb.open("R58M12345", page="files")           # a device tab, on its Files page
    tadb.call("R58M12345", "shell", "getprop ro.product.model")
    for event in tadb.events():                    # devices, tabs, pages, screens, log
        print(event["type"], event)
    tadb.quit()

A program with one Settings page for all its tools starts it with
``launch(..., hide=("settings",))`` and draws ADB Central's part of that page
from ``tadb.settings_schema()``, ``tadb.settings()`` and
``tadb.apply_settings({...})`` (the ``settings_changed`` event says when a
value changed in ADB Central).

ADB Central runs as a process of its own inside the window you give it, so it
never mixes with your program's toolkit: PyQt5, PySide6, Tk, wx or no GUI at
all.  Only the standard library is used here.  :mod:`adbcentral.embed_qt` wraps
this as a Qt widget, and programs in other languages (Delphi, C#, …) speak
the same HTTP API: see EMBEDDING.md.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from typing import Iterator, Optional, Sequence

TOKEN_ENV = "ADBCENTRAL_API_TOKEN"
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW


class ADBCentralError(RuntimeError):
    """ADB Central refused a request, or could not be reached or started.
    :attr:`status` is the HTTP status (0 when there was no answer), and
    :attr:`result` what the refusal carried besides its reason (the settings
    that were wrong, for :meth:`Client.apply_settings`), else None."""

    def __init__(self, message: str, status: int = 0, result=None):
        super().__init__(message)
        self.status = status
        self.result = result


class Client:
    """The control API of an ADB Central that runs (see :func:`launch`)."""

    def __init__(self, port: int, token: str, *, host: str = "127.0.0.1", timeout: float = 30.0):
        self.base = f"http://{host}:{int(port)}/v1"
        self.token = token
        self.timeout = timeout
        # no proxy: the API is on this PC, and an office proxy would refuse it
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def request(self, method: str, path: str, body: Optional[dict] = None,
                timeout: Optional[float] = None):
        """Send one request; returns its ``result``, raises ADBCentralError.

        Asked from a thread with windows (a button's handler), the wait keeps
        answering what Windows sends that thread meanwhile: ADB Central inside
        one of its windows shares its input, and a focus change in ADB Central
        waits for the host's thread.  A host thread that only waited for the
        answer made each wait for the other."""
        if _thread_has_windows():
            return _answering_windows(lambda: self._request(method, path, body, timeout))
        return self._request(method, path, body, timeout)

    def _request(self, method, path, body, timeout):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with self._open(req, timeout=self.timeout if timeout is None else timeout) as resp:
                answer = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                answer = json.loads(exc.read().decode("utf-8"))
            except Exception:
                raise ADBCentralError(f"{method} {path}: HTTP {exc.code}", exc.code) from None
            raise ADBCentralError(answer.get("error") or f"HTTP {exc.code}", exc.code,
                                  answer.get("result")) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ADBCentralError(f"ADB Central did not answer {method} {path}: {exc}") from None
        if not answer.get("ok"):
            raise ADBCentralError(answer.get("error") or "the request failed")
        return answer.get("result")

    # ---- what ADB Central shows ----
    def info(self) -> dict:
        return self.request("GET", "/info")

    def devices(self) -> list:
        return self.request("GET", "/devices")

    def tabs(self) -> list:
        return self.request("GET", "/tabs")

    def open(self, serial: Optional[str] = None, *, page: Optional[str] = None,
             host: Optional[str] = None, port: int = 5555) -> dict:
        """Open a device tab (or bring the open one up): a connected device by
        *serial*, or a network device by *host* and *port*; *page* is one of
        terminal, logcat, files, controls, apps, phone, displays."""
        body = {"serial": serial} if serial else {"host": host, "port": port}
        if page:
            body["page"] = page
        return self.request("POST", "/open", body)

    def show(self, serial: Optional[str] = None, page: Optional[str] = None, *,
             tab: Optional[int] = None) -> dict:
        """Bring a device tab up, on *page* when given."""
        body = {"tab": tab} if tab is not None else {"serial": serial}
        if page:
            body["page"] = page
        return self.request("POST", "/show", body)

    def close_tab(self, serial: Optional[str] = None, *, tab: Optional[int] = None) -> dict:
        return self.request("POST", "/close", {"tab": tab} if tab is not None else {"serial": serial})

    def screen(self, serial: str, start: bool = True, *, display_id: Optional[int] = None) -> dict:
        """Start (or stop) the device's screen in its Device Control page."""
        body = {"serial": serial, "action": "start" if start else "stop"}
        if display_id is not None:
            body["display_id"] = int(display_id)
        return self.request("POST", "/screen", body)

    def ui(self) -> dict:
        """Which parts of the window show, the theme,
        and the window's minimum size: ``min_width`` / ``min_height`` in
        ADB Central's logical pixels, ``min_width_px`` / ``min_height_px`` in
        device pixels (the size the area you gave it must have, as
        GetClientRect counts) and ``pixel_ratio``.  An area smaller than that
        cuts ADB Central off: the ``min_size`` event says when it changes."""
        return self.request("GET", "/ui")

    def set_ui(self, **parts) -> dict:
        """Show or hide parts of the window (menubar, ribbon, sidebar,
        statusbar, log, settings, toasts; ``toolbar`` and ``tree`` name the
        ribbon and the sidebar too), or set ``theme``."""
        return self.request("POST", "/ui", parts)

    def press_toast(self, toast: str, action: str) -> dict:
        """Press a button of a toast your program shows itself: *toast* and one
        of the ``actions`` of its ``toast`` event (1.5.0)."""
        return self.request("POST", "/toast", {"toast": toast, "action": action})

    def cancel_progress(self, progress: str) -> dict:
        """Cancel the work a ``progress`` event tells of, by that event's
        ``progress`` (1.5.0)."""
        return self.request("POST", "/progress", {"progress": progress, "action": "cancel"})

    def dialog(self, name: str) -> dict:
        """Open one of ADB Central's dialogs: settings, new_target, connect or
        about (for a host that hides ADB Central's menu bar)."""
        return self.request("POST", "/dialog", {"name": name})

    # ---- ADB Central's settings, on the host's own Settings page (1.1.0) ----
    def settings_schema(self) -> dict:
        """How to draw ADB Central's settings: ``{"schema_version",
        "tool_version", "sections": [{"key", "title", "help", "fields"}],
        "actions"}`` (EMBEDDING.md, "Settings")."""
        return self.request("GET", "/settings/schema")

    def settings(self) -> dict:
        """``{key: value}`` of every setting; a password only as ``{"set": bool}``."""
        return self.request("GET", "/settings")

    def apply_settings(self, changes: dict, persist: bool = True) -> dict:
        """Check *changes* (``{key: value}``) and save all of them, or none:
        ``{"ok", "applied", "errors": {key: reason}, "next_start"}``.  A value
        ADB Central refuses comes back in *errors* (``ok`` False), not as an
        exception.  ``persist=False`` only checks them, and previews those the
        window can show at once (the theme, the font size, …)."""
        try:
            return self.request("PUT", "/settings", {"changes": dict(changes),
                                                     "persist": bool(persist)})
        except ADBCentralError as exc:
            if exc.status == 400 and isinstance(exc.result, dict) and "errors" in exc.result:
                return exc.result
            raise

    def run_settings_action(self, key: str) -> dict:
        """Run an action of the schema (``detect_adb``, ``detect_scrcpy``):
        ``{"ok", "message", "values": {key: value}}``; it saves nothing."""
        return self.request("POST", "/settings/action", {"key": key})

    # ---- while your program replaces adb or scrcpy (1.3.0) ----
    def pause(self, reason: str = "", timeout_s: float = 600) -> dict:
        """Make ADB Central let go of adb and scrcpy, so their files can be
        replaced: recordings are finished, screens, shells, logcats and
        transfers stop, then the adb server where it is ADB Central's to
        stop, and nothing starts either until :meth:`resume`.

        Returns once that is so: ``{"paused": True, "reason", "timeout_s",
        "server", "running": [{"pid", "name", "path"}]}``.  *running* is what
        runs of adb and scrcpy from ADB Central's tool folders all the same
        (another program's, a shared server): replace the files once it is
        empty.  *server* is ``"stopped"``, ``"none"`` (none ran),
        ``"shared"`` (with the network), ``"other"`` (another program's) or
        ``"running"`` (it did not stop).  It takes up to a minute or so while
        a recording is saved.  Raises ADBCentralError when it could not
        pause: everything then goes on as before.

        *reason* is shown in ADB Central's window.  A pause nobody ends ends
        by itself after *timeout_s* seconds.  Asked again, the new reason and
        time count, and *running* is read again."""
        return self.request("POST", "/pause", {"reason": reason, "timeout_s": timeout_s},
                            timeout=max(self.timeout, 120.0))

    def resume(self) -> dict:
        """End a :meth:`pause`: the adb server starts, and the tabs, shells,
        logcats and embedded screens come back by themselves.  ``{"paused":
        False, "server": whether the adb server answers, "error"}``.  Fine
        without a pause."""
        return self.request("POST", "/resume", {}, timeout=max(self.timeout, 60.0))

    def focus(self) -> dict:
        return self.request("POST", "/focus", {})

    def quit(self) -> dict:
        return self.request("POST", "/quit", {})

    # ---- the device itself ----
    def call(self, serial: str, method: str, *args, timeout: Optional[float] = None, **kwargs):
        """Run one device command (an ``ADBHandler`` method ADB Central allows,
        listed by ``info()["device_calls"]``) and return its result:
        ``{"success", "value", "error", …}``."""
        body = {"serial": serial, "method": method, "args": list(args), "kwargs": kwargs}
        return self.request("POST", "/device", body, timeout=timeout or max(self.timeout, 600.0))

    def shell(self, serial: str, command: str, *, timeout: Optional[float] = None) -> str:
        """The output of an ``adb shell`` *command*; ADBCentralError when it failed."""
        kwargs = {} if timeout is None else {"timeout": timeout}
        result = self.call(serial, "shell", command, **kwargs)
        if not result.get("success"):
            raise ADBCentralError(str(result.get("error") or "the command failed"))
        value = result.get("value") or {}
        return value.get("stdout", "") if isinstance(value, dict) else str(value)

    # ---- what happens ----
    def poll_events(self, after: int = 0, wait: float = 20.0):
        """``(events after *after*, the newest id)``, waiting up to *wait* s."""
        found = self.request("GET", f"/events?after={int(after)}&wait={float(wait):g}",
                             timeout=float(wait) + 15.0)
        return found["events"], found["last"]

    def events(self, after: Optional[int] = None, wait: float = 20.0) -> Iterator[dict]:
        """Every event from now on (from *after* when given), as it happens.
        Ends when ADB Central has closed."""
        if after is None:
            after = self.info()["events"]
        while True:
            try:
                found, after = self.poll_events(after, wait)
            except ADBCentralError:
                return
            for event in found:
                yield event
                if event.get("type") == "closing":
                    return


def _thread_has_windows() -> bool:
    """Whether the calling thread owns a window (Windows only)."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        found = []
        callback = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(
            lambda _hwnd, _param: found.append(1) and False)
        ctypes.windll.user32.EnumThreadWindows(ctypes.windll.kernel32.GetCurrentThreadId(),
                                              callback, None)
        return bool(found)
    except Exception:
        return False


def _answering_windows(work):
    """Run *work* on a helper thread; meanwhile this thread takes the
    messages other threads send its windows (and only those: nothing the
    program posted or the user typed runs here), as Windows' own COM does."""
    import ctypes
    from ctypes import wintypes

    box = {}
    done = threading.Event()

    def run():
        try:
            box["value"] = work()
        except BaseException as exc:
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=run, name="adbcentral-api-request", daemon=True).start()
    u = ctypes.windll.user32
    u.MsgWaitForMultipleObjects.argtypes = (wintypes.DWORD, ctypes.c_void_p, wintypes.BOOL,
                                            wintypes.DWORD, wintypes.DWORD)
    msg = wintypes.MSG()
    qs_sendmessage = 0x0040
    pm_noremove_sent = 0x0000 | (qs_sendmessage << 16)  # PM_NOREMOVE | PM_QS_SENDMESSAGE
    while not done.is_set():
        u.MsgWaitForMultipleObjects(0, None, False, 15, qs_sendmessage)
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, pm_noremove_sent)
    if "error" in box:
        raise box["error"]
    return box.get("value")


_K32 = []


def _kernel32():
    if _K32:
        return _K32[0]
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    k32.CloseHandle.restype = wintypes.BOOL
    _K32.append(k32)
    return k32


def _process_handle(pid: int):
    """A handle that tells when process *pid* ends (Windows), or None."""
    if os.name != "nt" or not pid:
        return None
    try:
        return _kernel32().OpenProcess(0x00100000, False, int(pid)) or None  # SYNCHRONIZE
    except Exception:
        return None


def _handle_signalled(handle) -> Optional[bool]:
    try:
        state = _kernel32().WaitForSingleObject(handle, 0)
    except Exception:
        return None
    return {0: True, 0x102: False}.get(state)  # WAIT_OBJECT_0: ended; WAIT_TIMEOUT: runs


def _close_handle(handle) -> None:
    try:
        _kernel32().CloseHandle(handle)
    except Exception:
        pass


class Embedded(Client):
    """An ADB Central this program started (see :func:`launch`)."""

    def __init__(self, port: int, token: str, *, pid: int, window: int, parent: Optional[int],
                 process: Optional[subprocess.Popen] = None, timeout: float = 30.0):
        super().__init__(port, token, timeout=timeout)
        self.pid = pid
        self.window = window  # ADB Central's own window handle
        self.parent = parent
        self.process = process
        # Opened now, while ADB Central runs, so a pid used again later
        # cannot be taken for it.
        self._handle = _process_handle(pid)

    def _ended(self) -> Optional[bool]:
        """Whether ADB Central's process has ended; None where that cannot be
        told.  Asked of the process itself: a request to the API of an ADB
        Central that has gone waits for Windows to refuse it (about 2 s)."""
        if self.process is not None and self.process.pid == self.pid:
            return self.process.poll() is not None
        if self._handle:
            return _handle_signalled(self._handle)
        if os.name != "nt" and self.pid:
            try:
                os.kill(self.pid, 0)
            except ProcessLookupError:
                return True
            except OSError:  # (there, but not this user's)
                return False
            try:  # ended but not collected yet (Linux): it has ended all the same
                with open(f"/proc/{self.pid}/stat", "rb") as fh:
                    if fh.read().rsplit(b")", 1)[-1].split()[0] == b"Z":
                        return True
            except (OSError, IndexError):
                pass
            return False
        return None

    def focus(self) -> dict:
        # (held as a window of its own, it may come forward only with this
        # program's leave)
        if os.name == "nt" and self.pid:
            try:
                import ctypes

                ctypes.windll.user32.AllowSetForegroundWindow(int(self.pid))
            except Exception:
                pass
        return super().focus()

    def running(self) -> bool:
        if self._ended():
            return False
        try:
            self.request("GET", "/info", timeout=3.0)
            return True
        except ADBCentralError:
            return False

    def close(self, timeout: float = 15.0) -> None:
        """Close ADB Central as File > Exit does, and wait for it to go."""
        try:
            self.quit()
        except ADBCentralError:
            return
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ended = self._ended()
            if ended or (ended is None and not self.running()):
                return
            time.sleep(0.05 if ended is not None else 0.2)

    def __del__(self):
        handle, self._handle = getattr(self, "_handle", None), None
        if handle:
            _close_handle(handle)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def _has_gui() -> bool:
    """Whether this Python can run ADB Central's GUI (PySide6 is there; found,
    not imported: the host's own Qt binding stays the only one loaded)."""
    import importlib.util

    try:
        return importlib.util.find_spec("PySide6") is not None
    except (ImportError, ValueError):
        return False


def _bundled_gui() -> Optional[str]:
    """The Windows app the wheel carries, unpacked once per version
    (:mod:`bundled`), or None."""
    if os.name != "nt":
        return None
    try:
        from . import bundled
    except Exception:
        return None
    if not bundled.available():
        return None
    return bundled.ensure_app()


def command(exe: Optional[str] = None) -> list:
    """What starts ADB Central: *exe* (an ``ADBCentral.exe``), else the
    ADB Central of this Python, with no console window.  ADB Central's GUI runs on
    PySide6: in a Python without it (a PyQt5 program's, say) the app the
    Windows wheel carries is started instead."""
    if exe:
        return [exe]
    if not _has_gui():
        bundled = _bundled_gui()
        if bundled:
            return [bundled]
    python = sys.executable
    if os.name == "nt":
        windowless = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.isfile(windowless):
            python = windowless
    return [python, "-m", "adbcentral.gui.app"]


def launch(parent: Optional[int] = None, *, exe: Optional[str] = None, hide: Sequence[str] = (),
           api_port: int = 0, timeout: float = 90.0, extra_args: Sequence[str] = (),
           layout: Optional[str] = None, theme: Optional[str] = None,
           hosting: str = "child", host_name: Optional[str] = None) -> Embedded:
    """Start ADB Central inside the window *parent* (a window handle: ``int(
    widget.winId())`` in Qt), or as a window of its own when None, and wait
    until its control API answers.

    *hide* leaves out parts of its window (menubar, ribbon, sidebar,
    statusbar, log; toolbar and tree are the ribbon's and the sidebar's
    7.0.0 names; ``settings``: ADB Central's own ways to its settings, for a
    program whose Settings page shows them through :meth:`Client.settings_schema`).
    *layout* (``"standard"`` or ``"compact"``) and *theme* (a theme's key or name) are
    this run's View > Layout and theme from the first paint, not saved: the
    host's own, so ADB Central never comes up in another and then switches.
    *hosting* (1.3.0, Windows): ``"child"`` makes ADB Central a child window of
    *parent*; ``"owned"`` a window of its own that is kept over it, so that
    neither program can freeze the other (EMBEDDING.md, "Two ways to hold it").
    *host_name* (1.6.0): the host program's name, for what ADB Central says of
    it ("<name> updates ADB Central"); without it, "the host program".
    Raises ADBCentralError when it did not start within
    *timeout* seconds (its first start may fetch adb and scrcpy)."""
    if hosting not in ("child", "owned"):
        raise ValueError(f'hosting is "child" or "owned", not {hosting!r}')
    token = secrets.token_urlsafe(32)
    folder = tempfile.mkdtemp(prefix="adbcentral-embed-")
    handshake = os.path.join(folder, "handshake.json")
    args = command(exe) + ["--api-port", str(int(api_port)), "--handshake-file", handshake]
    if parent is not None:
        args += ["--embed-into", str(int(parent))]
        if hosting != "child":  # (an older ADBCentral.exe does not know it)
            args += ["--hosting", hosting]
    if hide:
        args += ["--hide", ",".join(hide)]
    if layout:
        args += ["--layout", str(layout)]
    if theme:
        args += ["--theme", str(theme)]
    if host_name:  # (an older ADB Central ignores it)
        args += ["--host-name", str(host_name)]
    args += [str(a) for a in extra_args]
    env = dict(os.environ, **{TOKEN_ENV: token})
    try:
        process = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=_NO_WINDOW)
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise ADBCentralError(f"ADB Central could not be started ({args[0]}): {exc}") from None
    try:
        found = _wait_for_handshake(handshake, process, timeout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if found.get("error"):
        raise ADBCentralError(f"ADB Central did not start: {found['error']}")
    if found.get("token") != token:
        raise ADBCentralError("ADB Central answered with another token")
    return Embedded(found["port"], token, pid=found.get("pid", process.pid),
                    window=found.get("window", 0), parent=parent, process=process)


def _wait_for_handshake(path: str, process: subprocess.Popen, timeout: float) -> dict:
    """The handshake ADB Central writes once its window is up."""
    deadline = time.monotonic() + timeout
    ended = None
    while time.monotonic() < deadline:
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, ValueError):
                pass  # (being replaced this instant: read it again)
        code = process.poll()
        if code not in (None, 0):
            raise ADBCentralError(f"ADB Central ended with exit code {code} before its window was up")
        if code == 0:
            # A launcher that hands over to another process ends with 0 at
            # once; an ADB Central that ended with 0 and wrote nothing is gone.
            ended = ended or time.monotonic()
            if time.monotonic() - ended > 5.0:
                raise ADBCentralError("ADB Central closed before its window was up")
        time.sleep(0.1)
    raise ADBCentralError(f"ADB Central was not up within {timeout:g} s")
