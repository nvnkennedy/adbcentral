"""The program copies earlier versions left behind, and their retirement.

Up to 1.1.2 the GUI ran as ADBCentral.exe: a copy of this Python's pythonw.exe
in ``~/.adbcentral/launcher/<environment>/bin/``, beside copies of the Python
DLLs, whose icon and version information ADB Central rewrote so Task Manager
would name it.  Rewriting a signed program file breaks its signature, and a
renamed interpreter that runs a generated script from the profile folder is
what antivirus programs report as a threat; so was the copy of the wheel's
one-file exe in ``~/.adbcentral/gui/``, which unpacked itself to the temporary
folder on every start.  The GUI now runs in this Python's own pythonw.exe, as
it is installed (or, without PySide6, as the bundled app: :mod:`bundled`).

What is left here: an old copy started by a pin or a shortcut hands the start
over to the real Python (:func:`run_branded`, which the copy's generated script
calls), and :func:`retire` removes the copies once nothing starts them.
"""

from __future__ import annotations

import ntpath
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Iterable, List

from .config import user_path

_BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
_STAGED = re.compile(r"adbcentral-gui-[^-]+-\d+\.exe(\.\d+\.new)?", re.IGNORECASE)  # 1.1.2's copies of the one-file exe


def has_qt() -> bool:
    """Whether this Python has PySide6 (found, not imported): without it the
    GUI is the bundled app."""
    import importlib.util

    try:
        return importlib.util.find_spec("PySide6") is not None
    except (ImportError, ValueError):
        return False


def copies_root() -> str:
    """``~/.adbcentral/launcher``: the renamed interpreters of 1.1.2 and earlier."""
    return user_path("launcher")


def staged_root() -> str:
    """``~/.adbcentral/gui``: the copies of the wheel's one-file exe of 1.1.2 and earlier."""
    return user_path("gui")


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([_norm(path), _norm(folder)]) == _norm(folder)
    except ValueError:  # another drive
        return False


def is_old_copy(path: str) -> bool:
    """Whether *path* is one of the program copies earlier versions made: a
    pin or a shortcut that starts one is pointed at what starts ADB Central now."""
    if not path:
        return False
    name = ntpath.basename(path)  # (a shortcut's target: a Windows path everywhere)
    if _STAGED.fullmatch(name):
        return True
    return name.lower() == "adbcentral.exe" and _inside(path, copies_root())


def _in_use(exe: str) -> bool:
    try:
        os.close(os.open(exe, os.O_WRONLY | os.O_APPEND))
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def retire(still_started: Iterable[str] = ()) -> List[str]:
    """Remove the old program copies (see the module's text) that are not
    running and that none of *still_started* (the programs pins and shortcuts
    start) is in.  Returns the folders and files removed."""
    keep = [p for p in still_started if p]
    removed: List[str] = []
    root = copies_root()
    try:
        names = os.listdir(root)
    except OSError:
        names = []
    for name in names:
        home = os.path.join(root, name)
        if not os.path.isdir(home) or not os.path.isfile(os.path.join(home, "pyvenv.cfg")):
            continue  # not a copy
        if any(_inside(p, home) for p in keep):
            continue
        bin_dir = os.path.join(home, "bin")
        try:
            programs = [os.path.join(bin_dir, n) for n in os.listdir(bin_dir) if n.lower().endswith(".exe")]
        except OSError:
            programs = []
        if any(_in_use(p) for p in programs):
            continue
        shutil.rmtree(home, ignore_errors=True)
        if not os.path.exists(home):
            removed.append(home)
    try:
        if os.path.isdir(root) and not os.listdir(root):
            os.rmdir(root)
    except OSError:
        pass
    staged = staged_root()
    # (up to 3.1.0 of the old name the copies went to the temporary folder)
    for folder in dict.fromkeys((staged, tempfile.gettempdir())):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if not _STAGED.fullmatch(name) or any(_norm(p) == _norm(path) for p in keep) or _in_use(path):
                continue
            try:
                os.remove(path)
                removed.append(path)
            except OSError:
                pass
    try:
        if os.path.isdir(staged) and not os.listdir(staged):
            os.rmdir(staged)
    except OSError:
        pass
    return removed


# Runs in the real interpreter: launch_gui of the ADB Central that the old copy
# was made for (a source checkout goes first on the path, as python main.py has it).
_HAND_OVER = (
    "import os, sys\n"
    "root = sys.argv.pop(1)\n"
    "if os.path.normcase(root) not in [os.path.normcase(os.path.abspath(p)) for p in sys.path if p]:\n"
    "    sys.path.insert(0, root)\n"
    "from adbcentral.cli import launch_gui\n"
    "sys.exit(launch_gui(sys.argv[1:]))\n"
)


def run_branded(argv: List[str], home: str) -> int:
    """What an old ADBCentral.exe does now (its generated script calls this,
    with ``sys.executable`` set back to the real interpreter): start the GUI
    in the real Python, as ``adbcentral-gui`` does, and end.  The GUI then
    points the pins and shortcuts that started the copy at itself and removes
    the copy."""
    if list(argv[:1]) == ["--probe"]:
        return 1  # never a working copy again
    import adbcentral

    root = os.path.dirname(os.path.dirname(os.path.abspath(adbcentral.__file__)))
    options = dict(cwd=os.path.dirname(sys.executable) or None, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    cmd = [sys.executable, "-c", _HAND_OVER, root] + [str(a) for a in argv]
    for flags in ((_BREAKAWAY, 0) if os.name == "nt" else (0,)):
        try:
            subprocess.Popen(cmd, creationflags=flags, **options)
            return 0
        except OSError:
            continue
    return 1
