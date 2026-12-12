"""One text size for every terminal and Logcat view, however it is changed."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog

from adbcentral.gui import console, logcat_view, main_window, settings as settings_mod


@pytest.fixture
def saved(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_mod, "_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings_mod, "_cache", None)
    later = []
    monkeypatch.setattr(settings_mod, "set_later", lambda key, value, **_k: later.append((key, value)))
    return later


@pytest.fixture
def views(qapp, saved):
    terminal = console.AnsiConsole(send_fn=lambda _data: None)
    log = logcat_view._ZoomEdit()
    log.set_font_size(11)
    yield terminal, log
    terminal.deleteLater()
    log.deleteLater()


def _sizes(views):
    return views[0].font_size(), views[1].font().pointSize()


def test_a_terminal_opens_at_11_pt(views):
    assert _sizes(views) == (11, 11)


def test_a_zoom_in_either_view_reaches_both(views, saved):
    terminal, log = views
    terminal.bump_font(2)
    assert _sizes(views) == (13, 13)
    log._bump(-1)
    assert _sizes(views) == (12, 12)
    assert saved == [("term_font_size", 13), ("term_font_size", 12)]


@pytest.mark.parametrize("which", [0, 1])
def test_ctrl_0_goes_back_to_the_default_size(views, saved, which):
    views[0].bump_font(4)
    press = QKeyEvent(QEvent.KeyPress, Qt.Key_0, Qt.ControlModifier)
    QApplication.sendEvent(views[which], press)
    assert _sizes(views) == (11, 11)
    assert saved[-1] == ("term_font_size", 11)


def test_a_host_programs_change_reaches_terminals_and_logcat(views):
    class Window:
        _layout_actions = {}

    main_window.MainWindow.apply_settings_live(Window(), {"term_font_size": 15}, {})
    assert _sizes(views) == (15, 15)


def test_the_settings_dialog_reaches_open_terminals(views, monkeypatch):
    class Dialog:
        def __init__(self, *_a):
            pass

        def exec(self):
            return QDialog.Accepted

        def changed_settings(self):
            return {"term_font_size": 16}

    monkeypatch.setattr(main_window, "SettingsDialog", Dialog, raising=False)

    class Window:
        _apply_theme = _log = staticmethod(lambda *_a, **_k: None)

    main_window.MainWindow.show_settings(Window())
    assert _sizes(views) == (16, 16)
