"""ADB Central as a widget of your own Qt program: PyQt5, PySide6, PyQt6 or PySide2.

    from adbcentral.embed_qt import ADBCentralWidget

    view = ADBCentralWidget(hide=("menubar",))       # put it in any layout
    view.started.connect(lambda: view.client.open("R58M12345", page="files"))
    view.event_received.connect(lambda e: print(e["type"], e))
    layout.addWidget(view)

ADB Central runs as a process of its own inside the widget, so its Qt never
meets your program's: a PySide6 program holds it as well as a PyQt5 one.
Some of its pages need more room than others; :attr:`minimum_changed` says
how much, and ``follow_minimum=True`` makes it the widget's own minimum size,
so your layout makes room instead of cutting ADB Central off.
:attr:`ADBCentralWidget.client` is the :class:`adbcentral.embed.Embedded` client
for everything else the API offers: a program with one Settings page for all
its tools uses ``hide=("settings",)`` and draws ADB Central's part of that page
from ``client.settings_schema()`` / ``client.settings()``, saves through
``client.apply_settings()``, and redraws on :attr:`settings_changed`.
The widget uses the Qt your program has already imported (else the first of
PyQt5, PySide6, PyQt6, PySide2 found).
"""

from __future__ import annotations

import importlib
import math
import sys
import threading
import time

from .embed import Embedded, ADBCentralError, _answering_windows, launch

_BINDINGS = ("PyQt5", "PySide6", "PyQt6", "PySide2")


def _binding() -> str:
    for name in _BINDINGS:
        if name in sys.modules:
            return name
    for name in _BINDINGS:
        try:
            importlib.import_module(f"{name}.QtWidgets")
            return name
        except ImportError:
            continue
    raise ImportError("adbcentral.embed_qt needs PyQt5, PySide6, PyQt6 or PySide2")


BINDING = _binding()
QtCore = importlib.import_module(f"{BINDING}.QtCore")
QtWidgets = importlib.import_module(f"{BINDING}.QtWidgets")
Signal = getattr(QtCore, "pyqtSignal", None) or QtCore.Signal


def _attribute(name: str):
    """A Qt.WidgetAttribute in any binding (PyQt6 has no short names)."""
    found = getattr(QtCore.Qt, name, None)
    return found if found is not None else getattr(QtCore.Qt.WidgetAttribute, name)


class _Life:
    """What the widget's threads know of it.  Not the widget itself: that may
    be gone by the time they ask."""

    def __init__(self):
        self.over = threading.Event()  # closed, or deleted
        self.gone = threading.Event()  # deleted
        self.taken = threading.Event()  # the widget has the started ADB Central


class _Messenger(QtCore.QObject):
    """Carries what the widget's threads have to say to the widget's own
    thread.  They never use a signal of the widget: Qt says that a widget goes
    only once it is half taken apart, and a signal of it at that moment ended
    the whole host program, with no error to catch.  This one has no parent
    and lives as long as anybody who uses it; Qt ends its connection with the
    widget safely, whatever thread is just sending."""

    said = Signal(object)


def _wait_at_most(done: threading.Event, seconds: float) -> None:
    """Wait on the program's window thread, which goes on taking what other
    threads send its windows (ADB Central's lies in one of them)."""
    if sys.platform == "win32":
        _answering_windows(lambda: done.wait(seconds))
    else:
        done.wait(seconds)


def _follow_events(client: Embedded, tell, close_wait: float) -> None:
    """The thread that hands ADB Central's events to the widget, until either goes."""
    # Its minimum as it is now, then every change (min_size events)
    # from the event that was the newest before it was read.  An older
    # ADB Central has no minimum to tell: then nothing is learnt.
    try:
        after = client.info()["events"]
        minimum = client.ui()
    except Exception:  # (only a size hint: never a reason to stop)
        after, minimum = None, None
    if minimum is not None and not tell("minimum", minimum):
        return
    for found in client.events() if after is None else client.events(after):
        if not tell("event", found):
            return  # the widget has gone (and ADB Central with it)
    # "closing" comes first of all: a recording may still be saved
    ended = getattr(client, "_ended", None)
    deadline = time.monotonic() + close_wait
    while ended is not None and ended() is False and time.monotonic() < deadline:
        time.sleep(0.1)
    tell("finished", None)


