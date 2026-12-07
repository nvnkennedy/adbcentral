"""A host program's first start of ADB Central, and the theme switch.

Reported from a host program: at the first start ADB Central came up looking
Compact though the host's layout is Standard, and Remote Control's device
actions sat over the screen; after one layout switch both were right.  And a
theme switch showed a toast that covered the host's page.

- A host gives its layout and theme at start (``--layout``, ``--theme``;
  ``embed.launch(layout=, theme=)``): set before the first paint, not saved.
- The page bar judges its room again once it shows and after a font or style
  change (judged before the window had its size and font, it stayed icons
  only, which looks like Compact).
- The device actions are placed again whenever a Remote Control card moves,
  changes size, shows or hides (not only when the page area changes size).
- A theme switch goes to the log, never to a toast.

Headless (Qt offscreen); the fake device of test_adb_processes stands in for adb."""

import json
import subprocess

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QFont, QIcon  # noqa: E402

from test_adb_processes import _Device, _close, _connect, _pump, _tab  # noqa: E402
from test_main_window_actions import make_window  # noqa: E402,F401  (a fixture)
from adbcentral import embed  # noqa: E402
from adbcentral.gui import embedding, page_bar  # noqa: E402


# ------------------------------------------------------- the start options
def test_a_host_gives_its_layout_and_theme_at_start():
    options = embedding.parse(["--embed-into", "0x10", "--layout", "Standard", "--theme", "White"])
    assert (options.parent, options.layout, options.theme) == (16, "standard", "White")
    assert embedding.parse([]).layout is None and embedding.parse([]).theme is None
    with pytest.raises(SystemExit):
        embedding.parse(["--layout", "roomy"])


def test_a_theme_is_given_by_its_key_or_its_label():
    from adbcentral.gui import theme

    assert theme.key_for("light") == "light" and theme.key_for("White") == "light"
    assert theme.key_for("black") == "dark"
    assert theme.key_for("slate-dark") == "dark"  # (a removed one: Black)
    assert theme.key_for("rainbow") is None and theme.key_for(None) is None


def test_embed_launch_passes_them_on(monkeypatch):
    seen = []

    def popen(args, **kwargs):
        seen.append(list(args))
        raise OSError("stop here")

    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(embed.ADBCentralError):
        embed.launch(123, exe="ADBCentral.exe", hide=("menubar",), layout="standard", theme="dark")
    args = seen[0]
    assert args[args.index("--layout") + 1] == "standard" and args[args.index("--theme") + 1] == "dark"
    seen.clear()
    with pytest.raises(embed.ADBCentralError):
        embed.launch(123, exe="ADBCentral.exe")
    assert "--layout" not in seen[0] and "--theme" not in seen[0]


def test_adbcentral_gui_passes_them_to_the_gui():
    import argparse

    from adbcentral import cli

    args = argparse.Namespace(parent=5, api_port=0, handshake="h.json", hide=("log",),
                              layout="compact", theme="White")
    assert cli._gui_arguments(args)[-4:] == ["--layout", "compact", "--theme", "White"]


