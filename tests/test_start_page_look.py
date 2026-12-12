"""The start page's card is one surface, whatever lies on it."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from adbcentral.gui import theme
from adbcentral.gui.welcome import WelcomeScreen


@pytest.mark.parametrize("name", ["dark", "light"])
def test_the_shortcuts_lie_on_the_card(qapp, name):
    theme.apply_to_app(qapp, name)

    class Window(QWidget):
        def __getattr__(self, _name):  # the tiles' actions
            return lambda *_a: None

    window = Window()
    page = WelcomeScreen(window)
    page.resize(1400, 1400)
    page.show()
    for _ in range(5):
        qapp.processEvents()
    keys = page._keys
    assert keys.isVisible()
    card = page.findChild(QWidget, "welcomeCard")
    picture = page.grab().toImage()
    ratio = picture.devicePixelRatio()

    def colour(widget, point):
        at = widget.mapTo(page, point)
        return picture.pixelColor(round(at.x() * ratio), round(at.y() * ratio))

    # the gap above its heading: nothing but background there
    assert colour(keys, QPoint(keys.width() // 2, 6)) == QColor(theme.palette(name)["panel"])
    assert colour(card, QPoint(card.width() // 2, 6)) == QColor(theme.palette(name)["panel"])
    page.close()
    page.deleteLater()


def test_the_shortcuts_are_drawn_as_keys(qapp):
    """The keys both tools share (test_ui_contract.py), each in a drawn key."""
    from PySide6.QtWidgets import QLabel

    page = WelcomeScreen(QWidget())
    caps = [label.text() for label in page.findChildren(QLabel, "keyCap")]
    names = [label.text() for label in page.findChildren(QLabel, "keyName")]
    assert dict(zip(caps, names)) == {
        "Ctrl+N": "Save a target", "Ctrl+T": "New session", "Ctrl+B": "Sessions",
        "F11": "Work area", "Shift+R": "Reconnect a closed shell", "Ctrl+Wheel": "Text size"}
    page.deleteLater()


def test_the_keys_go_first_then_the_second_lines(qapp):
    """Less room: first the shortcuts go, then the tiles' second lines, never
    the four tiles."""
    modes = [(mode["keys"], mode["compact"]) for mode in WelcomeScreen.MODES]
    assert modes[0] == (True, False)
    assert modes == sorted(modes, key=lambda mode: (not mode[0], mode[1]))
    assert all(not keys for keys, compact in modes if compact)
