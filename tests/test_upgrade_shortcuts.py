"""The first start after upgrading from 1.1.2 or earlier.

Up to 1.1.2 the Desktop and Start-menu shortcuts and a taskbar pin started a
program copy ADB Central had made: in a Python with PySide6, ADBCentral.exe, a
renamed copy of the interpreter in ``~/.adbcentral/launcher`` (its resources
rewritten); without PySide6, a copy of the wheel's one-file exe in
``~/.adbcentral/gui`` (up to 3.1 of the old name, in the temp folder).
Antivirus programs report such copies as a threat, and 1.2.0 makes none.

Whatever starts first after the upgrade, ADB Central starts (an old copy hands
the start over to the real Python), and that start leaves every shortcut and
the pin starting what starts ADB Central now, keeping their app ID and icon,
and removes the copies nothing starts any more.

The shortcuts are real ``.lnk`` files in folders of the test; the program
files are stand-ins that are never started.
"""
import json
import os
import subprocess
import sys
import tempfile
import types

import pytest

from adbcentral import bundled, cli, launcher, update, winshell

pytestmark = pytest.mark.skipif(os.name != "nt", reason="shortcut files and pins are Windows-only")

_STAGED = "adbcentral-gui-1.1.2-37711830.exe"
_TEMP_COPY = "adbcentral-gui-3.1.0-60109646.exe"


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A PC as 1.1.2 left it: ``links`` are the Desktop and Start-menu
    shortcuts and a taskbar pin, all starting the renamed interpreter."""
    home, temp, appdata = tmp_path / "home", tmp_path / "temp", tmp_path / "appdata"
    python, desk, programs = tmp_path / "Python", tmp_path / "Desktop", tmp_path / "Programs"
    pins = appdata / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar"
    for folder in (home, temp, python, desk, programs, pins):
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp))
    pythonw = python / "pythonw.exe"
    for path in (pythonw, python / "python.exe"):
        path.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "executable", str(pythonw))
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setattr(launcher, "has_qt", lambda: True)
    monkeypatch.setattr(cli, "_desktop_folder", lambda: str(desk))
    monkeypatch.setattr(cli, "_programs_folder", lambda: str(programs))
    monkeypatch.setitem(cli._JSON, "on", False)
    monkeypatch.setattr(update, "running_copy", lambda: {"same": True, "note": None})
    monkeypatch.setattr(winshell, "notify_changed", lambda paths: None)
    # the PowerShell fallback would write to the real Desktop and Start menu
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"started {a}"))
    # 1.1.2's renamed interpreter, and its copies of the one-file exe
    copy = home / ".adbcentral" / "launcher" / "py311-0123456789"
    (copy / "bin").mkdir(parents=True)
    renamed = copy / "bin" / "ADBCentral.exe"
    for path in (renamed, copy / "bin" / "python311.dll"):
        path.write_bytes(b"MZ")
    (copy / "pyvenv.cfg").write_text(f"home = {python}\n", encoding="utf-8")
    staged = home / ".adbcentral" / "gui" / _STAGED
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"MZ")
    temp_copy = temp / _TEMP_COPY
    temp_copy.write_bytes(b"MZ")
    links = {"desktop": str(desk / "ADB Central.lnk"), "start menu": str(programs / "ADB Central.lnk"),
             "pin": str(pins / "ADB Central.lnk")}
    icon = winshell.icon_file()
    for path in links.values():
        assert winshell.write_shortcut(path, str(renamed), "-m adbcentral_launch", str(copy), icon, "ADB Central")
    return types.SimpleNamespace(home=home, temp=temp, python=python, pythonw=str(pythonw), copy=copy,
                                 renamed=renamed, staged=staged, temp_copy=temp_copy, links=links, icon=icon,
                                 monkeypatch=monkeypatch)


def _starts(pc, *names):
    """What each of the shortcuts *names* (all of them by default) starts."""
    found = {name: winshell.read_shortcut(pc.links[name]) for name in names or pc.links}
    return {name: (info["target"], info["args"]) for name, info in found.items()}


def _gui_starts(pc, upkeep=True):
    """What the GUI does with the shortcuts as its window comes up: the
    taskbar's look at the pins (gui.taskbar), then its shortcut upkeep
    (unless turned off in Settings)."""
    cli._revive_shortcuts(winshell.pinned_shortcuts())
    if upkeep:
        assert cli.ensure_shortcuts() == {}  # quietly: nothing was missing


def test_one_start_repairs_the_shortcuts_and_the_pin_and_removes_the_copies(pc):
    old = (str(pc.renamed), "-m adbcentral_launch")
    assert _starts(pc) == {"desktop": old, "start menu": old, "pin": old}
    _gui_starts(pc)
    new = (pc.pythonw, "-m adbcentral gui")
    assert _starts(pc) == {"desktop": new, "start menu": new, "pin": new}
    for path in pc.links.values():  # pointed elsewhere, nothing else changed
        info = winshell.read_shortcut(path)
        assert info["app_id"] == winshell.APP_ID and info["icon"] == pc.icon
        assert info["workdir"] == str(pc.python)
    # no renamed interpreter, no copy of the one-file exe is left
    assert not os.path.exists(launcher.copies_root())
    assert not pc.staged.exists() and not pc.temp_copy.exists()
    before = {path: os.stat(path).st_mtime_ns for path in pc.links.values()}
    _gui_starts(pc)  # and they are right from then on: nothing is written again
    assert {path: os.stat(path).st_mtime_ns for path in pc.links.values()} == before


def test_with_shortcut_upkeep_turned_off_the_shortcuts_are_repaired_too(pc):
    """They are only pointed at what starts ADB Central: a shortcut that was
    removed is not made again."""
    os.remove(pc.links["desktop"])
    _gui_starts(pc, upkeep=False)
    new = (pc.pythonw, "-m adbcentral gui")
    assert not os.path.exists(pc.links["desktop"])
    assert _starts(pc, "start menu", "pin") == {"start menu": new, "pin": new}
    assert not pc.copy.exists()


def test_a_copy_still_running_stays_until_a_later_start(pc):
    """The old ADBCentral.exe that handed this start over may not have ended
    yet: its folder is left for the next start."""
    pc.monkeypatch.setattr(launcher, "_in_use", lambda path: os.path.basename(path) == "ADBCentral.exe")
    _gui_starts(pc)
    assert pc.copy.exists()
    new = (pc.pythonw, "-m adbcentral gui")
    assert _starts(pc) == {"desktop": new, "start menu": new, "pin": new}
    pc.monkeypatch.setattr(launcher, "_in_use", lambda path: False)
    _gui_starts(pc)
    assert not pc.copy.exists()


def test_a_copy_a_shortcut_could_not_be_repaired_from_stays(pc):
    """A pin that could not be pointed elsewhere still starts the copy, so
    the copy stays (an old copy hands its start over)."""
    real = winshell.retarget_shortcut
    pc.monkeypatch.setattr(winshell, "retarget_shortcut",
                           lambda path, *a: False if path == pc.links["pin"] else real(path, *a))
    _gui_starts(pc, upkeep=False)
    assert _starts(pc, "pin") == {"pin": (str(pc.renamed), "-m adbcentral_launch")}
    assert pc.renamed.exists()
    assert not pc.staged.exists()  # (nothing starts those)


def test_the_old_copy_started_by_a_shortcut_hands_over_to_the_real_python(pc, monkeypatch):
    """The shortcut's ADBCentral.exe -m adbcentral_launch runs 1.1.2's
    generated script, which calls run_branded of the installed (new)
    ADB Central: adbcentral-gui's work starts in the real Python."""
    handed = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kwargs: handed.append(cmd) or object())
    assert launcher.run_branded([], str(pc.copy)) == 0
    (command,), root = handed, os.path.dirname(os.path.dirname(os.path.abspath(cli.__file__)))
    assert command == [sys.executable, "-c", launcher._HAND_OVER, root]


