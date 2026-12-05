"""ADB Central PySide6 desktop GUI.

    from adbcentral.gui.app import main
    main()

Or run ``adbcentral-gui`` after installing the ``gui`` extra, or
``python -m adbcentral.gui``.
"""

from __future__ import annotations

import warnings

# Disconnecting a signal that has no connections: PySide6 warns and goes on,
# where PyQt5 raised TypeError (which the code catches). Not a fault either way.
warnings.filterwarnings("ignore", message=r"Failed to disconnect", category=RuntimeWarning)


def main():
    from .app import main as _main

    return _main()
