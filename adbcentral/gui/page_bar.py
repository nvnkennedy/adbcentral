"""The open device's pages, down the left edge of its tab.

Each device tab lists its pages (Terminal, Logcat, Files, Device Control,
Apps, Phone, a head unit's IVI Displays, extra Files tabs) in this bar
instead of a row of tabs across the top: the device's icon and name at its
head, one button per page, and the tab's own buttons (Split, More) at its
foot.  The device tab says which pages there are (:meth:`PageBar.set_pages`)
and which are open; the bar says which one was clicked.

Standard view: an icon with the page's short name under it.  Compact view
(View › Layout): icons only, names in tooltips, a narrower bar.  When the bar
is taller than its room, its page list scrolls, so it never sets the window's
minimum height.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

# Short names for the bar (tooltips keep the page's full name).
SHORT_NAMES = {
    "Device Control": "Control",
    "IVI Displays": "Displays",
}

STANDARD_WIDTH = 68
COMPACT_WIDTH = 40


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
        self._narrow = False  # Standard, but too little room: icons only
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
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setMinimumHeight(36)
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

        self._device_icon = None
        self._device_name = ""
        self.set_compact(False)

    # ---- what it shows ----
    def set_device(self, icon, name: str) -> None:
        """The device's icon (a QIcon) and name at the head of the bar."""
        self._device_icon = icon
        self._device_name = name or ""
        self._paint_head()

    def add_footer(self, button: QToolButton, label: str) -> None:
        """One of the device tab's buttons at the foot of the bar."""
        button.setObjectName("pageButton")
        button.setProperty("foot", "true")
        button.setProperty("label", label)
        button.setCursor(Qt.PointingHandCursor)
        self._foot_buttons.append(button)
        self._style_button(button)
        self._foot.addWidget(button, 0, Qt.AlignHCenter)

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
        self._narrow = not self._compact and self.width() < STANDARD_WIDTH and self.isVisible()
        self._restyle()

    def is_compact(self) -> bool:
        return self._compact

    def icons_only(self) -> bool:
        """Compact, or Standard in too little room."""
        return self._compact or self._narrow

    def sizeHint(self):  # noqa: N802 (Qt's name)
        hint = super().sizeHint()
        return QSize(COMPACT_WIDTH if self._compact else STANDARD_WIDTH, hint.height())

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(COMPACT_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        narrow = not self._compact and self.width() < STANDARD_WIDTH
        if narrow != self._narrow:
            self._narrow = narrow
            self._restyle()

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

    def _paint_head(self) -> None:
        name = self._device_name
        self.head.setToolTip(name)
        self._rule.setVisible(bool(name) or self._device_icon is not None)
        icon_html = ""
        if self._device_icon is not None:
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice

            pix = self._device_icon.pixmap(QSize(40, 40))
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.WriteOnly)
            pix.save(buffer, "PNG")
            b64 = bytes(data.toBase64()).decode("ascii")
            size = 18 if self.icons_only() else 20
            icon_html = f'<img src="data:image/png;base64,{b64}" width="{size}" height="{size}">'
        if self.icons_only() or not name:
            self.head.setText(icon_html)
        else:
            self.head.setText(f'{icon_html}<br><span style="font-weight:700">{escape(name)}</span>')
