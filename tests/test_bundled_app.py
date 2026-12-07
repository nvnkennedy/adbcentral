"""The bundled Windows app (adbcentral/bundled.py): built as one folder, zipped
into the wheel, unpacked once per version to
%LOCALAPPDATA%\\ADB Central\\app-<version>\\, never run half-unpacked, a broken
one replaced; started where the GUI cannot run from source (a Python without
PySide6).  Up to 1.1.2 the wheel carried a one-file exe that unpacked itself
to the temporary folder on every start, which antivirus programs report as a
threat.  And scripts/release.py bundles the zip and refuses a wheel without it."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

from adbcentral import bundled, cli

ROOT = Path(__file__).resolve().parent.parent


def _script(name):
    spec = importlib.util.spec_from_file_location(f"adbcentral_{name}_script", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_exe = _script("build_exe")
windows_only = pytest.mark.skipif(os.name != "nt", reason="the bundled app is Windows-only")


def make_app(folder: Path, marker: bytes = b"MZ app") -> Path:
    """A one-folder app as PyInstaller lays it out (its contents stand in)."""
    (folder / "_internal" / "PySide6").mkdir(parents=True)
    (folder / "ADBCentral.exe").write_bytes(marker)
    (folder / "_internal" / "python311.dll").write_bytes(b"dll" * 1000)
    (folder / "_internal" / "PySide6" / "Qt6Core.dll").write_bytes(b"qt" * 1000)
    return folder


@pytest.fixture()
def local_app_data(tmp_path, monkeypatch):
    base = tmp_path / "LocalAppData"
    base.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    return base / "ADB Central"


@pytest.fixture()
def app_zip(tmp_path):
    out = tmp_path / "wheel" / "adbcentral-gui.zip"
    build_exe.zip_app(make_app(tmp_path / "build" / "ADBCentral"), out)
    return out


@pytest.fixture()
def unpacks(monkeypatch):
    """How many times a zip was unpacked."""
    count = []
    real = zipfile.ZipFile.extractall

    def extractall(self, *args, **kwargs):
        count.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "extractall", extractall)
    return count


# ------------------------------------------------------------------ packaging
def test_package_data_ships_the_zipped_app_and_no_program_file():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    package_data = text.split("[tool.setuptools.package-data]", 1)[1].split("\n[", 1)[0]
    assert '"bin/*.zip"' in package_data and ".exe" not in package_data
    manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    assert "recursive-include adbcentral/bin *.zip *.txt" in manifest and "*.exe" not in manifest


def test_the_build_zips_the_app_folder_with_its_program_at_the_top(app_zip):
    with zipfile.ZipFile(app_zip) as archive:
        names = archive.namelist()
    assert "ADBCentral.exe" in names
    assert "_internal/PySide6/Qt6Core.dll" in names
    assert names == sorted(names)  # the same build, the same zip
    assert not [n for n in names if n.startswith(("/", "ADBCentral/"))]


def test_the_build_writes_the_release_zip_and_the_wheels(monkeypatch, tmp_path):
    monkeypatch.setattr(build_exe, "ROOT", tmp_path)
    monkeypatch.setattr(build_exe, "APP_DIR", make_app(tmp_path / "dist" / "ADBCentral"))
    monkeypatch.setattr(build_exe, "WHEEL_ZIP", tmp_path / "adbcentral" / "bin" / "adbcentral-gui.zip")
    monkeypatch.setattr(build_exe, "version", lambda: "9.9.9")
    monkeypatch.setattr(build_exe.subprocess, "call", lambda cmd, cwd=None: 0)  # (PyInstaller)
    monkeypatch.setitem(sys.modules, "PyInstaller", type(sys)("PyInstaller"))
    assert build_exe.main([]) == 0
    release = tmp_path / "dist" / "ADBCentral-9.9.9-win64.zip"
    wheel = tmp_path / "adbcentral" / "bin" / "adbcentral-gui.zip"
    assert release.read_bytes() == wheel.read_bytes()
    with zipfile.ZipFile(release) as archive:
        assert "ADBCentral.exe" in archive.namelist()


def test_release_bundles_the_versioned_zip(tmp_path, monkeypatch):
    release = _script("release")
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "ADBCentral-9.9.9-win64.zip").write_bytes(b"PK-9.9.9")
    (tmp_path / "adbcentral" / "bin").mkdir(parents=True)
    (tmp_path / "adbcentral" / "bin" / "adbcentral-gui.exe").write_bytes(b"MZ old")  # 1.1.2's
    monkeypatch.setattr(release, "run", lambda cmd: pytest.fail(f"unexpected build: {cmd}"))
    target = release.bundle_app("9.9.9")
    assert target == tmp_path / "adbcentral" / "bin" / "adbcentral-gui.zip"
    assert target.read_bytes() == b"PK-9.9.9"
    assert not (tmp_path / "adbcentral" / "bin" / "adbcentral-gui.exe").exists()


def test_release_detects_a_wheel_without_the_app_or_with_a_program_file(tmp_path, app_zip):
    release = _script("release")

    good, without = tmp_path / "good.whl", tmp_path / "without.whl"
    with zipfile.ZipFile(good, "w") as zf:
        zf.writestr("adbcentral/__init__.py", "")
        zf.write(app_zip, "adbcentral/bin/adbcentral-gui.zip")
    assert release.wheel_has_app(good)
    with zipfile.ZipFile(without, "w") as zf:
        zf.writestr("adbcentral/__init__.py", "")
    assert not release.wheel_has_app(without)
    with_exe = tmp_path / "with-exe.whl"
    with zipfile.ZipFile(with_exe, "w") as zf:
        zf.write(app_zip, "adbcentral/bin/adbcentral-gui.zip")
        zf.writestr("adbcentral/bin/adbcentral-gui.exe", b"MZ")
    assert not release.wheel_has_app(with_exe)
    empty_app = tmp_path / "empty-app.whl"
    with zipfile.ZipFile(empty_app, "w") as zf:
        inner = tmp_path / "inner.zip"
        with zipfile.ZipFile(inner, "w") as app:
            app.writestr("readme.txt", "no program")
        zf.write(inner, "adbcentral/bin/adbcentral-gui.zip")
    assert not release.wheel_has_app(empty_app)


# ------------------------------------------------------------------ unpacking
@windows_only
def test_the_app_is_unpacked_once_and_later_starts_run_it_straight_away(app_zip, local_app_data, unpacks):
    """The one-file exe unpacked itself on every start."""
    exe = bundled.ensure_app(str(app_zip), version="9.9.9")
    assert exe == str(local_app_data / "app-9.9.9" / "ADBCentral.exe")
    assert Path(exe).read_bytes() == b"MZ app" and len(unpacks) == 1
    dll = local_app_data / "app-9.9.9" / "_internal" / "python311.dll"
    before = dll.stat().st_mtime_ns
    for _ in range(3):
        assert bundled.ensure_app(str(app_zip), version="9.9.9") == exe
    assert len(unpacks) == 1 and dll.stat().st_mtime_ns == before
    assert sorted(p.name for p in local_app_data.iterdir()) == ["app-9.9.9"]  # nothing beside it
    source = json.loads((local_app_data / "app-9.9.9" / bundled.SOURCE).read_text())
    assert source["package"] == os.path.dirname(os.path.abspath(bundled.__file__))
    assert os.path.isfile(source["python"]) and os.path.isfile(source["pythonw"])


@windows_only
def test_a_running_app_is_never_pulled_from_under_it(app_zip, local_app_data):
    """Windows renames the folder of a running program; removing its files then
    took modules and Qt plugins the app had yet to load."""
    import shutil
    import subprocess

    folder = local_app_data / "app-9.9.9"
    folder.mkdir(parents=True)  # not whole: no stamp
    running = folder / "ADBCentral.exe"
    shutil.copy2(os.path.join(os.environ["WINDIR"], "System32", "PING.EXE"), running)
    (folder / "_internal").mkdir()
    (folder / "_internal" / "later.dll").write_bytes(b"loaded later")
    proc = subprocess.Popen([str(running), "-n", "30", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert bundled.in_use(str(running))
        assert bundled.ensure_app(str(app_zip), version="9.9.9") is None
        assert (folder / "_internal" / "later.dll").read_bytes() == b"loaded later"
        assert sorted(p.name for p in local_app_data.iterdir()) == ["app-9.9.9"]
    finally:
        proc.kill()
        proc.wait()
    assert bundled.ensure_app(str(app_zip), version="9.9.9")  # once it has ended


@windows_only
def test_an_antivirus_holding_a_file_only_delays_the_rename(app_zip, local_app_data, monkeypatch):
    real, refused = os.rename, []

    def busy_at_first(src, dst):
        if ".part-" in os.path.basename(src) and len(refused) < 3:
            refused.append(src)
            raise PermissionError(5, "Access is denied", src)
        real(src, dst)

    monkeypatch.setattr(bundled, "_RENAME_RETRIES", (0, 0, 0, 0, None))
    monkeypatch.setattr(os, "rename", busy_at_first)
    assert bundled.ensure_app(str(app_zip), version="9.9.9")
    assert len(refused) == 3


@windows_only
def test_a_frozen_program_that_ships_adbcentral_can_start_the_app(app_zip, local_app_data, tmp_path, monkeypatch):
    """Only the bundled app itself has no app to start."""
    host = tmp_path / "host" / "host.exe"
    host.parent.mkdir()
    host.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(host))
    assert bundled.ensure_app(str(app_zip), version="9.9.9")
    assert not (local_app_data / "app-9.9.9" / bundled.SOURCE).exists()  # it is no Python
    monkeypatch.setattr(sys, "executable", str(local_app_data / "app-9.9.9" / "ADBCentral.exe"))
    assert bundled.ensure_app(str(app_zip), version="9.9.9") is None


@windows_only
def test_a_half_unpacked_app_never_runs(app_zip, local_app_data, monkeypatch):
    """Unpacking stopped half-way (the disk full, the process ended): the
    folder the app runs from is never there half-filled."""
    real = zipfile.ZipFile.extractall

    def stopped(self, path, members=None, pwd=None):
        real(self, path, members[:1], pwd)  # one file, then it stops
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(zipfile.ZipFile, "extractall", stopped)
    assert bundled.ensure_app(str(app_zip), version="9.9.9") is None
    assert not (local_app_data / "app-9.9.9").exists()
    assert not [p for p in local_app_data.iterdir() if ".part-" in p.name]
    monkeypatch.setattr(zipfile.ZipFile, "extractall", real)
    assert bundled.ensure_app(str(app_zip), version="9.9.9")


@windows_only
@pytest.mark.parametrize("damage", ["no stamp", "a file gone", "another build"])
def test_a_broken_or_other_app_folder_is_replaced(app_zip, local_app_data, tmp_path, unpacks, damage):
    exe = bundled.ensure_app(str(app_zip), version="9.9.9")
    folder = Path(exe).parent
    zip_file = app_zip
    if damage == "no stamp":  # a copy stopped half-way
        (folder / bundled.STAMP).unlink()
    elif damage == "a file gone":  # a clean-up, an antivirus
        (folder / "_internal" / "PySide6" / "Qt6Core.dll").unlink()
    else:  # a new build of this version
        zip_file = tmp_path / "other" / "adbcentral-gui.zip"
        build_exe.zip_app(make_app(tmp_path / "other-build", b"MZ new"), zip_file)
    assert bundled.ensure_app(str(zip_file), version="9.9.9") == exe
    assert len(unpacks) == 2
    assert (folder / "_internal" / "PySide6" / "Qt6Core.dll").is_file()
    assert Path(exe).read_bytes() == (b"MZ new" if damage == "another build" else b"MZ app")
    assert sorted(p.name for p in local_app_data.iterdir()) == ["app-9.9.9"]


@windows_only
def test_a_zip_with_a_path_out_of_its_folder_is_refused(local_app_data, tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("ADBCentral.exe", b"MZ")
        archive.writestr("../escaped.txt", b"x")
    assert bundled.ensure_app(str(bad), version="9.9.9") is None
    assert not (local_app_data / "escaped.txt").exists()
    assert not (local_app_data / "app-9.9.9").exists()


@windows_only
def test_older_apps_not_running_are_removed(app_zip, local_app_data, monkeypatch):
    for name in ("app-1.0.0", "app-1.0.1", "app-9.9.9rc1", "app-9.9.10", "app-99.0.0", "app-9.9.9.post1"):
        make_app(local_app_data / name)
    running = {str(local_app_data / "app-1.0.1" / "ADBCentral.exe")}
    monkeypatch.setattr(bundled, "in_use", lambda exe: exe in running)
    bundled.ensure_app(str(app_zip), version="9.9.9")
    left = sorted(p.name for p in local_app_data.iterdir())
    # 1.0.1 still runs; the others are newer (another Python's, perhaps)
    assert left == ["app-1.0.1", "app-9.9.10", "app-9.9.9", "app-9.9.9.post1", "app-99.0.0"]
    running.clear()
    assert bundled.ensure_app(str(app_zip), version="9.9.9")  # unpacks nothing: leaves them
    assert "app-1.0.1" in os.listdir(local_app_data)
    bundled._sweep(str(local_app_data), str(local_app_data / "app-9.9.9"))
    assert "app-1.0.1" not in os.listdir(local_app_data)


def test_asking_whether_a_program_runs_never_makes_one(tmp_path):
    missing = tmp_path / "ADBCentral.exe"
    assert not bundled.in_use(str(missing)) and not missing.exists()


@windows_only
def test_an_empty_program_file_is_not_an_app(app_zip, local_app_data, unpacks):
    exe = bundled.ensure_app(str(app_zip), version="9.9.9")
    open(exe, "wb").close()  # an antivirus emptied it
    assert bundled.ensure_app(str(app_zip), version="9.9.9") == exe
    assert Path(exe).read_bytes() == b"MZ app" and len(unpacks) == 2


@windows_only
def test_a_stale_half_unpacked_copy_goes_on_any_start(app_zip, local_app_data):
    assert bundled.ensure_app(str(app_zip), version="9.9.9")
    part = local_app_data / "app-9.9.9.part-abc"
    make_app(part)
    fresh = local_app_data / "app-9.9.9.part-new"
    make_app(fresh)
    old = time.time() - 2 * bundled._STALE_PART_S
    os.utime(part, (old, old))
    assert bundled.ensure_app(str(app_zip), version="9.9.9")  # the fast path
    assert not part.exists() and fresh.exists()  # (another start may be unpacking)


def test_runs_for_another_program_are_known_by_their_options():
    for hosted in (["--embed-into", "12"], ["--handshake-file=h.json"], ["--embed", "1"],
                   ["--hide", "menubar", "--handshake", "h"]):
        assert bundled.is_hosted(hosted), hosted
    for desktop in ([], ["--hide", "menubar"], ["--api-port", "0"], ["-platform", "windows"], ["--"], ["--x"]):
        assert not bundled.is_hosted(desktop), desktop


def test_without_the_zip_there_is_no_bundled_app(tmp_path):
    assert bundled.ensure_app(str(tmp_path / "missing.zip")) is None


# ------------------------------------------------------------------ starting it
@pytest.fixture()
def no_pyside6(monkeypatch):
    monkeypatch.setitem(sys.modules, "PySide6", None)  # import PySide6 -> ImportError


@pytest.fixture()
def started(monkeypatch):
    calls = {"detached": [], "waited": []}
    monkeypatch.setattr(bundled, "start_detached", lambda cmd, cwd=None: calls["detached"].append(cmd) or True)
    monkeypatch.setattr(bundled.subprocess, "call", lambda cmd, **kw: calls["waited"].append(cmd) or 7)
    return calls


def test_without_pyside6_adbcentral_gui_runs_the_unpacked_app_on_its_own(no_pyside6, started, monkeypatch):
    """It ran a copy of the one-file exe, which unpacked itself on every
    start; now the app unpacked once, started on its own."""
    monkeypatch.setattr(bundled, "available", lambda: True)
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: r"C:\apps\app-1\ADBCentral.exe")
    assert cli.launch_gui(["--some", "option"]) == 0
    assert started["detached"] == [[r"C:\apps\app-1\ADBCentral.exe", "--some", "option"]]
    # a run for another program: waited for, its exit code
    assert cli.launch_gui(["--embed-into", "123", "--handshake-file", "h.json"]) == 7
    assert started["waited"] == [[r"C:\apps\app-1\ADBCentral.exe", "--embed-into", "123",
                                  "--handshake-file", "h.json"]]


def test_without_pyside6_or_the_app_adbcentral_gui_says_what_is_missing(no_pyside6, started, monkeypatch, capsys):
    monkeypatch.setattr(bundled, "available", lambda: False)
    assert cli.launch_gui([]) == 1
    assert "PySide6" in capsys.readouterr().err
    assert started == {"detached": [], "waited": []}


def test_without_pyside6_a_blocked_app_is_said_not_raised(no_pyside6, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(bundled, "available", lambda: True)
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: r"C:\a\ADBCentral.exe")

    def blocked(*args, **kwargs):
        raise OSError(1260, "blocked by group policy")

    monkeypatch.setattr(bundled, "run_app", blocked)
    assert cli.launch_gui([]) == 1
    assert "could not be started" in capsys.readouterr().err
    assert "blocked by group policy" in (tmp_path / ".adbcentral" / "crash.log").read_text(encoding="utf-8")


def test_the_shortcuts_start_the_app_or_the_gui_from_source(started, monkeypatch):
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: r"C:\a\ADBCentral.exe")
    assert bundled.main([]) == 0
    assert started["detached"] == [[r"C:\a\ADBCentral.exe"]]
    seen = []
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: None)
    monkeypatch.setattr(cli, "launch_gui", lambda argv=None: seen.append(argv) or 3)
    assert bundled.main(["--x"]) == 3 and seen == [["--x"]]


def test_an_embedding_program_without_pyside6_starts_the_unpacked_app(monkeypatch):
    from adbcentral import embed

    monkeypatch.setattr(embed, "_has_gui", lambda: False)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(bundled, "available", lambda: True)
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: r"C:\a\ADBCentral.exe")
    assert embed.command() == [r"C:\a\ADBCentral.exe"]
    assert embed.command(r"D:\Tools\ADBCentral\ADBCentral.exe") == [r"D:\Tools\ADBCentral\ADBCentral.exe"]
    monkeypatch.setattr(bundled, "ensure_app", lambda *a, **k: None)
    assert embed.command()[1:] == ["-m", "adbcentral.gui.app"]  # (then the GUI of this Python)


def test_the_unpacked_app_s_shortcuts_start_it_through_the_python_that_unpacked_it(tmp_path, monkeypatch):
    """So they survive an update: -m adbcentral.bundled starts the app of
    whatever version is installed then."""
    app = tmp_path / "ADB Central" / "app-1.0.1"
    app.mkdir(parents=True)
    (app / bundled.STAMP).write_text("{}", encoding="utf-8")
    package = tmp_path / "site-packages" / "adbcentral"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    pyw = tmp_path / "Python" / "pythonw.exe"
    pyw.parent.mkdir()
    pyw.write_bytes(b"MZ")
    (app / bundled.SOURCE).write_text(json.dumps({"python": str(pyw), "pythonw": str(pyw),
                                                  "package": str(package)}), encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "ADBCentral.exe"))
    assert cli._resolve_gui_target() == (str(pyw), "-m adbcentral.bundled", str(pyw.parent))
    pyw.unlink()  # that Python is gone: the app itself
    assert cli._resolve_gui_target() == (str(app / "ADBCentral.exe"), "", str(app))


def test_an_app_unzipped_by_hand_is_its_own_shortcut(tmp_path, monkeypatch):
    exe = tmp_path / "Tools" / "ADBCentral" / "ADBCentral.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert bundled.running_app_dir() is None
    assert cli._resolve_gui_target() == (str(exe), "", str(exe.parent))


# ------------------------------------------------- the app's own entry point
def _gui_entry_module():
    return _script("gui_entry")


def test_exe_self_test_finishes_without_a_stderr(tmp_path, monkeypatch):
    """A windowed exe has sys.stderr = None: writing the verdict there raised,
    and the frozen exe then waited on an error dialog until CI cancelled it."""
    import types

    entry = _gui_entry_module()
    fake_winrm = types.ModuleType("winrm")
    fake_winrm.Session = lambda *args, **kwargs: object()
    monkeypatch.setitem(sys.modules, "winrm", fake_winrm)
    monkeypatch.setattr(importlib, "import_module", lambda name: types.ModuleType(name))
    monkeypatch.setattr(os.path, "expanduser", lambda path: str(tmp_path))
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setenv("ADBCENTRAL_SELFTEST", "winrm")
    assert entry.run() == 0
    report = (tmp_path / ".adbcentral" / "winrm-selftest.txt").read_text(encoding="utf-8")
    assert report.startswith("WINRM-SELFTEST: ALL OK")


def test_exe_startup_failure_is_reported_without_a_stderr(tmp_path, monkeypatch):
    entry = _gui_entry_module()
    monkeypatch.setattr(os.path, "expanduser", lambda path: str(tmp_path))
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setitem(sys.modules, "ctypes", None)  # no message box either
    entry._fatal("boom")  # must not raise
    assert "boom" in (tmp_path / ".adbcentral" / "crash.log").read_text(encoding="utf-8")
