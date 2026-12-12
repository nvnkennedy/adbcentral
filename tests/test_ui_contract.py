"""What ADB Central shares with Shell Central, its sister tool: the same
sizes, themes and keys.  Shell Central's tests hold the same values, so a change
here is made there too."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QAction, QKeySequence, QShortcut

from adbcentral.gui import settings as settings_mod, settings_api, theme

TEXT_SIZE_PT = 11  # (Ctrl+0 goes back to it)
THEMES = {"dark": ("Black", "#000000"), "light": ("White", "#ffffff")}
# key -> what it does in both tools
WINDOW_KEYS = ("Ctrl+N", "Ctrl+T", "Ctrl+W", "Ctrl+Return", "Ctrl+B", "F11", "F1")
CATEGORIES = ["Appearance", "Terminal", "Logs and saving", "Startup"]
LABELS = {"theme": "Theme", "layout": "Layout", "term_font": "Terminal font",
          "term_font_size": "Terminal font size",
          "duplicate_device_action": "A saved target that is open"}


def test_the_text_size_of_terminals_and_logs():
    assert settings_mod.DEFAULTS["term_font_size"] == TEXT_SIZE_PT


def test_there_are_two_themes_black_and_white():
    assert {key: (theme.THEME_LABELS[key], theme.palette(key)["win"])
            for key in theme.THEMES} == THEMES


def test_shared_settings_have_the_same_names():
    fields = {field["key"]: field["label"]
              for section in settings_api.settings_schema()["sections"]
              for field in section["fields"]}
    assert {key: fields[key] for key in LABELS} == LABELS


def test_the_settings_categories_in_their_order(qapp, tmp_path, monkeypatch):
    """(Screen and Tools are ADB Central's own.)"""
    from adbcentral.gui.settings_dialog import SettingsDialog

    monkeypatch.setattr(settings_mod, "_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings_mod, "_cache", None)
    dialog = SettingsDialog()
    try:
        shown = [dialog.nav.item(row).text() for row in range(dialog.nav.count())]
        assert [name for name in shown if name not in ("Screen", "Tools")] == CATEGORIES
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_the_windows_keys(qapp, tmp_path, monkeypatch):
    from test_small_slot import _host_window

    window = _host_window(tmp_path, monkeypatch)
    try:
        keys = {shortcut.key().toString() for shortcut in window.findChildren(QShortcut)}
        for action in window.findChildren(QAction):
            keys |= {key.toString() for key in action.shortcuts()}
        assert {QKeySequence(key).toString() for key in WINDOW_KEYS} - keys == set()
    finally:
        window.close()
        window.deleteLater()
