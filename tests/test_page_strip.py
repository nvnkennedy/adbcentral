"""The strip down a device tab's left edge: pages and actions apart.

Pages are flat rows, the open one marked; actions (Screen, Split, Reboot, More)
are round buttons below a line.  The names go where there is no room for them,
the shapes and everything that can be pressed stay.  Nothing of the device
tab floats over its pages.  Headless; no adb, no scrcpy.
"""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QLabel, QMenu, QToolButton, QVBoxLayout, QWidget  # noqa: E402

from test_adb_processes import _Device, _close, _connect, _pump, _tab  # noqa: E402
from adbcentral.gui import page_bar  # noqa: E402

NAMES = ("Terminal", "Logcat", "File Transfer", "Remote Control", "Apps", "Phone")


@pytest.fixture
def names_fit(monkeypatch):
    """(The offscreen platform's stand-in font is far wider than Windows'.)"""
    monkeypatch.setattr(page_bar.PageBar, "_names_fit", lambda self: True)


@pytest.fixture
def strip(qapp, names_fit):
    bar = page_bar.PageBar()
    bar.set_pages([(name, QIcon(), name, "blue") for name in NAMES], "Logcat")
    bar.made = [QToolButton() for _ in range(5)]
    for button, label in zip(bar.made, ("Reconnect", "Screen", "Split ▾", "Reboot ▾", "More ▾")):
        bar.add_action(button, label)
    bar.made[0].hide()
    host = QWidget()
    column = QVBoxLayout(host)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(bar)
    bar.host = host
    yield bar
    host.close()
    host.deleteLater()


@pytest.fixture
def tab(qapp):
    widget = _tab(qapp)
    _connect(widget, _Device())
    widget.resize(1100, 700)
    widget.show()
    _pump(qapp, lambda: False, 0.1)
    yield widget
    _close(qapp, widget)


def _give(qapp, bar, height, width=page_bar.STANDARD_WIDTH):
    bar.host.resize(width, height)
    bar.host.show()
    _pump(qapp, lambda: False, 0.08)


def _below(bar, upper, lower):
    return upper.mapTo(bar, upper.rect().bottomLeft()).y() < lower.mapTo(bar, lower.rect().topLeft()).y()


# ---------------------------------------------------------------- two groups
def test_pages_and_actions_are_two_groups_with_captions(qapp, strip):
    _give(qapp, strip, 700)
    reconnect, screen, split, reboot, more = strip.made
    assert strip.pages_caption.text() == "Pages" and strip.pages_caption.isVisible()
    assert strip.actions_caption.text() == "Actions" and strip.actions_caption.isVisible()
    last_page = strip.button_for("Phone")
    assert _below(strip, last_page, strip.actions_caption)
    assert _below(strip, strip.actions_caption, screen)
    assert _below(strip, screen, split) and _below(strip, split, reboot) and _below(strip, reboot, more)
    # a page is marked as open, an action never is
    assert [b.key for b in strip._buttons if b.isChecked()] == ["Logcat"]
    assert not any(button.isCheckable() for button in strip.made)
    # names beside the icons, in both groups
    assert last_page.toolButtonStyle() == screen.toolButtonStyle() == Qt.ToolButtonTextBesideIcon


