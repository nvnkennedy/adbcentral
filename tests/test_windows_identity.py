"""ADB Central as its own app on Windows: pins, shortcuts and the window's
identity, and no program file of its own making.

Up to 1.1.2 the GUI ran in ADBCentral.exe, a copy of the interpreter whose icon
and version information ADB Central rewrote (adbcentral.launcher), and the
wheel carried a one-file exe that unpacked itself to the temporary folder on
every start.  Antivirus programs report both as a threat.  Now the GUI runs in
this Python's own pythonw.exe as it is installed (without PySide6: the bundled
one-folder app, test_bundled_exe), its window tells the taskbar what a pin
shows and starts, its shortcuts carry its app ID (adbcentral.winshell), and the
copies earlier versions made are handed over and removed."""

import ctypes
import json
import os
import struct
import subprocess
import sys
import types
from pathlib import Path

import pytest

from adbcentral import cli, launcher, winshell

windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows program files, COM and windows")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def own_home(tmp_path, monkeypatch):
    """A home of the test's own."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def _ico_sizes(path):
    with open(path, "rb") as fh:
        data = fh.read()
    _reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert kind == 1 and count
    return sorted(struct.unpack_from("<B", data, 6 + 16 * i)[0] or 256 for i in range(count))


# ------------------------------------------------------------------ icons
def test_the_icon_comes_dark_and_light_in_every_size():
    for name in ("icon.ico", "icon-light.ico"):
        assert _ico_sizes(winshell.asset(name)) == [16, 24, 32, 48, 64, 128, 256], name


def test_the_icon_for_the_taskbar_is_a_lasting_copy_of_its_mode(own_home):
    dark, light = winshell.icon_file(False), winshell.icon_file(True)
    assert dark.startswith(str(own_home)) and light.startswith(str(own_home))
    with open(dark, "rb") as a, open(winshell.asset("icon.ico"), "rb") as b:
        assert a.read() == b.read()
    with open(light, "rb") as a, open(winshell.asset("icon-light.ico"), "rb") as b:
        assert a.read() == b.read()
    with open(dark, "wb") as fh:
        fh.write(b"stale")  # an older icon: brought up to date
    winshell.icon_file(False)
    with open(dark, "rb") as a, open(winshell.asset("icon.ico"), "rb") as b:
        assert a.read() == b.read()


def test_the_taskbar_mode_is_read_from_windows(monkeypatch):
    values = {"SystemUsesLightTheme": 1}

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def query(_key, name):
        if name not in values:
            raise FileNotFoundError(2, "no such value")
        return values[name], 4  # REG_DWORD

    fake = types.SimpleNamespace(HKEY_CURRENT_USER=0, OpenKey=lambda *_a: Key(), QueryValueEx=query)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    assert winshell.taskbar_is_light() is True
    values["SystemUsesLightTheme"] = 0
    assert winshell.taskbar_is_light() is False
    values.clear()  # Windows 10 before the setting existed: a dark taskbar
    assert winshell.taskbar_is_light() is False


def test_the_taskbar_mode_is_read_from_windows(monkeypatch):
    values = {"SystemUsesLightTheme": 1}

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def query(_key, name):
        if name not in values:
            raise FileNotFoundError(2, "no such value")
        return values[name], 4  # REG_DWORD

    fake = types.SimpleNamespace(HKEY_CURRENT_USER=0, OpenKey=lambda *_a: Key(), QueryValueEx=query)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    assert winshell.taskbar_is_light() is True
    values["SystemUsesLightTheme"] = 0
    assert winshell.taskbar_is_light() is False
    values.clear()  # Windows 10 before the setting existed: a dark taskbar
    assert winshell.taskbar_is_light() is False


# ------------------------------------------- no program file of its own
def _package_sources():
    for path in (ROOT / "adbcentral").rglob("*.py"):
        yield path, path.read_text(encoding="utf-8")


def test_nothing_rewrites_a_program_file_or_copies_the_interpreter():
    """Rewriting pythonw.exe's resources broke its signature, and a renamed
    interpreter running a generated script from the profile folder is what
    antivirus programs report as a threat."""
    for path, text in _package_sources():
        for word in ("UpdateResource", "BeginUpdateResource", "EndUpdateResource"):
            assert word not in text, f"{path.name} rewrites a program file ({word})"
    launcher_text = (ROOT / "adbcentral" / "launcher.py").read_text(encoding="utf-8")
    assert "copy2" not in launcher_text and "pythonw.exe" not in launcher_text.split('"""', 2)[2]


