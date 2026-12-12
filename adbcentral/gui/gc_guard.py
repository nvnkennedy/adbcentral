"""Python's garbage collector on the window's thread only.

Python looks for reference cycles on whichever thread happens to allocate: in
ADB Central often one that reads adb, a log or a file listing.  What it finds
it destroys on that thread.  PySide6 hands widgets over to the main thread for
that, but not other Qt objects: a QTimer, a QAction or a plain QObject dies on
the worker, its timer still running or an event for it still queued on the
window's thread, and the next one is an access violation.  It depends on
timing, so it looked like a window that now and then just vanished.

:func:`install` switches the automatic collection off and runs the same
generations from a timer on the window's thread.  ADB Central's own process
does that; a program that only imports adbcentral keeps its own collector.
"""

from __future__ import annotations

import gc
import time

from PySide6.QtCore import QCoreApplication, QObject, QThread, QTimer

INTERVAL_MS = 250
# A full collection walks every object there is: at most this often, and for
# about 1 % of the time at most.
FULL_EVERY_S = 20.0
FULL_SHARE = 100.0

_collector = None


class _Collector(QObject):
    """Collects on the thread it lives on, as often as Python's thresholds say."""

    def __init__(self, parent):
        super().__init__(parent)
        self._was_enabled = gc.isenabled()
        self._full_after = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(INTERVAL_MS)
        self._timer.timeout.connect(self.check)
        gc.disable()
        self._timer.start()

    def check(self) -> int:
        """Collect what is due; the generation collected, or -1."""
        if gc.isenabled():  # something switched it on again
            gc.disable()
        young, middle, old = gc.get_count()
        most_young, most_middle, most_old = gc.get_threshold()
        if not most_young or young <= most_young:
            return -1
        if old > most_old and middle > most_middle:
            started = time.monotonic()
            if started >= self._full_after:
                gc.collect(2)
                took = time.monotonic() - started
                self._full_after = started + max(FULL_EVERY_S, took * FULL_SHARE)
                return 2
        generation = 1 if middle > most_middle else 0
        gc.collect(generation)
        return generation

    def stop(self) -> None:
        self._timer.stop()
        if self._was_enabled:
            gc.enable()


def install() -> bool:
    """Collect on the window's thread only, until :func:`uninstall` or the end
    of the application.  Called there, once the QApplication exists; False (and
    nothing changes) elsewhere.  A second call changes nothing."""
    global _collector
    import shiboken6

    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        return False
    if _collector is None or not shiboken6.isValid(_collector):
        _collector = _Collector(app)
    return True


def uninstall() -> None:
    """Back to Python's own collection, if it was on."""
    global _collector
    import shiboken6

    collector, _collector = _collector, None
    if collector is not None and shiboken6.isValid(collector):
        collector.stop()
        collector.deleteLater()
