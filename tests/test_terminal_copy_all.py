"""Copy all, next to Copy in every terminal (Android shell, PowerShell,
Command Prompt): the terminal's whole history goes to the clipboard, the
part kept on disk too, not only what is on screen."""
import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def shells(qapp):
    from adbcentral.gui.device_tab import ShellPanel

    panel = ShellPanel(None, device_name="phone")
    yield panel
    for widget in (panel.android_widget, panel.ps_widget, panel.cmd_widget):
        try:
            widget.term.close_archive()
        except Exception:
            pass
    panel.deleteLater()
    qapp.processEvents()


def test_every_terminal_has_copy_all_next_to_copy(shells):
    from PySide6.QtWidgets import QPushButton

    for widget in (shells.android_widget, shells.ps_widget, shells.cmd_widget):
        names = [b.accessibleName() for b in widget.findChildren(QPushButton) if b.accessibleName()]
        assert names.index("Copy all") == names.index("Copy") + 1
        assert widget.btn_copy_all.toolTip().startswith("Copy all")


def test_copy_all_copies_the_whole_history(shells, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from adbcentral.gui import fileutil

    said = []
    monkeypatch.setattr(fileutil, "activity_toast", lambda parent, message, **k: said.append(message))
    widget = shells.android_widget
    term = widget.term
    term._sb._MEMORY_LIMIT = 64  # most of it goes to disk, as a long session's does
    lines = [f"line {i}" for i in range(400)]
    term.feed(("\r\n".join(lines) + "\r\n").encode())
    while term._inq:
        term._drain_tick()
    widget._copy_all_output()
    copied = QApplication.clipboard().text()
    assert "line 0" in copied and "line 399" in copied
    assert said and said[-1].startswith("Copied all")


def test_a_history_too_big_for_the_clipboard_offers_save(qapp, monkeypatch):
    """Hours of logcat: Copy all built gigabytes on the window's thread."""
    from PySide6.QtWidgets import QApplication

    from adbcentral.gui import device_tab, fileutil
    from adbcentral.gui.device_tab import ShellPanel

    panel = ShellPanel(None, device_name="phone")
    shown = []
    try:
        widget = panel.android_widget
        monkeypatch.setattr(widget.term._sb, "history_bytes",
                            lambda: device_tab._COPY_ALL_MAX_BYTES + 1)
        monkeypatch.setattr(widget.term._sb, "full_text",
                            lambda: (_ for _ in ()).throw(AssertionError("built anyway")))
        monkeypatch.setattr(fileutil, "activity_toast",
                            lambda parent, message, **k: shown.append((message, k)))
        QApplication.clipboard().setText("before")
        widget._copy_all_output()
        assert QApplication.clipboard().text() == "before"
        assert shown and "too big" in shown[0][0] and shown[0][1]["level"] == "warning"
    finally:
        panel.close_panel()
        panel.deleteLater()
