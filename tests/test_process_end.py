"""The GUI process ends without a crash, whatever still waits to be deleted."""
import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Widgets whose deleteLater() nobody carries out any more: the event loop has
# ended.  Their buttons' signals are connected to Python.  (SetErrorMode: no
# Windows error dialog and no crash record for this one.)
_CHILD = """
import faulthandler, os, sys
if os.name == "nt":
    import ctypes
    ctypes.windll.kernel32.SetErrorMode(0x0002)
faulthandler.enable()
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget
from adbcentral.gui import app as gui_app
app = QApplication([])
class Card(QWidget):
    answered = Signal(object)
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        for n in range(6):
            button = QPushButton("x"); box.addWidget(button)
            button.clicked.connect(lambda _c=False, v=n: self.answered.emit(v))
cards = [Card() for _ in range(5)]
for card in cards:
    card.deleteLater()
sys.stdout = open(1, "w", buffering=65536, closefd=False)
print("LAST LINE")
gui_app._exit_now(7)
"""


def test_widgets_that_still_wait_to_be_deleted_crash_nothing(tmp_path):
    env = dict(os.environ, PYTHONPATH=ROOT, QT_QPA_PLATFORM="offscreen")
    done = subprocess.run([sys.executable, "-c", _CHILD], env=env, cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=120)
    assert "violation" not in done.stderr and "Segmentation" not in done.stderr, done.stderr[:600]
    assert (done.returncode, done.stdout.strip()) == (7, "LAST LINE")
