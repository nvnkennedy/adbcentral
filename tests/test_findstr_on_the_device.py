"""``ps -A | findstr word`` typed in the device's terminal works as it does after
``adb shell`` in PowerShell: the function that does it, run in real shells."""
import os
import shutil
import subprocess

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui.device_tab import _AndroidShellWidget as Shell  # noqa: E402

LINES = "trace-icc one\nTRACE-ICC two\nother line\na.b\naxb\n"


def _shell(name):
    found = shutil.which(name)
    if os.name == "nt":  # (Git's, never Windows' own bash, which is WSL)
        found = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git", "usr", "bin", name + ".exe")
    if not found or not os.path.isfile(found):
        pytest.skip(f"no {name}")
    return found


@pytest.mark.parametrize("name", ["dash", "bash", "mksh", "ksh"])
@pytest.mark.parametrize("typed, shown", [
    ("findstr trace-icc", ["trace-icc one"]),
    ("findstr /I trace-icc", ["trace-icc one", "TRACE-ICC two"]),
    ("findstr /v /i trace", ["other line", "a.b", "axb"]),
    ("findstr /n other", ["3:other line"]),
    ("findstr 'one other'", ["trace-icc one", "other line"]),
    ("findstr /c:'other line'", ["other line"]),
    ("findstr /c:a.b", ["a.b"]),
    ("findstr a.b", ["a.b", "axb"]),
    ("findstr /x axb", ["axb"]),
    ("findstr '*'", []),
    ("findstr nothing", []),
    ("findstr -- other", None)])
def test_it_finds_what_findstr_finds(name, typed, shown):
    shell = _shell(name)
    folder = os.path.dirname(shell)
    done = subprocess.run([shell, "-c", Shell._FINDSTR + "; " + typed], input=LINES, text=True,
                          capture_output=True, timeout=30,
                          env={**os.environ, "PATH": folder + os.pathsep + "/usr/bin" + os.pathsep + "/bin"})
    assert not done.stderr
    if shown is not None:
        assert done.stdout.splitlines() == shown and done.returncode == (0 if shown else 1)


def test_the_setup_line_holds_it_and_still_fits():
    widget = type("W", (), {"_LS_COLOURS": Shell._LS_COLOURS, "_FINDSTR": Shell._FINDSTR})()
    whole = Shell._setup_line(widget, "/a" * 200, (200, 60))
    assert b"findstr()" in whole and len(whole) < Shell._LINE_MAX and whole.count(b"\n") == 1
    assert b"findstr" not in Shell._setup_line(widget, "/", (200, 60), plain=True)
