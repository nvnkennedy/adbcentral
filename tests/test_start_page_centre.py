"""The start page's card is in the middle of its page, across and up and down,
in every window size and state, and what is in the card is centred in it.

The page: the window's area right of the docked session panel, below the tab
row and above the status bar.  The sizes are logical pixels: the second half
are the first ones' on a 125 % display."""
import sys

import pytest

pytest.importorskip("PySide6")
pytestmark = pytest.mark.skipif(sys.platform != "win32",
                                reason="a Windows window's sizes, in Windows' fonts")

from PySide6.QtCore import QPoint, QRect, QSize  # noqa: E402

from adbcentral.gui import embedding, theme  # noqa: E402
from adbcentral.gui.welcome import WelcomeScreen  # noqa: E402
from test_pinned_sessions import HU, PASSENGER, PIXEL  # noqa: E402
from test_small_slot import start_window  # noqa: E402,F401

SIZES = [(704, 379), (930, 522), (1049, 562), (1366, 768), (1920, 1080), (2560, 1440),
         (744, 418), (839, 450), (1092, 614), (1536, 864), (2048, 1152)]


def _turns(count=8):
    from PySide6.QtWidgets import QApplication

    for _ in range(count):
        QApplication.processEvents()


def _settle(win):
    """What a change queued is done, and the window at least at its minimum
    (as the user's window is)."""
    for _ in range(3):
        _turns()
        least = win.minimumSize().expandedTo(win.minimumSizeHint())
        if win.width() < least.width() or win.height() < least.height():
            win.resize(win.size().expandedTo(least))
    _turns()


def _page(win) -> QRect:
    """The page in the window's pixels, from the parts around it."""
    row = win.tabs.tabBar()
    left = win.tabs.mapTo(win, QPoint(0, 0)).x()  # (after the tree and its handle)
    top = row.mapTo(win, QPoint(0, row.height())).y()
    bar = win.statusBar()
    bottom = win.height() if bar.isHidden() else bar.geometry().top()
    return QRect(left, top, win.width() - left, bottom - top)


def _middle(rect):
    return rect.left() + rect.width() / 2, rect.top() + rect.height() / 2


def _in(win, widget) -> QRect:
    return QRect(widget.mapTo(win, QPoint(0, 0)), widget.size())


def _check(win, what=""):
    """The card in the middle of the page, whole, its content in its middle."""
    welcome = win.welcome
    assert welcome.isVisible(), what
    page, card = _page(win), _in(win, welcome.card)
    (px, py), (cx, cy) = _middle(page), _middle(card)
    assert abs(px - cx) <= 1, f"{what}: {cx - px:+} px across (card {card}, page {page})"
    if welcome.verticalScrollBar().isVisible():
        assert card.top() - page.top() <= 24, f"{what}: not at the top"
    else:
        assert abs(py - cy) <= 1, f"{what}: {cy - py:+} px down (card {card}, page {page})"
        assert page.contains(card), f"{what}: the card {card} is cut by the page {page}"
    # the title: its icon and its name as one line
    title = _in(win, welcome.brand_mark).united(_in(win, welcome.logo))
    assert abs(_middle(title)[0] - cx) <= 1, f"{what}: the title {title} in {card}"
    tiles = [_in(win, tile) for tile in welcome.tiles]
    around = tiles[0]
    for tile in tiles[1:]:
        around = around.united(tile)
    assert abs(_middle(around)[0] - cx) <= 1, f"{what}: the tiles {around} in {card}"
    if welcome._keys.isVisible():
        heading = _in(win, welcome.keys_title)
        assert abs(_middle(heading)[0] - cx) <= 1, f"{what}: Shortcuts {heading} in {card}"
        caps = [_in(win, cap) for cap, _name in welcome.keys]
        names = [_in(win, name) for _cap, name in welcome.keys]
        group = caps[0]
        for part in caps + names:
            group = group.united(part)
        assert abs(_middle(group)[0] - cx) <= 1, f"{what}: the keys {group} in {card}"
        for column in (0, 1):  # (aligned under each other)
            assert len({cap.left() for cap in caps[column::2]}) == 1
            assert len({name.left() for name in names[column::2]}) == 1


def _tiles_are_equal(win) -> bool:
    """(An odd width leaves one column a pixel wider.)"""
    tiles = win.welcome.tiles
    widths, heights = [t.width() for t in tiles], [t.height() for t in tiles]
    return max(widths) - min(widths) <= 1 and max(heights) - min(heights) <= 1


