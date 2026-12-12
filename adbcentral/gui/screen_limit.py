"""How many screens run at once, and which of them get lighter video.

Every screen is a scrcpy process that decodes its own video, and an embedded
one shares ADB Central's input queue, so a window full of them gets slow and
each more one is another that can hang.  Settings › scrcpy › Screens at once
(``max_live_screens``) limits them, in all pages and device tabs together.  A
start beyond it first pauses screens nobody sees (:func:`make_room`): they
start again by themselves when their page shows and there is room.

A panel (:class:`~adbcentral.gui.mirror_panel.MirrorPanel`) is asked what it
does (``wants_screen``, ``can_pause``); nothing is kept here that could differ
from it.  All of this runs on the window's thread, and a start counts from the
moment it is let through, so two quick starts cannot both take the last place.
"""

from __future__ import annotations

import itertools
import weakref

from PySide6.QtCore import QObject, QTimer, Signal

from . import settings as settings_mod
from .fileutil import _alive

MOST = 12  # the setting's upper end
# The third and later embedded screen (Settings › scrcpy › Lighter video…)
LIGHTER_FROM = 3
LIGHTER_MAX_SIZE = 1280
LIGHTER_MAX_FPS = 30

_panels = weakref.WeakSet()
_order = itertools.count(1)


class _Room(QObject):
    """Says that a place may have become free (a screen ended, or the setting
    changed), once the event that did it is over."""

    changed = Signal()
    _asked = Signal()

    def __init__(self):
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.changed)
        self._asked.connect(self._soon)

    def _soon(self) -> None:
        self._timer.start()

    def ask(self) -> None:
        self._asked.emit()  # (a setting may be saved on any thread)


_room = None


def room() -> _Room:
    global _room
    if _room is None or not _alive(_room):
        _room = _Room()
        settings_mod.add_listener(_on_settings)
    return _room


def _on_settings(keys) -> None:
    if "max_live_screens" in keys and _room is not None and _alive(_room):
        _room.ask()


def add(panel) -> None:
    """*panel* may run a screen."""
    _panels.add(panel)


def limit() -> int:
    """Settings › scrcpy › Screens at once."""
    try:
        value = int(settings_mod.get("max_live_screens", settings_mod.DEFAULTS["max_live_screens"]))
    except (TypeError, ValueError):
        value = settings_mod.DEFAULTS["max_live_screens"]
    return max(1, min(MOST, value))


def running(exclude=None) -> list:
    """The panels whose screen runs or is on its way, except *exclude*."""
    found = []
    for panel in list(_panels):
        if panel is exclude or not _alive(panel):
            continue
        try:
            if panel.wants_screen():
                found.append(panel)
        except RuntimeError:  # being destroyed
            pass
    return found


def _plan(panel, spare=()):
    """The screens to pause so that *panel*'s may start: [] when there is a
    place, None when there is none to be had.  *spare*: never paused."""
    others = running(exclude=panel)
    need = len(others) + 1 - limit()
    if need <= 0:
        return []
    unseen = [p for p in others if p not in spare and p.can_pause()]
    if len(unseen) < need:
        return None
    unseen.sort(key=lambda p: p.last_seen())
    return unseen[:need]


def has_room(panel, spare=()) -> bool:
    """Whether :func:`make_room` would let *panel*'s screen start."""
    return _plan(panel, spare) is not None


def make_room(panel, spare=()) -> bool:
    """Let *panel*'s screen start, pausing as many screens out of sight as
    that takes, the least recently seen first.  False, and nothing is paused,
    when too few can be."""
    plan = _plan(panel, spare)
    if plan is None:
        return False
    for other in plan:
        other.pause_screen()
    return True


def next_place() -> int:
    """Places are numbered in the order the screens started."""
    return next(_order)


def started_before(panel) -> int:
    """How many running screens started before *panel*'s."""
    mine = panel.screen_place()
    return sum(1 for other in running(exclude=panel)
               if (other.screen_place() or 0) < (mine or float("inf")))


_said_lighter = False


def say_lighter_once() -> bool:
    """True the first time: the log says once that later screens get lighter
    video."""
    global _said_lighter
    said, _said_lighter = _said_lighter, True
    return not said


def forget_all() -> None:
    """For the tests: no panel of an earlier one counts."""
    global _said_lighter
    _said_lighter = False
    _panels.clear()
