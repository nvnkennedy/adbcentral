"""The Quick row above the Android terminal: one-click commands, the user's own
list, hidden or shown, and nothing taken from a small window.  Headless; a
made-up device, no adb."""
import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QToolButton  # noqa: E402

from test_adb_processes import _close, _connect, _Device, _pump, _tab  # noqa: E402
from test_console_notices import ANDROID, _android, _out, _render, _type  # noqa: E402
from adbcentral.gui import fileutil, quick_commands, settings  # noqa: E402


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings, "_DIR", str(tmp_path))


@pytest.fixture
def toasts(monkeypatch):
    said = []
    monkeypatch.setattr(fileutil, "activity_toast",
                        lambda _parent, text, **kwargs: said.append((text, kwargs.get("detail"))))
    return said


@pytest.fixture
def widget(qapp, monkeypatch):
    shell = _android(qapp, monkeypatch)
    shell.sent = []
    shell._write = lambda data: shell.sent.append(data) or True
    shell._show_banner_and_prompt()
    _render(shell.term)
    yield shell
    shell.close_panel()


# ------------------------------------------------------------------ the list
def test_the_list_is_kept_as_rows(tmp_path):
    rows = [{"name": "Disk", "command": "df -h"}, {"name": "", "command": "ps -A"}]
    quick_commands.save({quick_commands.COMMANDS_KEY: rows})
    assert quick_commands.commands() == rows
    stored = json.loads((tmp_path / "settings.json").read_text("utf-8"))
    assert stored["terminal_quick_commands"] == rows
    settings.get("terminal_quick_commands")[0]["name"] = "changed"  # a copy: not the settings
    assert quick_commands.commands() == rows
    settings.update({"term_font_size": 12})  # another save keeps them
    assert quick_commands.commands() == rows


def test_a_list_edited_by_hand_is_cleaned():
    assert quick_commands.clean([
        "ls", {"command": "  "}, {"command": "a\nb"}, {"name": None, "command": "id"}, 7,
    ]) == [{"name": "", "command": "a b"}, {"name": "", "command": "id"}]
    assert quick_commands.clean("no list") == []


def test_a_host_program_can_set_both():
    from adbcentral.gui import settings_api

    fields = {f["key"]: f for s in settings_api._sections() for f in s["fields"]}
    assert fields["terminal_quick_row"]["type"] == "bool"
    table = fields["terminal_quick_commands"]
    assert [f["key"] for f in table["list_fields"]] == ["name", "command"]
    kept, problem = settings_api.check_value(table, [{"name": "", "command": "df -h"}])
    assert problem is None and kept == [{"name": "", "command": "df -h"}]


# ------------------------------------------------------------------- running
def test_a_click_runs_the_command_in_the_shell(widget):
    button = next(b for b in widget.quick_row._buttons if b.text() == "df -h")
    button.click()
    _render(widget.term)
    assert widget.sent == [b"df -h\n"]
    assert f"{ANDROID}df -h\n" in widget.term.toPlainText()
    assert widget.term._history[-1] == "df -h"  # Up brings it back


def test_what_is_typed_already_stays_on_the_line(widget):
    _type(widget.term, "rm -r /sdcard/x")
    assert widget.run_quick_command("df -h")
    _render(widget.term)
    assert widget.sent == [b"df -h\n"]  # never joined with it
    assert widget.term._line == "rm -r /sdcard/x"


def test_a_running_command_never_gets_it_as_input(widget, toasts):
    assert widget.run_quick_command("logcat")
    _out(widget.term, "a line\nanother")
    del widget.sent[:]
    assert not widget.run_quick_command("df -h")
    assert widget.sent == [] and "busy" in toasts[-1][0]


def test_a_closed_shell_says_how_to_bring_it_back(widget, toasts):
    widget.term.set_alive(False)
    assert not widget.run_quick_command("df -h")
    assert widget.sent == [] and "Shift+R" in toasts[-1][1]


# ------------------------------------------------------------------- the row
def _row(qapp, width):
    row = quick_commands.QuickRow()
    row.resize(width, row.HEIGHT)
    row.show()
    _pump(qapp, lambda: False, 0.05)
    return row