class ADBCentralWidget(QtWidgets.QWidget):
    """A widget that holds a whole ADB Central (see the module's notes).

    It starts ADB Central the first time it is shown (or on :meth:`start`), and
    ADB Central closes with it.  Signals, all on the widget's thread:
    :attr:`started` (``client`` can be used), :attr:`failed` (why not),
    :attr:`event_received` (each event of the API), :attr:`finished` (it has
    closed), :attr:`minimum_changed` (width, height: the smallest this widget
    can be, in its own logical pixels, without cutting ADB Central off; also
    :attr:`adbcentral_minimum`), :attr:`settings_changed` (the keys of
    ADB Central's settings that changed, also an ``event_received`` of type
    ``settings_changed``).  With ``follow_minimum=True`` the widget takes
    that as its minimum size (never below 320 x 240); without, the widget's
    minimum stays yours to set.  A new minimum counts once it has held for
    :attr:`SETTLE_MS` (ADB Central's minimum jumps for a moment as it starts,
    and a layout that followed each jump would jump with it).  No method
    waits for ADB Central; only as the program quits (``aboutToQuit``) the
    widget gives it up to :attr:`QUIT_WAIT_S` to take the request to close.  (Not
    ``event``: that name is QWidget's own, and taking it crashed the
    widget.)"""

    started = Signal()
    failed = Signal(str)
    event_received = Signal(object)
    finished = Signal()
    minimum_changed = Signal(int, int)
    settings_changed = Signal(list)

    BASE_MINIMUM = (320, 240)
    SETTLE_MS = 300
    QUIT_WAIT_S = 1.0
    CLOSE_WAIT_S = 60.0  # from ADB Central's "closing" to its end, at most

    def __init__(self, parent=None, *, exe=None, hide=(), autostart: bool = True,
                 timeout: float = 90.0, follow_minimum: bool = False,
                 layout: str | None = None, theme: str | None = None,
                 hosting: str = "child", host_name: str | None = None):
        super().__init__(parent)
        # A window of its own (a handle) for ADB Central to go into, without
        # turning the widgets around it into windows as well.
        self.setAttribute(_attribute("WA_NativeWindow"), True)
        self.setAttribute(_attribute("WA_DontCreateNativeAncestors"), True)
        self.setMinimumSize(*self.BASE_MINIMUM)
        self.client: Embedded | None = None
        self._exe = exe
        self._hide = tuple(hide)
        self._layout, self._theme = layout, theme  # this run's, from the first paint (see embed.launch)
        self._hosting = hosting  # "child" or "owned" (see embed.launch)
        self._host_name = host_name  # (see embed.launch)
        self._autostart = autostart
        self._timeout = timeout
        self._follow_minimum = bool(follow_minimum)
        self._reported = None  # ADB Central's last minimum report (GET /v1/ui, min_size)
        self.adbcentral_minimum = None  # (width, height) in this widget's pixels, once known
        self._settle = QtCore.QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(self.SETTLE_MS)
        self._settle.timeout.connect(self._apply_minimum)
        self._starting = False
        self._closed = False
        self._life = life = _Life()
        # (no method of the widget: it is gone when this is called)
        self.destroyed.connect(lambda *_a: (life.gone.set(), life.over.set()))
        # results of the worker threads, handed to this widget's thread
        self._messenger = _Messenger()
        self._messenger.said.connect(self._on_result)
        # The program quits: ADB Central closes now, as File > Exit does, rather
        # than when it notices its window gone.  (Only hidden, as a page of a
        # tab widget is, it stays: the window is still there.)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._on_quit)

    def start(self) -> None:
        """Start ADB Central inside this widget (once)."""
        if self._starting or self.client is not None or self._closed:
            return
        self._starting = True
        parent = int(self.winId())
        life, tell = self._life, self._teller()
        options = {"exe": self._exe, "hide": self._hide, "timeout": self._timeout,
                   "layout": self._layout, "theme": self._theme, "hosting": self._hosting}
        if self._host_name:  # (only when given: the launch stays as it was for every other host)
            options["host_name"] = self._host_name

        def work():
            try:
                client = launch(parent, **options)
            except ADBCentralError as exc:
                tell("failed", str(exc))
                return
            # Handed over, or closed here: the widget may have gone meanwhile,
            # and so may the event loop that would bring it this.
            if tell("started", client):
                while not life.taken.wait(0.1):
                    if life.over.is_set():
                        break
            if not life.taken.is_set():
                client.close()

        threading.Thread(target=work, name="adbcentral-embed-start", daemon=True).start()

    def _teller(self):
        """``tell(kind, value)`` for a worker: hands it to the widget's thread;
        False when the widget has gone.  It knows nothing of the widget."""
        gone, messenger = self._life.gone, self._messenger

        def tell(kind: str, value) -> bool:
            if gone.is_set():
                return False
            try:
                messenger.said.emit((kind, value))
            except RuntimeError:  # (the program ends, and its Qt has gone)
                return False
            return True

        return tell

    def _on_result(self, item) -> None:
        kind, value = item
        if kind == "started":
            self._starting = False
            if self._closed:
                return  # (the starting thread closes it)
            self._life.taken.set()
            self.client = value
            threading.Thread(target=_follow_events, args=(value, self._teller(), self.CLOSE_WAIT_S),
                             name="adbcentral-embed-events", daemon=True).start()
            self.started.emit()
        elif kind == "failed":
            self._starting = False
            self.failed.emit(value)
        elif kind == "event":
            if isinstance(value, dict) and value.get("type") == "min_size":
                self._take_minimum(value)
            self.event_received.emit(value)
            if isinstance(value, dict) and value.get("type") == "settings_changed":
                self.settings_changed.emit(list(value.get("keys") or []))
        elif kind == "minimum":
            self._take_minimum(value)
        elif kind == "finished":
            self.client = None
            self.finished.emit()

    # ---- ADB Central's minimum size ----
    def _take_minimum(self, report) -> None:
        if not isinstance(report, dict) or "min_width_px" not in report:
            return
        self._reported = report
        self._settle.start()  # (again: only a minimum that holds counts)

    def _apply_minimum(self) -> None:
        """ADB Central's minimum in device pixels, as this widget's logical
        pixels (the two programs may scale differently)."""
        report = self._reported
        if report is None:
            return
        try:
            ratio = float(self.devicePixelRatioF() or 1.0)
            width = math.ceil(round(int(report["min_width_px"]) / ratio, 6))
            height = math.ceil(round(int(report["min_height_px"]) / ratio, 6))
        except (KeyError, TypeError, ValueError):
            return
        if (width, height) != self.adbcentral_minimum:
            self.adbcentral_minimum = (width, height)
            if self._follow_minimum:
                self.setMinimumSize(max(self.BASE_MINIMUM[0], width),
                                    max(self.BASE_MINIMUM[1], height))
            self.minimum_changed.emit(width, height)

    def stop(self) -> None:
        """Close ADB Central (it also closes by itself when this widget goes).
        Returns at once: :attr:`finished` says when it has closed."""
        self._closed = True
        self._life.over.set()
        client = self.client
        if client is not None:
            threading.Thread(target=client.close, daemon=True).start()

    def _on_quit(self) -> None:
        self._closed = True
        self._life.over.set()
        client = self.client
        if client is None:
            return
        asked = threading.Event()

        def ask():
            try:
                client.quit()
            except ADBCentralError:
                pass
            finally:
                asked.set()

        # One that hangs is not waited for: some seconds after its area has
        # gone it is ended by a thread of its own (gui/window_ties).
        threading.Thread(target=ask, name="adbcentral-embed-quit", daemon=True).start()
        _wait_at_most(asked, self.QUIT_WAIT_S)

    def showEvent(self, event):
        super().showEvent(event)
        if self._autostart:
            self.start()

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)
