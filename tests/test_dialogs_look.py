"""The connect / target dialogs as desktop dialogs (1.1.2): a header with the
title and one line on what the dialog is for, aligned forms, the action as
the default button with Cancel beside it at one size (Enter and Esc), no
blank spin-arrow boxes, only the fields the chosen connection needs, Pair in
one dialog that checks what is typed, and what a Wi-Fi search found as a list
with Connect or Pair.  Before, Cancel was bare text beside a filled Connect,
the port fields showed two empty boxes, Save a target showed all three
connections at once (two greyed), Pair was two text prompts and Discover a
Yes / No box."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QAbstractSpinBox, QDialog, QFormLayout, QWidget  # noqa: E402

import cutcheck  # noqa: E402
from adbcentral.gui import connect_dialog, dialog_parts, theme  # noqa: E402
from adbcentral.gui.session_dialog import SessionDialog  # noqa: E402


@pytest.fixture(autouse=True)
def no_scans(monkeypatch):
    monkeypatch.setattr(connect_dialog._ScanThread, "run", lambda self: None)
    monkeypatch.setattr(connect_dialog, "park_thread", lambda thread: None)


def _shown(qapp, dialog):
    dialog.show()
    for _ in range(3):
        qapp.processEvents()
    return dialog


def _closed(dialog):
    dialog.close()
    dialog.deleteLater()


def _field_lefts(dialog, forms):
    """Where each form's fields start, in the dialog."""
    lefts = set()
    for form in forms:
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.FieldRole)
            if item is None or not form.isRowVisible(row):
                continue
            widget = item.widget()
            if widget is None and item.layout() is not None and item.layout().count():
                widget = item.layout().itemAt(0).widget()
            if widget is not None and widget.isVisible():
                lefts.add(widget.mapTo(dialog, widget.rect().topLeft()).x())
    return lefts