def test_adbcentral_shortcut_writes_shortcuts_that_open_the_app(pc, capsys):
    assert cli.create_shortcut([]) == 0
    assert "Created/refreshed" in capsys.readouterr().out
    new, old = (pc.pythonw, "-m adbcentral gui"), (str(pc.renamed), "-m adbcentral_launch")
    assert _starts(pc) == {"desktop": new, "start menu": new, "pin": old}  # (a pin is the GUI's)
    _gui_starts(pc)
    assert _starts(pc, "pin") == {"pin": new}


def test_without_pyside6_they_start_the_bundled_app_of_the_installed_version(pc, monkeypatch, tmp_path):
    """A Python without PySide6: its shortcuts and pin started a copy of the
    one-file exe.  The bundled app, unpacked and started by adbcentral-gui,
    points them at ``pythonw -m adbcentral.bundled`` of the Python that
    unpacked it (the app of whatever version is installed then)."""
    for path in pc.links.values():
        assert winshell.write_shortcut(path, str(pc.staged), "", str(pc.staged.parent), pc.icon, "ADB Central")
    assert winshell.write_shortcut(pc.links["pin"], str(pc.temp_copy), "", str(pc.temp), pc.icon, "ADB Central")
    monkeypatch.setattr(launcher, "has_qt", lambda: False)
    monkeypatch.setattr(bundled, "available", lambda: True)
    app = tmp_path / "local" / "ADB Central" / "app-9.9.9"
    app.mkdir(parents=True)
    (app / "ADBCentral.exe").write_bytes(b"MZ")
    (app / bundled.STAMP).write_text("{}", encoding="utf-8")
    (app / bundled.SOURCE).write_text(json.dumps({
        "python": str(pc.python / "python.exe"), "pythonw": pc.pythonw,
        "package": os.path.dirname(os.path.abspath(bundled.__file__))}), encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)  # the bundled app, running
    monkeypatch.setattr(sys, "executable", str(app / "ADBCentral.exe"))
    _gui_starts(pc)
    new = (pc.pythonw, "-m adbcentral.bundled")
    assert _starts(pc) == {"desktop": new, "start menu": new, "pin": new}
    assert not pc.staged.exists() and not pc.temp_copy.exists() and not pc.copy.exists()
