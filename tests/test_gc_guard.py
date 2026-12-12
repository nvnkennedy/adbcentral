"""Garbage is collected on the window's thread: a Qt object that dies on a
worker, its timer still running, took the whole window with it."""
import gc
import inspect
import threading
import time

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui import app as gui_app, gc_guard


class _Cycle:
    """Garbage only the collector finds; it notes the thread it dies on."""

    def __init__(self, died_on):
        self.me = self
        self.died_on = died_on

    def __del__(self):
        self.died_on.append(threading.get_ident())


def _on_a_worker(fn):
    thread = threading.Thread(target=fn)
    thread.start()
    thread.join()


def _busy_worker():
    """What reading a log does: far more new objects than a collection takes."""
    kept = [[number] for number in range(20 * gc.get_threshold()[0] + 5000)]
    assert kept


@pytest.fixture
def garbage():
    enabled = gc.isenabled()
    gc.collect()
    died_on = []
    yield died_on
    gc_guard.uninstall()
    (gc.enable if enabled else gc.disable)()


def test_without_the_guard_a_worker_collects_the_windows_garbage(garbage):
    gc.enable()
    _Cycle(garbage)
    worker = []
    _on_a_worker(lambda: (worker.append(threading.get_ident()), _busy_worker()))
    assert garbage == worker  # (the fault itself: why there is a guard)


def test_garbage_is_collected_on_the_windows_thread_only(qapp, garbage):
    assert gc_guard.install() and gc_guard.install()
    _Cycle(garbage)
    _on_a_worker(_busy_worker)
    assert garbage == []
    kept = [[number] for number in range(gc.get_threshold()[0] + 100)]
    deadline = time.monotonic() + 10
    while not garbage and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert garbage == [threading.get_ident()] and kept


def test_the_guard_is_set_on_the_windows_thread_and_goes_again(qapp, garbage):
    gc.enable()
    said = []
    _on_a_worker(lambda: said.append(gc_guard.install()))
    assert said == [False] and gc.isenabled()
    gc_guard.install()
    assert not gc.isenabled()
    gc_guard.uninstall()
    assert gc.isenabled()


def test_the_app_sets_it_before_anything_starts_a_thread():
    source = inspect.getsource(gui_app.main)
    assert (source.index("app = QApplication(") < source.index("gc_guard.install()")
            < source.index("_prewarm_adb_server()"))
