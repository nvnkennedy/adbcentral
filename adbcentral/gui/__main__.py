"""Enable ``python -m adbcentral.gui`` (as ``adbcentral-gui``: on Windows the GUI
runs as ADBCentral.exe, see :mod:`adbcentral.launcher`)."""

from ..cli import launch_gui

if __name__ == "__main__":
    raise SystemExit(launch_gui())
