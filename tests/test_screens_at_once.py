"""How many screens run at once, the lighter video of the later ones, what the
screens do when their device goes away, and the upkeep of hidden ones.

Headless (offscreen Qt); no device, adb or scrcpy is used: launches and stops
are stand-ins the test drives.
"""

import os
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import QStackedWidget, QWidget  # noqa: E402

import adbcentral.gui.mirror_panel as mp  # noqa: E402
from adbcentral.gui import screen_limit, screen_registry  # noqa: E402
from adbcentral.gui import settings as settings_mod  # noqa: E402


def _pump(qapp, ms):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _Launch:
    """_MirrorLaunchThread stand-in: the test says how the launch went."""

    made = []

    def __init__(self, handler, opts, log_path):
        self.handler, self.opts = handler, opts
        self.done, self.fail = _Signal(), _Signal()
        _Launch.made.append(self)

    def start(self):
        pass

    def cancel(self):
        pass

    def isRunning(self):
        return False

    def isFinished(self):
        return True


class _Stop:
    """_MirrorStopThread stand-in: ends when the test says so."""

    made = []

    def __init__(self, session, window_title=None, window_handle=None):
        self.session, self.at_once = session, False
        self.done = _Signal()
        self.running = True
        _Stop.made.append(self)

    def start(self):
        pass

    def finish(self):
        self.running = False
        self.session.running = False
        self.done.emit(True)

    def isRunning(self):
        return self.running

    def isFinished(self):
        return not self.running


class _Session:
    log_path = None
    pid = 4242

    def __init__(self):
        self.running = True

    def read_log(self):
        return ""

    def stop(self, timeout=None):
        self.running = False


class _Dispatcher:
    def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
        return True

    def stop(self):
        pass


@pytest.fixture
def made(qapp, monkeypatch, tmp_path):
    """Makes panels of devices s1, s2, …; each is a page of one stack."""
    monkeypatch.setattr(settings_mod, "_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings_mod, "_DIR", str(tmp_path))
    _Launch.made, _Stop.made = [], []
    monkeypatch.setattr(mp, "_MirrorLaunchThread", _Launch)
    monkeypatch.setattr(mp, "_MirrorStopThread", _Stop)
    monkeypatch.setattr(mp, "_RecWaitThread", _Stop)
    monkeypatch.setattr(mp, "park_thread", lambda thread: None)
    monkeypatch.setattr(mp.MirrorPanel, "embeds_scrcpy", staticmethod(lambda: True))
    monkeypatch.setattr(mp.MirrorPanel, "_scrcpy_needs_installing", lambda self: False)
    monkeypatch.setattr(mp.MirrorPanel, "_RESUME_DELAY_MS", 10)
    screen_limit.forget_all()
    stack = QStackedWidget()
    stack.setAttribute(Qt.WA_DontShowOnScreen, True)
    stack.addWidget(QWidget())
    panels = []

    def make(count):
        for _ in range(count):
            handler = type("H", (), {"serial": f"s{len(panels) + 1}", "config": None})()
            panel = mp.MirrorPanel(handler, {"name": handler.serial}, dispatcher=_Dispatcher())
            panel.logged = []
            panel.log.connect(panel.logged.append)
            panels.append(panel)
            stack.addWidget(panel)
        return panels[-count:]

    make.stack = stack
    stack.show()
    yield make
    for panel in panels:
        panel.close_panel()
    stack.close()
    stack.deleteLater()
    screen_limit.forget_all()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.DeferredDelete)


def _embedded(panel):
    """Its scrcpy came up and lies in the page."""
    launch = _Launch.made[-1]
    panel._on_mirror_launched(_Session(), True)
    panel._stop_embed_timer()
    panel._embed_on = True  # (off Windows too)
    panel._child_hwnd = 1  # (no window: Win32 calls leave it alone)
    panel._became_ready = True
    panel._refresh_buttons()
    return launch