def test_the_app_is_built_as_one_folder_never_packed():
    """A one-file exe unpacks Python and Qt to the temporary folder on every
    start; packed (UPX) program files look like malware.  Task Manager names
    the process after its FileDescription."""
    spec = (ROOT / "adbcentral-gui.spec").read_text(encoding="utf-8")
    assert "COLLECT(" in spec and "exclude_binaries=True" in spec
    assert "upx=True" not in spec and spec.count("upx=False") == 2
    assert "EXE_NAME = 'ADBCentral'" in spec
    assert "StringStruct('FileDescription', 'ADB Central')" in spec
    assert "version=VERSION_INFO" in spec
    assert "'adbcentral/assets/icon-light.ico'" in spec  # the light taskbar's icon travels too
    build = (ROOT / "scripts" / "build_exe.py").read_text(encoding="utf-8")
    assert "--onefile" not in build and "onefile" not in spec.lower()


# ------------------------------------------------- how the GUI starts
def test_launch_gui_runs_the_gui_in_this_python(monkeypatch, own_home):
    """No copy of the interpreter is made or started: the GUI runs here."""
    pytest.importorskip("PySide6")
    import adbcentral.gui.app as app

    ran = []
    monkeypatch.setattr(app, "main", lambda argv=None: ran.append(list(argv or [])) or 0)
    monkeypatch.setattr(cli, "_prewarm_gui_adb_server", lambda: ran.append("prewarm"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("nothing is started"))
    assert cli.launch_gui(["--embed-into", "123", "--api-port", "0", "--handshake-file", "h.json"]) == 0
    assert ran == ["prewarm", ["--embed-into", "123", "--api-port", "0", "--handshake-file", "h.json"]]
    assert not os.path.exists(launcher.copies_root())


def test_python_m_adbcentral_gui_is_launch_gui():
    import adbcentral.gui.__main__ as entry

    assert entry.launch_gui is cli.launch_gui


def test_shortcuts_start_this_pythons_own_pythonw(monkeypatch):
    """Python's program file as it is installed, never a copy of it, nor
    pip's adbcentral-gui.exe stub."""
    from adbcentral import bundled

    folder = os.path.join(os.sep, "Python")  # (a path of this system's own kind)
    pythonw = os.path.join(folder, "pythonw.exe")
    monkeypatch.setattr(launcher, "has_qt", lambda: True)
    monkeypatch.setattr(cli, "windowless_python", lambda: pythonw)
    assert cli._resolve_gui_target() == (pythonw, "-m adbcentral gui", folder)
    assert cli._resolve_gui_target(build=False) == cli._resolve_gui_target()
    # without PySide6, the bundled app through -m adbcentral.bundled (its version's)
    monkeypatch.setattr(launcher, "has_qt", lambda: False)
    monkeypatch.setattr(bundled, "available", lambda: True)
    assert cli._resolve_gui_target() == (pythonw, "-m adbcentral.bundled", folder)
    monkeypatch.setattr(bundled, "available", lambda: False)
    assert cli._resolve_gui_target()[1] == "-m adbcentral gui"


# -------------------------------- the copies earlier versions left behind
def _old_copy(home, name="py311-0123456789", running=False):
    """A renamed interpreter as 1.1.2 made them."""
    folder = Path(launcher.copies_root()) / name
    (folder / "bin").mkdir(parents=True)
    (folder / "bin" / "ADBCentral.exe").write_bytes(b"MZ")
    (folder / "bin" / "python311.dll").write_bytes(b"MZ")
    (folder / "pyvenv.cfg").write_text("home = C:\\Python\n", encoding="utf-8")
    (folder / "Lib" / "site-packages").mkdir(parents=True)
    return folder


def test_an_old_copy_is_known_as_one(own_home):
    copy = _old_copy(own_home)
    assert launcher.is_old_copy(str(copy / "bin" / "ADBCentral.exe"))
    assert launcher.is_old_copy(str(Path(launcher.staged_root()) / "adbcentral-gui-1.1.2-37711830.exe"))
    assert launcher.is_old_copy("C:\\Temp\\adbcentral-gui-3.1.0-21.exe")  # (the temp folder, up to 3.1.0)
    assert not launcher.is_old_copy("D:\\Tools\\ADBCentral\\ADBCentral.exe")  # the app, unzipped
    assert not launcher.is_old_copy("C:\\Python\\pythonw.exe")
    assert not launcher.is_old_copy("")


def test_old_copies_are_removed_once_nothing_starts_them(own_home, monkeypatch):
    first, second, third = (_old_copy(own_home, name) for name in ("py311-a", "py311-b", "py311-c"))
    staged = Path(launcher.staged_root())
    staged.mkdir(parents=True)
    old_exe, half = staged / "adbcentral-gui-1.1.2-37711830.exe", staged / "adbcentral-gui-1.1.2-37711830.exe.42.new"
    for path in (old_exe, half):
        path.write_bytes(b"MZ")
    (Path(launcher.copies_root()) / "notes.txt").write_text("not a copy", encoding="utf-8")
    busy = str(third / "bin" / "ADBCentral.exe")
    monkeypatch.setattr(launcher, "_in_use", lambda path: os.path.normcase(path) == os.path.normcase(busy))
    removed = launcher.retire([str(second / "bin" / "ADBCentral.exe")])  # a pin still starts the second
    assert sorted(removed) == sorted([str(first), str(old_exe), str(half)])
    assert not first.exists() and second.exists() and third.exists()  # the third is running
    assert not staged.exists()  # emptied, then removed
    monkeypatch.setattr(launcher, "_in_use", lambda path: False)
    assert sorted(launcher.retire([])) == sorted([str(second), str(third)])
    assert sorted(os.listdir(launcher.copies_root())) == ["notes.txt"]
    assert launcher.retire([]) == []


def test_an_old_copy_hands_its_start_to_the_real_python(monkeypatch, tmp_path):
    """An old ADBCentral.exe started by a pin runs its generated script, which
    calls run_branded: the GUI starts in the real Python, and the copy ends."""
    started = []

    class Proc:
        pass

    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw)) or Proc())
    assert launcher.run_branded(["--embed-into", "7"], str(tmp_path)) == 0
    (cmd, kw), = started
    assert cmd[0] == sys.executable and cmd[1] == "-c" and cmd[2] == launcher._HAND_OVER
    assert cmd[-2:] == ["--embed-into", "7"]
    assert kw["stdin"] == subprocess.DEVNULL
    assert launcher.run_branded(["--probe"], str(tmp_path)) == 1  # never taken for a working copy
    assert len(started) == 1