def _check_buttons(dialog, action, cancel):
    assert action.isDefault() and action.property("role") == "ok"
    assert action.size() == cancel.size()  # one height, one width
    assert action.width() >= dialog_parts.BUTTON_WIDTH
    assert cancel.property("role") != "ghost"  # a button, not bare text
    footer = dialog.findChild(QWidget, "dialogFooter")
    assert footer is not None and action.mapTo(dialog, action.rect().bottomRight()).x() > (
        dialog.width() // 2)  # at the bottom right


def test_the_connect_dialog_is_a_proper_dialog(qapp):
    dlg = _shown(qapp, connect_dialog.ConnectDialog(None))
    try:
        assert dlg.windowTitle() == "Connect a device"
        assert dlg.head.title.text() == "Connect a device" and dlg.head.lead.text()
        _check_buttons(dlg, dlg.connect_btn, dlg.cancel_btn)
        heights = {}
        for page in range(3):
            dlg.mode.setCurrentIndex(page)
            qapp.processEvents()
            heights[page] = dlg.height()
            # the forms' fields start at one edge, the save box under them
            lefts = _field_lefts(dlg, (dlg._top_form, dlg._net_form, dlg._rem_form))
            lefts.add(dlg.save_chk.mapTo(dlg, dlg.save_chk.rect().topLeft()).x())
            assert len(lefts) == 1, (page, lefts)
            assert not cutcheck.cut_widgets(dlg), cutcheck.describe(cutcheck.cut_widgets(dlg))
        # each page as tall as it needs: the Network page's two fields no longer
        # sit over the device lists' height
        assert heights[1] < heights[0] and heights[1] < heights[2]
        for box in (dlg.net_port, dlg.rem_port):
            assert box.buttonSymbols() == QAbstractSpinBox.NoButtons
    finally:
        _closed(dlg)


def test_enter_connects_and_esc_cancels(qapp, monkeypatch):
    from PySide6.QtTest import QTest

    accepted = []
    dlg = _shown(qapp, connect_dialog.ConnectDialog(None))
    monkeypatch.setattr(dlg, "_accept", lambda: accepted.append(True))
    try:
        dlg.mode.setCurrentIndex(1)
        dlg.net_host.setCurrentText("10.0.0.7")
        dlg.net_host.lineEdit().setFocus()
        QTest.keyClick(dlg.net_host.lineEdit(), Qt.Key_Return)
        assert accepted == [True]
        QTest.keyClick(dlg, Qt.Key_Escape)
        assert dlg.result() == QDialog.Rejected and not dlg.isVisible()
    finally:
        _closed(dlg)


def test_save_a_target_shows_only_the_chosen_connection(qapp):
    dlg = _shown(qapp, SessionDialog(None))
    try:
        assert dlg.windowTitle() == "Save a target"
        _check_buttons(dlg, dlg.ok_btn, dlg.cancel_btn)
        fields = {0: (dlg.serial,), 1: (dlg.host, dlg.port),
                  2: (dlg.srv_host, dlg.srv_port, dlg.rserial)}
        for mode in range(3):
            dlg.mode.setCurrentIndex(mode)
            qapp.processEvents()
            for other, widgets in fields.items():
                for widget in widgets:
                    assert widget.isVisible() == (other == mode), (mode, widget)
            assert len(_field_lefts(dlg, (dlg._form,))) == 1
            assert not cutcheck.cut_widgets(dlg), cutcheck.describe(cutcheck.cut_widgets(dlg))
        for box in (dlg.port, dlg.srv_port):
            assert box.buttonSymbols() == QAbstractSpinBox.NoButtons
    finally:
        _closed(dlg)


def test_editing_a_target_keeps_its_fields(qapp):
    dlg = SessionDialog(None, existing={"name": "Bench", "type": "network",
                                        "host": "10.0.0.7", "port": 5556})
    try:
        assert dlg.windowTitle() == "Edit target"
        assert dlg.result_session() == {"name": "Bench", "type": "network", "host": "10.0.0.7",
                                        "port": 5556}
    finally:
        _closed(dlg)


def test_pair_asks_for_the_address_and_the_code_at_once(qapp):
    dlg = _shown(qapp, connect_dialog.PairDialog(None))
    try:
        assert dlg.windowTitle() == "Pair a device"
        _check_buttons(dlg, dlg.pair_btn, dlg.cancel_btn)
        assert not dlg.pair_btn.isEnabled()
        from PySide6.QtTest import QTest

        dlg.address.setText("10.0.0.7")
        QTest.keyClicks(dlg.code, "12a34567")  # digits only, six of them
        assert dlg.code.text() == "123456"
        assert dlg.pair_btn.isEnabled()
        dlg.accept()  # no port: it says so and stays open
        assert dlg.error.isVisible() and "port" in dlg.error.text() and dlg.isVisible()
        dlg.address.setText("10.0.0.7:37425")
        assert not dlg.error.isVisible()
        dlg.accept()
        assert dlg.result() == QDialog.Accepted
        assert dlg.target() == ("10.0.0.7", 37425) and dlg.pairing_code() == "123456"
    finally:
        _closed(dlg)


def test_pair_starts_on_the_code_when_the_address_is_known(qapp):
    dlg = _shown(qapp, connect_dialog.PairDialog(None, address="[fe80::1]:37425"))
    try:
        assert dlg.target() == ("fe80::1", 37425)
        assert dlg.focusWidget() is dlg.code
    finally:
        _closed(dlg)


FOUND = [{"service": "connect", "address": "10.0.0.7:41555", "host": "10.0.0.7",
          "port": 41555, "name": "adb-HU-1"},
         {"service": "pairing", "address": "10.0.0.9:37425", "host": "10.0.0.9",
          "port": 37425, "name": "adb-PH-2"}]


def test_discover_lists_what_it_found_with_connect_or_pair(qapp):
    dlg = _shown(qapp, connect_dialog.DiscoverDialog(None, FOUND))
    try:
        assert dlg.list.count() == 2 and "needs pairing" in dlg.list.item(1).text()
        assert dlg.action_btn.text() == "Connect" and dlg.close_btn.text() == "Close"
        _check_buttons(dlg, dlg.action_btn, dlg.close_btn)
        dlg.list.setCurrentRow(1)
        assert dlg.action_btn.text() == "Pair…"
        assert dlg.action_btn.size() == dlg.close_btn.size()
        dlg.accept()
        assert dlg.choice() == ("pair", FOUND[1])
    finally:
        _closed(dlg)
    dlg = _shown(qapp, connect_dialog.DiscoverDialog(None, FOUND))
    try:
        dlg.accept()
        assert dlg.choice() == ("connect", FOUND[0])
    finally:
        _closed(dlg)


def test_discover_with_nothing_found_offers_pairing(qapp):
    dlg = _shown(qapp, connect_dialog.DiscoverDialog(None, []))
    try:
        assert dlg.list is None and dlg.action_btn.text() == "Pair a device…"
        dlg.reject()
        assert dlg.choice() is None  # Close: nothing
    finally:
        _closed(dlg)


@pytest.mark.parametrize("theme_name", ["dark", "light"])
def test_every_dialog_shows_whole_in_both_themes(qapp, theme_name):
    theme.apply_to_app(qapp, theme_name)  # (conftest gives the look back)
    made = [connect_dialog.ConnectDialog(None), SessionDialog(None), connect_dialog.PairDialog(None),
            connect_dialog.DiscoverDialog(None, FOUND), connect_dialog.DiscoverDialog(None, [])]
    for dlg in made:
        _shown(qapp, dlg)
        try:
            issues = cutcheck.cut_widgets(dlg)
            assert not issues, f"{dlg.windowTitle()}:\n{cutcheck.describe(issues)}"
        finally:
            _closed(dlg)


def test_the_theme_draws_spin_buttons_and_clear_checkboxes(qapp):
    for name in ("dark", "light"):
        css = theme.stylesheet(name)
        c = theme.THEMES[theme.resolve_name(name)]
        # up / down buttons with chevrons (none were drawn: two empty boxes)
        for rule in ("QAbstractSpinBox::up-button", "QAbstractSpinBox::down-button",
                     "QAbstractSpinBox::up-arrow {", "QAbstractSpinBox::down-arrow {"):
            assert rule in css, rule
        assert 'QAbstractSpinBox[typed="true"]' in css
        # a checkbox's edge in the secondary text's colour, not the faint line's
        start = css.index("QCheckBox::indicator, QGroupBox::indicator {")
        assert f'border: 1px solid {c["dim"]}' in css[start:start + 200]


def test_the_main_window_pairs_a_device_a_search_found(qapp, monkeypatch):
    """Discover's Pair opens Pair with the device's pairing address in it."""
    from adbcentral.gui import main_window as mw

    asked = []

    class _Window:
        def pair_device(self, *_a, address=""):
            asked.append(address)

        def _open_session(self, session, name):
            asked.append(session)

    window = _Window()
    mw.MainWindow._act_on_discovered(window, ("pair", FOUND[1]))
    mw.MainWindow._act_on_discovered(window, ("pair", None))
    mw.MainWindow._act_on_discovered(window, ("connect", FOUND[0]))
    mw.MainWindow._act_on_discovered(window, None)
    assert asked == ["10.0.0.9:37425", "",
                     {"name": "10.0.0.7:41555", "type": "network", "host": "10.0.0.7",
                      "port": 41555}]
