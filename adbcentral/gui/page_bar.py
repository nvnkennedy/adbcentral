"""The open device's pages, down the left edge of its tab.

Each device tab lists its pages (Terminal, Logcat, File Transfer, Remote Control,
Apps, Phone, a head unit's IVI Displays, extra Transfer tabs) in this bar
instead of a row of tabs across the top: the device's icon and name at its
head, one button per page, and the tab's own buttons (Split, More) at its
foot.  The device tab says which pages there are (:meth:`PageBar.set_pages`)
and which are open; the bar says which one was clicked.

Standard view: an icon with the page's short name under it.  Compact view
(View › Layout): icons only, names in tooltips, a narrower bar.  Standard
shows the icons alone too where the bar has too little room for the names:
narrower than Standard's width, or lower than its pages with their names
(1.1.0: a host's small area cut the last pages off, with no way to them).
When even the icons do not fit, the page list scrolls, with a slim scroll
bar, so it never sets the window's minimum height.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

# Short names for the bar (tooltips keep the page's full name).
SHORT_NAMES = {
    "Remote Control": "Remote",
    "File Transfer": "Transfer",
    "IVI Displays": "Displays",
}

STANDARD_WIDTH = 68
COMPACT_WIDTH = 40
# A page's (and a foot button's) height with its name under its icon, and
# with its icon alone (see PageBar._style_button).
STANDARD_BUTTON = 46
ICON_BUTTON = 32


def short_name(text: str) -> str:
    return SHORT_NAMES.get(text, text)


class PageButton(QToolButton):
    """One page in the bar."""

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
    """The page bar of one device tab (see the module's notes)."""

    page_clicked = Signal(str)
    page_context_menu = Signal(str, object)  # key, global QPoint
    page_middle_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._compact = False
        self._narrow = False  # Standard, but too narrow: icons only
        self._short = False  # Standard, but too low for the names: icons only
        # Standard, too low for the device's name at the head as well as the
        # pages' names: the head shows the device's icon alone (its name is on
        # the tab above), so the pages keep their names
        self._lean = False
        self._icon_png = ""  # the device's icon, as the head's HTML holds it
        self._buttons = []
        self._foot_buttons = []
        self._pages = []
        self._current = set()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 6)
        column.setSpacing(2)

        self.head = QLabel()
        self.head.setObjectName("pageBarHead")
        self.head.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.head.setWordWrap(True)
        self.head.setTextFormat(Qt.RichText)
        column.addWidget(self.head)
        self._rule = QFrame()
        self._rule.setObjectName("pageBarRule")
        self._rule.setFixedHeight(1)
        column.addWidget(self._rule)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("pageBarScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # a slim scroll bar (theme.py) where even the icons do not fit
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # (its scroll bars' size is no minimum width: the bar's own is)
        self._scroll.setMinimumSize(1, 36)
        holder = QWidget()
        holder.setObjectName("pageBarList")
        self._list = QVBoxLayout(holder)
        self._list.setContentsMargins(0, 2, 0, 2)
        self._list.setSpacing(2)
        self._list.addStretch(1)
        self._scroll.setWidget(holder)
        column.addWidget(self._scroll, 1)

        self._foot = QVBoxLayout()
        self._foot.setContentsMargins(0, 0, 0, 0)
        self._foot.setSpacing(2)
        column.addLayout(self._foot)

        # measures the head as Standard shows it (see _standard_height)
        # a page button as Standard draws one, never shown: what each page's
        # name needs (see _names_fit)
        self._probe = QToolButton(self)
        self._probe.setObjectName("pageButton")
        self._probe.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self._probe.setIconSize(QSize(20, 20))
        self._probe.hide()
        self._measure = QLabel(self)
        self._measure.setObjectName("pageBarHead")
        self._measure.setWordWrap(True)
        self._measure.setTextFormat(Qt.RichText)
        self._measure.hide()

        self._device_icon = None
        self._device_name = ""
        self.set_compact(False)

    # ---- what it shows ----
    def set_device(self, icon, name: str) -> None:
        """The device's icon (a QIcon) and name at the head of the bar."""
        self._device_icon = icon
        self._device_name = name or ""
        self._icon_png = ""
        if icon is not None:
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice

            pix = icon.pixmap(QSize(40, 40))
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.WriteOnly)
            pix.save(buffer, "PNG")
            self._icon_png = bytes(data.toBase64()).decode("ascii")
        self._paint_head()
        self._check_room()

    def add_footer(self, button: QToolButton, label: str) -> None:
        """One of the device tab's buttons at the foot of the bar."""
        button.setObjectName("pageButton")
        button.setProperty("foot", "true")
        button.setProperty("label", label)
        button.setCursor(Qt.PointingHandCursor)
        self._foot_buttons.append(button)
        self._style_button(button)
        self._foot.addWidget(button, 0, Qt.AlignHCenter)
        self._check_room()

    def set_pages(self, pages, current=()) -> None:
        """*pages*: ``(key, icon, name, tone)`` in order; *current*: the keys
        of the page(s) on screen (two or four in split view)."""
        pages = list(pages)
        if [p[:3] for p in pages] == [p[:3] for p in self._pages] and self._buttons:
            self._pages = pages
            self.set_current(current)
            return
        self._pages = pages
        for button in self._buttons:
            self._list.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons = []
        for at, (key, icon, name, tone) in enumerate(pages):
            button = PageButton(key)
            button.setIcon(icon)
            button.setProperty("label", short_name(name))
            button.setProperty("tone", tone or "")
            button.setToolTip(name)
            button.setAccessibleName(name)
            self._style_button(button)
            button.clicked.connect(lambda _=False, k=key: self.page_clicked.emit(k))
            button.context_menu.connect(lambda pos, k=key: self.page_context_menu.emit(k, pos))
            button.installEventFilter(self)
            self._list.insertWidget(at, button, 0, Qt.AlignHCenter)
            self._buttons.append(button)
        self._check_room()
        self.set_current(current)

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

    def set_compact(self, compact: bool) -> None:
        self._compact = bool(compact)
        if self._compact:
            self.setFixedWidth(COMPACT_WIDTH)
        else:
            # as wide as Standard wants when there is room, as narrow as
            # Compact when there is not (see resizeEvent): the window's
            # minimum does not grow by the names
            self.setMinimumWidth(COMPACT_WIDTH)
            self.setMaximumWidth(STANDARD_WIDTH)
        self._narrow = not self._compact and (
            (self.width() < STANDARD_WIDTH and self.isVisible()) or not self._names_fit())
        self._short = (not self._compact and self.isVisible()
                       and self.height() < self._standard_height(with_name=False))
        self._lean = (not self._compact and self.isVisible()
                      and self.height() < self._standard_height())
        self._restyle()

    def is_compact(self) -> bool:
        return self._compact

    def icons_only(self) -> bool:
        """Compact, or Standard in too little room (too narrow, or too low
        for the pages with their names)."""
        return self._compact or self._narrow or self._short

    def sizeHint(self):  # noqa: N802 (Qt's name)
        hint = super().sizeHint()
        return QSize(COMPACT_WIDTH if self._compact else STANDARD_WIDTH, hint.height())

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
            # the names' height follows the font: judged again with the
            # final one (a host's DPI, the theme), not the first one's
            QTimer.singleShot(0, self, self._check_room)

    def _check_room(self) -> None:
        """Icons alone while Standard's names do not fit (see icons_only).
        Judged again once the bar shows and after a font or style change: a
        bar judged before its window had its size and its final font (a host
        program's area at the first start) stayed icons only, which looks
        like Compact, until a layout switch."""
        if self._compact:
            return
        narrow = self.width() < STANDARD_WIDTH or not self._names_fit()
        lean = self.height() < self._standard_height()
        short = lean and self.height() < self._standard_height(with_name=False)
        if (narrow, short, lean) != (self._narrow, self._short, self._lean):
            self._narrow, self._short, self._lean = narrow, short, lean
            self._restyle()

    def _names_fit(self) -> bool:
        """Whether every page's name fits a Standard button (a larger font, or
        the test platform's wide stand-in font, cut them: "Terminal" needed
        102 px of a button's 58)."""
        probe = self._probe
        probe.ensurePolished()  # (the stylesheet's font for page buttons)
        metrics = probe.fontMetrics()
        room = STANDARD_WIDTH - 10  # a Standard button's width (_style_button)
        for button in self._buttons + [b for b in self._foot_buttons if not b.isHidden()]:
            label = button.property("label") or ""
            # the text and 6 px beside it, as tests/cutcheck.py judges a name cut
            if label and metrics.horizontalAdvance(label) + 6 > room + 1:
                return False
        return True

    def _standard_height(self, with_name: bool = True) -> int:
        """The height that shows every page with its name, the device's name
        at the head (unless *with_name* is False) and the foot's buttons with
        theirs (Standard).  It does not depend on what shows now, so the bar
        never goes back and forth."""
        column = self.layout()
        margins = column.contentsMargins()
        pages = len(self._buttons)
        feet = sum(1 for button in self._foot_buttons if not button.isHidden())
        listed = self._list.contentsMargins()
        parts = [pages * STANDARD_BUTTON + max(0, pages - 1) * self._list.spacing()
                 + listed.top() + listed.bottom()]
        if feet:
            parts.append(feet * STANDARD_BUTTON + (feet - 1) * self._foot.spacing())
        html = self._head_html(icons_only=not with_name)
        head = 0
        if html:
            if self._measure.text() != html:
                self._measure.setText(html)
            self._measure.ensurePolished()
            head = max(0, self._measure.heightForWidth(STANDARD_WIDTH))
        parts.append(head)
        if self._device_name or self._device_icon is not None:
            parts.append(self._rule.minimumHeight())  # the rule under the head
        return (margins.top() + margins.bottom() + sum(parts)
                + column.spacing() * (len(parts) - 1))

    def _restyle(self) -> None:
        self.setProperty("compact", "true" if self.icons_only() else "false")
        for button in self._buttons + self._foot_buttons:
            self._style_button(button)
        self._paint_head()
        for widget in (self, *self._buttons, *self._foot_buttons, self.head):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if (isinstance(watched, PageButton) and event.type() == QEvent.MouseButtonRelease
                and event.button() == Qt.MiddleButton):
            self.page_middle_clicked.emit(watched.key)
            return True
        return super().eventFilter(watched, event)

    # ---- look ----
    def _style_button(self, button: QToolButton) -> None:
        label = button.property("label") or ""
        button.setText(label)
        if self.icons_only():
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            button.setIconSize(QSize(19, 19))
            button.setFixedSize(32, 32)
        else:
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(20, 20))
            button.setFixedSize(STANDARD_WIDTH - 10, 46)

    def _head_html(self, icons_only: bool) -> str:
        """The head: the device's icon, and its name under it in Standard."""
        name = self._device_name
        icon_html = ""
        if self._icon_png:
            size = 18 if icons_only else 20
            icon_html = (f'<img src="data:image/png;base64,{self._icon_png}" '
                         f'width="{size}" height="{size}">')
        if icons_only or not name:
            return icon_html
        return f'{icon_html}<br><span style="font-weight:700">{escape(name)}</span>'

    def _paint_head(self) -> None:
        name = self._device_name
        self.head.setToolTip(name)
        self._rule.setVisible(bool(name) or self._device_icon is not None)
        html = self._head_html(self.icons_only() or self._lean)
        if self.head.text() != html:
            self.head.setText(html)
