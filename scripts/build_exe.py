#!/usr/bin/env python
"""
Build the ADB Central GUI (PySide6) into a Windows app of its own with its
icon, using PyInstaller, and zip it.

    pip install "adbcentral[gui]" pyinstaller
    python scripts/build_exe.py

Output:
    dist/ADBCentral/                     the app: ADBCentral.exe and _internal/
    dist/ADBCentral-<version>-win64.zip  that folder zipped, for the GitHub release
    adbcentral/bin/adbcentral-gui.zip    the same zip, for the wheel: in a Python
                                         without PySide6, adbcentral.bundled unpacks
                                         it once per version to
                                         %LOCALAPPDATA%\\ADB Central\\app-<version>\\

The app is one folder, never one file: a one-file exe unpacks Python and Qt to
the temporary folder and loads them from there on every start, and antivirus
programs report that as a threat.  Nothing is packed (UPX) either.

Run from the repo root so the spec finds adbcentral/.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "adbcentral-gui.spec"
APP_DIR = ROOT / "dist" / "ADBCentral"
EXE_NAME = "ADBCentral.exe"
WHEEL_ZIP = ROOT / "adbcentral" / "bin" / "adbcentral-gui.zip"


def version() -> str:
    text = (ROOT / "adbcentral" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if match is None:
        raise RuntimeError("Could not read ADB Central's version.")
    return match.group(1)


def release_zip_path(ver: str | None = None) -> Path:
    """The zip for the GitHub release page."""
    return ROOT / "dist" / f"ADBCentral-{ver or version()}-win64.zip"


def zip_app(folder: Path, out: Path) -> None:
    """The one-folder app as a zip: its files at the zip's top level
    (ADBCentral.exe and _internal/), in a fixed order; written beside *out* and
    renamed over it, so a stopped build never leaves half a zip there."""
    if not (folder / EXE_NAME).is_file():
        raise SystemExit(f"{folder} has no {EXE_NAME}: build it first.")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        # in the order of their names as the zip has them, on any system
        files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
        for name in sorted(files):
            archive.write(files[name], name)
    os.replace(tmp, out)


def main(argv=None) -> int:
    try:
        import PyInstaller  # noqa
    except ImportError:
        sys.exit("PyInstaller is required: pip install pyinstaller")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(SPEC)]
    print("Running:", " ".join(str(c) for c in cmd))
    rc = subprocess.call(cmd, cwd=str(ROOT))
    if rc != 0:
        return rc
    release = release_zip_path()
    zip_app(APP_DIR, release)
    zip_app(APP_DIR, WHEEL_ZIP)
    print(f"\nDone. The app: {APP_DIR.relative_to(ROOT)}\\{EXE_NAME}; zipped: "
          f"{release.relative_to(ROOT)} and {WHEEL_ZIP.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
