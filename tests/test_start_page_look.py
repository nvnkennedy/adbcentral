"""The start page's card is one surface, whatever lies on it."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from adbcentral.gui import theme
from adbcentral.gui.welcome import WelcomeScreen


@pytest.mark.parametrize("name", ["dark", "light"])
def test_getting_started_lies_on_the_card(qapp, name):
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
    hints = page._hints
    assert hints.isVisible()
    card = page.findChild(QWidget, "welcomeCard")
    picture = page.grab().toImage()
    ratio = picture.devicePixelRatio()

    def colour(widget, point):
        at = widget.mapTo(page, point)
        return picture.pixelColor(round(at.x() * ratio), round(at.y() * ratio))

    # the gap above its heading: nothing but background there
    assert colour(hints, QPoint(hints.width() // 2, 6)) == QColor(theme.palette(name)["panel"])
    assert colour(card, QPoint(card.width() // 2, 6)) == QColor(theme.palette(name)["panel"])
    page.close()
    page.deleteLater()
