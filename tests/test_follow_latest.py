"""Every log and output view follows its newest line, and a "↓ Latest"
button says when it does not: the app log, Logcat and the Android terminal.

At the bottom the view follows and the button is off ("Showing the newest
line").  Scrolled up, the view stays where it is while lines come in, and the
button is on with the count of new lines; a click goes to the newest line and
follows again.  Headless (Qt offscreen); no device."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui.follow_latest import LABEL, TIP_FOLLOWING, TIP_PAUSED  # noqa: E402


def _following(button):
    return (not button.isEnabled() and button.text() == LABEL
            and button.toolTip() == TIP_FOLLOWING and button.is_following())


def _check_follows(qapp, view, button, add):
    """*add(n)* adds n lines to *view*; *button* is its Latest button."""
    view.resize(400, 120)
    view.show()
    add(200)
    qapp.processEvents()
    bar = view.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    assert _following(button)
    bar.setValue(0)  # the user scrolls up to read
    qapp.processEvents()
    assert button.isEnabled() and button.text() == LABEL and button.toolTip() == TIP_PAUSED
    add(3)
    qapp.processEvents()
    assert bar.value() == 0  # not pulled away from what is being read
    assert button.text() == f"{LABEL} (+3)"
    button.click()
    qapp.processEvents()
    assert bar.value() == bar.maximum() and _following(button)
    add(5)
    qapp.processEvents()
    assert bar.value() == bar.maximum() and _following(button)


def test_the_app_log_follows_and_says_when_it_does_not(qapp):
    from adbcentral.gui.log_panel import LogPanel

    panel = LogPanel()
    count = [0]

    def add(n):
        for _ in range(n):
            count[0] += 1
            panel.append(f"[INFO] line {count[0]}")

    try:
        _check_follows(qapp, panel.view, panel.latest, add)
    finally:
        panel.close()
        panel.deleteLater()


def test_logcat_follows_and_says_when_it_does_not(qapp):
    from adbcentral.gui.logcat_view import LogcatPanel

    panel = LogcatPanel(None)
    count = [0]

    def add(n):
        lines = []
        for _ in range(n):
            count[0] += 1
            lines.append(f"12-21 10:00:00.000  100  100 I Tag: line {count[0]}")
        panel._draw_lines(lines)

    try:
        _check_follows(qapp, panel.view, panel.btn_latest, add)
        assert panel.btn_pause.text() == "Pause"  # (Pause is another thing)
    finally:
        panel.close()
        panel.deleteLater()


def test_the_terminal_has_latest_instead_of_follow_output(qapp):
    from PySide6.QtWidgets import QPushButton

    from adbcentral.gui.device_tab import _AndroidShellWidget

    from test_android_shell_lifecycle import _Handler

    widget = _AndroidShellWidget(_Handler(), device_name="mock", info={"kind": "phone"},
                                 autostart=False)
    try:
        labels = [b.text() for b in widget.findChildren(QPushButton)]
        assert "Follow output" not in labels and LABEL in labels
        term = widget.term

        def add(n):
            term._echo("line\n" * n)
            term._drain_tick()

        _check_follows(qapp, term, widget.btn_latest, add)
        assert term._follow_latest is True  # (it comes back at its newest line)
        term.verticalScrollBar().setValue(0)
        qapp.processEvents()
        assert term._follow_latest is False
    finally:
        widget.close()
        widget.deleteLater()


def test_a_new_filter_or_clear_follows_again_and_counts_nothing(qapp):
    """Lines drawn again for a filter are no new lines (traps another
    reader found: +N counted the redraw, and a view left at its bottom
    stayed paused)."""
    from adbcentral.gui.log_panel import LogPanel

    panel = LogPanel()
    panel.resize(400, 120)
    panel.show()
    try:
        for i in range(200):
            panel.append(f"[INFO] line {i}")
        qapp.processEvents()
        panel.view.verticalScrollBar().setValue(0)
        panel.append("[WARNING] a new one")
        qapp.processEvents()
        assert panel.latest.text() == f"{LABEL} (+1)"
        panel.level_box.setCurrentIndex(panel.level_box.count() - 1)  # (another filter)
        qapp.processEvents()
        assert _following(panel.latest) and panel.latest.new_lines() == 0
        panel.view.verticalScrollBar().setValue(0)
        panel._clear()
        qapp.processEvents()
        assert _following(panel.latest)
    finally:
        panel.close()
        panel.deleteLater()


@pytest.mark.parametrize("shown", [True, False])
def test_a_view_at_its_line_limit_keeps_following(qapp, shown):
    """The top lines go as new ones come: the view follows on, shown or
    behind another tab."""
    from adbcentral.gui.log_panel import LogPanel

    panel = LogPanel()
    panel.view.setMaximumBlockCount(40)
    panel.resize(400, 120)
    if shown:
        panel.show()
    try:
        for i in range(300):
            panel.append(f"[INFO] line {i}")
            if i % 50 == 0:
                qapp.processEvents()
        qapp.processEvents()
        panel.show()
        qapp.processEvents()
        bar = panel.view.verticalScrollBar()
        assert _following(panel.latest) and bar.value() == bar.maximum()
        assert panel.view.toPlainText().rstrip().endswith("line 299")
    finally:
        panel.close()
        panel.deleteLater()


def test_a_terminal_made_taller_follows_again(qapp):
    """Scrolled up a little, then the window grows: the lines come back into
    view, the offset clamps to the end, and the terminal follows again."""
    from adbcentral.gui.device_tab import _AndroidShellWidget

    from test_android_shell_lifecycle import _Handler

    widget = _AndroidShellWidget(_Handler(), device_name="mock", info={"kind": "phone"},
                                 autostart=False)
    widget.ensure_started = lambda: None  # (shown for its size only: no shell is opened)
    try:
        term = widget.term
        widget.resize(600, 300)
        widget.show()
        term._echo("line\n" * 40)
        qapp.processEvents()
        bar = term.verticalScrollBar()
        bar.setValue(bar.maximum() - 6)
        qapp.processEvents()
        assert not widget.btn_latest.is_following()
        widget.resize(600, 1400)  # (all of it fits now)
        qapp.processEvents()
        assert widget.btn_latest.is_following() and not widget.btn_latest.isEnabled()
        term._echo("more\n" * 80)
        qapp.processEvents()
        assert bar.value() == bar.maximum() and widget.btn_latest.is_following()
    finally:
        widget.close()
        widget.deleteLater()


def test_one_wheel_notch_up_in_a_terminal_pauses_it(qapp):
    """The terminal's own follow check allows 2 lines: 3 up (a wheel notch)
    is reading, and new output must not pull the view back down."""
    from adbcentral.gui.device_tab import _AndroidShellWidget

    from test_android_shell_lifecycle import _Handler

    widget = _AndroidShellWidget(_Handler(), device_name="mock", info={"kind": "phone"},
                                 autostart=False)
    widget.ensure_started = lambda: None  # (shown for its size only: no shell is opened)
    try:
        term = widget.term
        widget.resize(600, 300)
        widget.show()
        term._echo("line\n" * 200)
        qapp.processEvents()
        bar = term.verticalScrollBar()
        bar.setValue(bar.maximum() - 3)
        qapp.processEvents()
        assert not widget.btn_latest.is_following()
        where = bar.value()
        term._echo("more\n" * 5)
        qapp.processEvents()
        assert bar.value() == where
    finally:
        widget.close()
        widget.deleteLater()