def test_the_hand_over_runs_this_adbcentral_in_the_real_python(tmp_path):
    """A source checkout goes first on the path, as python main.py has it; an
    installed ADB Central is taken from where the interpreter finds it."""
    root = tmp_path / "checkout"
    (root / "adbcentral").mkdir(parents=True)
    (root / "adbcentral" / "__init__.py").write_text("")
    (root / "adbcentral" / "cli.py").write_text(
        "import json, sys\n"
        "def launch_gui(argv):\n"
        "    print(json.dumps({'argv': argv, 'path': sys.path, 'file': __file__}))\n"
        "    return 7\n")

    def hand_over(**env):
        env = dict({k: v for k, v in os.environ.items() if k != "PYTHONPATH"}, **env)
        # -S: without its site folders this Python has no ADB Central of its own
        # that a wrong path could start in place of the stand-in
        out = subprocess.run([sys.executable, "-S", "-c", launcher._HAND_OVER, str(root), "-style", "fusion"],
                             capture_output=True, text=True, timeout=60, cwd=str(tmp_path), env=env)
        assert out.returncode == 7, out.stderr
        return json.loads(out.stdout)

    seen = hand_over()
    assert seen["argv"] == ["-style", "fusion"] and seen["path"][0] == str(root)
    assert os.path.dirname(seen["file"]) == str(root / "adbcentral")
    seen = hand_over(PYTHONPATH=str(root))  # on the interpreter's own path, as an installed one is
    assert seen["path"].count(str(root)) == 1 and os.path.dirname(seen["file"]) == str(root / "adbcentral")



