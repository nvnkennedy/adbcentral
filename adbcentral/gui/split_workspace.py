"""Split view across sessions.

This is about single pages; whole sessions side by side are session_grid.py's.

A device tab splits its own pages into two or four panes (DeviceTab's
``_activate_split``).  This module holds what such a split is made of (a pane
with its slim header, the splitters, even sizes, the room Device Control
needs) and the split tab: panes that come from different open sessions, e.g.
the phone's Logcat beside the head unit's Device Control, in a tab of their
own ("⊞ Split", its title listing the devices).

A page lives in one place.  While it is lent to a split tab
(``DeviceTab.lend_page``) its own session shows a placeholder in its place,
with a button to go there.  Closing the split tab gives every page back to
its session, in its order; closing a session takes its pages back and the
split rearranges: two panes or more stay a split, one left closes the split
tab and that page goes home.  No page is ever built twice: a split moves the
persistent pages, it never starts a second shell, logcat or screen.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QSplitter, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import icons

GLYPH = "⊞"
# what the pane beside Device Control keeps at least when it gives way
OTHER_MIN = 300


# --------------------------------------------------------------------------- #
# the parts of a split (a device tab's own split uses them too)
# --------------------------------------------------------------------------- #
def make_pane(title_text: str, widget: QWidget) -> QFrame:
    """A pane: one slim header (its title; device actions go at its end, see
    ``header_row``) above *widget*, the persistent page itself."""
    pane = QFrame()
    pane.setObjectName("splitPane")
    # A File browser has a large preferred size; a split must still start
    # balanced and let the user choose where the space goes.
    pane.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    header = QWidget()
    header.setObjectName("splitPaneHeader")
    row = QHBoxLayout(header)
    row.setContentsMargins(0, 0, 4, 0)
    row.setSpacing(4)
    title = QLabel(title_text)
    title.setObjectName("splitPaneTitle")
    row.addWidget(title, 1)
    pane.header_row = row
    pane.title_label = title
    layout.addWidget(header)
    layout.addWidget(widget, 1)
    # QTabWidget.removeTab() hides its page, and moving it into the pane does
    # not undo that (labelled but empty panes): show the existing page again.
    widget.show()
    return pane


def arrange(panes, orientation=None) -> QSplitter:
    """The splitters for 2, 3 or 4 *panes* in reading order: two side by side
    (*orientation* Qt.Horizontal, the default) or one above the other; three
    or four as rows of two (the last row of three panes is one pane wide)."""
    if len(panes) == 2:
        root = QSplitter(orientation or Qt.Horizontal)
        for pane in panes:
            root.addWidget(pane)
        root.setStretchFactor(0, 1)
        root.setStretchFactor(1, 1)
    else:
        root = QSplitter(Qt.Vertical)
        for part in (panes[:2], panes[2:]):
            if len(part) == 1:
                root.addWidget(part[0])
                continue
            row = QSplitter(Qt.Horizontal)
            for pane in part:
                row.addWidget(pane)
            row.setChildrenCollapsible(False)
            row.setHandleWidth(8)
            row.setStretchFactor(0, 1)
            row.setStretchFactor(1, 1)
            root.addWidget(row)
        root.setStretchFactor(0, 1)
        root.setStretchFactor(1, 1)
    root.setObjectName("sessionSplitter")
    root.setChildrenCollapsible(False)
    root.setHandleWidth(8)
    return root


def header_index(count: int, orientation=None) -> int:
    """The top right pane, by its place in reading order: the device actions
    (Return to tabs among them) go in its header."""
    if count == 2 and (orientation or Qt.Horizontal) == Qt.Vertical:
        return 0
    return 1


def rows(root):
    """*root* and the row splitters directly in it (never a page's own)."""
    if root is None:
        return []
    found = [root]
    for index in range(root.count()):
        child = root.widget(index)
        if isinstance(child, QSplitter):
            found.append(child)
    return found


def even_out(root) -> None:
    """Every splitter of the split: equal usable space for its panes."""
    for splitter in rows(root):
        count = splitter.count()
        if count < 1:
            continue
        available = (splitter.width() if splitter.orientation() == Qt.Horizontal
                     else splitter.height())
        splitter.setSizes([max(1, available // count)] * count)


def give_room(splitter, needs, other_min: int = OTHER_MIN) -> None:
    """Two panes side by side: a pane that needs a width (Device Control: its
    screen and its controls side by side) gets it, when the pane beside it
    keeps *other_min*; two that need one get both when they fit.  Otherwise
    the sizes stay (Device Control's controls fold instead)."""
    if (not isinstance(splitter, QSplitter) or splitter.orientation() != Qt.Horizontal
            or splitter.count() != 2 or len(needs) != 2 or not any(needs)):
        return
    sizes = splitter.sizes()
    available = sum(sizes)
    if all(needs):
        if sum(needs) > available or all(sizes[i] >= needs[i] for i in (0, 1)):
            return
        spare = available - sum(needs)
        sizes = [needs[0] + spare // 2, needs[1] + spare - spare // 2]
    else:
        index = 0 if needs[0] else 1
        need = needs[index]
        if sizes[index] >= need or available - need < other_min:
            return
        sizes[index], sizes[1 - index] = need, available - need
    splitter.setSizes(sizes)


# --------------------------------------------------------------------------- #
# the window's open sessions
# --------------------------------------------------------------------------- #
def host_tabs(widget):
    """The window's tab row holding *widget* (a device tab or a split tab), or
    None."""
    try:
        tabs = getattr(widget.window(), "tabs", None)
    except RuntimeError:  # (deleted)
        return None
    if isinstance(tabs, QTabWidget) and tabs.indexOf(widget) >= 0:
        return tabs
    return None


def _window_of(widget):
    """The main window *widget* is open in, in a tab or side by side with
    other sessions (session_grid), or None."""
    try:
        window = widget.window()
        pages = getattr(window, "all_pages", None)
        return window if callable(pages) and widget in pages() else None
    except RuntimeError:  # (deleted)
        return None


def _alive(session) -> bool:
    try:
        return bool(getattr(session, "handler", None)) and not getattr(
            session, "_session_closed", False)
    except RuntimeError:
        return False


def open_sessions(tab):
    """*tab* first, then every other open device session of its window that
    has pages a split can show, in the order of their tabs."""
    found = [tab]
    window, tabs = _window_of(tab), host_tabs(tab)
    if window is None and tabs is None:
        return found
    for other in (window.all_pages() if window is not None
                  else [tabs.widget(index) for index in range(tabs.count())]):
        if (other is tab or not hasattr(other, "lend_page") or not _alive(other)
                or not other._split_choices()):
            continue
        found.append(other)
    return found


def session_name(session) -> str:
    """The name a session goes by: its tab's title ("vivo V2318 (2)")."""
    window, tabs = _window_of(session), host_tabs(session)
    if window is not None:
        text = window.page_title(session).strip()
        if text:
            return text
    elif tabs is not None:
        text = tabs.tabText(tabs.indexOf(session)).strip()
        if text:
            return text
    label = getattr(session, "title_label", None)
    try:
        text = str(label.text()).strip() if label is not None else ""
    except RuntimeError:
        text = ""
    return text or str((getattr(session, "session", None) or {}).get("name") or "Device")


def show_tab(widget) -> None:
    window, tabs = _window_of(widget), host_tabs(widget)
    if window is not None:
        window.show_page(widget)
    elif tabs is not None:
        tabs.setCurrentWidget(widget)


def open_split(origin, entries, orientation=None):
    """Open the pages *entries* (``(session, key)`` in reading order, from
    more than one session) as a split tab of their own in *origin*'s window.
    Returns the split tab, or None."""
    window = _window_of(origin)
    tabs = window.tabs if window is not None else host_tabs(origin)
    if tabs is None:
        return None
    workspace = SplitWorkspace()
    if not workspace.set_entries(entries, orientation):
        workspace.deleteLater()
        return None
    index = tabs.addTab(workspace, workspace.title())
    tabs.setTabToolTip(index, workspace.tooltip())
    tone = getattr(tabs, "set_tab_tone", None)
    if tone is not None:
        tone(workspace, "blue")
    tabs.setCurrentWidget(workspace)
    update = getattr(origin.window(), "_update_center", None)
    if callable(update):
        update()
    return workspace


# --------------------------------------------------------------------------- #
# what a session shows in the place of a lent page
# --------------------------------------------------------------------------- #
class LentPage(QWidget):
    """A page's stand-in among its session's pages while the page is in a
    split tab: says so, with a button to go there."""

    def __init__(self, label: str, go, parent=None):
        super().__init__(parent)
        self.setObjectName("lentPage")
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(10)
        column.addStretch(1)
        art = QLabel()
        art.setPixmap(icons.pixmap("split-view", 40, "blue"))
        art.setAlignment(Qt.AlignCenter)
        column.addWidget(art)
        title = QLabel("Shown in the Split tab")
        title.setObjectName("settingsPageTitle")
        title.setAlignment(Qt.AlignCenter)
        column.addWidget(title)
        hint = QLabel(f"{label} is in a pane of the Split tab. Closing that tab, or "
                      "Return to tabs there, brings it back here.")
        hint.setObjectName("mutedHint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        column.addWidget(hint)
        self.button = QPushButton("Go to the Split tab")
        self.button.setProperty("role", "ok")
        self.button.clicked.connect(go)
        line = QHBoxLayout()
        line.addStretch(1)
        line.addWidget(self.button)
        line.addStretch(1)
        column.addLayout(line)
        column.addStretch(2)


# --------------------------------------------------------------------------- #
# a session's device actions in a pane header of the split tab
# --------------------------------------------------------------------------- #
class _SessionActions(QWidget):
    """A session's actions (Screen, Reboot, and Reconnect when there is one to
    make) as icons, for a pane header of the split tab, where the session's own
    strip is not on screen.  Each one stands in for the session's own button:
    the same menu, a click clicks it, and it shows, hides and enables with it."""

    _SYNC = (QEvent.ShowToParent, QEvent.HideToParent, QEvent.EnabledChange,
             QEvent.ToolTipChange)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.setObjectName("deviceActions")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 4, 2)
        row.setSpacing(6)
        self.pairs = []
        for original in session.pane_actions():
            button = QToolButton(self)
            button.setIcon(original.icon())
            button.setIconSize(QSize(18, 18))
            button.setText(original.text())
            button.setAccessibleName(original.text().replace(" ▾", ""))
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            role = original.property("role")
            if role:
                button.setProperty("role", role)
            menu = original.menu()
            if menu is not None:
                button.setMenu(menu)  # (shared: the menu stays the session's)
                button.setPopupMode(original.popupMode())
            else:
                button.clicked.connect(original.click)
            row.addWidget(button, 0, Qt.AlignVCenter)
            self.pairs.append((original, button))
            original.installEventFilter(self)
        self.sync()

    def sync(self) -> None:
        for original, button in self.pairs:
            try:
                button.setVisible(not (original.isHidden() and original.testAttribute(
                    Qt.WA_WState_ExplicitShowHide)))
                button.setEnabled(original.isEnabled())
                button.setToolTip(original.toolTip() or original.text().replace(" ▾", ""))
            except RuntimeError:  # the session's button is gone (closing)
                button.hide()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() in self._SYNC:
            self.sync()
        return False


# --------------------------------------------------------------------------- #
# the split tab
# --------------------------------------------------------------------------- #
class SplitWorkspace(QWidget):
    """A tab of its own holding the panes of a split whose pages come from
    more than one open session.  It answers the main window's Split menu as a
    device tab does (``_configure_split``, ``_even_split_sizes``,
    ``_leave_split``, ``_split_keys``) and is closed like any tab
    (``close_session``: every page goes home)."""

    is_split_tab = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("splitWorkspace")
        self._orientation = None
        self._entries = []  # (session, key) per pane, in reading order
        self._panes = {}  # (session, key) -> pane
        self._actions = {}  # session -> _SessionActions
        self._watched = []  # sessions whose new titles retitle the tab
        self._root = None
        self._closed = False
        self._closing_tab = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(0)
        self._layout = layout
        back = QToolButton(self)
        back.setIcon(icons.icon("columns", "purple"))
        back.setText("Return to tabs")
        back.setAccessibleName("Return to tabs")
        back.setToolTip("Return to tabs: every page goes back to its session")
        back.setToolButtonStyle(Qt.ToolButtonIconOnly)
        back.clicked.connect(self.dissolve)
        back.hide()
        self.btn_return = back

    # ---- what it holds ----
    @property
    def _split_keys(self):
        """The panes as ``(session, key)``: not empty while it holds a split."""
        return tuple(self._entries)

    def entries(self):
        return list(self._entries)

    def sessions(self):
        found = []
        for session, _key in self._entries:
            if session not in found:
                found.append(session)
        return found

    def pane(self, session, key):
        return self._panes.get((session, key))

    def holds(self, session, key) -> bool:
        return (session, key) in self._panes

    def title(self) -> str:
        names = [session_name(session) for session in self.sessions()]
        return f"{GLYPH} Split: {', '.join(names)}" if names else f"{GLYPH} Split"

    def tooltip(self) -> str:
        names = [session_name(session) for session in self.sessions()]
        if len(names) > 1:
            names = f"{', '.join(names[:-1])} and {names[-1]}"
        else:
            names = "".join(names)
        return (f"Split view of {names}. Closing this tab gives every page back to "
                "its session.")

    def _pane_title(self, session, key) -> str:
        icon, label = session._split_meta(key) or ("", key)
        return f"  {icon}  {session_name(session)} · {label}"

    # ---- showing pages ----
    def set_entries(self, entries, orientation=None) -> bool:
        """Show the pages *entries* (``(session, key)``, reading order, two to
        four), each borrowed from its session; pages it held that are not
        among them go home.  False (and every page home) when fewer than two
        could be shown."""
        wanted = []
        for entry in entries:
            if entry not in wanted:
                wanted.append(entry)
        for entry in list(self._entries):
            if entry not in wanted:
                self._drop(entry)
        shown = []
        for session, key in wanted:
            if (session, key) not in self._panes:
                page = session.lend_page(key, self)
                if page is None:
                    continue
                self._panes[(session, key)] = make_pane(self._pane_title(session, key), page)
                self._watch(session)
            shown.append((session, key))
        self._entries = shown
        self._orientation = orientation
        if len(shown) < 2:
            self._give_back_all()
            return False
        self._rebuild()
        return True

    def release_page(self, session, key) -> None:
        """*session* wants its page *key* back (another split takes it, the
        page closes): its pane goes, the split rearranges (or closes)."""
        if (session, key) in self._panes:
            self._drop((session, key))
            self._after_drop()

    def release_session(self, session) -> None:
        """*session* is closing: every pane of its pages goes at once."""
        mine = [entry for entry in self._entries if entry[0] is session]
        if not mine:
            return
        for entry in mine:
            self._drop(entry)
        self._after_drop()

    def _drop(self, entry) -> None:
        session, key = entry
        self._park_actions()  # out of the pane headers before a pane goes
        pane = self._panes.pop(entry, None)
        if entry in self._entries:
            self._entries.remove(entry)
        try:
            session.take_back_page(key)  # the page leaves the pane for its session
        except RuntimeError:
            pass  # (the session is gone already)
        if pane is not None:
            pane.setParent(None)
            pane.deleteLater()
        if session not in self.sessions():
            actions = self._actions.pop(session, None)
            if actions is not None:
                actions.setParent(None)
                actions.deleteLater()

    def _after_drop(self) -> None:
        if len(self._entries) >= 2:
            self._rebuild()
        else:
            self.dissolve()

    def _give_back_all(self) -> None:
        for entry in list(self._entries):
            self._drop(entry)
        for entry in list(self._panes):  # (a pane that never made it into the list)
            self._drop(entry)
        root, self._root = self._root, None
        if root is not None:
            self._layout.removeWidget(root)
            root.setParent(None)
            root.deleteLater()
        self.btn_return.hide()

    # ---- the layout ----
    def _rebuild(self) -> None:
        old = self._root
        self._park_actions()
        panes = [self._panes[entry] for entry in self._entries]
        orientation = self._orientation if len(panes) == 2 else None
        root = arrange(panes, orientation)  # (moves the panes out of the old one)
        self._layout.addWidget(root, 1)
        self._root = root
        for pane in panes:
            pane.show()
        self._place_actions(panes, orientation)
        if old is not None:
            self._layout.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self._retitle()
        for session, key in self._entries:
            if key == "controls":
                # Device Control moved between parents: keep its screen attached
                session._schedule_embed_check()
        QTimer.singleShot(0, self, self.even_sizes)
        QTimer.singleShot(120, self, self.even_sizes)
        self._sync_screens()

    def _park_actions(self) -> None:
        for widget in (*self._actions.values(), self.btn_return):
            widget.hide()
            widget.setParent(self)

    def _place_actions(self, panes, orientation) -> None:
        """Each session's device actions, as icons, in the header of its first
        pane; Return to tabs at the end of the top right pane's."""
        placed = []
        for session, key in self._entries:
            if session in placed:
                continue
            placed.append(session)
            actions = self._actions.get(session)
            if actions is None:
                actions = self._actions[session] = _SessionActions(session, self)
            self._panes[(session, key)].header_row.addWidget(actions)
            actions.show()
        panes[header_index(len(panes), orientation)].header_row.addWidget(self.btn_return)
        self.btn_return.show()

    def even_sizes(self) -> None:
        """Every pane the same room; Device Control the width it needs."""
        if self._root is None:
            return
        even_out(self._root)
        self._give_device_control_room()

    def _need(self, pane) -> int:
        entry = next((entry for entry, held in self._panes.items() if held is pane), None)
        if entry is None or entry[1] != "controls":
            return 0
        view = getattr(entry[0], "_control_view", None)
        need = view.needed_width() if hasattr(view, "needed_width") else 0
        return need + 2 * pane.frameWidth() if need else 0

    def _give_device_control_room(self) -> None:
        for splitter in rows(self._root):
            if splitter.orientation() == Qt.Horizontal and splitter.count() == 2:
                give_room(splitter, [self._need(splitter.widget(i)) for i in (0, 1)])

    # ---- titles ----
    def _watch(self, session) -> None:
        if session in self._watched:
            return
        self._watched.append(session)
        signal = getattr(session, "title_changed", None)
        if signal is not None:
            signal.connect(self._schedule_retitle)

    def _schedule_retitle(self, *_args) -> None:
        # after the main window has renamed the session's own tab
        QTimer.singleShot(0, self, self._retitle)

    def _retitle(self) -> None:
        for (session, key), pane in self._panes.items():
            pane.title_label.setText(self._pane_title(session, key))
        tabs = host_tabs(self)
        if tabs is not None:
            index = tabs.indexOf(self)
            tabs.setTabText(index, self.title())
            tabs.setTabToolTip(index, self.tooltip())

    # ---- on screen ----
    def on_screen(self) -> bool:
        """True while this is the window's open tab."""
        tabs = host_tabs(self)
        if tabs is not None:
            return tabs.currentWidget() is self
        return self.isVisible()

    def reveal(self, session=None, key=None) -> None:
        """Open this tab (a lent page's Go to the Split tab, a host or the
        ribbon asking for the page), *key*'s pane focused as in a split."""
        show_tab(self)
        if session is not None and key is not None and self.holds(session, key):
            session._focus_split_view(key)

    def _sync_screens(self) -> None:
        """Device Control's max view and keyboard follow this tab on screen."""
        for session, key in self._entries:
            if key == "controls":
                try:
                    session.set_workspace_active(self.on_screen())
                except RuntimeError:
                    pass

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        QTimer.singleShot(0, self, self._sync_screens)

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        super().hideEvent(event)
        self._sync_screens()

    # ---- the main window's Split menu ----
    def _configure_split(self, count, orientation=None):
        """Another arrangement, in the dialog of the first pane's session."""
        sessions = self.sessions()
        if sessions:
            sessions[0]._configure_split(count, orientation, replacing=self)

    def _even_split_sizes(self):
        self.even_sizes()

    def _leave_split(self, *_args):
        self.dissolve()

    # ---- closing ----
    def dissolve(self) -> None:
        """Return to tabs: every page goes back to its session, then this tab
        closes (the session of the page that went home last is shown)."""
        home = next((session for session, _key in reversed(self._entries)
                     if _alive(session)), None)
        self._give_back_all()
        if not self._closing_tab:
            self._closing_tab = True
            QTimer.singleShot(0, self, lambda: self._close_tab(home))

    def _close_tab(self, home=None) -> None:
        tabs = host_tabs(self)
        if tabs is None:
            return
        was_current = tabs.currentWidget() is self
        closer = getattr(self.window(), "_close_tab", None)
        index = tabs.indexOf(self)
        if callable(closer):
            closer(index)  # (calls close_session, then deletes this tab)
        else:
            self.close_session()
            tabs.removeTab(index)
            self.deleteLater()
        try:
            if was_current and home is not None and _alive(home):
                show_tab(home)
        except RuntimeError:
            pass  # (that session's tab is gone too)

    def close_session(self) -> None:
        """The tab closes: every page goes back to its session."""
        self._closed = True
        self._give_back_all()