def _save(win, *targets):
    for name in list(win.store.names()):
        win.store.delete(name)
    for target in targets:
        win.store.save(target)
    win.refresh_sessions()


PINNED = (dict(HU, pinned=True), dict(PIXEL, pinned=True), PASSENGER)


@pytest.mark.parametrize("layout", ["standard", "compact"])
@pytest.mark.parametrize("saved", [(), PINNED], ids=["empty", "pinned"])
def test_the_card_is_in_the_middle_at_every_size(start_window, layout, saved):  # noqa: F811
    win = start_window
    win.set_layout_mode(layout, persist=False)
    _save(win, *saved)
    for menubar in (False, True):
        win.set_ui_parts(menubar=menubar)
        for panel in (True, False):
            win.resize(1366, 768)  # (with room for both the choice is the user's)
            _settle(win)
            win._toggle_devices(panel)
            for size in SIZES:
                win.resize(*size)
                _settle(win)
                what = f"{size} {layout} menu bar {menubar} panel {panel}"
                _check(win, what)
                assert not win._drawer.is_over(), what
                if win._sessions_open():  # (beside the panel, not under it)
                    assert panel and _page(win).left() > win._sidebar_dock.geometry().right(), what
                # (a window kept at its minimum, wider than asked for, has no
                # room for it: Qt's offscreen fonts are wider than Windows' ones)
                assert _tiles_are_equal(win) or win.width() > size[0], (
                    what, [t.geometry() for t in win.welcome.tiles])


def test_it_is_there_from_the_first_paint(start_window, qapp):  # noqa: F811
    win = start_window
    win.hide()
    win.resize(1180, 700)
    win.show()
    win.repaint()
    _check(win, "first paint")
    for size in SIZES:  # and in the resize itself, before anything else runs
        win.resize(*size)
        win.layout().activate()
        if not win.welcome.verticalScrollBar().isVisible():
            _check(win, f"resized to {size}")


def test_a_theme_or_layout_switch_keeps_it_there(start_window, qapp):  # noqa: F811
    win = start_window
    win.resize(1366, 768)
    try:
        for name in ("light", "dark"):
            win._apply_theme(name, persist=False, announce=False)
            _settle(win)
            _check(win, name)
            for layout in ("compact", "standard"):
                win.set_layout_mode(layout, persist=False)
                _settle(win)
                _check(win, f"{name} {layout}")
    finally:
        theme.apply_to_app(qapp, "dark")


def test_it_is_there_after_the_last_device_tab_closes(start_window, monkeypatch):  # noqa: F811
    win = start_window
    for size in ((930, 522), (1366, 768)):
        win.resize(*size)
        win._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
        _settle(win)
        assert not win.welcome.isVisible()
        win._close_tab(0)
        _settle(win)
        _check(win, f"{size} after the tab")


def test_in_a_hosts_area_with_the_panel_over_it(start_window):  # noqa: F811
    """No room for the panel beside the page: its handle lays it over the
    page, whose middle stays where it is."""
    win = start_window
    for area in (QSize(1049, 562), QSize(704, 379), QSize(win.minimumSize().width(), 420),
                 QSize(1366, 768)):
        for _ in range(3):  # (as the embedder does)
            win.fit_host_area(area)
            win.resize(embedding.settable_size(win, area))
            _settle(win)
        _check(win, f"host area {area}")
        if win._sidebar_dock.isHidden():
            win._toggle_devices(True)
            _settle(win)
            assert win._drawer.is_over()
            _check(win, f"host area {area}, the panel over it")
            win._toggle_devices(False)


def test_a_page_too_small_for_it_keeps_equal_margins(qapp):
    """Lower than the card: it starts at the top and scrolls, and its middle
    is the page's, the scroll bar counted."""
    from PySide6.QtWidgets import QWidget

    theme.apply_to_app(qapp, "dark")
    owner = QWidget()
    welcome = WelcomeScreen(owner)
    welcome.resize(900, 130)
    welcome.show()
    _turns()
    assert welcome.verticalScrollBar().isVisible()
    assert not welcome.horizontalScrollBar().isVisible()
    card = QRect(welcome.card.mapTo(welcome, QPoint(0, 0)), welcome.card.size())
    assert abs(card.left() - (welcome.width() - card.right() - 1)) <= 2
    assert 0 <= card.top() <= 24
    welcome.close()
    welcome.deleteLater()