def _run(panel, seen=None):
    panel.start(embed=True)
    _embedded(panel)
    if seen is not None:
        panel._seen_at = seen


def test_two_quick_starts_cannot_both_take_the_last_place(made):
    settings_mod.set("max_live_screens", 2)
    one, two, three = made(3)
    for panel in (one, two, three):
        panel.start()  # (none of them has come up yet)
    assert len(_Launch.made) == 2
    assert three.status.text() == ("Not started: 2 screens run, the most at once. Stop one, or "
                                   "raise Settings › scrcpy › Screens at once.")
    assert not three.is_active() and screen_registry.registry().holder(("s3", 0)) is None
    assert not three.btn_mirror.isHidden()


def test_the_screen_out_of_sight_the_longest_is_paused(made, qapp):
    settings_mod.set("max_live_screens", 3)
    one, two, three, four = made(4)
    _run(one, seen=30.0)
    _run(two, seen=10.0)
    _run(three, seen=20.0)
    four.start()
    assert two.is_paused() and not one.is_paused() and not three.is_paused()
    assert two.ended_how() == "paused" and "Paused" in two.status.text()
    assert four.is_active() and len(screen_limit.running()) == 3
    # its page shows while its scrcpy still closes, and there is room: it comes back
    one.stop()
    made.stack.setCurrentWidget(two)
    _pump(qapp, 60)
    assert two._queued_start is not None and not two.is_paused()
    launches = len(_Launch.made)
    next(stop for stop in _Stop.made).finish()
    _pump(qapp, 60)
    assert len(_Launch.made) == launches + 1 and two._launch_pending


def test_what_is_seen_recorded_heard_or_in_its_own_window_is_never_paused(made):
    settings_mod.set("max_live_screens", 4)
    seen, recorded, heard, separate, more = made(5)
    _run(seen)
    made.stack.setCurrentWidget(seen)
    _run(recorded)
    recorded._recording, recorded._rec_mode = True, "device"
    _run(heard)
    heard._sound_asked = True
    separate.start(embed=False)
    separate._on_mirror_launched(_Session(), False)
    more.start()
    assert "Not started: 4 screens run" in more.status.text()
    assert not any(panel.is_paused() for panel in (seen, recorded, heard, separate))
    recorded._recording, recorded._rec_mode = False, None
    more.start()
    assert recorded.is_paused() and more._launch_pending


def test_a_paused_screen_waits_for_room_and_stop_ends_the_wait(made, qapp):
    settings_mod.set("max_live_screens", 1)
    one, two = made(2)
    _run(one)
    two.start(embed=False)
    two._on_mirror_launched(_Session(), False)
    assert one.is_paused()
    _Stop.made[0].finish()
    launches = len(_Launch.made)
    made.stack.setCurrentWidget(one)
    _pump(qapp, 60)
    assert one.is_paused() and len(_Launch.made) == launches
    assert one.status.text() == ("Paused: 1 screen runs, the most at once. It starts again when "
                                 "one of them stops.")
    two.stop()
    _pump(qapp, 60)
    assert one._launch_pending and not one.is_paused()

    one.pause_screen()  # paused again, its launch still being cancelled
    one.stop()
    assert not one.is_paused()
    _Launch.made[-1].fail.emit("cancelled")
    _pump(qapp, 60)
    assert not one.wants_screen()


def test_more_screens_at_once_bring_a_paused_screen_back(made, qapp):
    settings_mod.set("max_live_screens", 1)
    one, two = made(2)
    _run(one)
    two.start(embed=False)
    two._on_mirror_launched(_Session(), False)
    _Stop.made[0].finish()
    made.stack.setCurrentWidget(one)
    _pump(qapp, 60)
    settings_mod.set("max_live_screens", 2)
    _pump(qapp, 60)
    assert one._launch_pending


