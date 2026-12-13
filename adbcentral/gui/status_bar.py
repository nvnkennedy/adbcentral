"""The main window's status bar: what is going on, at a glance and in colour.

On the left, the state of things (connected to a device, devices attached,
nothing yet) or the latest message, with an icon and a label in the colour
of its kind: green for done, amber for warnings, red for errors, blue for
information. On the right, chips for the ADB server, the devices and the
version, each with a dot in the colour of its state (a busy state pulses);
a click opens what belongs to it. In a narrow window the message gives way
first (it ends in "…", its tooltip has all of it), then the chips say it
shorter. Every colour comes from the theme at paint
time, so a theme switch needs nothing rebuilt.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QStatusBar, QWidget

from . import theme
from .icons import icon
from .qtutil import elided

# The kinds of state and message, and the theme colour each one is shown in.
TONE_TOKENS = {
    "ok": "ok_text", "warn": "warn_text", "error": "danger_text",
    "info": "accent_text", "accent": "accent_text", "idle": "dim",
}
# Icon tones (icons.icon) for the same kinds.
_ICON_TONES = {"ok": "ok", "warn": "warn", "error": "danger", "info": "accent",
               "accent": "accent", "idle": "dim"}
_DEFAULT_GLYPHS = {"ok": "check", "warn": "alert", "error": "x", "info": "info",
                   "accent": "info", "idle": "info"}
_LABELS = {"warn": "Warning", "error": "Error"}


def tone_color(tone: str) -> QColor:
    """The theme's colour for a kind of state (see :data:`TONE_TOKENS`)."""
    return QColor(theme.palette()[TONE_TOKENS.get(tone, "dim")])


def _blend(base: QColor, over: QColor, amount: float) -> QColor:
    return QColor(round(base.red() + (over.red() - base.red()) * amount),
                  round(base.green() + (over.green() - base.green()) * amount),
                  round(base.blue() + (over.blue() - base.blue()) * amount))


def _bar_font(widget: QWidget, bold: bool = False) -> QFont:
    font = QFont(widget.font())
    font.setPointSizeF(9.5)  # (a second line's size: nothing under 9 pt)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return font


