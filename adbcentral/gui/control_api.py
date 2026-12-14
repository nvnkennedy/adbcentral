"""The control API: another program drives ADB Central, on this PC.

HTTP with JSON, on 127.0.0.1 only, so any language can use it (Python,
Delphi, C#, a shell with curl).  Every request carries the token:
``Authorization: Bearer <token>``.  Answers are ``{"ok": true, "result": …}``
or ``{"ok": false, "error": "…"}`` with a matching HTTP status.

    GET  /v1/info                  this ADB Central: version, window, what it offers
    GET  /v1/devices               the devices adb reports, and which are open
    GET  /v1/tabs                  the open tabs, and the page each shows
    GET  /v1/ui                    which parts of the window show, and its minimum size
    GET  /v1/events?after=N&wait=S what happened since event N (waits up to S s)
    POST /v1/open                  {"serial"} or {"host", "port"}, optional "page"
    POST /v1/show                  {"serial" or "index", "page"}: bring a tab and page up
    POST /v1/close                 {"serial" or "index"}: close a tab
    POST /v1/screen                {"serial", "action": "start"|"stop", "display_id"}
    POST /v1/device                {"serial", "method", "args", "kwargs"}: a device command
    POST /v1/ui                    {"menubar", "ribbon", "sidebar", "statusbar", "log",
                                    "settings", "theme": name}
                                   ("toolbar" = "ribbon", "tree" = "sidebar")
    POST /v1/dialog                {"name": "settings"|"new_target"|"connect"|"about"}
    POST /v1/pause                 {"reason", "timeout_s"}: let go of adb and scrcpy
                                   (the host replaces their files)
    POST /v1/resume                go on after a pause
    POST /v1/focus                 give ADB Central the keyboard
    POST /v1/quit                  close ADB Central
    GET  /v1/settings/schema       how a host draws ADB Central's settings (settings_api)
    GET  /v1/settings              their values (a password only as {"set": true|false})
    PUT  /v1/settings              {"changes": {key: value}, "persist": true}: checked, then
                                   all saved or none (400 with "result" when one is wrong)
    POST /v1/settings/action       {"key": "detect_adb"|…}: values for the settings page

Requests that change the window run on its thread; device commands run on
the request's own thread, so a long ``shell`` never holds the window up.  A
request that only reads (devices, tabs, parts, info) waits half a second for
the window at most, then answers with what it showed at its last look (a
host's window and ADB Central's share their input on Windows: each may be
waiting on the other for a moment, and a read must never make that worse).  A
browser can't use the API: a request with an ``Origin`` header is refused, and
it never knows the token.  EMBEDDING.md has the details and examples.
"""

from __future__ import annotations

import base64
import dataclasses
import hmac
import inspect
import json
import logging
import os
import secrets
import sys
import threading
import time
import urllib.parse
from collections import deque
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from .. import __version__
from . import busy, embedding, notices
from . import settings as settings_mod
from . import settings_api
from .host_pause import DEFAULT_TIMEOUT_S, MAX_TIMEOUT_S

API_VERSION = 1
_MAX_BODY = 1 << 20  # a request is a few hundred bytes; never read a flood
_WAIT_MAX_S = 60.0  # the longest /v1/events waits for something to happen

# The pages of a device tab, by the names the API gives them, and DeviceTab's own.
PAGES = {
    "terminal": "shell", "logcat": "logcat", "files": "files", "controls": "controls",
    "screen": "controls", "apps": "apps", "phone": "phone", "displays": "ivi",
}

# ADB Central's own dialogs a host may open (its menu bar may be hidden), by the
# MainWindow method that opens each.
DIALOGS = {"settings": "show_settings", "new_target": "new_session",
           "connect": "open_connect", "about": "_about"}

# Device commands the API runs (ADBHandler methods), each a request that ends.
# Streaming ones (logcat, an interactive shell, a mirror) are left out: they
# belong in the window, where they have a page.
DEVICE_CALLS = frozenset((
    "shell", "shell_many", "getprop", "get_state", "get_serialno", "device_info",
    "build_info", "battery", "battery_status", "health", "is_automotive", "quick_identity",
    "keyevent", "keyevents", "input_text", "tap", "swipe", "scroll", "tap_center",
    "screen_on", "screen_off", "media", "expand_notifications", "collapse_notifications",
    "get_brightness", "set_brightness", "open_url", "open_settings",
    "set_wifi", "set_bluetooth", "set_airplane",
    "reboot", "root", "unroot", "remount", "wait_for_device", "wait_for_boot",
    "list_dir", "make_dir", "remove", "move", "copy", "stat_path", "chmod",
    "push", "pull", "install", "install_multiple", "uninstall", "list_packages",
    "clear_app", "start_app", "start_activity", "stop_app", "grant", "revoke",
    "current_activity", "screenshot", "list_displays",
    "forward", "reverse", "list_forwards", "remove_forward",
    "dial", "end_call", "call_state", "call_log", "sms_list", "send_sms",
))


class ApiError(Exception):
    """A request the API answers with *status* and *message* (and *result*,
    when the answer carries one: the settings that were wrong, say)."""

    def __init__(self, status: int, message: str, result=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.result = result


def jsonable(value, depth: int = 0):
    """*value* as JSON can carry it: results and records as objects, bytes
    as ``{"base64": …}``, anything else as its text."""
    if depth > 8:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return {"base64": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(v, depth + 1) for v in value]
    if isinstance(value, BaseException):
        return f"{type(value).__name__}: {value}"
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: jsonable(getattr(value, f.name), depth + 1)
                for f in dataclasses.fields(value)}
    if hasattr(value, "_asdict"):
        return jsonable(value._asdict(), depth + 1)
    return str(value)