def test_the_shapes_say_page_or_action_at_every_size(qapp, strip):
    for height in (700, 400, 330, 290, 250):
        _give(qapp, strip, height)
        for button in strip.made[1:]:
            assert button.objectName() == "actionButton"
            assert button.property("round") == str(button.height() // 2)  # its ends are round
            if strip.icons_only():
                assert button.width() == button.height()
        assert all(b.objectName() == "pageButton" for b in strip._buttons)


def test_every_round_shape_has_its_rule(qapp, strip):
    """A radius the stylesheet does not know would draw a square action."""
    from adbcentral.gui import theme

    css = theme.stylesheet("dark")
    for _page, action, *_rest in page_bar._SIZES.values():
        assert f'QToolButton#actionButton[round="{action // 2}"] {{ border-radius: {action // 2}px; }}' in css


def test_the_captions_go_first_then_the_names_then_it_scrolls(qapp, strip):
    seen = []
    for shows in (page_bar.FULL, page_bar.NAMES, page_bar.ICONS, page_bar.TIGHT,
                  page_bar.TINY):
        _give(qapp, strip, strip._height_of(shows))
        seen.append((strip.captions_shown(), strip.icons_only()))
        bar = strip._scroll.verticalScrollBar()
        assert not bar.isVisible(), shows  # it fits whole
        lowest = strip.made[-1]
        assert lowest.mapTo(strip, lowest.rect().bottomLeft()).y() < strip.height()
    assert seen == [(True, False), (False, False), (False, True), (False, True), (False, True)]
    _give(qapp, strip, strip._height_of(page_bar.TINY) - 60)
    assert strip._scroll.verticalScrollBar().isVisible()
    _give(qapp, strip, 700)
    assert strip.captions_shown() and strip.width() == page_bar.STANDARD_WIDTH


def test_icons_alone_take_compacts_width(qapp, strip):
    """Never a wide strip with lone icons in the middle of it."""
    _give(qapp, strip, 330)
    assert strip.icons_only() and strip.maximumWidth() == page_bar.COMPACT_WIDTH
    _give(qapp, strip, 700)
    strip.give_room(page_bar.STANDARD_WIDTH - 1)
    _pump(qapp, lambda: False, 0.05)
    assert strip.icons_only() and strip.maximumWidth() == page_bar.COMPACT_WIDTH
    strip.give_room(page_bar.STANDARD_WIDTH)
    _pump(qapp, lambda: not strip.icons_only(), 1.0)
    assert not strip.icons_only()


def test_the_least_size_is_compacts(qapp, strip):
    _give(qapp, strip, 700)
    least = strip.minimumSizeHint()
    assert least.width() == page_bar.COMPACT_WIDTH and least.height() <= 40


def test_compact_has_no_captions_and_every_tooltip(qapp, strip):
    _give(qapp, strip, 700)
    strip.set_compact(True)
    _pump(qapp, lambda: False, 0.05)
    assert strip.icons_only() and not strip.captions_shown()
    assert strip.pages_caption.isHidden() and strip.actions_caption.isHidden()
    assert [b.toolTip() for b in strip._buttons] == list(NAMES)
    assert len(strip.actions_shown()) == 4


def test_keyboard_and_screen_reader(qapp, strip):
    _give(qapp, strip, 700)
    assert [b.accessibleName() for b in strip.made] == [
        "Reconnect", "Screen", "Split", "Reboot", "More"]
    chain = strip._buttons + strip.made
    assert all(b.focusPolicy() & Qt.TabFocus for b in chain)
    for before, after in zip(chain, chain[1:]):
        assert before.nextInFocusChain() is after
    groups = {b.parentWidget().accessibleName() for b in strip._buttons}
    assert groups == {"Pages"}
    assert {b.parentWidget().accessibleName() for b in strip.actions_shown()} == {"Actions"}


def test_an_action_that_shows_takes_its_place(qapp, strip):
    height = strip._height_of(page_bar.FULL)
    _give(qapp, strip, height)
    assert strip.captions_shown()
    strip.made[0].show()  # Reconnect
    _pump(qapp, lambda: not strip.captions_shown(), 1.0)
    assert strip.made[0] in strip.actions_shown() and not strip.captions_shown()
    strip.made[0].hide()
    _pump(qapp, lambda: strip.captions_shown(), 1.0)
    assert strip.captions_shown()


# ------------------------------------------------------------- the device tab
def test_a_device_tab_has_its_actions_in_the_strip_only(tab, qapp):
    assert [b.text() for b in tab._page_bar.actions_shown()] == [
        "Screen", "Split ▾", "Reboot ▾", "More ▾"]
    stack = tab._content_stack
    for page in ("shell", "logcat", "files", "controls", "apps", "phone"):
        tab.show_subtab(page)
        _pump(qapp, lambda: False, 0.05)
        loose = [w for w in stack.children() if isinstance(w, QWidget) and w.isVisible()
                 and w is not stack.currentWidget()]
        assert not loose, (page, loose)  # nothing floats over it


def test_reconnect_shows_among_the_actions_when_there_is_one_to_make(tab, qapp):
    assert tab.btn_reconnect not in tab._page_bar.actions_shown()
    tab._offer_reconnect()
    assert tab._page_bar.actions_shown()[0] is tab.btn_reconnect
    assert tab.btn_reboot.isEnabled()


def test_screen_opens_remote_control_and_starts_the_screen(tab, qapp, monkeypatch):
    started = []
    monkeypatch.setattr(tab.mirror_tab, "start", lambda **kwargs: started.append(kwargs))
    tab.show_subtab("logcat")
    tab.btn_mirror.click()
    assert tab.inner.currentWidget() is tab.combo_view and len(started) == 1
    # showing already: the page opens, the running screen is left alone
    monkeypatch.setattr(tab.mirror_tab, "is_active", lambda: True)
    tab.show_subtab("logcat")
    tab.btn_mirror.click()
    assert tab.inner.currentWidget() is tab.combo_view and len(started) == 1


def test_more_is_grouped_with_headings(tab):
    actions = [a for a in tab.btn_more.menu().actions() if a.isVisible()]
    headings = [a.text() for a in actions if hasattr(a, "defaultWidget") and a.defaultWidget()]
    assert headings == ["Pages", "Screen", "Device"]
    for action in actions:
        if action.text() in headings:
            assert not action.isEnabled()  # the arrow keys go past it
            assert isinstance(action.defaultWidget(), QLabel)
    texts = [a.text() for a in actions]
    # (its key, which the page answers, at the right of the row)
    assert (texts.index("New Transfer tab\tCtrl+Shift+T") < texts.index("Screen")
            < texts.index("Device"))


def test_the_screen_buttons_are_on_remote_control_with_their_names(tab, qapp):
    mirror = tab.mirror_tab
    named = (mirror.btn_shot, mirror.btn_record, mirror.btn_max)
    assert [b.text() for b in named] == ["Screenshot", "Record", "Maximize"]
    tab.show_subtab("controls")
    wide = mirror.toolbar_width(names=True) + 1300
    if qapp.platformName() == "windows":  # (no window is wider than the screen)
        wide = min(wide, qapp.primaryScreen().availableGeometry().width() - 20)
    seen = []
    for width in range(wide, 700, -60):
        tab.resize(width, 800)
        _pump(qapp, lambda: False, 0.1)
        styles = {b.toolButtonStyle() for b in named}
        assert len(styles) == 1  # all three or none
        seen.append((styles == {Qt.ToolButtonTextBesideIcon}, bool(mirror.btn_mirror.text())))
    # their names go before Start's does
    assert (True, False) not in seen and (False, True) in seen
    if qapp.platformName() != "windows" or wide > 1700:
        assert seen[0] == (True, True)


def test_the_names_never_fold_remote_controls_controls(tab, qapp, names_fit):
    """As wide as the screen, its controls and the icons need: the strip
    shows icons, rather than names with the controls gone."""
    tab.show_subtab("controls")
    view = tab.combo_view
    _pump(qapp, lambda: False, 0.2)
    tab.resize(view.needed_width() + page_bar.COMPACT_WIDTH + 10, 800)
    _pump(qapp, lambda: False, 0.3)
    assert tab._page_bar.width() == page_bar.COMPACT_WIDTH
    assert not view.controls_card.isHidden()
    tab.resize(view.needed_width() + page_bar.STANDARD_WIDTH + 10, 800)
    _pump(qapp, lambda: not tab._page_bar.icons_only(), 1.0)
    assert tab._page_bar.width() == page_bar.STANDARD_WIDTH
    assert not view.controls_card.isHidden()


def test_a_menu_rows_key_is_only_shown(qapp):
    """The key at the right of a row does not take it from the one that answers
    it: two owners would be ambiguous, and Qt then runs neither."""
    from PySide6.QtTest import QTest

    from PySide6.QtGui import QKeySequence, QShortcut

    from adbcentral.gui.qtutil import menu_key

    window, ran = QWidget(), []
    QShortcut(QKeySequence("Ctrl+N"), window, activated=lambda: ran.append("window"))
    button = QToolButton(window)
    menu = QMenu(button)
    menu_key(menu.addAction("Save a target", lambda: ran.append("row")), "Ctrl+N")
    button.setMenu(menu)
    window.show()
    qapp.setActiveWindow(window)
    try:
        _pump(qapp, lambda: False, 0.05)
        QTest.keyClick(window, Qt.Key_N, Qt.ControlModifier)
        assert ran == ["window"]
    finally:
        window.close()
        window.deleteLater()


# ------------------------------------------------------- the keyboard stays put
def test_an_update_of_the_same_pages_keeps_the_buttons_and_the_focus(qapp, strip):
    """Icons never compare equal: every page switch made new buttons, and the
    focus fell on Screen, where the next Space started the screen."""
    _give(qapp, strip, 700)
    qapp.setActiveWindow(strip.host)
    before = list(strip._buttons)
    before[4].setFocus(Qt.TabFocusReason)
    strip.set_pages([(name, QIcon(), name, "blue") for name in NAMES], "Apps")
    assert strip._buttons == before and qapp.focusWidget() is before[4]
    # a page more: the others stay, and Tab still goes down the strip
    names = NAMES[:3] + ("Transfer 2",) + NAMES[3:]
    strip.set_pages([(name, QIcon(), name, "blue") for name in names], "Apps")
    assert [b.key for b in strip._buttons] == list(names)
    assert qapp.focusWidget() is before[4] is strip.button_for("Apps")
    chain = strip._buttons + strip.made
    for one, other in zip(chain, chain[1:]):
        assert one.nextInFocusChain() is other
    _pump(qapp, lambda: False, 0.05)
    tops = [b.mapTo(strip, b.rect().topLeft()).y() for b in strip._buttons]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    # the page with the focus goes: the open page has it, never an action
    strip.button_for("Transfer 2").setFocus(Qt.TabFocusReason)
    strip.set_pages([(name, QIcon(), name, "blue") for name in NAMES], "Apps")
    assert qapp.focusWidget() is strip.button_for("Apps")


def test_a_page_keeps_its_button_when_its_name_changes(qapp, strip):
    _give(qapp, strip, 700)
    button = strip.button_for("Phone")
    strip.set_pages([(name, QIcon(), "IVI Displays" if name == "Phone" else name, "blue")
                     for name in NAMES], "Logcat")
    assert strip.button_for("Phone") is button
    assert (button.text(), button.toolTip(), button.accessibleName()) == (
        "Displays", "IVI Displays", "IVI Displays")


@pytest.mark.parametrize("page", ["logcat", "files", "controls", "apps", "phone"])
def test_space_on_a_page_opens_it_and_the_focus_stays_there(tab, qapp, monkeypatch, page):
    from PySide6.QtTest import QTest

    started = []
    monkeypatch.setattr(tab, "show_screen", lambda: started.append(True))
    qapp.setActiveWindow(tab)
    button = tab._page_bar.button_for(page)
    button.setFocus(Qt.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(qapp.focusWidget(), Qt.Key_Space)
        _pump(qapp, lambda: False, 0.15)
        assert tab._page_bar.current() == {page}
        assert qapp.focusWidget() is tab._page_bar.button_for(page)
    assert not started


def test_more_takes_a_screenshot_with_and_without_a_screen_page(qapp, monkeypatch):
    """Screenshot is above the screen on Remote Control only: a session without
    that page, and every other page under F11, had none."""
    for screenless in (False, True):
        widget = _tab(qapp, screenless=screenless)
        try:
            _connect(widget, _Device())
            taken = []
            monkeypatch.setattr(widget, "screenshot", lambda: taken.append(True))
            rows = {a.text(): a for a in widget.btn_more.menu().actions()}
            rows["Screenshot"].trigger()
            assert taken == [True]
            assert ("Show screen in this tab" in rows) != screenless
        finally:
            _close(qapp, widget)


@pytest.mark.parametrize("name", ["dark", "light"])
def test_reconnect_shows_the_pointer_and_the_keyboard(qapp, strip, name):
    """The filled action had the looks of none of its states but one."""
    from adbcentral.gui import theme

    theme.apply_to_app(qapp, name)
    try:
        button = strip.made[0]
        button.setProperty("role", "ok")
        button.show()
        _give(qapp, strip, 700)
        strip._style_button(button)
        button.style().unpolish(button)
        button.style().polish(button)
        qapp.setActiveWindow(strip.host)
        strip.made[1].setFocus(Qt.TabFocusReason)
        _pump(qapp, lambda: False, 0.05)
        plain = button.grab().toImage()
        button.setFocus(Qt.TabFocusReason)
        _pump(qapp, lambda: False, 0.05)
        assert button.grab().toImage() != plain
        css = theme.stylesheet(name)
        filled = css.index('QToolButton#actionButton[role="ok"] {')
        assert css.index('QToolButton#actionButton[role="ok"]:hover') > filled
        assert css.index('QToolButton#actionButton[role="ok"]:focus') > filled
    finally:
        theme.apply_to_app(qapp, "dark")
