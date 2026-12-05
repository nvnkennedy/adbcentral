"""A page toolbar that does not fit its row: the buttons' labels go first (the
icon stays, the label becomes its tooltip), and only if the icons do not fit
either do whole groups wrap, into rows as even as they can be.  Before, it
wrapped button by button and a single icon ended up on a row of its own."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QFrame, QPushButton, QWidget  # noqa: E402

from adbcentral.gui import icons  # noqa: E402
from adbcentral.gui.flowlayout import ToolbarFlowLayout  # noqa: E402


@pytest.fixture
def bar(qapp):
    host = QWidget()
    row = ToolbarFlowLayout(host, hspacing=6, vspacing=4)
    row.setContentsMargins(0, 0, 0, 0)

    def separator():
        line = QFrame()
        line.setObjectName("barSeparator")
        line.setFrameShape(QFrame.VLine)
        line.setFixedSize(1, 22)
        return line

    buttons = []
    for group in (("Pause", "Clear"), ("Level", "Filter"), ("Reconnect", "Follow", "Save")):
        if buttons:
            row.addWidget(separator())
        for name in group:
            button = QPushButton(name)
            button.setIcon(icons.icon("refresh", "green"))
            row.addWidget(button)
            buttons.append(button)
    host.full = sum(b.sizeHint().width() for b in buttons) + 200  # labels shown, separators
    host.show()
    host.buttons, host.row = buttons, row
    yield host
    host.deleteLater()


def _fit(host, width, qapp):
    host.resize(width, host.row.heightForWidth(width))
    host.row.setGeometry(host.rect())
    qapp.processEvents()
    tops = sorted({b.geometry().top() for b in host.buttons})
    return [[b for b in host.buttons if b.geometry().top() == top] for top in tops]


def _full_width(host):
    return host.full


def test_a_row_that_fits_keeps_every_label(bar, qapp):
    rows = _fit(bar, _full_width(bar), qapp)
    assert len(rows) == 1 and [b.text() for b in bar.buttons][:2] == ["Pause", "Clear"]


def test_labels_go_before_anything_wraps(bar, qapp):
    full = _full_width(bar)
    rows = _fit(bar, full - 260, qapp)
    assert len(rows) == 1  # the icons alone fit
    assert all(b.text() == "" for b in bar.buttons)
    assert bar.buttons[0].toolTip() == "Pause"  # its name is its tooltip


def test_whole_groups_wrap_evenly_and_no_button_is_alone(bar, qapp):
    rows = _fit(bar, 120, qapp)
    assert len(rows) >= 2
    assert all(len(row) >= 2 for row in rows)  # never one icon on a row of its own
    names = [[b.property("flowLabel") for b in row] for row in rows]
    for group in (["Pause", "Clear"], ["Level", "Filter"]):
        assert any(all(n in row for n in group) for row in names)  # a group stays together


def test_labels_come_back_when_there_is_room(bar, qapp):
    full = _full_width(bar)
    _fit(bar, full - 260, qapp)
    rows = _fit(bar, full, qapp)
    assert len(rows) == 1 and bar.buttons[0].text() == "Pause"
    assert bar.buttons[0].toolTip() == ""  # the tooltip it was given goes again


def test_a_separator_is_drawn_only_between_groups_on_one_row(bar, qapp):
    _fit(bar, 120, qapp)
    separators = [w for w in bar.findChildren(QFrame) if w.objectName() == "barSeparator"]
    tops = {b.geometry().top() for b in bar.buttons}
    for line in separators:
        g = line.geometry()
        if not bar.rect().intersects(g):
            continue  # where a row ends: out of sight
        same_row = [b for b in bar.buttons if b.geometry().top() <= g.center().y() <= b.geometry().bottom()]
        assert any(b.geometry().right() < g.left() for b in same_row)
        assert any(b.geometry().left() > g.right() for b in same_row)
    assert len(tops) >= 2
