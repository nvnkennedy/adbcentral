"""The start screen shown in the central area when no device tab is open — a
landing page with the branding, quick actions and a couple of getting-started
hints, so the app never opens to a blank rectangle."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
                               QLayout, QPushButton, QScrollArea, QFrame, QSizePolicy,
                               QToolButton)

from .icons import icon


def _glyph(name: str, tone: str, icon_size: int, box: int, badge: bool = False) -> QToolButton:
    """A non-interactive icon that follows live theme switches.

    ``badge=True`` gives it the tone's soft wash (the theme's tinted-button
    rule); otherwise it is a flat #iconButton with just the coloured glyph.
    Padding and corners come from theme.py (#welcomeBadge, #iconButton[flush]).
    """
    b = QToolButton()
    b.setIcon(icon(name, tone))
    b.setIconSize(QSize(icon_size, icon_size))
    b.setFixedSize(box, box)
    b.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    b.setFocusPolicy(Qt.NoFocus)
    if badge:
        b.setObjectName("welcomeBadge")
        b.setProperty("tone", tone)
    else:
        b.setObjectName("iconButton")
        b.setProperty("flush", "true")
    return b


class _Spacing:
    """A gap in a box layout that can be taken away (a QSpacerItem has no
    hide): its height while shown, nothing while not."""

    def __init__(self, item, height: int):
        self.item, self.height = item, height

    def show(self, shown: bool) -> None:
        self.item.changeSize(0, self.height if shown else 0,
                             QSizePolicy.Minimum, QSizePolicy.Fixed)


def _spacing(layout, height: int) -> _Spacing:
    layout.addSpacing(height)
    return _Spacing(layout.itemAt(layout.count() - 1).spacerItem(), height)


class _WelcomeTile(QPushButton):
    """A two-line action tile: a tinted icon badge, a bold title and a subtitle."""

    def __init__(self, icon_name: str, tone: str, title: str, sub: str, slot, parent=None):
        super().__init__(parent)
        self.setObjectName("welcomeTile")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        self.setMinimumHeight(68)
        self.setToolTip(sub)
        self.clicked.connect(lambda _=False: slot())

        hl = QHBoxLayout(self)
        hl.setContentsMargins(14, 12, 16, 12)
        hl.setSpacing(12)
        self._row = hl

        # The badge's wash comes from the theme's tone rules, so it restyles
        # itself on a live theme switch (no multicolour emoji in the chrome).
        self.badge = _glyph(icon_name, tone, 22, 40, badge=True)
        hl.addWidget(self.badge, 0, Qt.AlignVCenter)

        vl = QVBoxLayout()
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(2)

        # font and colour come from the theme's #welcomeTileTitle / #welcomeTileSub rules
        t_lbl = QLabel(title)
        t_lbl.setObjectName("welcomeTileTitle")
        t_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        sub_lbl = QLabel(sub)
        sub_lbl.setObjectName("welcomeTileSub")
        sub_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        sub_lbl.setWordWrap(True)
        vl.addWidget(t_lbl)
        vl.addWidget(sub_lbl)
        hl.addLayout(vl, 1)
        self.title_label, self.sub_label = t_lbl, sub_lbl
        self.compact = False

    def set_compact(self, compact: bool) -> None:
        """Icon and name only (*compact*), the subtitle kept as the tooltip;
        else the full tile with its subtitle under the name."""
        compact = bool(compact)
        if compact == self.compact:
            return
        self.compact = compact
        self.sub_label.setHidden(compact)
        self.badge.setFixedSize(*((28, 28) if compact else (40, 40)))
        self.badge.setIconSize(QSize(16, 16) if compact else QSize(22, 22))
        self._row.setContentsMargins(*((10, 6, 12, 6) if compact else (14, 12, 16, 12)))
        self._row.setSpacing(8 if compact else 12)
        self.setMinimumHeight(self._least_height())
        self.updateGeometry()

    def _least_height(self) -> int:
        return 40 if self.compact else 68

    def sizeHint(self):
        lay = self.layout()
        if lay:
            hint = lay.sizeHint()
            hint.setHeight(max(hint.height(), self._least_height()))
            return hint
        return super().sizeHint()

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        """As narrow as the name allows: the subtitle wraps (QPushButton's own
        minimum is its full width, which kept the start page wide)."""
        lay = self.layout()
        if not lay:
            return super().minimumSizeHint()
        least = lay.totalMinimumSize()
        return QSize(least.width(), max(least.height(), self._least_height()))


class WelcomeScreen(QScrollArea):
    """A themed welcome card in a centred column near the top third. Wired to
    the main window's own actions so the tiles do exactly what the menus and
    sidebar do."""

    # (icon, tone, title, subtitle, the window's action) - the New menu's own
    TILES = (
        ("plug", "green", "Connect a device", "USB, Wi-Fi / IP or a remote PC", "open_connect"),
        ("plus-circle", "blue", "Save a target", "Without connecting (Ctrl+N)", "new_session"),
        ("wifi", "teal", "Discover Wi-Fi devices", "Android 11 and later", "discover_wireless"),
        ("link", "purple", "Pair a device", "Wireless debugging, Android 11+", "pair_device"),
    )
    # small links under the tiles: (icon, tone, text, the window's action)
    LINKS = (
        ("download", "amber", "Get or update adb && scrcpy", "upgrade_tools_gui"),
    )

    def __init__(self, win):
        super().__init__()
        self._win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # No selector-less stylesheet here: it would cascade into the card and
        # tiles and wipe their #welcomeCard / #welcomeTile fills.
        host = QWidget()
        self.setWidget(host)
        outer = QVBoxLayout(host)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        self._outer = outer

        card = QWidget()
        card.setObjectName("welcomeCard")
        # a plain QWidget only paints its #welcomeCard fill/border with this
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setMaximumWidth(720)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(32, 28, 32, 24)
        cl.setSpacing(8)
        self.card, self._card_layout = card, cl

        brand = QHBoxLayout()
        brand.setSpacing(10)
        # ADB Central's own icon (its light-taskbar version on a light theme)
        self.brand_mark = _glyph("smartphone", "accent", 34, 40)
        self._set_brand_icon()
        brand.addWidget(self.brand_mark, 0, Qt.AlignVCenter)
        logo = QLabel("ADB Central")
        logo.setObjectName("welcomeLogo")
        brand.addWidget(logo, 0, Qt.AlignVCenter)
        brand.addStretch(1)
        cl.addLayout(brand)
        tag = QLabel("Android ADB + scrcpy toolkit — automotive / IVI head units and phones")
        tag.setObjectName("welcomeTag")
        tag.setWordWrap(True)
        cl.addWidget(tag)
        self._tag = tag
        self._tag_gap = _spacing(cl, 16)

        sec = QLabel("QUICK START")
        sec.setObjectName("welcomeSection")
        cl.addWidget(sec)
        self._quick_label = sec
        self._quick_gap = _spacing(cl, 4)

        grid = QGridLayout()
        grid.setSpacing(12)
        self._grid = grid
        self.tiles = []
        for icon_name, tone, title, sub, action in self.TILES:
            tile = _WelcomeTile(icon_name, tone, title, sub, self._action(action), card)
            self.tiles.append(tile)
        self._columns = 0
        self._arrange(2)
        cl.addLayout(grid)
        links = QHBoxLayout()
        links.setSpacing(6)
        self.links = []
        for icon_name, tone, text, action in self.LINKS:
            link = QPushButton(text)
            link.setObjectName("welcomeLink")
            link.setProperty("role", "ghost")
            link.setIcon(icon(icon_name, tone))
            link.setCursor(Qt.PointingHandCursor)
            link.clicked.connect(self._action(action))
            links.addWidget(link)
            self.links.append(link)
        links.addStretch(1)
        self._links_gap = _spacing(cl, 2)
        cl.addLayout(links)

        # GETTING STARTED: its heading, gaps and lines, the first to go when
        # the page has too little room (the tiles stay)
        hints = QWidget()
        hints.setObjectName("welcomeHints")
        hl = QVBoxLayout(hints)
        hl.setContentsMargins(0, 16, 0, 0)
        hl.setSpacing(8)
        sec2 = QLabel("GETTING STARTED")
        sec2.setObjectName("welcomeSection")
        hl.addWidget(sec2)
        hl.addSpacing(2)
        self._hints = hints
        cl.addWidget(hints)
        for icon_name, tone, line in (
            ("usb", "green",
             "Plug in a device (or turn on wireless debugging): it appears under "
             "Connected in Sessions; double-click it to open it."),
            ("plus", "blue",
             "Saved targets keep phones and head units one click away: "
             "New › Save a target (Ctrl+N)."),
            ("displays", "purple",
             "Each device opens as a tab, its pages (Terminal, Logcat, Files, Control, "
             "Apps, Phone) down the tab's left edge. View › Layout › Compact gives the "
             "pages more room."),
        ):
            row = QHBoxLayout()
            row.setSpacing(10)
            txt = QLabel(line)
            txt.setObjectName("welcomeHint")
            txt.setWordWrap(True)
            row.addWidget(_glyph(icon_name, tone, 16, 20), 0, Qt.AlignTop)
            row.addWidget(txt, 1)
            hl.addLayout(row)

        self._foot_gap = _spacing(cl, 16)
        self._foot = QLabel()
        self._foot.setObjectName("welcomeFoot")
        self._foot.setWordWrap(True)
        cl.addWidget(self._foot)
        self.refresh_status([])
        self.set_scanning_status()

        centre = QHBoxLayout()
        centre.addStretch(1)
        centre.addWidget(card)
        centre.addStretch(1)
        outer.addLayout(centre)
        outer.addStretch(1)  # in the middle of its area, up and down as across
        self.mode = None
        self._fitting = False
        self._apply(self.MODES[0])

    # ---- the page in the room it has -------------------------------------
    # From the full page to the most compact, the first that fits is shown:
    # (tiles' columns, icon and name only, GETTING STARTED, tagline and
    # footer, the adb && scrcpy link and the QUICK START heading).  Below
    # the last one the page scrolls, and the window's minimum is that one's.
    MODES = (
        dict(columns=2, compact=False, hints=True, extras=True, links=True),
        dict(columns=2, compact=False, hints=False, extras=True, links=True),
        dict(columns=2, compact=False, hints=False, extras=False, links=True),
        dict(columns=4, compact=False, hints=False, extras=False, links=True),
        dict(columns=2, compact=True, hints=False, extras=False, links=True),
        dict(columns=4, compact=True, hints=False, extras=False, links=True),
        dict(columns=2, compact=True, hints=False, extras=False, links=False),
        dict(columns=4, compact=True, hints=False, extras=False, links=False),
        dict(columns=1, compact=True, hints=False, extras=False, links=False),
    )
    #: the one whose size is the window's minimum: the most compact 2 x 2
    LEAST = 6

    def _arrange(self, columns: int) -> None:
        """The tiles in *columns* columns (2: 2 x 2, 4: one row, 1: one column)."""
        if columns == self._columns:
            return
        grid = self._grid
        for tile in self.tiles:
            grid.removeWidget(tile)
        for i, tile in enumerate(self.tiles):
            grid.addWidget(tile, i // columns, i % columns)
        for column in range(4):
            grid.setColumnStretch(column, 1 if column < columns else 0)
        self._columns = columns

    def _apply(self, mode: dict) -> None:
        self._arrange(mode["columns"])
        for tile in self.tiles:
            tile.set_compact(mode["compact"])
        self._hints.setHidden(not mode["hints"])
        for part in (self._tag, self._foot):
            part.setHidden(not mode["extras"])
        for part in [self._quick_label] + self.links:
            part.setHidden(not mode["links"])
        for gap, shown in ((self._tag_gap, mode["extras"]), (self._foot_gap, mode["extras"]),
                           (self._quick_gap, mode["links"]), (self._links_gap, mode["links"])):
            gap.show(shown)
        roomy = not mode["compact"]
        self._card_layout.setContentsMargins(*((32, 28, 32, 24) if roomy else (16, 12, 16, 12)))
        self._outer.setContentsMargins(*((24, 24, 24, 24) if roomy else (8, 8, 8, 8)))
        for layout in [self._card_layout] + self.card.findChildren(QLayout):
            layout.invalidate()
        # one row of full tiles is wider than the 2 x 2 card; never narrower
        # than what the card's content needs (a larger font squeezed the tiles'
        # titles under a cap of 720 px: "Discover Wi-Fi devices" was cut)
        least = self._card_layout.totalMinimumSize().width()
        self.card.setMaximumWidth(max(1040 if mode["columns"] == 4 else 720, least))
        self.mode = mode

    def _needs(self, width: int) -> tuple:
        """The room the page takes as it is now: its least width, and its
        height at *width* (or at its least width when that is wider)."""
        card = self._card_layout
        margins = self._outer.contentsMargins()
        across = margins.left() + margins.right()
        least = card.totalMinimumSize().width()
        # the width the card gets: the stretches either side of it leave it
        # its preferred width (not the room's), less where the room is less
        preferred = card.totalSizeHint().width()
        inner = max(least, min(preferred, width - across, self.card.maximumWidth()))
        if card.hasHeightForWidth():
            tall = card.totalHeightForWidth(inner)
        else:
            tall = card.totalSizeHint().height()
        tall = max(tall, card.totalMinimumSize().height())
        return least + across, tall + margins.top() + margins.bottom()

    def _fit(self) -> None:
        """Show the fullest arrangement that fits the page's room."""
        if self._fitting:
            return
        self._fitting = True
        try:
            self.card.ensurePolished()  # (the theme's fonts, before measuring)
            room = self.maximumViewportSize()
            over = []
            for mode in self.MODES:
                self._apply(mode)
                wide, tall = self._needs(room.width())
                if wide <= room.width() and tall <= room.height():
                    break
                over.append((max(0, wide - room.width()) + max(0, tall - room.height()), len(over)))
            else:
                # nothing fits (a host's area smaller than the window's
                # minimum): the one that leaves the least of itself out of
                # sight, rather than always the 2 x 2 (one column in a narrow
                # area, one row in a low one); the rest scrolls
                self._apply(self.MODES[min(over)[1]])
            self.widget().updateGeometry()
        finally:
            self._fitting = False

    def least_size(self) -> QSize:
        """The smallest room the page shows whole in (the most compact 2 x 2,
        with nothing else): what the window asks for as its minimum."""
        current = self.mode
        self.card.ensurePolished()
        self._apply(self.MODES[self.LEAST])
        wide, tall = self._needs(0)
        if current is not None and current is not self.MODES[self.LEAST]:
            self._apply(current)
        return QSize(wide, tall)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._fit()

    def _set_brand_icon(self) -> None:
        from PySide6.QtGui import QIcon

        from .. import winshell
        from . import theme

        light = theme._luminance(theme.palette()["win"]) > 0.4
        path = winshell.asset("icon-light.png" if light else "icon.png")
        app_icon = QIcon(path)
        if not app_icon.isNull():
            self.brand_mark.setIcon(app_icon)

    def changeEvent(self, event):  # noqa: N802 (Qt's name)
        super().changeEvent(event)
        from PySide6.QtCore import QEvent

        if event.type() in (QEvent.StyleChange, QEvent.PaletteChange):
            self._set_brand_icon()  # a theme switch: the matching icon
        if event.type() in (QEvent.StyleChange, QEvent.FontChange):
            # another theme or font: other sizes, so another fit and minimum
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, self._restyled)

    def _restyled(self) -> None:
        try:
            self._fit()
            keep = getattr(self._win, "_keep_room_for_welcome", None)
            if callable(keep):
                keep()
        except RuntimeError:
            pass  # (closed meanwhile)

    def _action(self, name):
        """A click on a tile or link: the window's action *name*, looked up
        when clicked."""
        def run(*_args):
            action = getattr(self._win, name, None)
            if callable(action):
                action()
        return run

    def _on_open_target(self):
        """Open the selected saved target, else a connected device, else the
        first saved target; with none of them, add a new target.

        A connected device opens exactly as a double-click in the sidebar
        opens it (the window's open_live_device): this tile used to build its
        own USB target even for a Wi-Fi device ("host:port"), so opening the
        same head unit from the sidebar later made a second full tab instead
        of noticing the first."""
        if hasattr(self._win, "_selected_name") and self._win._selected_name():
            self._win.open_selected()
            return
        live = list(getattr(self._win, "_live_devices", None) or [])
        if live:
            # Prefer one adb can talk to: an offline or unauthorized device
            # would only fail to connect.
            device = next((d for d in live if getattr(d, "is_online", False)), live[0])
            self._win.open_live_device(device.serial)
            return
        if hasattr(self._win, "store") and self._win.store.sessions:
            first = self._win.store.sessions[0]
            self._win._open_session(first, first.get("name", "Device"))
            return
        self._win.new_session()

    def set_scanning_status(self):
        """Show initial scanning status while ADB initializes."""
        ver = getattr(self._win, "_version", "")
        self._foot.setText(f"Detecting connected devices…    ·    ADB Central {ver}")

    def refresh_status(self, devices):
        """Called when the live-device list changes, so the footer reflects what's
        actually plugged in."""
        ver = getattr(self._win, "_version", "")
        n = len(devices or [])
        if n == 0:
            state = "No device connected yet — plug one in or add a target to begin."
        elif n == 1:
            state = "1 device connected — double-click it in Sessions to open it."
        else:
            state = f"{n} devices connected — double-click one in Sessions to open it."
        self._foot.setText(f"{state}    ·    ADB Central {ver}")