# ------------------------------------------------------ shortcut upkeep
def test_an_out_of_date_shortcut_is_refreshed_quietly(monkeypatch, tmp_path):
    made = []
    desk, start = tmp_path / "desk.lnk", tmp_path / "start.lnk"
    for path in (desk, start):
        path.write_text("lnk")
    monkeypatch.setattr(cli, "_shortcut_paths", lambda name="ADB Central": [
        ("desktop", str(desk), lambda n: made.append("desktop") or True),
        ("start menu", str(start), lambda n: made.append("start menu") or True)])
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(cli, "_resolve_gui_target", lambda build=True: ("C:\\Python\\pythonw.exe", "-m adbcentral gui", "C:\\Python"))
    monkeypatch.setattr(cli, "_shortcut_icon", lambda: "C:\\i\\dark.ico")
    monkeypatch.setattr(cli, "_shortcut_blocker", lambda: None)
    current = {"target": "C:\\Python\\pythonw.exe", "args": "-m adbcentral gui", "icon": "C:\\i\\dark.ico",
               "app_id": winshell.APP_ID}
    infos = {str(desk): dict(current), str(start): dict(current, target="C:\\Python\\Scripts\\adbcentral-gui.exe")}
    monkeypatch.setattr(winshell, "read_shortcut", lambda path: infos.get(path))
    assert cli.ensure_shortcuts() == {}  # refreshed, not reported
    assert made == ["start menu"]
    made.clear()
    infos[str(start)] = dict(current, app_id=None)  # a pin of it would show beside the window
    cli.ensure_shortcuts()
    assert made == ["start menu"]
    made.clear()
    infos[str(start)] = dict(current, icon="C:\\i\\light.ico")  # the other mode's icon
    cli.ensure_shortcuts()
    assert made == ["start menu"]
    made.clear()
    infos[str(start)] = dict(current)
    infos[str(desk)] = None  # unreadable: not ours to judge
    assert cli.ensure_shortcuts() == {} and made == []
    infos[str(start)] = dict(current, args="")
    monkeypatch.setattr(cli, "_shortcut_blocker", lambda: "runs another copy")
    assert cli.ensure_shortcuts() == {} and made == []  # never while blocked


# ------------------------------------------------- Windows: the real things
def _window():
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    return user32, user32.CreateWindowExW(0, "STATIC", "adbcentral-test", 0, 0, 0, 10, 10,
                                          None, None, None, None)


@windows_only
def test_a_window_tells_the_taskbar_what_a_pin_shows_and_starts():
    user32, hwnd = _window()
    try:
        command = winshell.command_line("C:\\Program Files\\Python\\pythonw.exe", "-m adbcentral gui")
        assert command == '"C:\\Program Files\\Python\\pythonw.exe" -m adbcentral gui'
        assert winshell.set_window_identity(hwnd, command, "C:\\t\\icon.ico")
        assert winshell.window_identity(hwnd) == {
            "ID": winshell.APP_ID, "RelaunchCommand": command,
            "RelaunchDisplayNameResource": "ADB Central", "RelaunchIconResource": "C:\\t\\icon.ico,0"}
    finally:
        user32.DestroyWindow(hwnd)


@windows_only
def test_a_pins_command_never_exceeds_what_windows_keeps(tmp_path):
    """A pin's command holds 255 characters: a longer path goes in its 8.3
    form, and a command that still won't fit sets the app ID alone."""
    deep = tmp_path / ("folder with a long name " * 5).strip() / "bin"  # under MAX_PATH
    deep.mkdir(parents=True)
    exe = deep / "pythonw.exe"
    exe.write_bytes(b"MZ")
    line = winshell.command_line(str(exe), "-m adbcentral gui")
    assert len(line) <= 255 or len(winshell.short_path(str(exe))) > 240  # 8.3 names can be off
    user32, hwnd = _window()
    try:
        assert not winshell.set_window_identity(hwnd, "C:\\" + "x" * 300, "C:\\t\\icon.ico")
        assert winshell.window_identity(hwnd)["ID"] == winshell.APP_ID
    finally:
        user32.DestroyWindow(hwnd)


