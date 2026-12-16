"""A host may delete the widget at any moment, also while ADB Central starts or
tells it something: a signal of a widget that Qt is deleting can end the host
program, with no error to catch.  The threads therefore never speak to one."""
import subprocess
import sys
import time

import pytest

pytest.importorskip("PySide6")

from adbcentral import embed_qt  # noqa: E402

# a host that makes and deletes widgets whose threads never stop talking
_HOST = r"""
import sys, threading, time
sys.setswitchinterval(1e-5)  # (the threads take turns far more often: without it the fault is hardly ever met)
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QWidget
import shiboken6
from adbcentral import embed_qt

app = QApplication([])


class Client:
    is_running = True
    def info(self): return {"events": 0}
    def ui(self): return {"min_width_px": 400, "min_height_px": 300}
    def close(self): pass
    quit = close
    def events(self, after=0):
        while True:
            yield {"type": "noise"}


embed_qt.launch = lambda *_a, **_k: Client()
until, made = time.monotonic() + float(sys.argv[1]), 0
while time.monotonic() < until:
    host = QWidget()
    views = [embed_qt.ADBCentralWidget(host, autostart=False) for _ in range(3)]
    for view in views:
        view.start()
    end = time.monotonic() + 0.004 * (made % 6)
    while time.monotonic() < end:
        app.processEvents()
    if made % 2:
        host.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    else:
        shiboken6.delete(host)
    made += 1
    del host, views, view
time.sleep(1)  # (the last ones notice within a moment)
print("made", made, "threads", threading.active_count(), flush=True)
import os; os._exit(0)
"""


def test_a_host_that_deletes_it_while_its_threads_talk_lives_on():
    done = subprocess.run([sys.executable, "-X", "faulthandler", "-c", _HOST, "6"], text=True,
                          capture_output=True, timeout=120)
    assert done.returncode == 0 and "made" in done.stdout, (done.returncode, done.stderr[-2500:])
    assert "Traceback" not in done.stderr, done.stderr[-2500:]  # (no thread ended in an error)
    assert int(done.stdout.split()[-1]) == 1, done.stdout  # (nor goes on for a widget that went)


def test_no_thread_uses_a_signal_of_the_widget():
    """What the stress above finds only now and then."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(embed_qt))
    widget = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ADBCentralWidget")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Thread":
            target = next(k.value for k in node.keywords if k.arg == "target")
            assert not (isinstance(target, ast.Attribute) and getattr(target.value, "id", "") == "self")
    for node in ast.walk(widget):  # (the functions inside methods are the threads')
        if isinstance(node, ast.FunctionDef) and node not in widget.body:
            assert "self" not in {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}, node.name


def test_its_threads_end_with_the_widget(qapp, monkeypatch):
    """One that went on reading events for a widget long gone never ended."""
    closed, asked = [], []

    class Client:
        def info(self):
            return {"events": 0}

        ui = info

        def close(self):
            closed.append(True)

        def events(self, after=0):
            while True:
                asked.append(True)
                time.sleep(0.01)
                yield {"type": "noise"}

    monkeypatch.setattr(embed_qt, "launch", lambda *_a, **_k: Client())
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.start()
    until = time.monotonic() + 10
    while not asked and time.monotonic() < until:
        qapp.processEvents()
    import shiboken6

    shiboken6.delete(view)
    time.sleep(0.2)
    count = len(asked)
    time.sleep(0.2)
    assert count and len(asked) == count