class EventLog:
    """What happened, numbered, for ``GET /v1/events``: the last *keep* events,
    and a wait for the next one."""

    def __init__(self, keep: int = 1000):
        self._items = deque(maxlen=keep)
        self._last = 0
        self._closed = False
        self._cond = threading.Condition()
        self._answering = 0  # /v1/events requests between asking and answered

    @contextmanager
    def request(self):
        """Around one ``/v1/events`` request, its answer sent included (see
        :meth:`drain`)."""
        with self._cond:
            self._answering += 1
        try:
            yield
        finally:
            with self._cond:
                self._answering -= 1
                self._cond.notify_all()

    def drain(self, timeout: float) -> bool:
        """Wait until every waiting request has been answered: the API ends
        with this process, and the last event must have left it by then."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._answering:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._cond.wait(left)
        return True

    @property
    def last(self) -> int:
        return self._last

    def publish(self, event_type: str, /, **data) -> None:
        with self._cond:
            self._last += 1
            self._items.append({**data, "id": self._last, "time": round(time.time(), 3),
                                "type": event_type})
            self._cond.notify_all()

    def after(self, last_id: int, wait: float = 0.0):
        """``(events after *last_id*, the newest id)``; waits up to *wait*
        seconds for one when there is none yet."""
        deadline = time.monotonic() + max(0.0, min(float(wait), _WAIT_MAX_S))
        with self._cond:
            while True:
                found = [e for e in self._items if e["id"] > last_id]
                left = deadline - time.monotonic()
                if found or left <= 0 or self._closed:
                    return found, self._last
                self._cond.wait(left)

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows lets a second server take a port in use with SO_REUSEADDR: the
    # API's port must be its own
    allow_reuse_address = False
    api = None

    def handle_error(self, request, client_address):
        """A client that went away (a host that quit with a connection still
        open) is no error; anything else goes to ADB Central's log, never to a
        console the host may have."""
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        logging.getLogger("adbcentral.gui").warning(
            "control API: a request from %s failed: %s", client_address, error)


class _Handler(BaseHTTPRequestHandler):
    server_version = "ADBCentral"
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):  # (ADB Central's log has what matters)
        pass

    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")

    def do_PUT(self):
        self._serve("PUT")

    def do_DELETE(self):
        self._serve("DELETE")

    def _serve(self, method: str) -> None:
        api = self.server.api
        try:
            if self.headers.get("Origin"):
                raise ApiError(403, "the control API is not for web pages")
            if not api.authorized(self.headers.get("Authorization", "")):
                raise ApiError(401, "the token is missing or wrong")
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            path = url.path.rstrip("/") or "/"
            body = self._body() if method in ("POST", "PUT") else {}
            if path == "/v1/events":
                with api.events.request():
                    self._reply(200, {"ok": True,
                                      "result": api.dispatch(method, path, body, query)})
                return
            result = api.dispatch(method, path, body, query)
            self._reply(200, {"ok": True, "result": result})
        except ApiError as exc:
            answer = {"ok": False, "error": exc.message}
            if exc.result is not None:
                answer["result"] = exc.result
            self._reply(exc.status, answer)
        except Exception as exc:  # a bug, or a device command that raised
            self._reply(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Content-Length is not a number")
        if length > _MAX_BODY:
            raise ApiError(413, "the request is too large")
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "the body is not JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "the body must be a JSON object")
        return data

    def _reply(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, default=str).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # the client went away


def _text(body: dict, key: str, *, required: bool = True) -> str:
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ApiError(400, f'"{key}" is missing')
        return ""
    if not isinstance(value, (str, int)):
        raise ApiError(400, f'"{key}" must be text')
    return str(value).strip()


class ControlApi(QObject):
    """The control API of one ADB Central window (see the module's notes)."""

    _call = Signal(object)
    _busy_changed = Signal()
    BUSY_MS = 250  # the busy event comes this often at most
    UI_TIMEOUT_S = 10.0  # a request that changes the window
    READ_WAIT_S = 0.5  # a request that reads: then the last look answers
    # A pause has limits of its own (gui/host_pause: recordings 25 s, then
    # ending adb and scrcpy); a resume waits for the adb server's start.
    PAUSE_WAIT_S = 100.0
    RESUME_WAIT_S = 40.0
    # A started screen is told once its window is known, or after this long.
    SCREEN_WINDOW_S = 10.0
    # ... and an ended one once its scrcpy has gone, or after this long.
    SCREEN_END_S = 25.0

    def __init__(self, window, *, port: int = 0, token: str | None = None, parent=None):
        super().__init__(parent)
        self.window = window
        self.token = token or secrets.token_urlsafe(32)
        self.events = EventLog()
        self._call.connect(self._run_call, Qt.QueuedConnection)
        self._server = _Server(("127.0.0.1", int(port)), _Handler)
        self._server.api = self
        self._thread = None
        self._tab_ids = {}  # tab widget -> its number in the API
        self._next_tab = 1
        self._seen = {"devices": {}, "tabs": {}, "current": None, "pages": {}, "min_size": None,
                      "sidebar": None}
        self._busy_told = []
        self._busy_soon = QTimer(self)
        self._busy_soon.setSingleShot(True)
        self._busy_soon.setInterval(self.BUSY_MS)
        self._busy_soon.timeout.connect(self._notice_busy)
        self._busy_changed.connect(self._look_at_busy, Qt.QueuedConnection)
        self._tell_busy = self._busy_changed.emit
        busy.on_change(self._tell_busy)
        busy.on_event(self.events.publish)  # recording_started, toast, progress, …
        self._screens_seen = {}  # (panel id, pid) -> what /v1/events knows of it
        self._closing_told = False
        self._snapshot = {}  # what the window showed at the last look (_notice)
        self._snapshot_lock = threading.Lock()
        self._watch = QTimer(self)
        self._watch.setInterval(400)
        self._watch.timeout.connect(self._notice)
        log = getattr(getattr(window, "log_panel", None), "line_added", None)
        if log is not None:
            log.connect(lambda text: self.events.publish("log", text=text))
        closing = getattr(window, "closing", None)
        if closing is not None:
            closing.connect(self.say_closing)
        tree = getattr(window, "sidebar_shown", None)
        if tree is not None:  # (looked at after the event: how it ends counts)
            tree.connect(lambda _shown: QTimer.singleShot(0, self, self._notice_sidebar))
        pause = self._host_pause()
        if pause is not None:
            pause.paused.connect(lambda answer: self._pause_changed("paused", answer))
            pause.resumed.connect(lambda how: self._pause_changed("resumed", how))

    # ---- life ----
    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        name="adbcentral-control-api", daemon=True)
        self._thread.start()
        self._notice()
        self._watch.start()
        settings_mod.add_listener(self._settings_saved)
        self.events.publish("ready", version=__version__)

    def stop(self) -> None:
        self._watch.stop()
        settings_mod.remove_listener(self._settings_saved)
        self.say_closing("quit")  # (said already when the window closed)
        busy.off_change(self._tell_busy)
        busy.off_event(self.events.publish)
        self._busy_soon.stop()
        self.events.close()
        self.events.drain(1.0)
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass

    def say_closing(self, reason: str) -> None:
        """The ``closing`` event, once: as the window begins to close, well
        before this API ends."""
        if not self._closing_told:
            self._closing_told = True
            self.events.publish("closing", reason=str(reason or "quit"))

    def handshake(self) -> dict:
        """What the handshake file holds: how a host reaches this API."""
        return {"api": self.url, "port": self.port, "token": self.token, "pid": os.getpid(),
                "version": __version__, "api_version": API_VERSION,
                "window": self._window_handle(), "embedded": embedding.is_embedded(),
                "hosting": embedding.hosting()}

    def authorized(self, header: str) -> bool:
        scheme, _sep, value = str(header or "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(
            value.strip().encode("utf-8"), self.token.encode("utf-8"))

    # ---- the window's thread ----
    def on_ui(self, fn, timeout: float | None = None):
        """Run *fn* on the window's thread and return what it returns."""
        if threading.current_thread() is threading.main_thread():
            return fn()
        box = {"done": threading.Event()}
        self._call.emit((fn, box))
        if not box["done"].wait(self.UI_TIMEOUT_S if timeout is None else timeout):
            raise ApiError(504, "ADB Central's window did not answer in time (a dialog may be open)")
        if "error" in box:
            raise box["error"]
        return box["result"]

    def _run_call(self, item) -> None:
        fn, box = item
        try:
            box["result"] = fn()
        except BaseException as exc:  # handed to the request's thread
            box["error"] = exc
        finally:
            box["done"].set()

    # ---- routes ----
    def dispatch(self, method: str, path: str, body: dict, query: dict):
        routes = {
            ("GET", "/v1/info"): lambda: self._read("info", self._info),
            ("GET", "/v1/devices"): lambda: self._read("devices", self._devices),
            ("GET", "/v1/tabs"): lambda: self._read("tabs", self._tabs),
            ("GET", "/v1/ui"): lambda: self._read("ui", self._ui),
            ("GET", "/v1/events"): lambda: self._events(query),
            ("POST", "/v1/open"): lambda: self.on_ui(lambda: self._open(body)),
            ("POST", "/v1/show"): lambda: self.on_ui(lambda: self._show(body)),
            ("POST", "/v1/close"): lambda: self.on_ui(lambda: self._close(body)),
            ("POST", "/v1/screen"): lambda: self.on_ui(lambda: self._screen(body)),
            ("POST", "/v1/ui"): lambda: self.on_ui(lambda: self._set_ui(body)),
            ("POST", "/v1/device"): lambda: self._device(body),
            ("POST", "/v1/dialog"): lambda: self.on_ui(lambda: self._dialog(body)),
            ("POST", "/v1/toast"): lambda: self.on_ui(lambda: self._press(body, "toast")),
            ("POST", "/v1/progress"): lambda: self.on_ui(lambda: self._press(body, "progress")),
            ("POST", "/v1/pause"): lambda: self._pause(body),
            ("POST", "/v1/resume"): self._resume,
            ("POST", "/v1/focus"): lambda: self.on_ui(self._focus),
            ("POST", "/v1/quit"): lambda: self.on_ui(self._quit),
            # settings: the request's own thread (a credential vault may be
            # slow); only showing a change waits for the window
            ("GET", "/v1/settings/schema"): settings_api.settings_schema,
            ("GET", "/v1/settings"): settings_api.get_settings,
            ("PUT", "/v1/settings"): lambda: self._put_settings(body),
            ("POST", "/v1/settings/action"): lambda: self._settings_action(body),
        }
        route = routes.get((method, path))
        if route is None:
            if any(p == path for _m, p in routes):
                raise ApiError(405, f"{path} does not take {method}")
            raise ApiError(404, f"no such request: {method} {path}")
        return route()

    def _read(self, name: str, fn):
        """*fn*'s answer from the window, or the last look's when the window
        is busy for longer than :attr:`READ_WAIT_S`."""
        try:
            return self.on_ui(fn, timeout=self.READ_WAIT_S)
        except ApiError as exc:
            if exc.status != 504:
                raise
        with self._snapshot_lock:
            found = self._snapshot.get(name)
        if found is None:
            raise ApiError(504, "ADB Central's window is busy; ask again in a moment")
        if name == "info":
            found = dict(found, events=self.events.last)
        return found

    def _remember(self) -> None:
        """Keep what the window shows now, for reads that cannot wait (the
        window's thread)."""
        try:
            snapshot = {"info": self._info(), "devices": self._devices(),
                        "tabs": self._tabs(), "ui": self._ui()}
        except Exception:
            return
        with self._snapshot_lock:
            self._snapshot = snapshot

    def _window_handle(self) -> int:
        try:
            return int(self.window.winId())
        except Exception:
            return 0

    def _info(self) -> dict:
        options = embedding.active()
        return {
            "version": __version__, "api_version": API_VERSION, "pid": os.getpid(),
            "window": self._window_handle(), "embedded": options.embedded,
            "hosting": embedding.hosting(),
            "parent": options.parent, "pages": sorted(PAGES), "ui_parts": list(embedding.HIDE_PARTS),
            "device_calls": sorted(DEVICE_CALLS), "dialogs": sorted(DIALOGS),
            "settings_schema": settings_api.SCHEMA_VERSION, "events": self.events.last,
            "sidebar": bool(self.window.ui_parts().get("sidebar")),
            "busy": busy.current(), **self._pause_state(), "screens": [dict(r) for r, _s in self._screen_list()],
        }

    # ---- the pause of a host that replaces adb / scrcpy ----
    def _host_pause(self):
        return getattr(self.window, "host_pause", None)

    def _pause_state(self) -> dict:
        pause = self._host_pause()
        on = pause is not None and pause.state == "paused"
        return {"paused": on, "pause_reason": pause.reason if on else ""}

    def _refuse_paused(self) -> None:
        """409 while paused, or on the way there (any thread)."""
        pause = self._host_pause()
        if pause is not None and pause.active:
            raise ApiError(409, pause.text)

    def _pause_changed(self, event: str, data: dict) -> None:
        data = dict(data)
        data.pop("paused", None)
        self._remember()  # (a read that cannot wait tells the new state too)
        self.events.publish(event, **data)

    def _pause(self, body: dict) -> dict:
        unknown = sorted(set(body) - {"reason", "timeout_s"})
        if unknown:
            raise ApiError(400, f'no field called {unknown[0]!r}: give "reason" and "timeout_s"')
        reason = body.get("reason") or ""
        if not isinstance(reason, str):
            raise ApiError(400, '"reason" must be text')
        seconds = body.get("timeout_s", DEFAULT_TIMEOUT_S)
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not 1 <= seconds <= MAX_TIMEOUT_S):
            raise ApiError(400, f'"timeout_s" must be from 1 to {MAX_TIMEOUT_S:g} seconds')
        reason = " ".join(reason.split())[:200]
        return self._ticket(lambda pause: pause.pause(reason, float(seconds)),
                            self.PAUSE_WAIT_S, "ADB Central could not pause in time")

    def _resume(self) -> dict:
        return self._ticket(lambda pause: pause.resume(), self.RESUME_WAIT_S,
                            "ADB Central goes on, but its adb server has not started yet")

    def _ticket(self, ask, wait: float, late: str) -> dict:
        """Ask the window's pause for something and wait on this request's
        own thread for its answer.  A request that gave up leaves nothing
        behind: a pause nobody was told of ends again."""
        pause = self._host_pause()
        if pause is None:
            raise ApiError(409, "this window cannot be paused")
        lock, state = threading.Lock(), {"ticket": None, "gone": False}

        def begin():
            with lock:
                if not state["gone"]:  # (else: the window was busy for too long)
                    state["ticket"] = ask(pause)

        try:
            self.on_ui(begin)
            ticket = state["ticket"]
            if not ticket.wait(wait):
                raise ApiError(504, late)
        except ApiError:
            with lock:
                state["gone"] = True
                ticket = state["ticket"]
            if ticket is not None:
                self._call.emit((lambda: pause.give_up(ticket), {"done": threading.Event()}))
            raise
        if ticket.error:
            raise ApiError(409, ticket.error)
        return ticket.result

    # ---- the screens scrcpy shows ----
    def _screen_list(self) -> list:
        """``[(record, scrcpy session)]`` of the device screens that run now
        (see screen_registry; the screencap renderer has no process: pid 0)."""
        module = sys.modules.get("adbcentral.gui.screen_registry")
        if module is None:
            return []  # no device page was ever opened
        found = []
        for (_device, display), panel in sorted(module.registry().held().items(),
                                                key=lambda item: item[0]):
            try:
                session = getattr(panel, "_scrcpy", None)
                screencap = getattr(panel, "_screencap", None) is not None
                if session is None and not screencap:
                    continue  # (starting, or closing)
                window = getattr(panel, "_child_hwnd", None)
                embedded = screencap or bool(window) or bool(getattr(panel, "_embed_on", False))
                found.append(({
                    "serial": str(getattr(panel.handler, "serial", None) or ""),
                    "display": display, "pid": int(session.pid) if session is not None else 0,
                    "window": int(window or getattr(panel, "_separate_hwnd", None) or 0),
                    "embedded": embedded, "page": self._page_holding(panel),
                }, (id(panel), session)))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                continue  # (a panel being destroyed)
        return found

    def _page_holding(self, panel) -> str:
        """The API's name of the page that shows *panel*'s screen: "controls",
        "displays", or "screens" for the window's own Screens tab."""
        for _index, tab in self._device_tabs():
            if tab.isAncestorOf(panel):
                subtabs = getattr(tab, "_subtabs", None) or {}
                for name in ("displays", "controls"):
                    page = subtabs.get(PAGES[name])
                    if page is not None and page.isAncestorOf(panel):
                        return name
                return "controls"
        return "screens"

    def _notice_screens(self) -> None:
        """Publish ``screen_started`` and ``screen_ended``."""
        now = time.monotonic()
        current = {}
        for record, (panel, session) in self._screen_list():
            current[(panel, record["pid"])] = (record, session)
        known = self._screens_seen
        for key, (record, session) in current.items():
            entry = known.get(key)
            if entry is None:
                entry = known[key] = {"since": now, "told": False, "ended": None}
            entry.update(record=record, session=session)
            # scrcpy's window comes up a moment after its process
            if not entry["told"] and (record["window"] or not record["pid"] or os.name != "nt"
                                      or now - entry["since"] >= self.SCREEN_WINDOW_S):
                entry["told"] = True
                self.events.publish("screen_started", **record)
        for key in [k for k in known if k not in current]:
            entry = known[key]
            session = entry["session"]
            if entry["ended"] is None:
                # gone from its page while scrcpy still runs: it was stopped
                entry["ended"] = now
                entry["stopped"] = session is None or bool(session.running)
            if (session is not None and session.running
                    and now - entry["ended"] < self.SCREEN_END_S):
                continue  # still closing: its exit code is not known yet
            del known[key]
            if not entry["told"]:
                self.events.publish("screen_started", **entry["record"])
            code, reason = None, "stopped" if entry["stopped"] else "closed"
            if session is not None:
                try:
                    ended = session.outcome()
                    code = ended["exit_code"]
                    if code and not entry["stopped"]:
                        reason = ended["error"] or reason
                except Exception:
                    pass
            self.events.publish("screen_ended", **entry["record"], exit_code=code, reason=reason)

    # devices and tabs
    def _device_tabs(self):
        from .device_tab import DeviceTab

        return [(i, page) for i, page in enumerate(self._pages()) if isinstance(page, DeviceTab)]

    def _pages(self) -> list:
        """Every open page, the sessions side by side one by one: their shared
        Pinned tab is the window's business, not a tab of the API."""
        pages = getattr(self.window, "all_pages", None)
        if pages is not None:
            return pages()
        tabs = self.window.tabs
        return [tabs.widget(i) for i in range(tabs.count())]

    def _current_page(self):
        current = getattr(self.window, "current_page", None)
        return current() if current is not None else self.window.tabs.currentWidget()

    def _in_grid(self, tab) -> bool:
        side = getattr(self.window, "side_by_side", None)
        return side is not None and side.holds(tab)

    def _title(self, tab) -> str:
        title = getattr(self.window, "page_title", None)
        tabs = self.window.tabs
        return title(tab) if title is not None else tabs.tabText(tabs.indexOf(tab))

    def _bring_up(self, tab) -> None:
        show = getattr(self.window, "show_page", None)
        (show if show is not None else self.window.tabs.setCurrentWidget)(tab)

    @staticmethod
    def tab_serial(tab) -> str:
        """The serial a device tab works with (``host:port`` for a network one)."""
        handler = getattr(tab, "handler", None)
        config = getattr(handler, "config", None)
        target = getattr(config, "target", None)
        if target:
            return str(target)
        session = getattr(tab, "session", None) or {}
        if session.get("serial"):
            return str(session["serial"])
        if session.get("host"):
            return f"{session['host']}:{session.get('port') or 5555}"
        return ""

    def _tab_id(self, tab) -> int:
        if tab not in self._tab_ids:
            self._tab_ids[tab] = self._next_tab
            self._next_tab += 1
            screen = getattr(tab, "screen_active", None)
            if screen is not None:
                screen.connect(lambda active, t=tab: self.events.publish(
                    "screen", tab=self._tab_ids.get(t), serial=self.tab_serial(t),
                    active=bool(active)))
        return self._tab_ids[tab]

    @staticmethod
    def page_of(tab) -> str:
        """The API's name of the page *tab* shows ("" when it can't say)."""
        subtabs = getattr(tab, "_subtabs", None) or {}
        inner = getattr(tab, "inner", None)
        current = inner.currentWidget() if inner is not None else None
        if current is None:
            return ""
        for name, key in PAGES.items():
            if name != "screen" and subtabs.get(key) is current:
                return name
        return ""

    def _tab_record(self, index, tab) -> dict:
        from .device_tab import DeviceTab

        if isinstance(tab, DeviceTab):
            kind = "terminal" if getattr(tab, "_terminal_only", False) else "device"
        else:
            kind = "other"
        return {
            "tab": self._tab_id(tab), "index": index, "title": self._title(tab),
            "kind": kind, "serial": self.tab_serial(tab) if kind in ("device", "terminal") else "",
            "page": self.page_of(tab) if kind == "device" else "",
            "connected": bool(getattr(tab, "handler", None)) if kind != "other" else False,
            "current": tab is self._current_page(),
            # side by side with others in the window's Pinned tab
            "grid": self._in_grid(tab),
        }

    def _tabs(self) -> list:
        return [self._tab_record(i, page) for i, page in enumerate(self._pages())]

    def _devices(self) -> list:
        open_serials = {self.tab_serial(tab) for _i, tab in self._device_tabs()}
        return [{
            "serial": d.serial, "state": d.state, "online": d.is_online,
            "network": d.is_network, "model": d.model, "product": d.product,
            "device": d.device, "open": d.serial in open_serials,
        } for d in list(getattr(self.window, "_live_devices", None) or [])]

    def _find_tab(self, body: dict, *, full: bool = True):
        """``(index, tab)`` of the device tab *body* names by ``serial`` (or
        ``tab``, or ``index``); ApiError 404 when none is open."""
        tabs = self._device_tabs()
        if full:
            tabs = [(i, t) for i, t in tabs if not getattr(t, "_terminal_only", False)]
        if body.get("tab") is not None:
            for i, tab in tabs:
                if self._tab_ids.get(tab) == body.get("tab"):
                    return i, tab
            raise ApiError(404, f"no device tab {body.get('tab')}")
        if body.get("index") is not None:
            for i, tab in tabs:
                if i == body.get("index"):
                    return i, tab
            raise ApiError(404, f"no device tab at index {body.get('index')}")
        serial = _text(body, "serial")
        # the device's first (full) tab before another session of it, whose
        # tab may come first in the tab row
        for screenless in (False, True):
            for i, tab in tabs:
                if (self.tab_serial(tab) == serial
                        and bool(getattr(tab, "_screenless", False)) == screenless):
                    return i, tab
        raise ApiError(404, f"{serial} is not open (POST /v1/open opens it)")

    @staticmethod
    def _page_key(page) -> str:
        key = PAGES.get(str(page or "").strip().lower())
        if key is None:
            raise ApiError(400, f"no page called {page!r}: the pages are {', '.join(sorted(PAGES))}")
        return key

    def _show_page(self, tab, page: str) -> str:
        """Show *page* in *tab*, or once the tab has connected (its pages are
        made then)."""
        key = self._page_key(page)
        if "_subtabs" in tab.__dict__ and tab._subtabs.get(key) is not None:
            tab.show_subtab(key)
            return "shown"
        tab._api_page = key  # shown by _notice once the tab has its pages
        return "waiting for the device to connect"

    def _open(self, body: dict) -> dict:
        window = self.window
        page = body.get("page")
        if page is not None:
            self._page_key(page)  # checked before anything opens
        serial = _text(body, "serial", required=False)
        host = _text(body, "host", required=False)
        if not serial and not host:
            raise ApiError(400, 'give "serial" (a connected device) or "host" (and "port")')
        if not serial:
            from ..config import validate_port

            try:
                port = validate_port(body.get("port") or 5555)
            except ValueError as exc:
                raise ApiError(400, str(exc))
            serial = f"{host}:{port}"
        try:
            index, tab = self._find_tab({"serial": serial})
        except ApiError:
            index = None
        if index is None:
            self._refuse_paused()
            live = {d.serial for d in getattr(window, "_live_devices", None) or []}
            if serial in live:
                window.open_live_device(serial)
            elif host:
                window._open_session({"name": host, "type": "network", "host": host,
                                      "port": int(serial.rsplit(":", 1)[1])}, host)
            else:
                raise ApiError(404, f"{serial} is not connected (GET /v1/devices lists what is)")
            index, tab = self._find_tab({"serial": serial})
        self._bring_up(tab)
        shown = self._show_page(tab, page) if page is not None else ""
        return dict(self._tab_record(index, tab), page_state=shown)

    def _show(self, body: dict) -> dict:
        index, tab = self._find_tab(body)
        self._bring_up(tab)
        shown = self._show_page(tab, body["page"]) if body.get("page") is not None else ""
        return dict(self._tab_record(index, tab), page_state=shown)

    def _close(self, body: dict) -> dict:
        index, tab = self._find_tab(body, full=False)
        if self._in_grid(tab):
            self.window.close_page(tab)
        else:
            self.window._close_tab(self.window.tabs.indexOf(tab))
        return {"closed": self._tab_ids.pop(tab, None)}

    def _screen(self, body: dict) -> dict:
        _index, tab = self._find_tab(body)
        action = _text(body, "action")
        panel = getattr(tab, "mirror_tab", None)
        if getattr(tab, "_screenless", False):
            raise ApiError(409, "that tab is another session of the device, without the "
                                "screen; its first tab shows the screen")
        if panel is None:
            raise ApiError(409, "the device has not connected yet")
        if action == "start":
            self._refuse_paused()
            tab.show_subtab("controls")
            if body.get("display_id") is not None:
                panel.start(display_id=int(body["display_id"]))
            else:
                panel.start()
        elif action == "stop":
            panel.stop()
        else:
            raise ApiError(400, 'the action is "start" or "stop"')
        return {"action": action, "serial": self.tab_serial(tab)}

    # the window
    def _ui(self) -> dict:
        from . import theme

        parts = self.window.ui_parts()
        parts["theme"] = theme.current_name()
        parts.update(embedding.minimum_report(self.window))
        return parts

    def _set_ui(self, body: dict) -> dict:
        from . import theme

        parts = {k: body[k] for k in embedding.HIDE_PARTS if k in body}
        unknown = set(body) - set(parts) - {"theme"}
        if unknown:
            raise ApiError(400, f"no part called {', '.join(sorted(unknown))}")
        for key, value in parts.items():
            if not isinstance(value, bool):
                raise ApiError(400, f'"{key}" must be true or false')
        if "theme" in body:
            name = str(body["theme"] or "")
            if name not in theme.THEMES:
                raise ApiError(400, f"no theme called {name!r}: {', '.join(theme.THEMES)}")
            self.window._apply_theme(name)
        if parts:
            self.window.set_ui_parts(**parts)
        return self._ui()

    def _dialog(self, body: dict) -> dict:
        """Open one of ADB Central's dialogs.  It opens after this answer has
        gone: a dialog waits for the user, and the request must not."""
        name = _text(body, "name")
        method = getattr(self.window, DIALOGS.get(name, ""), None)
        if method is None:
            raise ApiError(400, f"no dialog called {name!r}: {', '.join(sorted(DIALOGS))}")
        QTimer.singleShot(0, method)
        return {"opening": name}

    def _press(self, body: dict, name: str) -> dict:
        """Press a button of a toast, or Cancel of a piece of work, that the
        host shows itself.  It runs after this answer has gone (it may open a
        dialog)."""
        which, action = body.get(name), _text(body, "action")
        call = notices.action(which, action)
        if call is None:
            raise ApiError(404, f"{name} {which!r} has no {action!r} (any more)")
        QTimer.singleShot(0, call)
        return {name: which, "action": action}

    def _focus(self) -> dict:
        window = self.window
        owned = embedding.hosting() == "owned"
        parent = embedding.active().parent
        if parent and not owned and not embedding.host_answers(parent):
            # Windows takes the keyboard from the host's window first, and
            # waits for that window: one that hangs would hang this one too.
            return {"focused": False, "reason": "the host's window does not answer"}
        window.activateWindow()
        window.setFocus()
        if os.name == "nt":
            try:
                import ctypes

                ctypes.windll.user32.SetFocus(self._window_handle())
            except Exception:
                pass
        if owned:
            # a window of its own: Windows decides whether it may come forward
            from .owned_window import is_foreground

            if not is_foreground(self._window_handle()):
                return {"focused": False, "reason": "Windows did not let ADB Central's window "
                        "come forward (the host was not the active program)"}
        return {"focused": True}

    def _quit(self) -> dict:
        # after this answer has gone
        QTimer.singleShot(0, lambda: embedding.close_window(self.window, "quit"))
        return {"quitting": True}

    # settings (see settings_api)
    def _put_settings(self, body: dict) -> dict:
        unknown = sorted(set(body) - {"changes", "persist"})
        if unknown:
            raise ApiError(400, f'no field called {unknown[0]!r}: give "changes" and "persist"')
        changes = body.get("changes")
        if not isinstance(changes, dict):
            raise ApiError(400, '"changes" must be an object: {"setting": value, …}')
        persist = body.get("persist", True)
        if not isinstance(persist, bool):
            raise ApiError(400, '"persist" must be true or false')
        result = settings_api.apply_settings(changes, persist=persist, live=self._show_settings)
        if not result["ok"]:
            reasons = "; ".join(f"{key}: {why}" for key, why in result["errors"].items())
            raise ApiError(400, reasons or "the settings were not changed", result=result)
        return result

    def _show_settings(self, changes: dict, previous: dict):
        """The window shows settings that changed (or a preview of them)."""
        show = getattr(self.window, "apply_settings_live", None)
        if show is None:
            return []
        return self.on_ui(lambda: show(changes, previous))

    def _settings_action(self, body: dict) -> dict:
        key = _text(body, "key")
        try:
            return settings_api.run_settings_action(key)
        except ValueError as exc:
            raise ApiError(400, str(exc))

    def _settings_saved(self, keys) -> None:
        """settings.add_listener: a value changed (the Settings dialog, a
        zoom, this API, …); bookkeeping and remembered lists are not said."""
        known = settings_api.setting_keys()
        changed = sorted(k for k in set(keys) if k in known)
        if changed:
            self.events.publish("settings_changed", keys=changed)

    # events
    def _events(self, query: dict) -> dict:
        try:
            after = int(query.get("after", 0))
            wait = float(query.get("wait", 0))
        except ValueError:
            raise ApiError(400, '"after" and "wait" are numbers')
        found, last = self.events.after(after, wait)
        return {"events": found, "last": last}

    def _look_at_busy(self) -> None:
        if not self._busy_soon.isActive():
            self._notice_busy()
            self._busy_soon.start()  # (what changes until then is told after)

    def _notice_busy(self) -> None:
        """Publish what would be lost if this process ended, when that has
        changed.  A host must know it before anything hangs."""
        now = busy.current()
        if now != self._busy_told:
            self._busy_told = now
            self._remember()  # (a read while the window is busy has it as well)
            self.events.publish("busy", busy=now)

    def _notice(self) -> None:
        """Publish what changed since the last look (the window's thread)."""
        seen = self._seen
        devices = {d.serial: d.state for d in getattr(self.window, "_live_devices", None) or []}
        for serial, state in devices.items():
            if seen["devices"].get(serial) != state:
                self.events.publish("device", serial=serial, state=state)
        for serial in set(seen["devices"]) - set(devices):
            self.events.publish("device", serial=serial, state="gone")
        seen["devices"] = devices

        open_pages = self._pages()
        now = {}
        for tab in open_pages:
            now[self._tab_id(tab)] = tab
            pending = tab.__dict__.get("_api_page") if hasattr(tab, "__dict__") else None
            if pending and tab.__dict__.get("_subtabs") and tab._subtabs.get(pending) is not None:
                tab._api_page = None
                tab.show_subtab(pending)
        for number, tab in now.items():
            if number not in seen["tabs"]:
                record = self._tab_record(open_pages.index(tab), tab)
                self.events.publish("tab_opened", **record)
        for number in set(seen["tabs"]) - set(now):
            self.events.publish("tab_closed", tab=number)
            gone = seen["tabs"][number]
            self._tab_ids.pop(gone, None)
        seen["tabs"] = now
        current = self._current_page()
        if current in open_pages and seen["current"] is not current:
            seen["current"] = current
            self.events.publish("tab_selected",
                                **self._tab_record(open_pages.index(current), current))
        pages = {}
        for number, tab in now.items():
            page = self.page_of(tab)
            pages[number] = page
            if page and seen["pages"].get(number) not in (None, page):
                self.events.publish("page", tab=number, serial=self.tab_serial(tab), page=page)
        seen["pages"] = pages
        # The window's minimum size (a page that needs more room): a host
        # gives it room.  The first look only notes it; GET /v1/ui has it.
        minimum = embedding.minimum_report(self.window)
        if seen.get("min_size") is not None and seen["min_size"] != minimum:
            self.events.publish("min_size", **minimum)
        seen["min_size"] = minimum
        self._notice_sidebar()
        self._notice_screens()
        self._remember()
        self._notice_busy()

    def _notice_sidebar(self) -> None:
        """Publish whether the session tree shows, when that has changed (the
        first look only notes it; GET /v1/info and /v1/ui have it)."""
        if self._closing_told:
            return
        shown, before = bool(self.window.ui_parts().get("sidebar")), self._seen["sidebar"]
        self._seen["sidebar"] = shown
        if before is not None and before != shown:
            self._remember()
            self.events.publish("sidebar", shown=shown)

    # devices
    def _handler_for(self, serial: str):
        """The tab's own connection to *serial* when it is open, else a new one."""
        for _index, tab in self._device_tabs():
            if self.tab_serial(tab) == serial and getattr(tab, "handler", None) is not None:
                return tab.handler
        from ..config import ADBConfig
        from ..core import ADBHandler
        from .adb_path import gui_adb_path

        live = {d.serial for d in getattr(self.window, "_live_devices", None) or []}
        if serial not in live:
            raise ApiError(404, f"{serial} is not connected (GET /v1/devices lists what is)")
        return ADBHandler(ADBConfig(serial=serial, adb_path=gui_adb_path()), quiet=True)

    def _device(self, body: dict):
        serial = _text(body, "serial")
        method = _text(body, "method")
        if method not in DEVICE_CALLS:
            raise ApiError(400, f"{method!r} is not a device command the API runs "
                                "(GET /v1/info lists them)")
        args = body.get("args") or []
        kwargs = body.get("kwargs") or {}
        if not isinstance(args, list) or not isinstance(kwargs, dict):
            raise ApiError(400, '"args" is a list and "kwargs" an object')
        if "safe" in kwargs:
            raise ApiError(400, '"safe" is set by the API: a failure comes back as the result')
        self._refuse_paused()
        handler = self.on_ui(lambda: self._handler_for(serial))
        fn = getattr(handler, method)
        try:
            takes_safe = "safe" in inspect.signature(fn).parameters
        except (TypeError, ValueError):
            takes_safe = False
        if takes_safe:
            kwargs = dict(kwargs, safe=True)
        work = {"push": "transfer", "pull": "transfer", "install": "install",
                "install_multiple": "install"}.get(method)
        if work is not None:
            names = args[0] if args and isinstance(args[0], (list, tuple)) else args[:1]
            name = ", ".join(os.path.basename(str(n).rstrip("/\\")) for n in names)
            fn = busy.while_running(work, serial, f"{method} {name}".strip(), fn)
        try:
            result = fn(*args, **kwargs)
        except TypeError as exc:  # wrong arguments for the command
            raise ApiError(400, f"{method}: {exc}")
        if getattr(result, "success", True) is False:
            self._refuse_paused()  # (a pause ended it)
        return jsonable(result)