@windows_only
def test_shortcuts_carry_the_app_id_and_keep_it_when_their_icon_follows_the_mode(tmp_path):
    ours, older, other = (str(tmp_path / n) for n in ("ours.lnk", "older.lnk", "other.lnk"))
    assert winshell.write_shortcut(ours, sys.executable, "-m adbcentral gui", str(tmp_path),
                                   str(tmp_path / "dark.ico"), "ADB Central")
    info = winshell.read_shortcut(ours)
    assert info == {"target": sys.executable, "args": "-m adbcentral gui", "workdir": str(tmp_path),
                    "icon": str(tmp_path / "dark.ico"), "app_id": winshell.APP_ID}
    # an earlier ADB Central's, without the app ID, and somebody else's
    launcher_exe = tmp_path / "Scripts" / "adbcentral-gui.exe"
    launcher_exe.parent.mkdir()
    launcher_exe.write_bytes(b"MZ")
    assert winshell.write_shortcut(older, str(launcher_exe), "", str(tmp_path), str(tmp_path / "dark.ico"),
                                   "ADB Central", app_id=None)
    assert winshell.read_shortcut(older)["app_id"] is None
    assert winshell.write_shortcut(other, sys.executable, "", str(tmp_path), str(tmp_path / "dark.ico"),
                                   "Other", app_id="Someone.Else")

    light = str(tmp_path / "light.ico")
    changed = winshell.sync_shortcut_icons(light, [ours, older, other])
    assert sorted(changed) == sorted([ours, older])
    assert winshell.read_shortcut(ours) == dict(info, icon=light)  # the app ID stays
    assert winshell.read_shortcut(older)["icon"] == light
    assert winshell.read_shortcut(other)["icon"] == str(tmp_path / "dark.ico")
    assert winshell.sync_shortcut_icons(light, [ours, older]) == []  # already


@windows_only
@windows_only
def test_a_shortcut_to_an_old_copy_is_pointed_at_what_starts_adbcentral(own_home, monkeypatch):
    """A pin or a shortcut that starts a copy an earlier version made (a
    renamed interpreter, a copy of the wheel's one-file exe) is pointed at
    what starts ADB Central now, keeping its app ID and icon; then the copies
    go.  Anything else is left alone."""
    monkeypatch.setattr(winshell, "notify_changed", lambda paths: None)
    tmp_path = own_home
    icon = str(tmp_path / "dark.ico")
    copy = _old_copy(own_home)
    staged = Path(launcher.staged_root())
    staged.mkdir(parents=True)
    old_exe = staged / "adbcentral-gui-1.1.2-37711830.exe"
    old_exe.write_bytes(b"MZ")
    gone = str(tmp_path / "temp" / "adbcentral-gui-3.1.0-20.exe")
    pythonw = str(tmp_path / "Python" / "pythonw.exe")
    os.makedirs(os.path.dirname(pythonw))
    Path(pythonw).write_bytes(b"MZ")
    renamed, one_file, dead, unzipped, other = (str(tmp_path / n) for n in (
        "renamed.lnk", "one-file.lnk", "dead.lnk", "unzipped.lnk", "other.lnk"))
    assert winshell.write_shortcut(renamed, str(copy / "bin" / "ADBCentral.exe"), "-m adbcentral_launch",
                                   str(copy), icon, "ADB Central")
    assert winshell.write_shortcut(one_file, str(old_exe), "", str(staged), icon, "ADB Central")
    assert winshell.write_shortcut(dead, gone, "--x", str(tmp_path), icon, "ADB Central")
    assert winshell.write_shortcut(unzipped, str(tmp_path / "Tools" / "ADBCentral.exe"), "",
                                   str(tmp_path), icon, "ADB Central")  # the app from GitHub: not a copy
    assert winshell.write_shortcut(other, str(tmp_path / "gone" / "notepad.exe"), "", str(tmp_path), icon,
                                   "Other", app_id="Someone.Else")
    before = {path: winshell.read_shortcut(path) for path in (unzipped, other)}

    # what starts ADB Central is itself such a copy: nothing to point at
    assert winshell.revive_shortcuts([renamed], str(old_exe), "", str(staged)) == []
    paths = [renamed, one_file, dead, unzipped, other]
    changed = winshell.revive_shortcuts(paths, pythonw, "-m adbcentral gui", os.path.dirname(pythonw))
    assert changed == [renamed, one_file, dead]
    for path in changed:  # its app ID and icon stay
        assert winshell.read_shortcut(path) == {"target": pythonw, "args": "-m adbcentral gui",
                                                "workdir": os.path.dirname(pythonw), "icon": icon,
                                                "app_id": winshell.APP_ID}
    assert {path: winshell.read_shortcut(path) for path in before} == before
    assert winshell.revive_shortcuts(paths, pythonw, "-m adbcentral gui", os.path.dirname(pythonw)) == []

    # cli's upkeep does the same for the pins and the Desktop and Start-menu
    # shortcuts, and then removes the copies nothing starts any more
    assert winshell.write_shortcut(renamed, str(copy / "bin" / "ADBCentral.exe"), "-m adbcentral_launch",
                                   str(copy), icon, "ADB Central")
    monkeypatch.setattr(cli, "_shortcut_paths", lambda name="ADB Central": [])
    monkeypatch.setattr(cli, "_resolve_gui_target", lambda build=True: (pythonw, "-m adbcentral gui",
                                                                         os.path.dirname(pythonw)))
    assert cli._revive_shortcuts([renamed, other]) == [renamed]
    assert not copy.exists() and not old_exe.exists()