def test_a_screen_that_starts_again_keeps_its_place(made, qapp):
    """Another display, the sound, a recording: the same screen, no new one."""
    settings_mod.set("max_live_screens", 2)
    one, two, three = made(3)
    _run(one)
    made.stack.setCurrentWidget(one)
    two.start(embed=False)
    two._on_mirror_launched(_Session(), False)
    place = one.screen_place()
    one.start()  # (replaces it: the old scrcpy closes first)
    _Stop.made[0].finish()  # the start follows from the event loop…
    three.start()  # …and nobody takes its place meanwhile
    assert "Not started" in three.status.text()
    _pump(qapp, 30)
    assert one._launch_pending and one.screen_place() == place


def test_a_refused_recording_leaves_no_recording_behind(made, monkeypatch):
    settings_mod.set("max_live_screens", 1)
    one, two = made(2)
    one.start(embed=False)
    two._recording, two._rec_path = True, "x.mp4"
    two._start_integrated_record("x.mp4", None)
    assert not two._recording and two._rec_mode is None and not two._rec_integrated_starting
    assert "Not started" in two.status.text() and two.btn_record.isEnabled()


def test_the_third_screen_gets_lighter_video(made, monkeypatch):
    monkeypatch.setattr(mp, "_IS_WIN", True)  # embedding is Windows-only
    monkeypatch.setattr(mp.MirrorPanel, "_take_back_keyboard", lambda self: None)
    settings_mod.set("max_live_screens", 12)
    panels = made(6)
    for panel in panels[:4]:
        panel.start(embed=True)
    sizes = [(launch.opts.max_size, launch.opts.max_fps) for launch in _Launch.made]
    assert sizes == [(None, None), (None, None), (1280, 30), (1280, 30)]
    args = _Launch.made[2].opts.to_args()
    assert args[:4] == ["--max-size", "1280", "--max-fps", "30"]
    said = [line for panel in panels for line in panel.logged if "lighter video" in line]
    assert len(said) == 1
    panels[4].start(embed=False)
    assert _Launch.made[-1].opts.max_size is None
    settings_mod.set("lighter_screens", False)
    panels[5].start(embed=True)
    assert _Launch.made[-1].opts.max_size is None


def test_the_first_screen_stays_scrcpys_own_when_it_starts_again(made, monkeypatch, qapp):
    monkeypatch.setattr(mp, "_IS_WIN", os.name == "nt")
    one, two, three = made(3)
    for panel in (one, two, three):
        panel.start(embed=True)
    assert screen_limit.started_before(one) == 0 and screen_limit.started_before(three) == 2
    one.start(embed=True)
    _Launch.made[0].done.emit(_Session())  # cancelled, closing
    _Stop.made[-1].finish()
    _pump(qapp, 30)
    assert screen_limit.started_before(one) == 0


# ---- Start all ------------------------------------------------------------------
def test_start_all_starts_what_may_run_and_says_how_many_wait(made, qapp, monkeypatch):
    from adbcentral.gui.display_wall import DisplayWall

    monkeypatch.setattr(DisplayWall, "START_GAP_MS", 10)
    settings_mod.set("max_live_screens", 2)
    wall = DisplayWall(type("H", (), {"serial": "ivi", "config": None})(), {"name": "ivi"},
                       automotive=True, dispatcher=_Dispatcher())
    logged = []
    wall.log.connect(logged.append)
    wall.set_displays([{"id": i, "size": "1280x720"} for i in (0, 1, 2, 3)])
    try:
        wall.start_all()  # (the tab is hidden: the request carries on)
        for _ in range(4):
            panel = wall._waiting.panel if wall._waiting is not None else None
            if panel is not None:
                _embedded(panel)
                panel.screen_ready.emit()
            _pump(qapp, 60)
        panels = [tile.panel for tile in wall._tiles]
        assert [p.is_active() for p in panels] == [True, True, False, False]
        assert wall.summary.text() == "4 displays — 2 running, 2 waiting (at most 2 screens at once)"
        assert sum("2 screens wait to start" in line for line in logged) == 1
        panels[0].stop()
        _pump(qapp, 60)  # a place is free: the next one starts
        assert panels[2].is_active() and not panels[3].is_active()
        _embedded(panels[2])
        panels[2].screen_ready.emit()
        _pump(qapp, 60)
        assert "1 waiting" in wall.summary.text()
        wall.stop_all()
        _pump(qapp, 60)
        assert not any(p.wants_screen() for p in panels) and not wall.waiting_tiles()
        launches = len(_Launch.made)
        _pump(qapp, 60)
        assert len(_Launch.made) == launches
    finally:
        wall.close_panel()
        wall.deleteLater()