def test_the_window_opens_in_the_hosts_layout_and_saves_nothing(make_window, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(embedding, "_ACTIVE", embedding.EmbedOptions(parent=1, layout="compact"))
    win = make_window()
    assert win.layout_mode() == "compact" and win.property("compact") == "true"
    settings = tmp_path / ".adbcentral" / "settings.json"
    assert not settings.exists() or "layout" not in json.loads(settings.read_text(encoding="utf-8"))
    monkeypatch.setattr(embedding, "_ACTIVE", embedding.EmbedOptions(parent=1, layout="standard"))
    win = make_window()
    assert win.layout_mode() == "standard" and win.property("compact") == "false"


# ------------------------------------------------------- the theme switch
def test_a_theme_switch_is_logged_never_toasted(make_window):  # noqa: F811
    """Every line through _log shows a toast (and the status bar); a theme
    switch goes to the log panel alone, from the menus and the control API."""
    win = make_window()
    lines = []
    real = win.log_panel.append
    win.log_panel.append = lambda text: (lines.append(text), real(text))
    del win.logged[:]
    win._apply_theme("light", persist=False)
    assert any(line.startswith("[OK] Theme: ") for line in lines)
    assert not [line for line in win.logged if "Theme" in line]  # nothing for a toast


# ----------------------------------------------------------- the page bar
def test_the_page_bar_judges_its_room_again_after_a_font_change(qapp, monkeypatch):
    """The names' height follows the font: a bar judged with the first font
    stayed as it was until its size changed."""
    monkeypatch.setattr(page_bar.PageBar, "_names_fit", lambda self: True)  # (the room, not the names' widths)
    bar = page_bar.PageBar()
    bar.set_pages([(key, QIcon(), key.title(), "blue") for key in ("shell", "controls", "files", "apps")],
                  "shell")
    bar.set_device(QIcon(), "Pixel 8 Pro on the desk, a long name")
    normal = bar._standard_height()
    bar.resize(page_bar.STANDARD_WIDTH, normal + 4)
    bar.show()
    try:
        _pump(qapp, lambda: False, 0.05)
        assert not bar.icons_only()
        font = QFont(bar.font())
        font.setPointSize(font.pointSize() * 4)
        bar.setFont(font)  # (no resize: only the font)
        assert bar._standard_height() > normal + 4
        # (judged again: the device's name at the head no longer fits; the
        # pages keep their names, see the next test)
        _pump(qapp, lambda: bar._lean, 1.0)
        assert bar._lean and "Pixel 8 Pro" not in bar.head.text() and bar.height() == normal + 4
        bar.setFont(QFont())
        _pump(qapp, lambda: not bar._lean, 1.0)
        assert not bar._lean and not bar.icons_only() and "Pixel 8 Pro" in bar.head.text()
    finally:
        bar.close()
        bar.deleteLater()


def test_the_page_bar_judges_its_room_once_shown(qapp, monkeypatch):
    monkeypatch.setattr(page_bar.PageBar, "_names_fit", lambda self: True)  # (the room, not the names' widths)
    bar = page_bar.PageBar()
    bar.set_pages([("shell", QIcon(), "Terminal", "green")], "shell")
    bar.resize(page_bar.STANDARD_WIDTH, 20)
    bar._check_room()  # too low, before its window had its size
    assert bar.icons_only()
    bar.setGeometry(0, 0, page_bar.STANDARD_WIDTH, 500)
    bar.show()
    try:
        _pump(qapp, lambda: not bar.icons_only(), 1.0)
        assert not bar.icons_only()
    finally:
        bar.close()
        bar.deleteLater()


# --------------------------------------------------- the device actions
@pytest.fixture
def tab(qapp):
    widget = _tab(qapp)
    _connect(widget, _Device())
    widget.resize(1100, 700)
    widget.show()
    qapp.processEvents()
    yield widget
    _close(qapp, widget)


def _where_actions_go(tab):
    """In the controls card's title row while the controls show, else at the
    top right of the page (as _place_device_actions puts them)."""
    title = tab._controls_title()
    stack, actions = tab._content_stack, tab._device_actions
    hint = actions.sizeHint()
    if title is None:
        return "top right", actions.geometry().y() == 5
    row = title.mapTo(stack, title.rect().topLeft())
    return "title row", actions.geometry().y() == row.y() + max(0, (title.height() - hint.height()) // 2)


def test_the_device_actions_follow_the_controls_as_they_fold_and_come_back(tab, qapp):
    """Remote Control folds its controls (too narrow, Maximize view, Hide
    controls) without the page area changing size: the actions stayed where
    the controls' title row had been, over the screen."""
    tab.inner.setCurrentWidget(tab.combo_view)
    view = tab.combo_view
    _pump(qapp, lambda: False, 0.2)
    assert _where_actions_go(tab) == ("title row", True)
    view.set_controls_visible(False)
    _pump(qapp, lambda: _where_actions_go(tab) == ("top right", True), 1.0)
    assert _where_actions_go(tab) == ("top right", True)
    view.set_controls_visible(True)
    _pump(qapp, lambda: _where_actions_go(tab) == ("title row", True), 1.0)
    assert _where_actions_go(tab) == ("title row", True)
    actions = tab._device_actions.geometry()
    screen = view.screen_card.geometry().translated(view.screen_card.parentWidget().mapTo(
        tab._content_stack, view.screen_card.parentWidget().rect().topLeft()))
    # never over the screen card's picture: right of it, or above its toolbar
    assert actions.left() >= screen.right() - 2 or actions.bottom() <= screen.top() + 40


def test_the_device_actions_are_placed_again_when_a_card_moves(tab, qapp):
    tab.inner.setCurrentWidget(tab.combo_view)
    _pump(qapp, lambda: False, 0.2)
    placed = []
    real = tab._place_device_actions
    tab._place_device_actions = lambda: (placed.append(1), real())
    card = tab._action_cards[1]
    for kind in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide):
        tab.eventFilter(card, QEvent(kind))
    _pump(qapp, lambda: bool(placed), 1.0)
    assert len(placed) == 1  # once for the burst


def test_the_page_names_outlast_the_device_name_at_the_head(qapp, monkeypatch):
    """With 1.2.0's larger text the device's name at the head took three lines,
    and at 930 x 522 the page list fell back to icons alone (it showed names in
    1.1.2): too low for both, the head gives up the name (the tab shows it)
    before the pages give up theirs."""
    monkeypatch.setattr(page_bar.PageBar, "_names_fit", lambda self: True)  # (the room, not the names' widths)
    bar = page_bar.PageBar()
    bar.set_pages([(key, QIcon(), key.title(), "blue") for key in ("shell", "logcat", "files", "controls")],
                  "shell")
    bar.set_device(QIcon(), "Google Pixel 8 Pro")
    full, lean = bar._standard_height(), bar._standard_height(with_name=False)
    assert lean < full
    bar.show()
    try:
        for height, names, head_name in ((full + 2, True, True), ((full + lean) // 2, True, False),
                                         (lean - 4, False, False)):
            bar.resize(page_bar.STANDARD_WIDTH, height)
            _pump(qapp, lambda: False, 0.05)
            assert (not bar.icons_only()) == names, height
            assert ("Google Pixel 8 Pro" in bar.head.text()) == head_name, height
    finally:
        bar.close()
        bar.deleteLater()


def test_controls_folded_in_a_view_wide_enough_come_back_once_laid_out(tab, qapp):
    """The fold was judged at a resize only: one before the controls could
    measure themselves left them folded in a view wide enough for both
    (Remote Control at 930 x 522 with 1.2.0's larger text)."""
    tab.inner.setCurrentWidget(tab.combo_view)
    view = tab.combo_view
    _pump(qapp, lambda: False, 0.2)
    need = view.needed_width()
    assert need and view.width() >= need
    width = view.width()
    view._narrow_hides_controls = True  # (as a stale judgement left it)
    view._sync_controls()  # hides them, and queues the layout pass
    assert not view.controls_card.isVisible()
    # the layout pass, with no resize since, judges again: they come back
    _pump(qapp, lambda: view.controls_card.isVisible(), 1.0)
    assert view.controls_card.isVisible() and not view._narrow_hides_controls
    assert view.width() == width


def test_page_names_show_only_where_they_fit(qapp):
    """A name wider than its button was cut ("Terminal" needed 102 px of 58 in
    the test platform's wide font): the list shows icons alone then, as it
    does where it is too narrow or too low."""
    bar = page_bar.PageBar()
    bar.set_pages([("apps", QIcon(), "Apps", "blue")], "apps")
    bar.resize(page_bar.STANDARD_WIDTH, 600)
    bar.show()
    try:
        _pump(qapp, lambda: False, 0.05)
        assert bar.icons_only() == (not bar._names_fit())
        bar.set_pages([("shell", QIcon(), "A page with a name far too long for any button", "green")],
                      "shell")
        _pump(qapp, lambda: False, 0.05)
        assert not bar._names_fit() and bar.icons_only()
    finally:
        bar.close()
        bar.deleteLater()