def test_a_pin_made_of_a_window_is_found_beside_the_pinned_shortcuts(tmp_path, monkeypatch):
    """A pin of a shortcut is kept in User Pinned\\TaskBar.  Of a window whose
    app ID no Start-menu shortcut has, Windows makes a shortcut of its own in
    a folder under ImplicitAppShortcuts: there a pin of ADB Central's window
    never followed the taskbar's mode, and stayed on a copy of the exe that
    was gone."""
    pinned = tmp_path / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned"
    of_shortcuts, of_windows = pinned / "TaskBar", pinned / "ImplicitAppShortcuts"
    for folder in (of_shortcuts, of_windows / "58dc9c9c4a87b968", of_windows / "d356105fac5527ef"):
        folder.mkdir(parents=True)
    wanted = [of_shortcuts / "ADBCentral.lnk", of_windows / "58dc9c9c4a87b968" / "ADBCentral.lnk",
              of_windows / "d356105fac5527ef" / "Other.LNK"]
    for path in wanted + [of_shortcuts / "desktop.ini", of_windows / "notes.txt",
                          of_windows / "58dc9c9c4a87b968" / "desktop.ini"]:
        path.write_bytes(b"")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert sorted(winshell.pinned_shortcuts()) == sorted(str(path) for path in wanted)
    monkeypatch.setenv("APPDATA", str(tmp_path / "no-such-profile"))
    assert winshell.pinned_shortcuts() == []


def test_adbcentrals_shortcuts_are_known_with_or_without_the_app_id():
    known = winshell.is_adbcentral_shortcut
    assert known({"app_id": winshell.APP_ID, "target": "C:\\anything.exe"})
    assert known({"target": "C:\\Users\\u\\.adbcentral\\launcher\\py311-x\\bin\\ADBCentral.exe"})
    assert known({"target": "C:\\Python\\Scripts\\adbcentral-gui.exe"})
    assert known({"target": "D:\\Downloads\\ADBCentral-3.0.0-win64.exe"})
    assert known({"target": "C:\\Python\\pythonw.exe", "args": "-m adbcentral gui"})
    assert not known({"target": "C:\\Python\\pythonw.exe", "args": "-m idlelib"})
    assert not known({"target": "C:\\Windows\\notepad.exe", "app_id": "Other.App"})