def test_commands_without_room_are_in_the_menu_at_the_end(qapp):
    row = _row(qapp, 2000)
    try:
        assert all(b.isVisible() for b in row._buttons) and not row.btn_rest.isVisible()
        row.resize(420, row.HEIGHT)
        _pump(qapp, lambda: False, 0.05)
        shown = [b.text() for b in row._buttons if b.isVisible()]
        rest = [a.text() for a in row.btn_rest.menu().actions()]
        assert row.btn_rest.isVisible() and rest
        assert shown + rest == [r["command"] for r in quick_commands.commands()]
        for button in row.findChildren(QToolButton):
            if button.isVisible():
                assert button.width() >= button.minimumSizeHint().width() or button.maximumWidth() < 40
                assert row.rect().contains(button.geometry())
        ran = []
        row.run.connect(ran.append)
        row.btn_rest.menu().actions()[-1].trigger()
        assert ran == ["ip addr"]
    finally:
        row.close()


def test_an_edit_and_hide_reach_every_open_terminal(qapp):
    one, two = _row(qapp, 900), _row(qapp, 900)
    try:
        quick_commands.save({quick_commands.COMMANDS_KEY: [{"name": "Top & tail", "command": "top"}]})
        assert [b.text() for b in one._buttons] == [b.text() for b in two._buttons] == ["Top && tail"]
        one.btn_hide.click()
        assert not one.wanted() and not two.wanted() and not quick_commands.shown()
    finally:
        one.close()
        two.close()


def test_a_low_terminal_hides_the_row_and_the_menu_keeps_the_commands(qapp):
    tab = _tab(qapp)
    try:
        _connect(tab, _Device())
        tab.resize(1200, 700)
        tab.show()
        shell = tab.shell.android_widget
        _pump(qapp, lambda: shell.quick_row.isVisible(), 1.0)
        assert shell.quick_row.isVisible()
        least = shell.minimumSizeHint()
        shell.quick_row.hide()
        assert shell.minimumSizeHint().height() == least.height()  # it asks for nothing
        shell._place_quick_row()
        tab.resize(1200, 300)
        _pump(qapp, lambda: not shell.quick_row.isVisible(), 1.0)
        assert not shell.quick_row.isVisible() and shell.quick_row.wanted()
        menu = shell.btn_quick.menu()
        shell._fill_quick_menu(menu)
        texts = [a.text() for a in menu.actions() if a.text()]
        assert texts[:2] == ["getprop", "logcat -d -t 200"]
        show = next(a for a in menu.actions() if a.isCheckable())
        assert show.isChecked()
        show.setChecked(False)  # hidden for good, until asked for again
        tab.resize(1200, 700)
        _pump(qapp, lambda: False, 0.1)
        assert not shell.quick_row.isVisible()
        shell._fill_quick_menu(menu)
        next(a for a in menu.actions() if a.isCheckable()).setChecked(True)
        assert shell.quick_row.isVisible()
    finally:
        _close(qapp, tab)


# ---------------------------------------------------------------- the dialog
def test_the_dialog_edits_the_list(qapp):
    dialog = quick_commands.QuickCommandsDialog(quick_commands.commands())
    try:
        dialog.show()
        table = dialog.table
        table.selectRow(0)
        assert not dialog.btn_up.isEnabled() and dialog.btn_down.isEnabled()
        dialog.btn_down.click()  # getprop second
        dialog.btn_remove.click()  # and gone
        dialog.btn_add.click()
        editor = table.indexWidget(table.currentIndex()) or qapp.focusWidget()
        table.item(table.currentRow(), 0).setText("Uptime")
        table.item(table.currentRow(), 1).setText("uptime")
        assert editor is not None
        dialog.btn_add.click()  # an empty row is no command
        rows = dialog.commands()
        assert {"name": "Uptime", "command": "uptime"} in rows and len(rows) == 6
        assert "getprop" not in [r["command"] for r in rows]
        dialog.btn_defaults.click()
        assert dialog.commands() == settings.DEFAULTS["terminal_quick_commands"]
    finally:
        dialog.close()
        dialog.deleteLater()
