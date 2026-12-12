"""The rows of the session panel: one card per session, with its state as a
coloured dot, its name, where it is and whether it is connected, and a pin.  A row with an icon shows it in the dot's place.

A row is a card when it has :data:`STATE`; the others (a folder, "No devices
connected") are drawn as the plain rows of the panel's lists."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import (QFrame, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QStyle,
                               QStyledItemDelegate, QStyleOptionButton,
                               QToolTip)

from . import icons, theme
from .qtutil import INDENT, SECOND_LINE, make_two_line_delegate

# Qt.UserRole + 1..5 are taken (qtutil, the folders of main_window).
STATE = 0x0100 + 6  # "ok" connected, "warn" seen but not usable, "" neither
PINNED = 0x0100 + 7  # whether the session is pinned
SEARCH = 0x0100 + 8  # what Quick connect finds the row by besides its texts

_DOT = 9
_PIN = 16
_PIN_ROOM = 26  # the pin's place at the right, wide enough to hit
_GAP = 3  # between two cards (half above, half below)


def state_words(address: str, words: str) -> str:
    """The second line: where the session is, and its state when known.  The
    words of a state stay together when the line wraps."""
    return f"{address} · {words}" if words else address


class _CardDelegate(QStyledItemDelegate):
    def __init__(self, rows):
        super().__init__(rows)
        self._rows = rows
        self._plain = make_two_line_delegate(rows, one_line=True)

    # ---- measures ----
    @staticmethod
    def _fonts(font):
        name, second = QFont(font), QFont(font)
        name.setPointSizeF(10.5)
        name.setBold(True)
        second.setPointSizeF(9.5)
        second.setBold(False)
        return name, second

    @staticmethod
    def _lines(text: str, font, width: int, most: int = 2) -> list:
        """*text* in at most *most* lines of *width*, the last one ending in
        "…" when there is more."""
        metrics = QFontMetrics(font)
        if metrics.horizontalAdvance(text) <= width:
            return [text]
        layout = QTextLayout(text, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        starts = []
        layout.beginLayout()
        while len(starts) < most:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(1, width))
            starts.append((line.textStart(), line.textLength()))
        layout.endLayout()
        lines = [text[at:at + length].strip() for at, length in starts]
        last = starts[-1][0]
        lines[-1] = metrics.elidedText(text[last:].strip(), Qt.ElideRight, width)
        return lines

    def _padding(self) -> tuple:
        return (9, 4) if self._rows.compact else (10, 7)

    def _card(self, rect, index) -> QRect:
        return rect.adjusted(int(index.data(INDENT) or 0), _GAP // 2, 0, _GAP // 2 - _GAP)

    def _texts(self, font, index, card) -> tuple:
        across, _down = self._padding()
        mark = _DOT if index.data(Qt.DecorationRole) is None else _PIN
        left = card.left() + across + mark + across
        width = max(20, card.right() - (_PIN_ROOM if self._rows.pins else across) - left)
        name_font, second_font = self._fonts(font)
        name = self._lines(str(index.data(Qt.DisplayRole) or ""), name_font, width)
        # the state's words ("not connected") are one word to the wrapping
        second = str(index.data(SECOND_LINE) or "")
        where, dot, words = second.rpartition(" · ")
        second = where + dot + words.replace(" ", " ") if dot else second
        return left, width, name_font, name, second_font, (
            self._lines(second, second_font, width) if second else [])

    def sizeHint(self, option, index):  # noqa: N802 (Qt's name)
        if index.data(STATE) is None:
            return self._plain.sizeHint(option, index)
        width = self._rows.viewport().width()
        card = self._card(QRect(0, 0, width, 100), index)
        _l, _w, name_font, name, second_font, second = self._texts(option.font, index, card)
        height = (len(name) * QFontMetrics(name_font).height()
                  + len(second) * QFontMetrics(second_font).height())
        return QSize(60, height + 2 * self._padding()[1] + _GAP)

    def pin_rect(self, rect, index) -> QRect:
        card = self._card(rect, index)
        return QRect(card.right() - _PIN_ROOM + 1, card.top(), _PIN_ROOM, card.height())

    # ---- painting ----
    def paint(self, painter, option, index):
        state = index.data(STATE)
        if state is None:
            self._plain.paint(painter, option, index)
            return
        colours = theme.palette()
        hover = bool(option.state & QStyle.State_MouseOver)
        chosen = bool(option.state & QStyle.State_Selected)
        card = self._card(option.rect, index)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        fill = (theme.tint("blue") if chosen else
                colours["button"] if hover else colours["raised"])
        edge = colours["accent_text"] if chosen or hover else colours["border"]
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(QRectF(card).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)

        across, _down = self._padding()
        mark = index.data(Qt.DecorationRole)
        dot = theme.hue({"ok": "green", "warn": "amber"}.get(state, "dim"))
        if not state:
            dot = colours["line"]
        if mark is None:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(dot))
            painter.drawEllipse(QRectF(card.left() + across, card.center().y() - _DOT / 2 + 0.5,
                                       _DOT, _DOT))
        else:
            mark.paint(painter, QRect(card.left() + across, card.center().y() - _PIN // 2 + 1,
                                      _PIN, _PIN))

        left, width, name_font, name, second_font, second = self._texts(option.font, index, card)
        name_step = QFontMetrics(name_font).height()
        second_step = QFontMetrics(second_font).height()
        top = card.top() + (card.height() - len(name) * name_step - len(second) * second_step) // 2
        for lines, font, step, colour in ((name, name_font, name_step, colours["text"]),
                                          (second, second_font, second_step, colours["dim"])):
            painter.setFont(font)
            painter.setPen(QColor(colour))
            for line in lines:
                painter.drawText(QRect(left, top, width, step),
                                 int(Qt.AlignLeft | Qt.AlignVCenter), line)
                top += step

        if self._rows.pins:
            self._paint_pin(painter, option.rect, index, colours, hover)
        painter.restore()

    def _paint_pin(self, painter, rect, index, colours, hover) -> None:
        pinned = bool(index.data(PINNED))
        place = self.pin_rect(rect, index)
        over = self._rows.pin_under_mouse() == index.row()
        if over:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(colours["button_hover"]))
            painter.drawRoundedRect(QRectF(place.center().x() - 11.5, place.center().y() - 11.5,
                                           24, 24), 6, 6)
        painter.setOpacity(1.0 if pinned or over or hover else 0.55)
        icons.icon("pin", "blue" if pinned or over else "dim").paint(
            painter, QRect(place.center() - QPoint(_PIN // 2 - 1, _PIN // 2 - 1),
                           QSize(_PIN, _PIN)))


class WrappingButton(QPushButton):
    """A button whose text goes on two lines where one is too long for it
    (the panel is narrow, and a larger font makes the text wider)."""

    def __init__(self, first: str, second: str, parent=None):
        super().__init__(f"{first} {second}", parent)
        self._one, self._two = f"{first} {second}", f"{first}\n{second}"
        self.setAccessibleName(self._one)
        # (QPushButton's own policy never goes below the one-line width)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def _size_of(self, text: str) -> QSize:
        # (measured as QPushButton.sizeHint does; setText here would ask for
        # another layout pass, and that one again)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = text
        content = self.fontMetrics().size(Qt.TextShowMnemonic, text)
        return self.style().sizeFromContents(QStyle.CT_PushButton, option, content, self)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self._size_of(self.text())

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(self._size_of(self._two).width(), self.sizeHint().height())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        text = self._one if self._size_of(self._one).width() <= self.width() else self._two
        if text != self.text():
            self.setText(text)


class SessionCards(QListWidget):
    """A list of the session panel: as tall as its rows (the panel scrolls).
    ``pin_clicked(item)`` is a click on a row's pin, which neither chooses nor
    opens the row."""

    pin_clicked = Signal(object)

    def __init__(self, parent=None, *, one_click: bool = False, pins: bool = True,
                 pin_hints=("Pin", "Unpin")):
        super().__init__(parent)
        self.compact = False
        self.pins = pins
        self._one_click = one_click
        self._pin_hints = pin_hints
        self._over_pin = -1
        self._pressed_pin = None
        self._fitted_width = 0
        self._delegate = _CardDelegate(self)
        self.setItemDelegate(self._delegate)
        self.setFrameShape(QFrame.NoFrame)
        self.setIconSize(QSize(16, 16))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        model = self.model()
        model.rowsInserted.connect(self.fit_later)
        model.rowsRemoved.connect(self.fit_later)
        model.modelReset.connect(self.fit_later)
        self._fit_queued = False

    # ---- its height ----
    def fit_later(self, *_args) -> None:
        """Fit once the rows have their texts (they are set after the row is in)."""
        if not self._fit_queued:
            self._fit_queued = True
            QTimer.singleShot(0, self.fit)

    def fit(self) -> None:
        self._fit_queued = False
        try:
            height = sum(self.sizeHintForRow(row) for row in range(self.count())
                         if not self.item(row).isHidden())
        except RuntimeError:
            return  # (queued before the window closed)
        self.setFixedHeight(max(1, height) + 2 * self.frameWidth())
        self.scheduleDelayedItemsLayout()

    def set_compact(self, compact: bool) -> None:
        self.compact = bool(compact)
        self.fit()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        if self.viewport().width() != self._fitted_width:  # other line breaks
            self._fitted_width = self.viewport().width()
            self.fit_later()

    # ---- the pin ----
    def pin_rect(self, item: QListWidgetItem) -> QRect:
        """Where *item*'s pin is clicked, in the viewport (empty: it has none)."""
        index = self.indexFromItem(item)
        if not self.pins or index.data(STATE) is None:
            return QRect()
        return self._delegate.pin_rect(self.visualItemRect(item), index)

    def pin_under_mouse(self) -> int:
        return self._over_pin

    def _pin_at(self, point):
        item = self.itemAt(point)
        return item if item is not None and self.pin_rect(item).contains(point) else None

    def _show_pin_hover(self, row: int) -> None:
        if row != self._over_pin:
            self._over_pin = row
            self.viewport().update()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        self._pressed_pin = None
        if event.button() == Qt.LeftButton:
            self._pressed_pin = self._pin_at(event.position().toPoint())
            if self._pressed_pin is not None:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802 (Qt's name)
        if self._pin_at(event.position().toPoint()) is not None:
            event.accept()  # (two quick clicks on a pin are one)
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        pressed, self._pressed_pin = self._pressed_pin, None
        if pressed is not None:
            event.accept()
            if self._pin_at(event.position().toPoint()) is pressed:
                self.pin_clicked.emit(pressed)
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        if self._pressed_pin is not None:
            return
        point = event.position().toPoint()
        item = self.itemAt(point)
        on_pin = item is not None and self.pin_rect(item).contains(point)
        self._show_pin_hover(self.row(item) if on_pin else -1)
        opens = self._one_click and item is not None and item.data(STATE) is not None
        self.viewport().setCursor(Qt.PointingHandCursor if on_pin or opens else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802 (Qt's name)
        self._show_pin_hover(-1)
        super().leaveEvent(event)

    def viewportEvent(self, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.ToolTip:
            item = self._pin_at(event.pos())
            if item is not None:
                QToolTip.showText(event.globalPos(),
                                  self._pin_hints[1 if item.data(PINNED) else 0], self)
                return True
        return super().viewportEvent(event)
