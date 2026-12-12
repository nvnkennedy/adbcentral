"""The strip down the left edge of a device tab: its pages and its actions.

Two groups, apart in place and in shape.  Pages (Terminal, Logcat, File
Transfer, Remote Control, Apps, Phone, a head unit's IVI Displays, extra
Transfer tabs) are flat rows, the one on screen filled with a bar at its left
edge.  Actions (Screen, Split, Reboot, More) are round, outlined buttons below
a line.  The device tab says which pages there are (:meth:`PageBar.set_pages`)
and which are open; the strip says which one was clicked.

Standard view: each icon with its name beside it and a caption over each
group.  Compact view (View › Layout): icons only, names in tooltips, a narrower
strip; the shapes stay.  With too little room Standard gives up, in this order,
the captions, the names (icons only, as Compact), and some of the icons' height.
When even that does not fit the strip scrolls, with a slim scroll bar, so it
never sets the window's minimum height, and its least width is Compact's.

In a cell of sessions side by side (session_grid.py) a :class:`PageRow` stands
in for the strip: the same pages as icons in one row, the actions behind More.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from . import icons

# Short names for the strip (tooltips keep the page's full name).
SHORT_NAMES = {
    "Remote Control": "Remote",
    "File Transfer": "Transfer",
    "IVI Displays": "Displays",
}

STANDARD_WIDTH = 124
COMPACT_WIDTH = 40
SIDE = 6  # left and right of a button that shows its name

# What the strip shows, the most first (see PageBar._fitting).
FULL, NAMES, ICONS, TIGHT, TINY = range(5)
# (a page's height, an action's height, between two pages, between two actions,
# above and below everything) for each of them
_SIZES = {
    FULL: (34, 32, 2, 6, 5),
    NAMES: (34, 32, 2, 6, 5),
    ICONS: (32, 30, 2, 5, 6),
    TIGHT: (26, 26, 1, 2, 3),
    TINY: (22, 22, 1, 2, 2),
}
_CAPTION = 24  # a caption's height
_RULE = 1  # the line between the groups ...
_AROUND_RULE = {FULL: 6, NAMES: 6, ICONS: 6, TIGHT: 3, TINY: 2}  # ... and the room on both sides of it


def short_name(text: str) -> str:
    return SHORT_NAMES.get(text, text)


class PageButton(QToolButton):
    """One page in the strip."""

    context_menu = Signal(object)  # global QPoint

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.setObjectName("pageButton")
        self.key = key
        self.setCheckable(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.context_menu.emit(self.mapToGlobal(pos)))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def nextCheckState(self):  # noqa: N802 (Qt's name)
        pass  # the device tab says which page is open (set_current)


class PageBar(QFrame):
    """The strip of one device tab (see the module's notes)."""

    page_clicked = Signal(str)
    page_context_menu = Signal(str, object)  # key, global QPoint
    page_middle_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._compact = False
        self._roomy = True  # the tab has room for Standard's width (see give_room)
        self._shows = FULL
        self._buttons = []
        self._actions = []
        self._current = set()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("pageBarScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setFocusPolicy(Qt.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # a slim scroll bar (theme.py) where even the icons do not fit
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # (its scroll bars' size is no minimum width: the strip's own is)
        self._scroll.setMinimumSize(1, 36)
        outer.addWidget(self._scroll)
        holder = QWidget()
        holder.setObjectName("pageBarList")
        self._column = QVBoxLayout(holder)
        self._column.setSpacing(0)
        self._scroll.setWidget(holder)

        self.pages_caption, self._list = self._group("Pages")
        self._rule = QWidget()  # the line with the room around it
        self._rule.setObjectName("pageBarGroup")  # (nothing drawn but the line)
        self._rule_room = QVBoxLayout(self._rule)
        line = QFrame()
        line.setObjectName("pageBarRule")
        line.setFixedHeight(_RULE)
        self._rule_room.addWidget(line)
        self._column.addWidget(self._rule)
        self.actions_caption, self._action_list = self._group("Actions")
        self._column.addStretch(1)

        # a page button that is never shown: what each name needs (see _names_fit)
        self._probe = QToolButton(self)
        self._probe.setObjectName("pageButton")
        self._probe.setCheckable(True)
        self._probe.setChecked(True)  # (the open page's name is bold, the widest)
        self._probe.hide()
        self.set_compact(False)

    def _group(self, title: str):
        """A caption and the column of buttons under it."""
        caption = QLabel(title)
        caption.setObjectName("pageBarCaption")
        caption.setFixedHeight(_CAPTION)
        self._column.addWidget(caption)
        box = QWidget()
        box.setObjectName("pageBarGroup")
        box.setAccessibleName(title)  # a screen reader says which group a button is in
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        self._column.addWidget(box)
        return caption, column

    # ---- what it shows ----
    def add_action(self, button: QToolButton, label: str, name: str = "") -> None:
        """One of the device tab's actions: *label* on the button, *name* (the
        label without its arrow unless given) for a screen reader."""
        button.setObjectName("actionButton")
        button.setProperty("label", label)
        button.setAccessibleName(name or label.replace(" ▾", ""))
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.TabFocus)
        self._actions.append(button)
        button.installEventFilter(self)  # (shown or hidden: the room changes)
        self._style_button(button)
        self._action_list.addWidget(button, 0, Qt.AlignHCenter)
        self._check_room()

    def set_pages(self, pages, current=()) -> None:
        """*pages*: ``(key, icon, name, tone)`` in order; *current*: the keys
        of the page(s) on screen (two or four in split view)."""
        pages = list(pages)
        # A page keeps its button, and with it the keyboard: the focus of a
        # button made anew would fall on the next action, which Space presses.
        have = {button.key: button for button in self._buttons}
        focused = next((b for b in self._buttons if b.hasFocus()), None)
        order = []
        for at, (key, icon, name, _tone) in enumerate(pages):
            button = have.pop(key, None)
            if button is None:
                button = self._new_page(key)
            button.setIcon(icon)
            if button.toolTip() != name:
                button.setProperty("label", short_name(name))
                button.setToolTip(name)
                button.setAccessibleName(name)
                self._style_button(button)
            if self._list.indexOf(button) != at:
                self._list.removeWidget(button)
                self._list.insertWidget(at, button, 0, Qt.AlignHCenter)
            order.append(button)
        changed = order != self._buttons
        self._buttons = order
        if changed:
            # Tab goes down the strip: the pages, then the actions
            chain = order + self._actions
            for before, after in zip(chain, chain[1:]):
                QWidget.setTabOrder(before, after)
        self._check_room()
        self.set_current(current)
        if focused in have.values():  # (its page is gone: the open one has the keyboard)
            heir = next((b for b in order if b.isChecked()), order[0] if order else None)
            if heir is not None:
                heir.setFocus(Qt.OtherFocusReason)
        for button in have.values():
            self._list.removeWidget(button)
            button.hide()
            button.deleteLater()

    def _new_page(self, key: str) -> PageButton:
        button = PageButton(key)
        self._style_button(button)
        button.clicked.connect(lambda _=False: self.page_clicked.emit(key))
        button.context_menu.connect(lambda pos: self.page_context_menu.emit(key, pos))
        button.installEventFilter(self)
        return button

    def set_current(self, keys) -> None:
        if isinstance(keys, str):
            keys = (keys,)
        self._current = set(keys or ())
        for button in self._buttons:
            on = button.key in self._current
            if button.isChecked() != on:
                button.setChecked(on)
        for button in self._buttons:
            if button.isChecked():
                self._scroll.ensureWidgetVisible(button, 0, 4)
                break

    def keys(self):
        return [b.key for b in self._buttons]

    def current(self):
        return set(self._current)

    def button_for(self, key: str):
        return next((b for b in self._buttons if b.key == key), None)

    def actions_shown(self):
        # (one not laid out yet says hidden too: only hide() takes one away)
        return [b for b in self._actions
                if not (b.isHidden() and b.testAttribute(Qt.WA_WState_ExplicitShowHide))]

    # ---- the room it has ----
    def set_compact(self, compact: bool) -> None:
        self._compact = bool(compact)
        self._shows = self._fitting(sized=self.isVisible())
        self._restyle()

    def is_compact(self) -> bool:
        return self._compact

    def give_room(self, width: int) -> None:
        """*width*: what the tab can spare for the strip.  It is as wide as its
        names need or as narrow as its icons, never something between."""
        roomy = width >= STANDARD_WIDTH
        if roomy != self._roomy:
            self._roomy = roomy
            self._check_room()

    def _named(self, sized: bool) -> bool:
        """Whether the names may show: the tab spares their width, the strip
        is high enough for them and none would be cut."""
        return (self._roomy and not self._compact and self._names_fit()
                and (not sized or self.height() >= self._height_of(NAMES)))

    def _apply_width(self, named: bool) -> None:
        most = STANDARD_WIDTH if named else COMPACT_WIDTH
        # The least width stays Compact's: the names never make the window's
        # minimum wider.
        self.setMinimumWidth(COMPACT_WIDTH)
        if self.maximumWidth() != most:
            self.setMaximumWidth(most)
            self.updateGeometry()

    def icons_only(self) -> bool:
        """Compact, or Standard in too little room (too narrow, or too low
        for the names)."""
        return self._shows >= ICONS

    def captions_shown(self) -> bool:
        return self._shows == FULL

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(self.maximumWidth(), self._height_of(self._shows))

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(COMPACT_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._check_room()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        QTimer.singleShot(0, self, self._check_room)  # with the room it has once shown

    def changeEvent(self, event):  # noqa: N802 (Qt's name)
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            # the names' width follows the font: judged again with the final
            # one (a host's DPI, the theme), not the first one's
            QTimer.singleShot(0, self, self._check_room)

    def _check_room(self) -> None:
        """Show what fits (see the module's notes).  Judged again once the strip
        shows and after a font or style change: one judged before its window
        had its size and its final font (a host program's area at the first
        start) stayed icons only until a layout switch."""
        shows = self._fitting()
        if shows != self._shows:
            self._shows = shows
            self._restyle()

    def _fitting(self, *, sized: bool = True) -> int:
        """The most it can show in its size (*sized* False: it has none yet).
        It does not depend on what shows at the moment, so the strip never
        goes back and forth."""
        def room_for(shows):
            return not sized or self.height() >= self._height_of(shows)

        named = self._named(sized)
        self._apply_width(named)  # (wider, it is judged again once it is)
        if named and (not sized or self.width() >= STANDARD_WIDTH):
            return FULL if room_for(FULL) else NAMES
        return next((shows for shows in (ICONS, TIGHT) if room_for(shows)), TINY)

    def _names_fit(self) -> bool:
        """Whether every name fits a Standard button (a larger font, or the
        test platform's wide stand-in font, would cut them)."""
        probe = self._probe
        probe.ensurePolished()  # (the stylesheet's font for the buttons)
        metrics = probe.fontMetrics()
        # beside the text: the bar, the paddings, the icon and the gap (theme.py)
        room = STANDARD_WIDTH - 2 * SIDE - 3 - 4 - 26 - 4
        return all(metrics.horizontalAdvance(button.property("label") or "") <= room
                   for button in self._buttons + self.actions_shown())

    def _height_of(self, shows: int) -> int:
        """The height that shows every page and action in the way *shows*."""
        page, action, page_gap, action_gap, around = _SIZES[shows]
        pages, actions = len(self._buttons), len(self.actions_shown())
        height = 2 * around + pages * page + max(0, pages - 1) * page_gap
        if actions:
            height += (actions * action + (actions - 1) * action_gap
                       + _RULE + 2 * _AROUND_RULE[shows])
        if shows == FULL:
            height += _CAPTION * (2 if actions else 1)
        return height

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if kind in (QEvent.ShowToParent, QEvent.HideToParent) and watched in self._actions:
            QTimer.singleShot(0, self, self._actions_changed)
        elif (isinstance(watched, PageButton) and kind == QEvent.MouseButtonRelease
                and event.button() == Qt.MiddleButton):
            self.page_middle_clicked.emit(watched.key)
            return True
        return super().eventFilter(watched, event)

    def _actions_changed(self) -> None:
        self._shows = self._fitting()
        self._restyle()  # (the line and its caption go with the last action)

    # ---- look ----
    def _restyle(self) -> None:
        _page, _action, page_gap, action_gap, around = _SIZES[self._shows]
        self._column.setContentsMargins(0, around, 0, around)
        self._list.setSpacing(page_gap)
        self._action_list.setSpacing(action_gap)
        actions = bool(self.actions_shown())
        full = self._shows == FULL
        self.pages_caption.setVisible(full)
        self.actions_caption.setVisible(full and actions)
        self._rule.setVisible(actions)
        room, side = _AROUND_RULE[self._shows], 6 if self.icons_only() else 10
        self._rule_room.setContentsMargins(side, room, side, room)
        for button in self._buttons + self._actions:
            self._style_button(button)

    def _style_button(self, button: QToolButton) -> None:
        label = button.property("label") or ""
        if button.text() != label:
            button.setText(label)
        page, action, _gap, _gap2, _around = _SIZES[self._shows]
        is_page = isinstance(button, PageButton)
        height = page if is_page else action
        if self.icons_only():
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            icon = 16 if self._shows == TINY else 18
            button.setIconSize(QSize(icon, icon))
            width = 32 if is_page else height  # flat and square, or round
        else:
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            # (wider than the drawing: the room between an icon and its name)
            button.setIconSize(QSize(26, 18))
            width = STANDARD_WIDTH - 2 * SIDE
        button.setFixedSize(width, height)
        # the stylesheet's corner radius of a round button goes by its height
        shape = f"{height // 2}" if not is_page else ""
        icons = "true" if self.icons_only() else "false"
        if button.property("round") != shape or button.property("icons") != icons:
            button.setProperty("round", shape)
            button.setProperty("icons", icons)
            button.style().unpolish(button)
            button.style().polish(button)


class PageRow(QFrame):
    """A session's pages as one row of icons, the open one filled, and at its
    end Reconnect (while there is something to reconnect) and More with the
    session's actions.  It says what the strip says (the same signals)."""

    page_clicked = Signal(str)
    page_context_menu = Signal(str, object)  # key, global QPoint
    page_middle_clicked = Signal(str)

    HEIGHT, COMPACT_HEIGHT = 36, 32
    WIDEST, NARROWEST = 34, 22  # a page's button: many pages in little room share it

    def __init__(self, reconnect, menu: QMenu, parent=None):
        """*reconnect*: the session's own Reconnect button, which the one here
        follows (shown, enabled) and clicks."""
        super().__init__(parent)
        self.setObjectName("pageRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._buttons = []
        self._reconnect_of = reconnect
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(2)
        pages = QWidget()
        pages.setObjectName("pageBarGroup")  # (nothing drawn but the buttons)
        pages.setAccessibleName("Pages")
        self._list = QHBoxLayout(pages)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(2)
        row.addWidget(pages)
        row.addStretch(1)
        self.btn_reconnect = self._action(reconnect.icon(), "Reconnect")
        self.btn_reconnect.setProperty("role", "ok")
        self.btn_reconnect.clicked.connect(reconnect.click)
        row.addWidget(self.btn_reconnect)
        row.addSpacing(2)
        self.btn_more = self._action(icons.icon("more", "text"), "More")
        self.btn_more.setToolTip("More: the screen, split pages, reboot, device tools; back to a "
                                 "tab, close")
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        self.btn_more.setMenu(menu)
        row.addWidget(self.btn_more)
        self.set_compact(False)
        reconnect.installEventFilter(self)
        self._follow_reconnect()

    def _action(self, glyph, name) -> QToolButton:
        button = QToolButton()
        button.setObjectName("actionButton")
        button.setIcon(glyph)
        button.setIconSize(QSize(16, 16))
        button.setText(name)
        button.setAccessibleName(name)
        button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.TabFocus)
        button.setFixedSize(26, 26)
        button.setProperty("icons", "true")
        button.setProperty("round", "13")  # (the stylesheet's radius)
        return button

    def set_compact(self, compact: bool) -> None:
        self.setFixedHeight(self.COMPACT_HEIGHT if compact else self.HEIGHT)
        self._fit()

    def set_pages(self, pages, current=()) -> None:
        """As :meth:`PageBar.set_pages`."""
        have = {button.key: button for button in self._buttons}
        self._buttons = []
        for at, (key, glyph, name, _tone) in enumerate(pages):
            button = have.pop(key, None)
            if button is None:
                button = PageButton(key)
                button.setObjectName("pageRowButton")
                button.setToolButtonStyle(Qt.ToolButtonIconOnly)
                button.clicked.connect(lambda _=False, k=key: self.page_clicked.emit(k))
                button.context_menu.connect(
                    lambda pos, k=key: self.page_context_menu.emit(k, pos))
                button.installEventFilter(self)
            button.setIcon(glyph)
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setChecked(key in current)
            if self._list.indexOf(button) != at:
                self._list.insertWidget(at, button)
            self._buttons.append(button)
        for button in have.values():
            self._list.removeWidget(button)
            button.hide()
            button.deleteLater()
        chain = [*self._buttons, self.btn_reconnect, self.btn_more]
        for before, after in zip(chain, chain[1:]):
            QWidget.setTabOrder(before, after)
        self._fit()

    def keys(self):
        return [b.key for b in self._buttons]

    def button_for(self, key: str):
        return next((b for b in self._buttons if b.key == key), None)

    def _room(self) -> int:
        """The width beside the pages: the margins, Reconnect and More."""
        return 12 + 26 + 2 + 2 + 26 + 8

    def _fit(self) -> None:
        count = max(1, len(self._buttons))
        width = (self.width() - self._room()) // count - 2
        width = max(self.NARROWEST, min(self.WIDEST, width))
        glyph = 18 if width >= 26 else 16
        for button in self._buttons:
            button.setIconSize(QSize(glyph, glyph))
            button.setFixedSize(width, self.height() - 6)

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(self._room() + len(self._buttons) * (self.NARROWEST + 2), self.height())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._fit()

    def _follow_reconnect(self) -> None:
        own = self._reconnect_of
        self.btn_reconnect.setVisible(not (own.isHidden() and own.testAttribute(
            Qt.WA_WState_ExplicitShowHide)))
        self.btn_reconnect.setEnabled(own.isEnabled())
        self.btn_reconnect.setToolTip(own.toolTip())

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if watched is self._reconnect_of:
            if event.type() in (QEvent.ShowToParent, QEvent.HideToParent, QEvent.EnabledChange,
                                QEvent.ToolTipChange):
                self._follow_reconnect()
        elif (isinstance(watched, PageButton) and event.type() == QEvent.MouseButtonRelease
                and event.button() == Qt.MiddleButton):
            self.page_middle_clicked.emit(watched.key)
            return True
        return super().eventFilter(watched, event)
