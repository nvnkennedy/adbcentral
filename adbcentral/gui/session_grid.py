"""Sessions side by side: up to four whole device tabs in one tab, "Pinned (n)".

On a big monitor the sessions the user chose (a tab's right-click menu, *Show
side by side*) share one tab at the left of the tab row, each in a cell: its
state, name and address, a slim row with its pages, and the page itself.  In a
small window the same sessions are ordinary tabs.

Three parts:

- :func:`side_by_side` decides, from sizes only, whether the grid shows;
- :class:`SessionGrid` is the tab's page: the cells, the dividers, which cell
  has the keyboard, one cell maximized;
- :class:`GridKeeper` belongs to the main window: which sessions are chosen,
  when they move between their tabs and the cells, what is remembered.

A session is moved, never made again.  The device tab is the same widget in a
cell as in the tab row, it stays in the same window (scrcpy's window hangs on
the window, see ``MirrorPanel._ensure_video_host``), and the grid's tab is on
screen before a session leaves its own, so no other tab shows on the way.

This is about whole sessions.  A split (:mod:`split_workspace`) shows single
pages, of one session or of several.
"""

from __future__ import annotations

import contextlib

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QMenu, QSplitter,
                               QSplitterHandle, QTabBar, QToolButton, QVBoxLayout, QWidget)

from . import embedding, icons, theme
from . import settings as settings_mod
from .qtutil import elided, exec_menu, menu_key, smart_minimum

MOST = 4
MODES = ("auto", "compact", "pinned")
# Automatic: ADB Central's area (logical px) the grid shows from, and how much
# smaller it may get before the sessions are tabs again.
AUTO_FROM = QSize(1500, 820)
AUTO_HOLD = QSize(40, 30)
# What a cell needs for any of its pages to show whole: the widest page's
# minimum, and the tallest one's below the cell's head and its row of pages.
CELL_LEAST = QSize(640, 350)
_FIT_HOLD = 12  # (the same for a cell's room)
NO_SIZE = QSize(320, 160)  # less is no size to judge by
GAP = 6  # between the cells, and around them
_REMEMBERED = 24  # sessions, the latest pinned
_LOOK_MS = 150  # a window being dragged to a size is judged once it rests

NOT_THE_FAVOURITE = ("The pin in the Sessions panel is something else: it marks a saved session "
                     "as a favourite.")
PIN_TIP = ("Put this session in the Pinned tab, beside up to three others. It goes on running "
           "as it is. " + NOT_THE_FAVOURITE)
UNPIN_TIP = ("Take this session out of the Pinned tab, back to a tab of its own. "
             + NOT_THE_FAVOURITE)


# --------------------------------------------------------------------------- #
# whether the grid shows
# --------------------------------------------------------------------------- #
def room_for(count: int) -> QSize:
    """The page area that gives each of *count* cells its least size."""
    columns, rows = min(max(count, 1), 2), 1 if count < 3 else 2
    return QSize(columns * CELL_LEAST.width() + (columns + 1) * GAP,
                 rows * CELL_LEAST.height() + (rows + 1) * GAP)


def side_by_side(mode: str, count: int, area: QSize, page: QSize, shown: bool) -> bool:
    """Whether *count* chosen sessions show side by side.  *area*: all of ADB
    Central's room; *page*: the part a tab's page gets; *shown*: whether the
    grid shows now (it holds on a little longer than it takes to appear)."""
    if count < 1 or mode == "compact":
        return False
    need, hold = room_for(count), 0 if shown else _FIT_HOLD
    if page.width() < need.width() + hold or page.height() < need.height() + hold:
        return False  # (also with "Always": nothing is shown cut)
    if mode == "pinned":
        return True
    least = AUTO_FROM - AUTO_HOLD if shown else AUTO_FROM
    return area.width() >= least.width() and area.height() >= least.height()


def frame_cell_of(widget) -> None:
    """A click on *widget* that Qt does not see (on scrcpy's window): its cell
    is the active one, if it is in a cell."""
    grid = _grid_of(widget)
    if grid is not None:
        grid.set_active(grid.session_of(widget))


def _grid_of(widget):
    parent = widget.parentWidget()
    while parent is not None and not getattr(parent, "is_session_grid", False):
        parent = parent.parentWidget()
    return parent


def take_keyboard(widget) -> None:
    """The keyboard to *widget* for something its page did by itself: a shell
    that opened or came back.  In a cell only the active one's page takes it:
    with several sessions in sight, one that reconnects must not pull the
    keyboard out of the one the user types in."""
    grid = _grid_of(widget)
    if grid is None or grid.session_of(widget) is grid.active():
        widget.setFocus(Qt.OtherFocusReason)


