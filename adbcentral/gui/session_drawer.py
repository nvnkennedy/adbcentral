"""The session tree as a drawer beside the pages.

One rule: the tree stands beside the page, or not, as the user left it.  The
handle between the two, as tall as both, shows or hides it with one click, and
nothing else does: not a device that opens, not a screen that starts.  (Typing
in Quick connect shows it while there is something to look for.)

Where the window is too narrow for both, the tree is out of the way and the
handle (or Ctrl+B) lays it over the page instead, until the same again.  That
is not the user's choice of how the window looks, so it is not remembered, and
the choice comes back with the room.  The tree therefore never counts in the window's minimum.

Without its handle there is no tree either: a host program that leaves the
part "sidebar" out, the work area (F11) and a maximized screen hide the handle.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from . import embedding, theme


# Sent to the drawer when the tree covers another part of it than before, for
# what follows the widgets around it (scrcpy's window).
COVER_CHANGED = QEvent.Type(QEvent.registerEventType())


class DrawerHandle(QPushButton):
    """The bar between the tree and the page, with a chevron: to the left
    while the tree shows, to the right while it is hidden."""

    WIDTH = 22
    CHEVRON = QSize(7, 14)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sessionsHandle")
        self.setFixedWidth(self.WIDTH)
        self.setCheckable(True)  # (a screen reader says whether the tree shows)
        self.setCursor(Qt.PointingHandCursor)
        # Tab reaches it; a click leaves the keyboard in the terminal it was in
        self.setFocusPolicy(Qt.TabFocus)
        self.setAutoDefault(True)  # (Enter presses it, as Space does)
        self.setAttribute(Qt.WA_Hover)
        self.set_open(False)

    def nextCheckState(self):  # noqa: N802 (Qt's name)
        pass  # the drawer says whether the tree shows

    def set_open(self, shown: bool) -> None:
        self.setChecked(shown)
        name = "Hide sessions" if shown else "Show sessions"
        # Both keys work; a host program may keep Ctrl+B for itself.
        key = "Ctrl+Shift+B" if embedding.is_embedded() else "Ctrl+B"
        self.setToolTip(f"{name} ({key})")
        self.setAccessibleName(name)
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)  # (the fill and the lines: theme.py)
        colours = theme.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(colours["sel_text" if self.underMouse() else "text"]), 2.2,
                            Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        half = -self.CHEVRON.width() / 2 if self.isChecked() else self.CHEVRON.width() / 2
        x, y, high = self.width() / 2, self.height() / 2, self.CHEVRON.height() / 2
        painter.drawPolyline(QPolygonF([QPointF(x - half, y - high), QPointF(x + half, y),
                                        QPointF(x - half, y + high)]))
        painter.end()


class _Row(QHBoxLayout):
    """The page, with room at its left for what stands there.  The tree's
    part of that room is given only where there is enough, so the minimum
    leaves it out."""

    spare = 0

    def minimumSize(self):  # noqa: N802 (Qt's name)
        least = super().minimumSize()
        return QSize(least.width() - self.spare, least.height())


class SessionDrawer(QWidget):
    """The window's middle: the session tree, its handle and the page."""

    shown_changed = Signal(bool)  # the tree shows, or does not
    chosen = Signal(bool)         # the user's choice, to be remembered
    # The keyboard goes from the tree to the page: Esc, or the tree is hidden
    left = Signal()

    # Beside the tree a page keeps at least this: whole in less, but with its
    # toolbars on several rows.  (And no page that opens sends the tree away.)
    PAGE_LEAST = 640

    def __init__(self, tree: QWidget, page: QWidget, wanted: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("centralArea")
        self.tree = tree
        self.wanted = bool(wanted)  # beside the page, where there is room
        self._over = False          # over the page, where there is none
        self._searching = False     # for as long as Quick connect has text
        self._fitted = False        # there was room for both at the last look
        self._page_least = 0
        self._told = None
        tree.setParent(self)
        self.handle = DrawerHandle(self)
        self._row = _Row(self)
        self._row.setSpacing(0)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.addWidget(page, 1)
        self.handle.installEventFilter(self)
        escape = QShortcut(QKeySequence(Qt.Key_Escape), tree)
        escape.setContext(Qt.WidgetWithChildrenShortcut)
        escape.activated.connect(self.left)
        self._ready = True
        self.handle.show()  # (else it counts as hidden until the window shows)
        self.place()

    # ---- what shows ----
    def is_open(self) -> bool:
        return not self.tree.isHidden()

    def is_over(self) -> bool:
        """The tree lies over the page."""
        return self.is_open() and not self._row.spare

    def free_part(self) -> QRect:
        """What neither the tree nor its handle covers.  scrcpy's window is
        cut to it: it lies over everything of ours, the tree too."""
        left = self._handle_width() + (self.tree.width() if self.is_open() else 0)
        return QRect(left, 0, max(0, self.width() - left), self.height())

    def _handle_width(self) -> int:
        return 0 if self.handle.isHidden() else self.handle.WIDTH

    def page_width(self) -> int:
        """The width the page has, or would have with the tree hidden."""
        return self.width() - self._handle_width()

    def need_for_page(self, width: int) -> None:
        """The page shows something that needs *width* to be of use, more than
        its minimum (sessions side by side); 0: no more than that."""
        if width != self._page_least:
            self._page_least = width
            self.place()

    def fits(self) -> bool:
        """There is room for the tree and the whole page beside each other."""
        page = self._row.itemAt(0).minimumSize().width()
        return (self.page_width() - self.tree.maximumWidth()
                >= max(page, self._page_least, self.PAGE_LEAST))

    # ---- what is asked ----
    def ask(self, show=None) -> None:
        """The user shows, hides or (``None``) flips the tree."""
        if self.handle.isHidden():
            return
        show = not self.is_open() if show is None else bool(show)
        self._searching = False
        if self.fits():
            self._over = False
            if show != self.wanted:
                self.wanted = show
                self.chosen.emit(show)
        else:
            self._over = show
        self.place()

    def set_wanted(self, show: bool) -> None:
        """Show or hide the tree without remembering it: a setting that
        changed, or a host program."""
        self.wanted = bool(show)
        self._over = False
        self.place()

    def lay_over(self) -> None:
        """Show the tree over the page, where there is no room beside it."""
        if not self.handle.isHidden() and not self.fits():
            self._over = True
            self.place()

    def uncover(self) -> None:
        """Another page is shown: a tree that lies over it gets out of its way."""
        if self._over:
            self._over = False
            self.place()

    def search(self, on: bool) -> None:
        """Quick connect has text: the tree shows what matches.  What the
        user left shows again once it is empty."""
        if on != self._searching and not (on and self.is_open()):
            self._searching = on
            self.place()

    # ---- laying it out ----
    def place(self) -> None:
        """Put the tree and its handle where they belong, at once (a first
        frame at a new size is never painted with the old places)."""
        handle, fits = not self.handle.isHidden(), self.fits()
        if fits != self._fitted:
            self._over = False  # (with the room, the user's own choice is back)
        self._fitted = fits
        shown = handle and (self._searching or (self.wanted if fits else self._over))
        beside = shown and fits
        tree = self.tree.maximumWidth()
        spare, left = tree if beside else 0, self._handle_width()
        if spare != self._row.spare or self._row.contentsMargins().left() != spare + left:
            self._row.spare = spare
            self._row.setContentsMargins(spare + left, 0, 0, 0)
            self._row.invalidate()
            self._row.activate()
        self.tree.setGeometry(0, 0, tree, self.height())
        self.handle.setGeometry(tree if shown else 0, 0, self.handle.WIDTH, self.height())
        if self.tree.isHidden() == shown:
            had = self.tree.isAncestorOf(self.window().focusWidget() or self)
            if had and not shown:
                self.left.emit()  # (else Qt gives the handle the keyboard, framed)
            self.tree.setVisible(shown)
        if shown and not beside:
            self.tree.raise_()
            self.handle.raise_()
        if shown != self.handle.isChecked():
            self.handle.set_open(shown)
        if shown != self._told:
            self._told = shown
            self.shown_changed.emit(shown)
            QCoreApplication.sendEvent(self, QEvent(COVER_CHANGED))  # (free_part is another)

    def event(self, event):
        done = super().event(event)
        # (a page that needs more, or less, than the one before)
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest) and getattr(self, "_ready", False):
            self.place()
        return done

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if (watched is self.handle and getattr(self, "_ready", False)
                and event.type() in (QEvent.ShowToParent, QEvent.HideToParent)):
            self.place()
        return False