# ---- the device goes away --------------------------------------------------------
def test_an_embedded_screen_ends_at_once_when_its_device_goes(made):
    one, two, three = made(3)
    _run(one)
    assert one.device_gone() is True
    assert _Stop.made[-1].at_once and not one.wants_screen()
    assert one.ended_how() == "device-gone" and "device went away" in one.status.text()
    two.start(embed=False)
    two._on_mirror_launched(_Session(), False)
    assert two.device_gone() is False and two._scrcpy.running  # a window of its own
    three.start()
    assert three.device_gone() is True and three._cancel_launch
    assert three.device_gone() in (True, False)  # (asked twice: nothing breaks)


def test_a_recording_is_still_finished_when_its_device_goes(made):
    (one,) = made(1)
    _run(one)
    one._recording, one._rec_mode, one._rec_path = True, "integrated", "x.mp4"
    assert one.device_gone() is True
    assert one._record_finalizing and not _Stop.made[-1].at_once


def test_a_device_tab_tells_its_screens_that_the_device_went(monkeypatch):
    from adbcentral.gui.device_tab import DeviceTab

    told = []
    page = type("Page", (), {"device_gone": lambda self: told.append(self)})
    tab = DeviceTab.__new__(DeviceTab)
    tab.__dict__.update(mirror_tab=page(), display_wall=page())
    tab._screens_device_gone()
    assert len(told) == 2


def test_the_stop_worker_ends_a_gone_devices_scrcpy_without_asking(monkeypatch):
    monkeypatch.setattr(mp, "_post_close", lambda *a, **k: pytest.fail("it was asked"))
    asked = []
    session = type("S", (), {"running": False, "stop": lambda self, timeout: asked.append(timeout)})()
    worker = mp._MirrorStopThread(session, "title", 1)
    worker.at_once = True
    worker.run()
    assert asked == [0]


# ---- upkeep ----------------------------------------------------------------------
def test_a_hidden_screen_is_looked_after_slowly(made, qapp):
    (one,) = made(1)
    made.stack.setCurrentWidget(one)
    _run(one)
    assert one._mon.interval() == one.POLL_MS
    one._view_timer.start()
    made.stack.setCurrentIndex(0)
    assert one._mon.interval() == one.IDLE_POLL_MS
    _pump(qapp, 80)
    assert not one._view_timer.isActive()
    made.stack.setCurrentWidget(one)
    assert one._mon.interval() == one.POLL_MS
    # the page may still ask for the slow pace itself
    one.set_polling_paused(True)
    assert one._mon.interval() == one.IDLE_POLL_MS


@pytest.mark.skipif(os.name != "nt", reason="Win32 windows")
def test_all_windows_are_gone_over_once_a_second_at_most(monkeypatch):
    _c, u = mp._win_api()
    title = f"adbcentral-no-such-window-{time.monotonic_ns()}"
    assert mp._find_window(title) is None
    monkeypatch.setattr(mp, "_WINDOW_PASS_S", 30.0)
    assert title in mp._window_passes
    passes = mp._window_passes[title]
    assert mp._find_window(title) is None and mp._window_passes[title] == passes


def test_settings_take_one_to_twelve(made):
    for stored, used in ((0, 1), (1, 1), (12, 12), (99, 12)):
        settings_mod.set("max_live_screens", stored)
        assert screen_limit.limit() == used
