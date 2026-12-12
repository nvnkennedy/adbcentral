"""The Qt widget that holds ADB Central never keeps its program waiting, and
leaves no ADB Central behind.

The program quits while ADB Central hangs: ``quit()`` was called on the
program's window thread, for up to 30 s.  The widget goes while ADB Central is
still starting: the starting thread ended with a traceback (RuntimeError), and
nobody closed the ADB Central that came up."""
import threading
import time

import pytest

pytest.importorskip("PySide6")

from adbcentral import embed, embed_qt  # noqa: E402

from test_embedding_process import _Pretend, _pump  # noqa: E402


class _Hung(_Pretend):
    """An ADB Central that answers nothing until it is let go."""

    def __init__(self):
        super().__init__()
        self.let_go, self.asked = threading.Event(), threading.Event()

    def events(self):
        self.let_go.wait(60)
        return iter(())

    def quit(self):
        self.asked.set()
        self.let_go.wait(60)
        raise embed.ADBCentralError("no answer")

    close = quit


@pytest.fixture
def errors(monkeypatch):
    """What a thread died of."""
    seen = []
    monkeypatch.setattr(threading, "excepthook", lambda args: seen.append(args.exc_value))
    return seen


def test_quitting_does_not_wait_for_one_that_hangs(qapp):
    hung = _Hung()
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.client = hung
    try:
        began = time.monotonic()
        view._on_quit()
        took = time.monotonic() - began
        assert hung.asked.is_set()  # it was asked all the same
        assert took < 20, f"the program's window thread waited {took:.1f} s"
        began = time.monotonic()
        view.stop()
        assert time.monotonic() - began < 20
    finally:
        hung.let_go.set()
        view.client = None
        view.deleteLater()
        qapp.processEvents()


def test_quitting_goes_on_as_soon_as_it_has_answered(qapp):
    pretend = _Pretend()
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.client = pretend
    view.QUIT_WAIT_S = 60
    try:
        began = time.monotonic()
        view._on_quit()
        assert pretend.quit_asked and time.monotonic() - began < 30
    finally:
        view.client = None
        view.deleteLater()
        qapp.processEvents()


def _starting(monkeypatch):
    """A start under way: ``(the ADB Central it ends with, let it come up)``."""
    pretend, inside, up = _Pretend(), threading.Event(), threading.Event()

    def launch(parent, **kw):
        inside.set()
        assert up.wait(20)
        return pretend

    monkeypatch.setattr(embed_qt, "launch", launch)
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.start()
    assert inside.wait(5)
    return view, pretend, up


def test_a_widget_deleted_during_the_start_leaves_no_adbcentral(qapp, monkeypatch, errors):
    import shiboken6

    view, pretend, up = _starting(monkeypatch)
    shiboken6.delete(view)
    up.set()
    assert _pump(qapp, lambda: pretend.closed), "nobody closed the ADB Central that came up"
    assert errors == []


def test_a_widget_deleted_before_it_took_the_started_one(qapp, monkeypatch, errors):
    """The result was on its way to the widget's thread, and never arrived."""
    import shiboken6

    view, pretend, up = _starting(monkeypatch)
    up.set()
    time.sleep(0.3)  # (this thread runs no events: the result waits)
    shiboken6.delete(view)
    assert _pump(qapp, lambda: pretend.closed)
    assert errors == []


def test_a_program_that_quits_during_the_start_leaves_no_adbcentral(qapp, monkeypatch, errors):
    """Its event loop has ended: the widget hears nothing any more."""
    view, pretend, up = _starting(monkeypatch)
    try:
        view._on_quit()
        up.set()
        end = time.monotonic() + 5
        while not pretend.closed and time.monotonic() < end:
            time.sleep(0.01)  # (no events are run)
        assert pretend.closed and errors == []
    finally:
        view.deleteLater()
        qapp.processEvents()


def test_a_start_that_fails_after_the_widget_has_gone_is_quiet(qapp, monkeypatch, errors):
    import shiboken6

    inside, up = threading.Event(), threading.Event()

    def launch(parent, **kw):
        inside.set()
        up.wait(20)
        raise embed.ADBCentralError("there is no window to go into")

    monkeypatch.setattr(embed_qt, "launch", launch)
    view = embed_qt.ADBCentralWidget(autostart=False)
    view.start()
    assert inside.wait(5)
    shiboken6.delete(view)
    up.set()
    _pump(qapp, lambda: False, 0.3)
    assert errors == []
