"""A pause for the host program: it replaces adb or scrcpy on disk.

Windows does not let a running program's file be replaced, so a host asks
ADB Central to let go of both (``POST /v1/pause``, ``embed.Client.pause``) and
to go on afterwards (``/v1/resume``).  :class:`HostPause` belongs to the main
window and lives on its thread; only what blocks (ending processes, stopping
the adb server, reading the process table) runs on a worker.

It goes one way, in this order:

1. recordings are finished and screens closed, transfers cancelled, the
   device polls stopped.  The adb server still runs: a recording is pulled
   through it;
2. the device tabs, the device tracker and the server's startup check are
   held, and the adb clients they used get a moment to end by themselves;
3. nothing starts adb or scrcpy any more (:func:`adbcentral.adbproc.pause`,
   the one gate in this process);
4. what still runs is ended, then the adb server, where it is ADB Central's
   to stop;
5. the answer says what runs of adb and scrcpy all the same.

Another ADB Central of this account shares the adb server and the tools
folder: its window pauses along and goes on with this one (``_follow``; see
:mod:`adbcentral.neighbours`), and this one waits for its recordings too.

A step that fails or does not end in time fails the pause: the request says
so and everything comes back.  The window is never left half paused, and a
pause nobody ends (the host crashed) ends by itself.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from .. import adbproc, neighbours
from .fileutil import _alive
from .qtutil import FunctionThread, disconnect_signals, park_thread, thread_running

_log = logging.getLogger("adbcentral.gui")

RUNNING, PAUSING, PAUSED = "running", "pausing", "paused"
DEFAULT_TIMEOUT_S = 600.0
MAX_TIMEOUT_S = 24 * 3600.0


class Ticket:
    """The answer to one pause or resume request: the request's thread waits
    on it, the window's thread fills it in."""

    def __init__(self):
        self._done = threading.Event()
        self.result = None
        self.error = ""

    def complete(self, result: dict) -> None:
        if not self._done.is_set():
            self.result = dict(result)
            self._done.set()

    def fail(self, error: str) -> None:
        if not self._done.is_set():
            self.error = error or "the request failed"
            self._done.set()

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def wait(self, timeout: float) -> bool:
        return self._done.wait(timeout)


# --------------------------------------------------------------------------- #
# What blocks (a worker's thread, no Qt)
# --------------------------------------------------------------------------- #
# adb clients that end by themselves once their page is held get this long.
_CLEAN_END_S = 3.0
# A start of adb or scrcpy on its way, or a tools update swapping folders.
_STARTS_S = 8.0
# The adb server's lock, its kill-server and the wait for its port.
_SERVER_S = 10.0
# An ended process leaves the process table a moment later.
_GONE_S = 2.0
# A stopped server is watched this long: a program that does not know of the
# pause (an ADB Central before 1.3.0, another tool) starts it again at once.
_WATCH_S = 3.0


def _await_clients(cancelled) -> None:
    deadline = time.monotonic() + _CLEAN_END_S
    while adbproc.live_clients() and time.monotonic() < deadline and not cancelled.is_set():
        time.sleep(0.05)


def tool_folders(more=()) -> list:
    """The folders ADB Central runs adb and scrcpy from: its own tools folder,
    those of the copies in use, and *more*'s (paths of executables)."""
    from .. import tools
    from .adb_path import gui_adb_path

    paths = list(more)
    for find in (gui_adb_path, lambda: tools.locate("adb").get("path"),
                 lambda: tools.locate("scrcpy").get("path")):
        try:
            paths.append(find())
        except Exception:
            pass  # (not installed)
    folders = [tools.managed_tools_dir()]
    for path in paths:
        folder = os.path.dirname(path) if path else ""
        if folder and folder not in folders:
            folders.append(folder)
    return folders


def _below(path: str, folder: str) -> bool:
    def norm(value):
        return os.path.normcase(os.path.realpath(value))

    return norm(path).startswith(norm(folder).rstrip(os.sep) + os.sep)