# --------------------------------------------------------------------------- #
# a cell
# --------------------------------------------------------------------------- #
class _Head(QWidget):
    """A cell's head: the state dot, the name and where the session is.  The
    address gives way first, then the name ends in "…"."""

    pressed = Signal()
    double_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("gridCellHead")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.name, self.place, self.state = "", "", "warn"
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 4, 0)
        self.row.setSpacing(2)
        self.row.addStretch(1)

    def say(self, **what) -> None:
        for key, value in what.items():
            setattr(self, key, value)
        state = {"ok": "connected", "error": "not connected"}.get(self.state, "connecting")
        words = ", ".join(word for word in (self.name, self.place, state) if word)
        self.setAccessibleName(words)
        self.setToolTip(words + "\nDouble-click: maximize or restore. Right-click: more.")
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        colours = theme.palette()
        name_font, place_font = QFont(self.font()), QFont(self.font())
        name_font.setPointSizeF(10.5)
        name_font.setWeight(QFont.DemiBold)
        place_font.setPointSizeF(9.5)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.hue(icons.STATE_TONES.get(self.state, "warn"))))
        painter.drawEllipse(QRect(9, (self.height() - 9) // 2, 9, 9))
        left = 26
        buttons = [b.x() for b in self.findChildren(QToolButton) if not b.isHidden()]
        room = min(buttons, default=self.width()) - 8 - left
        metrics = QFontMetrics(name_font)
        name = elided(metrics, self.name, Qt.ElideRight, max(0, room))
        wide = metrics.horizontalAdvance(name)
        painter.setFont(name_font)
        painter.setPen(QColor(colours["text"]))
        painter.drawText(QRect(left, 0, wide + 2, self.height()), Qt.AlignVCenter, name)
        room -= wide + 9
        place = elided(QFontMetrics(place_font), self.place, Qt.ElideRight, max(0, room))
        if place and place != "…":
            painter.setFont(place_font)
            painter.setPen(QColor(colours["dim"]))
            painter.drawText(QRect(left + wide + 9, 0, room + 2, self.height()),
                             Qt.AlignVCenter, place)
        painter.end()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        self.pressed.emit()
        event.accept()

    def mouseDoubleClickEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()
        event.accept()


class SessionCell(QFrame):
    """One session in the grid: its head above the device tab itself, which
    shows its pages in a row of its own (``DeviceTab.set_in_grid``)."""

    def __init__(self, session, title: str, place: str, parent=None):
        super().__init__(parent)
        self.setObjectName("gridCell")
        self.session = session
        self.title = title
        self.setAccessibleName(title)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.head = _Head()
        self.head.setContextMenuPolicy(Qt.CustomContextMenu)
        self.head.customContextMenuRequested.connect(self._head_menu)
        column.addWidget(self.head)

        self.act_maximize = self._action("maximize", "blue", "Maximize")
        self.act_back = self._action("pin", "amber", "Back to a tab", UNPIN_TIP)
        self.act_close = self._action("x", "danger", "Close this session")
        self.btn_maximize = self._button(self.act_maximize)
        self.btn_back = self._button(self.act_back)
        menu_key(self.act_close, "Ctrl+W")
        self.show_maximized(False)
        self.head.say(name=title, place=place)
        self.set_active(False)

    def take_in(self) -> None:
        """The session itself, once the cell has its place and its size: its
        pages are laid out once, for that size."""
        if self.layout().indexOf(self.session) >= 0:
            return
        fit = getattr(self.session, "set_in_grid", None)
        if fit is not None:
            fit(True, (self.act_maximize, self.act_back, self.act_close))
        self.layout().addWidget(self.session, 1)
        self.session.show()  # (out of the tab row, Qt keeps it hidden)

    def _action(self, glyph, tone, text, tip="") -> QAction:
        action = QAction(icons.icon(glyph, tone), text, self)
        action.setToolTip(tip or text)
        return action

    def _button(self, action) -> QToolButton:
        button = QToolButton()
        button.setObjectName("gridCellButton")
        button.setIcon(action.icon())
        button.setIconSize(QSize(17, 17))
        button.setAccessibleName(action.text())
        button.setToolTip(action.toolTip())
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.StrongFocus)  # (after a click on Maximize, Esc restores)
        button.clicked.connect(lambda _checked=False: action.trigger())
        self.head.row.addWidget(button, 0, Qt.AlignVCenter)
        return button

    def _head_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        menu.addActions([self.act_maximize, self.act_back])
        menu.addSeparator()
        menu.addAction(self.act_close)
        exec_menu(menu, self.head.mapToGlobal(pos))
        menu.deleteLater()

    # ---- what it shows ----
    def set_title(self, title: str) -> None:
        self.title = title
        self.setAccessibleName(title)
        self.head.say(name=title)

    def set_state(self, state: str) -> None:
        self.head.say(state=state)

    def set_active(self, on: bool) -> None:
        value = "true" if on else "false"
        if self.property("active") == value:
            return
        self.setProperty("active", value)  # (the accent frame: theme.py)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def show_maximized(self, on: bool) -> None:
        text = "Restore" if on else "Maximize"
        self.act_maximize.setText(text)
        self.btn_maximize.setAccessibleName(text)
        self.btn_maximize.setToolTip(
            "Restore: the other sessions come back beside this one (Esc)" if on else
            "Maximize: this session fills the tab; again, or Esc, brings the others back")
        self.btn_maximize.setProperty("on", "true" if on else "false")
        self.btn_maximize.style().unpolish(self.btn_maximize)
        self.btn_maximize.style().polish(self.btn_maximize)

    def set_compact(self, compact: bool) -> None:
        self.head.setFixedHeight(26 if compact else 30)
        side = 22 if compact else 26
        for button in (self.btn_maximize, self.btn_back):
            button.setFixedSize(side, side)


# --------------------------------------------------------------------------- #
# the dividers
# --------------------------------------------------------------------------- #
class _Divider(QSplitterHandle):
    """A divider that a double-click puts back in the middle."""

    def mouseDoubleClickEvent(self, event):  # noqa: N802 (Qt's name)
        self.splitter().set_share(0.5)
        event.accept()


class _Line(QSplitter):
    """Two cells (or two rows of them) and the divider between; it keeps its
    place as a share of the room, whatever the window's size."""

    moved = Signal()

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setObjectName("gridLine")
        self.setHandleWidth(GAP)
        self.setChildrenCollapsible(False)
        self.share = 0.5
        self.splitterMoved.connect(self._on_moved)

    def createHandle(self):  # noqa: N802 (Qt's name)
        return _Divider(self.orientation(), self)

    def live(self) -> list:
        """What it holds, without the cells of closed sessions."""
        found = [self.widget(i) for i in range(self.count())]
        return [widget for widget in found if not getattr(widget, "buried", False)]

    def shown(self) -> list:
        return [self.widget(i) for i in range(self.count()) if not self.widget(i).isHidden()]

    def _on_moved(self, *_args) -> None:
        shown = self.shown()
        sizes = [size for at, size in enumerate(self.sizes()) if self.widget(at) in shown]
        if len(shown) == 2 and sum(sizes) > 0:
            self.share = sizes[0] / sum(sizes)
            self.moved.emit()

    def set_share(self, share: float) -> None:
        self.share = min(0.9, max(0.1, float(share)))
        self.apply()
        self.moved.emit()

    def apply(self) -> None:
        shown = self.shown()
        if len(shown) != 2:
            return
        total = (self.width() if self.orientation() == Qt.Horizontal else self.height()) - GAP
        if total > 1:
            first = round(total * self.share)
            room = {self.indexOf(shown[0]): first, self.indexOf(shown[1]): total - first}
            self.setSizes([room.get(at, 0) for at in range(self.count())])

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self.apply()


# --------------------------------------------------------------------------- #
# the Pinned tab's page
# --------------------------------------------------------------------------- #
class SessionGrid(QWidget):
    """The cells: one fills the tab, two lie side by side, three are two above
    a wide one, four are 2 x 2."""

    is_session_grid = True

    active_changed = Signal(object)  # the session whose cell has the keyboard
    maximized_changed = Signal()
    back_asked = Signal(object)  # a session: back to a tab, please
    close_asked = Signal(object)
    sizes_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sessionGrid")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._cells = []  # in reading order
        self._active = None
        self._maximized = None
        self._compact = False
        self.moving = False  # (sessions on their way: the focus is nobody's choice)
        column = QVBoxLayout(self)
        column.setContentsMargins(GAP, GAP, GAP, GAP)
        self.rows = _Line(Qt.Vertical)
        self.top, self.bottom = _Line(Qt.Horizontal), _Line(Qt.Horizontal)
        for line in (self.top, self.bottom):
            self.rows.addWidget(line)
            line.hide()
        for line in self.lines():
            line.moved.connect(self.sizes_changed)
        column.addWidget(self.rows)
        QApplication.instance().focusChanged.connect(self._on_focus)
        self._native = None  # the window's QWindow, watched for clicks

    def lines(self) -> tuple:
        return (self.rows, self.top, self.bottom)

    # ---- what it holds ----
    def sessions(self) -> list:
        return [cell.session for cell in self._cells]

    def cell(self, session):
        return next((cell for cell in self._cells if cell.session is session), None)

    def session_of(self, widget):
        """The session whose cell *widget* is in, or None."""
        return next((cell.session for cell in self._cells
                     if widget is not None and (cell is widget or cell.isAncestorOf(widget))), None)

    def add(self, session, title: str, place: str) -> SessionCell:
        cell = SessionCell(session, title, place, self)
        cell.set_compact(self._compact)
        cell.head.pressed.connect(lambda: self.give_keyboard(session))
        cell.head.double_clicked.connect(cell.act_maximize.trigger)
        cell.act_maximize.triggered.connect(lambda _on=False: self.maximize(
            None if self._maximized is session else session))
        cell.act_back.triggered.connect(lambda _on=False: self.back_asked.emit(session))
        cell.act_close.triggered.connect(lambda _on=False: self.close_asked.emit(session))
        screen = getattr(session, "screen_maximized", None)
        if screen is not None:
            screen.connect(self._on_screen_maximized)
        self._cells.append(cell)
        return cell

    def release(self, session, place) -> None:
        """*session* leaves: *place(session)* puts it where it goes, out of
        its cell, and the cell is deleted."""
        cell = self._take_out(session)
        if cell is None:
            return
        fit = getattr(session, "set_in_grid", None)
        if fit is not None:
            fit(False)
        place(session)
        cell.hide()
        cell.setParent(None)
        cell.deleteLater()

    def bury(self, session) -> None:
        """*session* closes: its cell is hidden with the session in it, and
        goes once that is deleted (its screen may take a while to end).
        Giving the session another parent first took longer than closing it."""
        cell = self._take_out(session)
        if cell is not None:
            cell.buried = True
            cell.hide()
            session.destroyed.connect(cell.deleteLater)

    def _take_out(self, session):
        cell = self.cell(session)
        if cell is None:
            return None
        if self._maximized is session:
            self.maximize(None)
        screen = getattr(session, "screen_maximized", None)
        if screen is not None:
            screen.disconnect(self._on_screen_maximized)
        self._cells.remove(cell)
        if self._active is session:
            self._active = None
        return cell

    def arrange(self, order) -> None:
        """Each session of *order* in its place, the added ones into their
        cells; a cell that has its place already stays untouched."""
        self._cells.sort(key=lambda cell: order.index(cell.session))
        for line, cells in ((self.top, self._cells[:2]), (self.bottom, self._cells[2:])):
            for at, cell in enumerate(cells):
                have = line.live()
                if have[at:at + 1] != [cell]:  # (one more change of parent: only where needed)
                    line.insertWidget(line.indexOf(have[at]) if at < len(have) else line.count(),
                                      cell)
        self._show_cells()
        self.layout().activate()
        for line in self.lines():
            line.apply()  # (each cell its size, before anything is in it)
        for cell in self._cells:
            cell.take_in()
        if self._active is None and self._cells:
            self.set_active(self._cells[0].session)

    def _show_cells(self) -> None:
        for cell in self._cells:
            cell.setVisible(self._maximized in (None, cell.session))
        for line in (self.top, self.bottom):
            line.setVisible(bool(line.shown()))
        for line in self.lines():
            line.apply()

    # ---- the cell that has the keyboard ----
    def active(self):
        return self._active

    def set_active(self, session) -> None:
        if session is self._active or self.cell(session) is None:
            return
        self._active = session
        for cell in self._cells:
            cell.set_active(cell.session is session)
        self.active_changed.emit(session)

    def _on_focus(self, _old, new) -> None:
        if not self.moving and new is not None:
            self.set_active(self.session_of(new))

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        native = self.window().windowHandle()
        if native is not None and native is not self._native:
            native.installEventFilter(self)
            self._native = native

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        # A click anywhere in a cell makes it the active one, also on what does
        # not take the keyboard (a toolbar's button).  Seen on the window's way
        # in, before the widget under it acts.
        if event.type() == QEvent.MouseButtonPress and watched is self._native and self.isVisible():
            session = self.session_of(self.window().childAt(event.position().toPoint()))
            if session is not None:
                self.set_active(session)
                # once what was clicked has had its chance to take the keyboard
                QTimer.singleShot(0, self, self._keyboard_to_active)
        return False

    def _keyboard_to_active(self) -> None:
        if self._active is not None and self.isVisible() and not self.moving:
            self.give_keyboard(self._active)

    def give_keyboard(self, session, had=False) -> None:
        """*session*'s cell, and the keyboard to its page, unless it is in
        that cell already.  *had*: the widget that had it, where Qt may have
        moved it since.  (The window's focus widget, not the program's: that
        is none while another program is the active one.)"""
        cell = self.cell(session)
        if cell is None:
            return
        self.set_active(session)
        has = self.window().focusWidget() if had is False else had
        focus = getattr(session, "focus_page", None)
        if focus is not None and (has is None or not cell.isAncestorOf(has)):
            focus()

    def reveal(self, session) -> None:
        """*session*'s cell in sight, the active one, with the keyboard."""
        if self._maximized not in (None, session):
            self.maximize(None)
        self.set_active(session)
        if not self.moving:
            self.give_keyboard(session)

    # ---- one cell fills the tab ----
    def maximized(self):
        return self._maximized

    def in_sight(self, session) -> bool:
        return self.cell(session) is not None and self._maximized in (None, session)

    def maximize(self, session) -> None:
        """*session*'s cell fills the tab; None: all of them again."""
        if session is self._maximized or (session is not None and self.cell(session) is None):
            return
        was, self._maximized = self._maximized, session
        had = self.window().focusWidget()
        leave = getattr(was, "leave_screen_maximized", None)
        if leave is not None:
            leave()  # (its screen had the whole window: that ends with it)
        for cell in self._cells:
            cell.show_maximized(cell.session is session)
        if session is not None:
            self.set_active(session)
        self._show_cells()
        self.maximized_changed.emit()
        if not self.moving:
            # (a cell that goes hands the focus to any widget that is left)
            self.give_keyboard(self._active, had)

    def _on_screen_maximized(self, on: bool) -> None:
        """Maximize above a session's screen: the screen gets the window, so
        its cell gets the tab."""
        session = self.sender()
        if on:
            self.maximize(session)
        elif self._maximized is session:
            self.maximize(None)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        # Esc only where nothing in the cell wanted it: a terminal and a
        # device's screen keep theirs (a shortcut would take it from them).
        if event.key() == Qt.Key_Escape and self._maximized is not None:
            self.maximize(None)
            event.accept()
            return
        super().keyPressEvent(event)

    # ---- sizes ----
    def set_compact(self, compact: bool) -> None:
        self._compact = compact
        for cell in self._cells:
            cell.set_compact(compact)

    def even_out(self) -> None:
        for line in self.lines():
            line.set_share(0.5)

    def shares(self) -> list:
        return [round(line.share, 4) for line in self.lines()]

    def set_shares(self, shares) -> None:
        for line, share in zip(self.lines(), shares):
            line.share = share
            line.apply()

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        """What the sessions need as tabs, not as cells: too small for the
        cells, they are tabs, so a window (or a host program, which is told
        its minimum) is never asked for the grid's room."""
        least = QSize(0, 0)
        for session in self.sessions():
            as_tab = getattr(session, "minimum_as_tab", None)
            least = least.expandedTo(as_tab() if as_tab is not None else smart_minimum(session))
        return least


# --------------------------------------------------------------------------- #
# which sessions, and where they are
# --------------------------------------------------------------------------- #
class GridKeeper(QObject):
    """The main window's sessions chosen for the grid (see the module's notes)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.grid = None  # the SessionGrid while it shows
        self.sessions = []  # the open ones that are chosen, in the grid's order
        self.host_area = None  # the area a host program gives (logical px)
        self._preview = None  # a host's unsaved choice of sessions_layout
        self._busy = False
        self._again = False  # the room changed while sessions were moving
        self._later = None  # the session to show once they may move
        self._closing_several = False
        self._gone = False  # (and a cell was taken out meanwhile)
        self._maximized = None  # the session whose cell filled the tab, for the next grid
        self._kept_out = []  # taken out before they could say which device they are
        self.dragging = False  # a tab is being dragged
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_LOOK_MS)
        self._timer.timeout.connect(lambda: self.settle())

    # ---- the setting ----
    def mode(self) -> str:
        mode = self._preview or settings_mod.get("sessions_layout", "auto")
        return mode if mode in MODES else "auto"

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown sessions layout: {mode!r}")
        self._preview = None
        self._save({"sessions_layout": mode})
        self.settle(asked=True)

    def show_mode(self, mode: str) -> None:
        """The setting changed elsewhere (the Settings dialog, a host
        program), or a host previews it unsaved."""
        self._preview = mode if settings_mod.get("sessions_layout", "auto") != mode else None
        self.settle(asked=True)

    def _save(self, changes: dict) -> None:
        try:
            settings_mod.update(changes)
        except (OSError, ValueError) as exc:
            self.window._log(f"[WARNING] could not save the sessions side by side: {exc}")

    # ---- the room ----
    def area(self) -> QSize:
        """ADB Central's room: a host program's area as it is; else the
        window without its menu, tab and status rows, counted as if they
        showed, so F11 or a maximized screen never moves a session."""
        window = self.window
        if embedding.is_embedded():
            return self.host_area or window.size()
        rows = (window.menuBar(), window.tabs.tabBar(), window.statusBar())
        return QSize(window.width(),
                     window.height() - sum(row.sizeHint().height() for row in rows))

    def page_room(self) -> QSize:
        """A tab's page, with the session tree out of the way: where both do
        not fit, the sessions side by side come before the tree."""
        window = self.window
        return QSize(window._drawer.page_width(),
                     window.tabs.height() - window.tabs.tabBar().sizeHint().height())

    def _holds_still(self) -> bool:
        """The work area (F11) or a maximized screen is on: they hide the
        menus, the log and the tree for a while, and the room they win is no
        reason to move a session (it would end the maximized screen)."""
        if getattr(self.window, "_work_area_saved", None) is not None:
            return True
        for page in self.window.all_pages():
            panel = getattr(page, "mirror_tab", None)
            if panel is not None and panel.isVisible() and panel.is_maximized():
                return True
        return False

    def _wanted(self, asked: bool) -> bool:
        mode, shown = self.mode(), self.grid is not None
        if not self.sessions or mode == "compact":
            return False
        if not self.window.isVisible() or (not asked and self._holds_still()):
            return shown
        area, page = self.area(), self.page_room()
        for size in (area, page):
            if size.width() < NO_SIZE.width() or size.height() < NO_SIZE.height():
                return shown  # (a host's area folded away for a moment)
        return side_by_side(mode, len(self.sessions), area, page, shown)

    def look_again(self) -> None:
        """The window's room may have changed."""
        if self._busy:
            self._again = True  # (judged once the move is over)
        elif self.sessions:
            self._timer.start()

    def _must_wait(self) -> bool:
        """A menu, a dialog or a dragged tab stands on the tabs as they are."""
        if self.dragging and QApplication.mouseButtons() == Qt.NoButton:
            self.dragging = False
        return bool(self.dragging or QApplication.activePopupWidget()
                    or QApplication.activeModalWidget())

    # ---- what the user asks ----
    def is_pinned(self, session) -> bool:
        return session in self.sessions

    def holds(self, session) -> bool:
        """Whether *session* is in a cell now."""
        return self.grid is not None and self.grid.cell(session) is not None

    def pin(self, session) -> bool:
        if session in self.sessions:
            return True
        if len(self.sessions) >= MOST:
            self.window._log(f"[INFO] {MOST} sessions are side by side already, the most there "
                             "is room for. Take one back to a tab first.")
            return False
        self.sessions.append(session)
        self._remember(session)
        self.settle(session, asked=True)
        if self.grid is None:
            self.window._log(f"[INFO] {self.window.page_title(session)}: {self._why_tabs()}")
        return True

    def _why_tabs(self) -> str:
        if self.mode() == "compact":
            return ("it stays a tab while View › Layout › Sessions side by side is "
                    "\"Never (tabs)\".")
        if self.mode() == "pinned" or len(self.sessions) > 2:
            need = room_for(len(self.sessions))
            return (f"{len(self.sessions)} sessions side by side need {need.width()} x "
                    f"{need.height()} for their pages. Until there is room they are tabs.")
        return (f"it shows side by side once ADB Central has {AUTO_FROM.width()} x "
                f"{AUTO_FROM.height()} to show it in. Until then it is a tab.")

    def unpin(self, session) -> None:
        if session not in self.sessions:
            return
        self.sessions.remove(session)
        self._forget([session])
        self.settle(asked=True)

    def unpin_all(self) -> None:
        sessions, self.sessions = self.sessions, []
        self._forget(sessions)
        self.settle(asked=True)

    def _remember(self, session) -> None:
        key = self._key(session)
        if key:
            known = [k for k in self._remembered() if k != key] + [key]
            self._save({"grid_sessions": known[-_REMEMBERED:]})
        if session in self._kept_out:
            self._kept_out.remove(session)

    def _forget(self, sessions) -> None:
        self._kept_out.extend(s for s in sessions if not self._key(s))
        keys = {self._key(session) for session in sessions}
        known = self._remembered()
        kept = [key for key in known if key not in keys]
        if kept != known:
            self._save({"grid_sessions": kept})

    # ---- remembered ----
    @staticmethod
    def _remembered() -> list:
        known = settings_mod.get("grid_sessions", [])
        return [key for key in known if isinstance(key, str)] if isinstance(known, list) else []

    def _key(self, session) -> str:
        """What *session* is known by when it is opened again: its device, and
        which of the device's sessions it is ("" when it cannot say)."""
        identity = self.window._tab_identity(session)
        if not identity or not any(identity[1:]):
            return ""
        which = ("terminal" if getattr(session, "_terminal_only", False)
                 else getattr(session, "_session_number", ""))
        return "|".join(str(part) for part in (*identity, which))

    def connected(self, session) -> None:
        """*session* knows its device ("the only device" had no serial till
        then): remembered, or put back, by that."""
        if session in self.sessions:
            if self._key(session) not in self._remembered():
                self._remember(session)
        elif session not in self._kept_out:
            self.opened(session)

    def opened(self, session) -> None:
        """A session opened: one that was in the grid goes back there."""
        if session in self.sessions or len(self.sessions) >= MOST:
            return
        key, known = self._key(session), self._remembered()
        if not key or key not in known or key in map(self._key, self.sessions):
            return

        def place(other):
            own = self._key(other)
            return known.index(own) if own in known else len(known)

        self.sessions = sorted([*self.sessions, session], key=place)
        self.settle(session if self.window.current_page() is session else None)

    def closed(self, session) -> bool:
        """*session* closes.  True when it was in a cell, which is out of sight
        then and goes with it."""
        for kept in (self.sessions, self._kept_out):
            if session in kept:
                kept.remove(session)
        if not self.holds(session):
            return False

        self.grid.moving = True
        self.grid.bury(session)
        self.grid.moving = False
        if self._closing_several:
            self._gone = True
        else:
            self.settle(gone=True, asked=True)
        return True

    @contextlib.contextmanager
    def closing_several(self):
        """The cells left over move up once, not after each session."""
        self._closing_several = True
        try:
            yield
        finally:
            self._closing_several = False
            gone, self._gone = self._gone, False
            if gone:
                self.settle(gone=True, asked=True)

    # ---- moving them ----
    def settle(self, show=None, *, gone: bool = False, asked: bool = False) -> None:
        """Put every chosen session where it belongs.  *show*: the session to
        have on screen then (else what was); *gone*: a cell was taken out, the
        others move up; *asked*: the user's own doing (else it waits for an
        open menu, and the work area and a maximized screen hold it)."""
        window = self.window
        if self._busy or getattr(window, "_closing", False):
            return
        if not asked and self._must_wait():
            self._later = show if show is not None else self._later
            self._timer.start()
            return
        self._timer.stop()
        if show is None and self._later in self.sessions:
            show = self._later
        self._later = None
        wanted, grid = self._wanted(asked), self.grid
        if not wanted and grid is None:
            return
        if (wanted and grid is not None and grid.sessions() == self.sessions
                and show is None and not gone):
            return  # (a size that changes nothing)
        tabs = window.tabs
        show = show if show is not None else window.current_page()
        # (the window's: while another program is the active one, that alone
        # knows which widget gets the keyboard)
        focus, native = window.focusWidget(), self._native_screen()
        self._busy = True
        tabs.setUpdatesEnabled(False)
        tabs.blockSignals(True)
        try:
            if wanted:
                self._into_cells(show)
            else:
                self._back_to_tabs(show)
            window._drawer.need_for_page(
                room_for(len(self.sessions)).width() if self.grid is not None else 0)
        finally:
            tabs.blockSignals(False)
            tabs.setUpdatesEnabled(True)
            self._busy = False
        tabs.pages_changed.emit()
        tabs.currentChanged.emit(tabs.currentIndex())
        window._update_center()
        self._give_focus_back(focus, native)
        if self._again:
            self._again = False
            self.look_again()  # (by the timer, and only a move asks again)

    def _into_cells(self, show) -> None:
        window, tabs, grid = self.window, self.window.tabs, self.grid
        if grid is None:
            grid = self.grid = SessionGrid()
            grid.set_compact(window.layout_mode() == "compact")
            grid.set_shares(self._shares())
            grid.back_asked.connect(self.unpin)
            grid.close_asked.connect(window.close_page)
            grid.active_changed.connect(lambda _session: window._update_status())
            grid.maximized_changed.connect(window._sync_workspaces)
            grid.sizes_changed.connect(self._keep_shares)
            tabs.insertTab(0, grid, icons.icon("pin", "blue"), "Pinned")
            tabs.set_tab_tone(grid, "green")
            for side in (QTabBar.LeftSide, QTabBar.RightSide):
                tabs.tabBar().setTabButton(0, side, None)  # (a cell closes, not all at once)
        grid.moving = True
        if show in self.sessions:
            tabs.setCurrentWidget(grid)  # (first: no other tab shows on the way)
        for session in grid.sessions():
            if session not in self.sessions:
                self._to_tab(session, tabs.indexOf(grid) + 1)
        for session in self.sessions:
            if grid.cell(session) is None:
                title = window.page_title(session)
                tabs.removeTab(tabs.indexOf(session))
                grid.add(session, title, window.session_place(session))
                window._refresh_tab_icon(session)
        grid.arrange(self.sessions)
        if self._maximized in self.sessions:
            grid.maximize(self._maximized)  # (as it was when there was room last)
        self._maximized = None
        if show in self.sessions:
            grid.reveal(show)
        grid.moving = False
        self._name_tab()

    def _back_to_tabs(self, show) -> None:
        tabs, grid = self.window.tabs, self.grid
        grid.moving = True
        was_open = tabs.currentWidget() is grid
        at = tabs.indexOf(grid) + 1
        sessions, active = grid.sessions(), grid.active()
        self._maximized = grid.maximized()
        for offset, session in enumerate(sessions):
            self._to_tab(session, at + offset)
        if was_open:
            back = next((s for s in (show, active, *sessions)
                         if s is not None and s is not grid and tabs.indexOf(s) >= 0), None)
            if back is not None:
                tabs.setCurrentWidget(back)
        self.grid = None
        tabs.set_tab_tone(grid, None)
        tabs.removeTab(tabs.indexOf(grid))
        # (a closed session may still be in it, waiting for its screen to end)
        from .mirror_panel import delete_when_released

        delete_when_released(grid)

    def _to_tab(self, session, index: int) -> None:
        title = self.grid.cell(session).title
        self.grid.release(session, lambda s: self.window.tabs.insertTab(index, s, title))
        self.window._refresh_tab_icon(session)

    def _native_screen(self):
        """The screen panel whose scrcpy window has the keyboard, if it is in
        a session that may move."""
        for session in self.sessions:
            panel = getattr(session, "mirror_tab", None)
            if panel is not None and getattr(panel, "_native_keyboard", False):
                return panel
        return None

    def _give_focus_back(self, focus, native) -> None:
        """The keyboard stays where it was (hidden for the move, the widget
        had lost it); where that has gone, it goes to the page on screen."""
        window, grid = self.window, self.grid
        page = window.current_page()
        try:
            there = (focus is not None and focus.isVisible() and focus.window() is window)
        except RuntimeError:  # (it went with a closed session)
            there = False
        in_cell = grid is not None and grid.cell(page) is not None
        if there and in_cell and grid.session_of(focus) not in (None, page):
            there = False  # (another session came forward)
        if not there:
            if in_cell:
                grid.give_keyboard(page, None)
            elif focus is not None and hasattr(page, "focus_page"):
                page.focus_page()
        elif native is not None and focus is native.container:
            if window.isActiveWindow():
                native._focus_embedded()
            else:  # (the panel hands it to scrcpy when the window is active again)
                focus.setFocus(Qt.OtherFocusReason)
                native._native_keyboard = True
        elif window.focusWidget() is not focus:
            focus.setFocus(Qt.OtherFocusReason)

    # ---- the tab, and the dividers ----
    def _name_tab(self) -> None:
        tabs = self.window.tabs
        index = tabs.indexOf(self.grid)
        sessions = self.grid.sessions()
        tabs.setTabText(index, f"Pinned ({len(sessions)})")
        names = ", ".join(self.window.page_title(session) for session in sessions)
        tabs.setTabToolTip(index, f"Sessions side by side: {names}. Ctrl+1 to Ctrl+{MOST} go to a "
                                  "session. " + NOT_THE_FAVOURITE)

    def renamed(self) -> None:
        if self.grid is not None and not self._busy:
            self._name_tab()

    def keep_left(self) -> None:
        """The Pinned tab stays the first (the others can be dragged)."""
        if self.grid is None or self._busy:
            return
        if QApplication.mouseButtons() != Qt.NoButton:
            QTimer.singleShot(50, self, self.keep_left)  # (once the tab is dropped)
            return
        at = self.window.tabs.indexOf(self.grid)
        if at > 0:
            self.window.tabs.tabBar().moveTab(at, 0)

    def focus_cell(self, number: int) -> None:
        """Ctrl+1 to Ctrl+4."""
        grid = self.grid
        if grid is None or self.window.tabs.currentWidget() is not grid:
            return
        sessions = grid.sessions()
        if number <= len(sessions):
            grid.reveal(sessions[number - 1])

    @staticmethod
    def _shares() -> list:
        try:
            found = [min(0.9, max(0.1, float(share)))
                     for share in settings_mod.get("grid_shares", [])]
        except (TypeError, ValueError):
            found = []
        return found if len(found) == 3 else [0.5, 0.5, 0.5]

    def _keep_shares(self) -> None:
        # (as text: a list in the settings holds text)
        settings_mod.set_later("grid_shares", [str(share) for share in self.grid.shares()])