class StatusChip(QWidget):
    """A pill on the status bar: a dot in the colour of the state and a short
    text. A busy state (``busy=True``) makes the dot pulse. In a bar with
    little room it shows its *short* text, the whole one in its tooltip."""

    clicked = Signal()
    HEIGHT = 22   # the pill is 18 high, with room around it (7.0.0: a slimmer bar)
    MARGIN = 2

    def __init__(self, text: str = "", tone: str = "idle", parent=None):
        super().__init__(parent)
        self._text, self._tone, self._busy = text, tone, False
        self._short, self._tip, self._shortened = "", "", False
        self._hover = self._clickable = False
        self._glow = 1.0
        self._pulse = QVariantAnimation(self)
        self._pulse.setStartValue(1.0)
        self._pulse.setKeyValueAt(0.5, 0.3)
        self._pulse.setEndValue(1.0)
        self._pulse.setDuration(1100)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._on_pulse)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover)

    # ---- state ----------------------------------------------------------------
    def set_state(self, text: str, tone: str, *, tooltip: Optional[str] = None,
                  busy: bool = False, short: str = "") -> None:
        changed = (text, short) != (self._text, self._short)
        self._text, self._tone, self._short = text, tone, short
        if tooltip is not None:
            self._tip = tooltip
        self.setAccessibleName(text)
        self._sync_tip()
        if busy != self._busy:
            self._busy = busy
            if busy:
                self._pulse.start()
            else:
                self._pulse.stop()
                self._glow = 1.0
        if changed:
            self.updateGeometry()
        self.update()

    def text(self) -> str:
        return self._text

    def shown_text(self) -> str:
        """What is painted: the text, or the short one, cut with "…" where
        even that has no room."""
        text = self._short if self._shortened and self._short else self._text
        return elided(QFontMetrics(_bar_font(self, bold=True)), text, Qt.ElideRight,
                      max(0, self.width() - self._AROUND_TEXT))

    def set_shortened(self, on: bool) -> None:
        if on != self._shortened:
            self._shortened = on
            self.updateGeometry()
            self._sync_tip()
            self.update()

    def _sync_tip(self) -> None:
        whole = self.shown_text() == self._text
        self.setToolTip("\n".join(part for part in ("" if whole else self._text, self._tip)
                                  if part))

    def tone(self) -> str:
        return self._tone

    def busy(self) -> bool:
        return self._busy

    def set_clickable(self, clickable: bool = True) -> None:
        self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
        self._clickable = clickable

    def _on_pulse(self, value) -> None:
        self._glow = float(value)
        self.update()

    # ---- geometry and painting -------------------------------------------------
    _AROUND_TEXT = 33 + 2 * MARGIN  # the dot and the room around both

    def width_of(self, text: str) -> int:
        # (a whole pixel more: at 125 % a text is a fraction wider than it says)
        return (QFontMetrics(_bar_font(self, bold=True)).horizontalAdvance(text) + 1
                + self._AROUND_TEXT)

    def full_width(self) -> int:
        return self.width_of(self._text)

    def short_width(self) -> int:
        return min(self.full_width(), self.width_of(self._short or self._text))

    def sizeHint(self) -> QSize:
        return QSize(self.short_width() if self._shortened else self.full_width(), self.HEIGHT)

    def minimumSizeHint(self) -> QSize:
        # (the bar never asks the window, or a host program, for more)
        return QSize(self.width_of("…"), self.HEIGHT)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_tip()

    def paintEvent(self, _event) -> None:
        c = theme.palette()
        tone = tone_color(self._tone)
        base = QColor(c["chrome"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m = self.MARGIN + 0.5
        rect = QRectF(self.rect()).adjusted(m, m, -m, -m)
        radius = rect.height() / 2
        solid = self._tone == "error"  # a problem stands out as a filled pill
        if solid:
            fill = QColor(c["danger"])
            p.setPen(QPen(fill.lighter(125) if self._hover else fill, 1))
            p.setBrush(fill)
            dot, text = QColor(c["on_danger"]), QColor(c["on_danger"])
        else:
            p.setPen(QPen(_blend(base, tone, 0.62 if self._hover else 0.46), 1))
            p.setBrush(_blend(base, tone, 0.28 if self._hover else 0.18))
            dot, text = QColor(tone), QColor(c["text"])
        p.drawRoundedRect(rect, radius, radius)
        dot.setAlphaF(max(0.0, min(1.0, self._glow)))
        p.setPen(Qt.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QRectF(rect.left() + 9, rect.center().y() - 4, 8, 8))
        p.setPen(text)
        p.setFont(_bar_font(self, bold=True))
        p.drawText(QRectF(rect.left() + 22.5, 0, rect.width() - 22.5, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, self.shown_text())

    def enterEvent(self, event) -> None:
        self._hover = self._clickable
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if (event.button() == Qt.LeftButton and self._clickable
                and self.rect().contains(event.pos())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class StatusMessage(QWidget):
    """The left of the status bar: an icon in the colour of the message's
    kind, a label ("Error", "Warning") in that colour, and the text, cut
    with "…" when the bar is narrow (the tooltip has all of it)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text, self._tone, self._glyph, self._label = "", "idle", "info", ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_message(self, text: str, tone: str = "info", glyph: Optional[str] = None,
                    label: Optional[str] = None) -> None:
        self._text, self._tone = text, tone
        self._glyph = glyph or _DEFAULT_GLYPHS.get(tone, "info")
        self._label = _LABELS.get(tone, "") if label is None else label
        self.setAccessibleName(f"{self._label} {text}".strip())
        self._sync_tip()
        self.update()

    def text(self) -> str:
        return self._text

    def tone(self) -> str:
        return self._tone

    def label(self) -> str:
        return self._label

    LEAST = 150  # shown before the chips say it shorter: the icon and a few words

    def sizeHint(self) -> QSize:
        # (it takes all the room the chips leave)
        return self.minimumSizeHint()

    def minimumSizeHint(self) -> QSize:
        return QSize(40, StatusChip.HEIGHT)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_tip()

    _TEXT_AT, _GAP = 32, 8  # after the icon; after the label

    def shown(self) -> tuple:
        """The label and the text as painted, each cut with "…" at the room
        there is."""
        bold, plain = QFontMetrics(_bar_font(self, bold=True)), QFontMetrics(_bar_font(self))
        # (a message of several lines: its lines one after the other)
        label, text = self._label, " ".join(self._text.split())
        room = max(0, self.width() - self._TEXT_AT - 6)
        left = room - (bold.horizontalAdvance(label) + self._GAP if label else 0)
        if label and text and left < plain.horizontalAdvance("…"):
            return elided(bold, label + "…", Qt.ElideRight, room), ""
        return label, elided(plain, text, Qt.ElideRight, left)

    def _sync_tip(self) -> None:
        whole = self.shown() == (self._label, self._text)
        self.setToolTip("" if whole else f"{self._label}: {self._text}" if self._label
                        else self._text)

    def paintEvent(self, _event) -> None:
        if not self._text:
            return
        c = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        label, text = self.shown()
        if self._tone in ("error", "warn") and self._label:
            # a problem gets a tinted banner as long as its text
            fm_bold = QFontMetrics(_bar_font(self, bold=True))
            fm = QFontMetrics(_bar_font(self))
            want = 30 + fm_bold.horizontalAdvance(label) + 8 + fm.horizontalAdvance(text) + 12
            banner = QRectF(1.5, 1.5, min(want, self.width() - 3), h - 3)
            tone = tone_color(self._tone)
            base = QColor(c["chrome"])
            p.setPen(QPen(_blend(base, tone, 0.45), 1))
            p.setBrush(_blend(base, tone, 0.15))
            p.drawRoundedRect(banner, 6, 6)
        icon(self._glyph, _ICON_TONES.get(self._tone, "dim")).paint(p, 8, (h - 16) // 2, 16, 16)
        x = self._TEXT_AT
        line = Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine
        if label:
            p.setFont(_bar_font(self, bold=True))
            p.setPen(tone_color(self._tone))
            wide = QFontMetrics(p.font()).horizontalAdvance(label)
            p.drawText(QRectF(x, 0, wide + 2, h), line, label)
            x += wide + self._GAP
        p.setFont(_bar_font(self))
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(x, 0, max(0, self.width() - x), h), line, text)


class StatusBar(QStatusBar):
    """A QStatusBar whose message area shows the kind of each message.

    :meth:`set_summary` is the standing state; :meth:`show_message` puts a
    message in front of it for *timeout* ms, after which the summary comes
    back (and ``messageChanged("")`` is emitted, as Qt does). ``showMessage``
    keeps Qt's signature for callers that don't know about kinds: its
    "Error: " / "Warning: " prefix picks the colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self.message = StatusMessage(self)
        self.addWidget(self.message, 1)
        self._chips = []  # in the order they get shorter
        self._summary = ("", "idle", None, "")
        self._current = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._restore)

    def add_chips(self, *chips, shorten) -> None:
        """Put *chips* at the right; *shorten*: the same ones, the first to
        get shorter first."""
        for chip in chips:
            self.addPermanentWidget(chip)
        self._chips = list(shorten)
        self._fit()

    def _fit(self) -> None:
        """Give the message the room that is left, and when that is too
        little, shorter chips, one after the other."""
        layout = self.layout()
        if layout is None or not self._chips:
            return
        margins = layout.contentsMargins()
        around = (margins.left() + margins.right() + 4
                  + len(self._chips) * (max(0, layout.spacing()) + 4))
        widths = {chip: chip.full_width() for chip in self._chips if not chip.isHidden()}
        for chip in self._chips:
            tight = self.width() < around + self.message.LEAST + sum(widths.values())
            chip.set_shortened(tight)
            if tight and chip in widths:
                widths[chip] = chip.short_width()
        layout.activate()  # at once: no frame with a chip cut

    def event(self, event):
        done = super().event(event)
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest) and getattr(self, "_chips", None):
            self._fit()
        return done

    def set_summary(self, text: str, tone: str = "idle", glyph: Optional[str] = None,
                    label: str = "") -> None:
        """The standing state: *label* in the colour of *tone* ("Connected"),
        then *text*."""
        self._summary = (text, tone, glyph, label)
        if not self._timer.isActive():
            self.message.set_message(text, tone, glyph, label=label)

    def summary(self):
        return self._summary

    def show_message(self, text: str, tone: str = "info", timeout: int = 0,
                     glyph: Optional[str] = None) -> None:
        self._current = text
        self.message.set_message(text, tone, glyph)
        if timeout > 0:
            self._timer.start(timeout)
        else:
            self._timer.stop()
        self.messageChanged.emit(text)

    def showMessage(self, text: str, timeout: int = 0) -> None:  # noqa: N802 (Qt's name)
        tone = "info"
        for prefix, kind in (("Error: ", "error"), ("Warning: ", "warn")):
            if text.startswith(prefix):
                text, tone = text[len(prefix):], kind
                break
        self.show_message(text, tone, timeout)

    def currentMessage(self) -> str:  # noqa: N802
        return self._current

    def clearMessage(self) -> None:  # noqa: N802
        self._timer.stop()
        self._restore()

    def _restore(self) -> None:
        self._current = ""
        text, tone, glyph, label = self._summary
        self.message.set_message(text, tone, glyph, label=label)
        self.messageChanged.emit("")