def stop_servers() -> tuple:
    """:func:`stop_server` for this PC's adb server, and for those this ADB
    Central started on other ports.  ``(what, executables, other ports
    stopped)``: *what* is the first one's."""
    from .. import tools

    local = tools.local_adb_port()
    what, executable = stop_server(local)
    executables, stopped = [executable], []
    for port in tools.started_ports():
        if port == local:
            continue
        ended, executable = stop_server(port)
        executables.append(executable)
        if ended == "stopped":
            stopped.append(port)
    return what, [path for path in executables if path], stopped


def stop_server(port: int) -> tuple:
    """Stop the adb server on *port* where it is ADB Central's to stop: one it
    started, or one that runs from ADB Central's own tools folder (left
    running by an earlier ADB Central, see Settings › Startup).  A server
    shared on the network and another program's are left alone.  Returns
    ``(what, its executable)``; *what* is "none" (none runs), "stopped",
    "shared", "other" or "running" (it did not stop)."""
    from .. import tools
    from ..devices import server_is_shared

    if not tools.is_adb_server_alive(port=port, timeout=0.5):
        return "none", ""
    executable = (tools.adb_server_status(port) or {}).get("executable") or ""
    if server_is_shared(port):
        return "shared", executable
    with tools.server_lock_patience(_SERVER_S):
        adb = tools.owned_adb_server(port)
        if not adb and executable and _below(executable, tools.managed_tools_dir()):
            adb = executable
        if not adb:
            return "other", executable
        with adbproc.allowed_while_paused():
            tools.kill_adb_server(adb, port)
    alive = tools.is_adb_server_alive(port=port, timeout=0.5)
    return ("running" if alive else "stopped"), executable


def _still_running(folders, expect_none: bool) -> list:
    """What runs of adb and scrcpy from *folders*.  With *expect_none* (the
    server has just stopped) an ending process gets a moment to go."""
    from .. import tools

    deadline = time.monotonic() + (_GONE_S if expect_none else 0.0)
    while True:
        found = tools.running_tools(folders)
        if found is None:
            raise RuntimeError("Windows did not say which processes run" if os.name == "nt"
                               else "the system did not say which processes run")
        if not found or time.monotonic() >= deadline:
            return found
        time.sleep(0.1)


def _started_by_another(cancelled) -> str:
    """Watch the server's port for :data:`_WATCH_S`; the executable of a
    server somebody else has started there ("?" when it does not say), or ""."""
    from .. import tools

    port = tools.local_adb_port()
    deadline = time.monotonic() + _WATCH_S
    while time.monotonic() < deadline and not cancelled.is_set():
        if tools.is_adb_server_alive(port=port, timeout=0.2):
            return (tools.adb_server_status(port) or {}).get("executable") or "?"
        time.sleep(0.1)
    return ""


def _stop_along(folders, cancelled) -> dict:
    """Step 4 for a window that pauses because another ADB Central does: the
    adb server is that one's business."""
    from .. import scrcpy

    if not adbproc.wait_started(_STARTS_S):
        raise RuntimeError("an update of adb or scrcpy is still under way")
    scrcpy.stop_all()
    adbproc.end_clients()
    return {"server": "other", "folders": folders, "ports": [], "running": []}


def _stop_all(folders, cancelled) -> dict:
    """Step 4 and 5, with the gate shut."""
    from .. import scrcpy, tools

    if not adbproc.wait_started(_STARTS_S):
        raise RuntimeError("an update of adb or scrcpy is still under way")
    with adbproc.allowed_while_paused():
        # a server just being started says whose it is
        tools.settle_adb_server_start(timeout=2.0)
    if cancelled.is_set():
        return {}
    scrcpy.stop_all()
    adbproc.end_clients()
    if cancelled.is_set():
        return {}
    server, executables, ports = stop_servers()
    if server == "stopped":
        again = _started_by_another(cancelled)
        if again:
            server = "other"
            executables.append(again if again != "?" else "")
    folders = list(folders) + [os.path.dirname(path) for path in executables if path]
    return {"server": server, "folders": folders, "ports": ports,
            "running": _still_running(folders, server in ("none", "stopped"))}


def _start_ports(ports) -> None:
    """Start the servers on other ports again that the pause stopped: the
    tabs on them would have adb start one that nobody owns."""
    from .. import tools
    from .adb_path import gui_adb_path

    for port in ports:
        tools.ensure_adb_server(gui_adb_path(), port=port)


# --------------------------------------------------------------------------- #
# The window's side
# --------------------------------------------------------------------------- #
class HostPause(QObject):
    """The pause of one main window (see the module's notes).  Every method
    is called on the window's thread and returns at once."""

    paused = Signal(object)  # the answer of the pause that has begun
    # {"why": "request" | "timeout" | "failed" | "other", "error"}; "other":
    # the other ADB Central it paused along with goes on
    resumed = Signal(object)

    POLL_MS = 100
    # Recordings being saved, screens closing, a restart or a share ending.
    QUIET_S = 25.0
    # The worker's steps have limits of their own; one that does not come
    # back at all must not leave the window paused for ever.
    WORKER_S = 45.0
    # Screens that ran start again once their device is back, if it is so soon.
    SCREENS_S = 60.0
    SCREENS_POLL_MS = 500
    # How often the other ADB Centrals' notes are read, and how long one that
    # does not answer (it hangs) is waited for.
    NEIGHBOURS_MS = 1000
    NEIGHBOUR_ANSWER_S = 3.0

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.state = RUNNING
        self.reason = ""
        self._timeout_s = DEFAULT_TIMEOUT_S
        self._answer = {}
        self._folders = []
        self._tickets = []  # pause requests that wait for the answer
        self._answered = []  # ... and those that have it
        self._resuming = []  # resume requests that wait for the adb server
        self._abort = None  # (why, error): resume once the worker is back
        self._job = None  # the worker's step under way
        self._cancelled = threading.Event()
        self._deadline = 0.0
        self._held = []  # tabs held (see MainWindow._hold_tabs)
        self._unconnected = []  # tabs that were still connecting
        self._known = None  # the tabs there were when it began (None: no pause)
        self._screens = []  # (panel, start arguments) to start again
        self._screens_until = 0.0
        self._closed = False
        self._quiet_timer = self._timer(self.POLL_MS, self._look_for_quiet)
        self._watchdog = self._timer(int(self.WORKER_S * 1000), self._worker_lost, once=True)
        self._expiry = self._timer(0, lambda: self.resume("timeout"), once=True)
        self._screens_timer = self._timer(self.SCREENS_POLL_MS, self._start_screens)
        self._own = False  # a host of this window asked for the pause
        self._began = 0.0
        self._ports = []  # adb servers on other ports it stopped
        self._say("idle")
        self._neighbours_timer = self._timer(self.NEIGHBOURS_MS, self.look)
        self._neighbours_timer.start()
        QTimer.singleShot(0, self.look)

    def _timer(self, interval, slot, once=False):
        timer = QTimer(self)
        timer.setSingleShot(once)
        timer.setInterval(interval)
        timer.timeout.connect(slot)
        return timer

    @property
    def active(self) -> bool:
        """Paused, or on the way there: nothing new starts."""
        return self.state != RUNNING

    @property
    def text(self) -> str:
        """Why something is refused now, as a sentence."""
        return "ADB Central is paused" + (f": {self.reason}" if self.reason else "")

    # ---- the other ADB Centrals of this account ----
    def _say(self, state: str, seconds: float = 1e9) -> None:
        neighbours.say("pause", state, self.reason, seconds)

    @staticmethod
    def _leader():
        """The note of another ADB Central that is paused, or about to be."""
        return next((note for note in neighbours.others("pause")
                     if note.state in ("pausing", "paused")), None)

    def look(self) -> None:
        """Pause along with another ADB Central, and go on when it does."""
        if self._closed or self._own:
            return
        leader = self._leader()
        if leader is not None and self.state == RUNNING:
            self._follow(leader)
        elif leader is None and self.state != RUNNING and self._abort is None:
            self._end("other", "", None)

    def _follow(self, leader) -> None:
        self.reason = leader.reason
        self._begin()

    # ---- requests ----
    def pause(self, reason: str = "", timeout_s: float = DEFAULT_TIMEOUT_S) -> Ticket:
        """Pause for at most *timeout_s*; the ticket's result is ``{"paused":
        True, "reason", "timeout_s", "server", "running"}``.  Asked again, the
        new reason and time count, and what runs is read again."""
        ticket = Ticket()
        if self._closed:
            ticket.fail("ADB Central is closing")
            return ticket
        self.reason, self._timeout_s = str(reason or ""), float(timeout_s)
        self._tickets.append(ticket)
        along, self._own = self.state != RUNNING and not self._own, True
        if along and self.state == PAUSED and self._job is None:
            # paused along with another one so far: now for a host of its own
            self.state = PAUSING
            self._show()
            self._shut(self._folders)
        elif self.state == PAUSED:
            self._say("paused", self._timeout_s + 5)
            adbproc.pause(self.reason, wait=0)  # (the reason a refusal gives)
            self._expiry.start(int(self._timeout_s * 1000))
            self._show()
            if self._job is None:
                self._work(lambda folders=self._folders: _still_running(folders, False),
                           self._counted)
        elif self.state == RUNNING:
            self._begin()
        elif self._abort is not None:
            # it was being given up (a resume): this round stops half-way,
            # and another follows
            self._abort = ("again", "")
            ended, self._resuming = self._resuming, []
            for other in ended:
                other.fail("paused again before the resume had finished")
        return ticket

    def resume(self, why: str = "request", error: str = "") -> Ticket:
        """End the pause; the ticket's result is ``{"paused": False,
        "server": whether the adb server answers, "error"}``."""
        ticket = Ticket()
        if self._closed:
            ticket.fail("ADB Central is closing")
            return ticket
        leader = self._leader() if self.state == PAUSED else None
        if leader is not None:
            # it stays paused along with the other one
            self._own = False
            self.reason = leader.reason
            self._expiry.stop()
            self._say("followed")
            adbproc.pause(self.reason, wait=0)
            self._show()
            ticket.fail("another ADB Central on this PC is paused"
                        + (f" ({leader.reason})" if leader.reason else "")
                        + "; this one goes on when that one does")
            return ticket
        if self.state == RUNNING:
            if self._resuming:
                self._resuming.append(ticket)  # the server is still starting
            else:
                ready = getattr(self._window, "_adb_state", "") == "ready"
                ticket.complete({"paused": False, "server": ready, "error": ""})
            return ticket
        self._end(why, error, ticket)
        return ticket

    def _end(self, why, error, ticket) -> None:
        if ticket is not None:
            self._resuming.append(ticket)
        if self.state == PAUSING and self._job is not None:
            self._abort = (why, error)  # (_reopen once the worker is back)
            self._cancelled.set()
        else:
            self._reopen(why, error)

    def give_up(self, ticket: Ticket) -> None:
        """Nobody waits for *ticket* any more (its request ran out of time
        and said so): a pause only it asked for ends."""
        for waiting in (self._tickets, self._answered):
            if ticket in waiting:
                waiting.remove(ticket)
                if not self._tickets and not self._answered and self.active:
                    self.resume("failed", "the request ran out of time")
                return

    def close(self) -> None:
        """The window closes: nothing more happens here.  The gate stays as
        it is, so the way out starts no adb either."""
        self._closed = True
        self._cancelled.set()
        for timer in (self._quiet_timer, self._watchdog, self._expiry, self._screens_timer,
                      self._neighbours_timer):
            timer.stop()
        neighbours.unsay("pause")
        job, self._job = self._job, None
        if job is not None:
            disconnect_signals(job, ("done", "fail"))
        for ticket in self._tickets + self._resuming:
            ticket.fail("ADB Central is closing")
        self._tickets, self._resuming = [], []

    # ---- the worker ----
    def _work(self, fn, done) -> None:
        """Run *fn* on a worker; *done* gets its result, unless the step was
        given up meanwhile."""
        job = FunctionThread(fn)
        self._job = job
        job.done.connect(lambda result, j=job: self._worked(j, done, result))
        job.fail.connect(lambda message, j=job: self._worked(j, None, message))
        park_thread(job)
        self._watchdog.start()
        job.start()

    def _worked(self, job, done, result) -> None:
        if job is not self._job or self._closed:
            return  # given up (_worker_lost), or the window has closed
        self._job = None
        self._watchdog.stop()
        if self._abort is not None:
            why, error = self._abort
            self._reopen(why, error)
        elif done is None:
            self._step_failed(str(result).partition(": ")[2] or str(result))
        else:
            try:
                done(result)
            except Exception as exc:
                _log.exception("the pause failed")
                self._step_failed(f"{type(exc).__name__}: {exc}")

    def _worker_lost(self) -> None:
        self._cancelled.set()
        job, self._job = self._job, None
        if job is None:
            return
        if self._abort is not None:
            self._reopen(*self._abort)
        else:
            self._step_failed("adb or scrcpy did not stop in time")

    def _step_failed(self, error: str) -> None:
        if self.state != PAUSED:
            self._reopen("failed", error)
            return
        # Paused already, and only what runs could not be read again: it
        # stays paused, and nobody is told a list that is not known.
        tickets, self._tickets = self._tickets, []
        for ticket in tickets:
            ticket.fail(f"still paused, but {error}")

    # ---- 1: recordings, screens, transfers ----
    def _begin(self) -> None:
        window = self._window
        self.state = PAUSING
        self._abort = None
        self._cancelled = threading.Event()
        self._began = time.monotonic()
        self._deadline = self._began + self.QUIET_S
        self._say("pausing" if self._own else "following",
                  self.QUIET_S + 2 * self.WORKER_S)
        self._screens_timer.stop()
        waiting, self._resuming = self._resuming, []
        for ticket in waiting:
            ticket.fail("paused again before the resume had finished")
        window._timer.stop()
        self._show()
        window._log("[INFO] Pausing" + (f" ({self.reason})" if self.reason else "")
                    + ": screens, transfers and the adb server stop…")
        try:
            self._quiet()
        except Exception as exc:
            _log.exception("could not pause")
            self._reopen("failed", f"{type(exc).__name__}: {exc}")
            return
        self._quiet_timer.start()

    def _panels(self) -> list:
        module = sys.modules.get("adbcentral.gui.mirror_panel")
        if module is None:
            return []  # no device page was ever opened
        return [p for p in self._window.findChildren(module.MirrorPanel) if _alive(p)]

    @staticmethod
    def _screen_to_restore(panel):
        """What starts *panel*'s screen again, or None: only a screen inside
        ADB Central (a separate scrcpy window would jump up by itself), and
        never as a recording."""
        if getattr(panel, "_closing", False) or panel.screen_key() is None:
            return None
        if not panel._screen_wanted():
            return None
        if not (getattr(panel, "_embed_on", False) or panel.screencap_view() is not None):
            return None
        spec = dict(getattr(panel, "_launch_spec", None) or {})
        return {"display_id": panel._screen_display(), "embed": spec.get("embed")}

    def _quiet(self) -> None:
        window = self._window
        # (a screen still waiting to start again after the last pause keeps its place)
        kept = [(panel, spec) for panel, spec in self._screens if _alive(panel)]
        for panel in self._panels():
            spec = self._screen_to_restore(panel)
            if spec is not None:
                kept = [(p, s) for p, s in kept if p is not panel] + [(panel, spec)]
            if getattr(panel, "_recording", False):
                panel._stop_record(restore_view=False)  # finished and saved, not cut
            panel.stop()
        self._screens = kept
        for tab in window._device_tabs():
            for page in getattr(tab, "_files_pages", list)():
                try:
                    page.cancel_transfers()
                except Exception as exc:
                    _log.warning("a transfer was not cancelled for the pause: %s", exc)
        broadcast = getattr(window, "_bcast", None)
        if broadcast is not None:
            broadcast.stop()

    def _look_for_quiet(self) -> None:
        """Wait for what must end by itself: cutting it would lose a
        recording, or leave the adb server half restarted."""
        waiting, updating = self._neighbours_busy(), False
        if waiting:
            pass
        elif self._window._server_worker_running():
            waiting = "a restart, a share or an update of adb is still running"
        else:
            for panel in self._panels():
                if getattr(panel, "_closing", False):
                    if panel.still_closing():
                        waiting = "a screen or a recording is still being closed"
                    continue
                if panel._screen_wanted():
                    panel.stop()  # (started again meanwhile)
                if panel.still_closing():
                    waiting = "a screen or a recording is still being closed"
            # The hourly update of adb and scrcpy.  Not longer than anything
            # else: once the gate is shut it replaces no file any more.
            updating = thread_running(getattr(self._window, "_tools_auto", None))
        late = time.monotonic() >= self._deadline
        if not waiting and (late or not updating):
            self._quiet_timer.stop()
            self._hold()
        elif late:
            self._quiet_timer.stop()
            self._reopen("failed", waiting)

    def _neighbours_busy(self) -> str:
        """What another ADB Central still has to finish before the adb server
        stops under it ("" when nothing)."""
        if not self._own:
            return ""
        for note in neighbours.others("pause"):
            if note.state == "following":
                return "another ADB Central on this PC is still closing its screens"
            if (note.state == "idle"
                    and time.monotonic() - self._began < self.NEIGHBOUR_ANSWER_S):
                return "another ADB Central on this PC has not answered"
        return ""

    # ---- 2: the tabs and the window's own adb threads ----
    def _hold(self) -> None:
        window = self._window
        for name in ("_adb_init", "_poll", "_tracker"):
            worker = getattr(window, name, None)
            if worker is None:
                continue
            stop = getattr(worker, "stop", None)
            if callable(stop):
                stop()
            # its answer would be about a server that is gone by then
            disconnect_signals(worker, ("ready", "note", "result", "failed", "lost"))
            park_thread(worker)
            setattr(window, name, None)
        waiting, window._tabs_awaiting_adb = window._tabs_awaiting_adb, []
        what = "ADB Central is paused"
        self._known = window._device_tabs()
        for tab in self._known:
            if getattr(tab, "handler", None) is None and thread_running(getattr(tab, "_ct", None)):
                tab._new_connect_thread()  # (detaches and cancels the one that runs)
                tab.status.setText(what)
                self._unconnected.append(tab)
        for tab in window._hold_all_tabs(what) + waiting:
            if tab not in self._held:
                self._held.append(tab)
        more = [getattr(getattr(tab, "handler", None), "_adb_path", None)
                for tab in window._device_tabs()]
        more = [path for path in more if isinstance(path, str)]
        cancelled = self._cancelled

        def settle():
            folders = tool_folders(more)  # (asks the tools their release: before the gate)
            _await_clients(cancelled)
            return folders

        self._work(settle, self._shut)

    # ---- 3 to 5 ----
    def _shut(self, folders) -> None:
        self._folders = folders
        adbproc.pause(self.reason, wait=0)
        own, cancelled = self._own, self._cancelled
        if own:
            # (before the server stops: no other ADB Central starts one then)
            self._say("paused", self._timeout_s + self.WORKER_S)
        stop = _stop_all if own else _stop_along
        self._work(lambda: stop(folders, cancelled),
                   lambda found: self._stopped(found, own))

    def _stopped(self, found, own: bool) -> None:
        self._folders = found.pop("folders")
        if self._own and not own:
            self._shut(self._folders)  # a host of this window asked meanwhile
            return
        self._ports += [port for port in found.pop("ports") if port not in self._ports]
        self.state = PAUSED
        adbproc.pause(self.reason, wait=0)  # (a later request's reason)
        self._answer = dict(found)
        if own:
            self._say("paused", self._timeout_s + 5)
            self._expiry.start(int(self._timeout_s * 1000))
        else:
            self._say("followed")
        self._show()
        answer = self._reply()
        left = ", ".join(f"{p['name']} ({p['pid']})" for p in answer["running"])
        self._window._log(f"[INFO] {self.text}. No adb or scrcpy starts until it goes on."
                          + (f" Still running: {left}" if left else ""))
        self.paused.emit(answer)
        self._hand_out(answer)

    def _counted(self, running) -> None:
        self._answer["running"] = running
        self._hand_out(self._reply())

    def _reply(self) -> dict:
        return {"paused": True, "reason": self.reason, "timeout_s": self._timeout_s,
                "server": self._answer.get("server", ""),
                "running": list(self._answer.get("running") or [])}

    def _hand_out(self, answer) -> None:
        tickets, self._tickets = self._tickets, []
        self._answered.extend(tickets)
        for ticket in tickets:
            ticket.complete(answer)

    # ---- and back ----
    def _reopen(self, why: str, error: str = "") -> None:
        """Everything comes back, from wherever the pause had got to."""
        window = self._window
        for timer in (self._quiet_timer, self._watchdog, self._expiry):
            timer.stop()
        self._cancelled.set()
        self._job = None  # (a count under way: its answer is out of date)
        self._abort = None
        self.state = RUNNING
        adbproc.resume()
        if why == "again":
            tickets, self._tickets = self._tickets, []
            self._begin()
            self._tickets = tickets + self._tickets
            return
        self._own = False
        self._say("idle")
        tickets, self._tickets, self._answered = self._tickets, [], []
        said = f"ADB Central could not pause: {error}" if why == "failed" else (
            "resumed before the pause was complete")
        for ticket in tickets:
            ticket.fail(said)
        leader = self._leader()
        if leader is not None:
            self._follow(leader)  # (the tabs it holds stay held)
            return
        from ..tools import clear_tools_cache

        clear_tools_cache()  # the host may have put other releases there
        held, self._held = self._held, []
        window._tabs_awaiting_adb.extend(t for t in held if t not in window._tabs_awaiting_adb)
        if why == "failed":
            window._log(f"[WARNING] {said}. Everything goes on.")
        else:
            window._log("[INFO] The pause ended"
                        + (f" by itself after {self._timeout_s:g} s" if why == "timeout" else "")
                        + ": the adb server starts and the devices come back…")
        ports, self._ports = self._ports, []
        if ports:
            threading.Thread(target=_start_ports, args=(ports,), name="adbcentral-ports",
                             daemon=True).start()
        starting = window._back_from_pause()
        self.resumed.emit({"why": why, "error": error})
        if not starting:
            # (a restart, a share or an update that kept the pause from
            # beginning starts the server itself once it is done)
            self.adb_ready(True, "")

    def adb_ready(self, ok: bool, message: str) -> None:
        """The adb server has started, or no try to start it is left
        (MainWindow._release_waiting)."""
        if self.active or self._closed:
            return
        waiting, self._resuming = self._resuming, []
        for ticket in waiting:
            ticket.complete({"paused": False, "server": bool(ok), "error": "" if ok else message})
        tabs, self._unconnected = self._unconnected, []
        known, self._known = self._known, None
        for tab in self._window._device_tabs() if known is not None else ():
            try:
                if tab in tabs:
                    tab.start_connect()
                elif (tab not in known and getattr(tab, "handler", None) is None
                        and not thread_running(getattr(tab, "_ct", None))):
                    tab.reconnect_device()  # opened during the pause: it could not connect
            except Exception as exc:
                _log.warning("a tab did not connect after the pause: %s", exc)
        if ok and self._screens:
            self._screens_until = time.monotonic() + self.SCREENS_S
            self._screens_timer.start()

    def _start_screens(self) -> None:
        """Start the screens that ran, each once its tab has its device back."""
        waiting = []
        for panel, spec in self._screens:
            if not _alive(panel) or getattr(panel, "_closing", False) or panel._screen_wanted():
                continue  # its tab closed, or somebody started it
            # (active but not wanted: it is still closing the one that ran)
            if panel.is_active() or not self._device_back(panel):
                waiting.append((panel, spec))
                continue
            try:
                panel.start(**spec)
            except Exception as exc:
                self._window._log(f"[WARNING] A screen did not start again: {exc}")
        self._screens = waiting
        if not waiting or time.monotonic() >= self._screens_until:
            self._screens = []
            self._screens_timer.stop()

    def _device_back(self, panel) -> bool:
        for tab in self._window._device_tabs():
            if tab.isAncestorOf(panel):
                if (getattr(tab, "_adb_restart_in_progress", False)
                        or getattr(tab, "_reconnecting", False)):
                    return False
                break
        handler = getattr(panel, "handler", None)
        if getattr(getattr(handler, "config", None), "adb_server_host", None):
            return True  # (another PC's device: not in this PC's list)
        serial = getattr(handler, "serial", None)
        return any(d.serial == serial and d.is_online
                   for d in getattr(self._window, "_live_devices", None) or [])

    def _show(self) -> None:
        """The status bar's chip and the device list say it plainly."""
        self._window._show_pause(self.state, self.text)
