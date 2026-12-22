"""Sizes are counted in 1024s everywhere (1 MB = 1,048,576 bytes, as Windows
Explorer and ``ls -lh`` count), and the exact bytes are always at hand: a
phone or a web page counts in 1000s and says 501 MB for a file of
501,234,567 bytes, which reads 478.0 MB here.

Pure Python: no Qt, no adb, no device."""

import types

import pytest

import adbcentral.cli as cli
from adbcentral.config import ADBConfig
from adbcentral.gui import transfer_log as tl
from adbcentral.gui.transfer_log import DONE, TransferLog, measure_remote
from adbcentral.results import SIZE_COUNTING, TransferResult, exact_bytes, size_tip

INSTALLER = 501_234_567  # 478.0 MB counted in 1024s, "501 MB" on a phone


def test_exact_bytes_separates_thousands():
    assert exact_bytes(INSTALLER) == "501,234,567 bytes"
    assert exact_bytes(1) == "1 byte"
    assert exact_bytes(0) == "0 bytes"
    assert exact_bytes(999) == "999 bytes"
    assert exact_bytes(1024) == "1,024 bytes"
    assert exact_bytes(None) == ""


def test_the_size_tip_says_the_bytes_the_rounded_size_and_the_counting():
    assert SIZE_COUNTING == "1 MB = 1,048,576 bytes, as Windows Explorer and ls -lh count"
    assert size_tip(INSTALLER) == (
        "501,234,567 bytes = 478.0 MB "
        "(1 MB = 1,048,576 bytes, as Windows Explorer and ls -lh count)")
    assert size_tip(1) == f"1 byte = 1 B ({SIZE_COUNTING})"
    assert size_tip(None) == ""


def test_a_transfer_result_says_its_exact_bytes():
    result = TransferResult("/sdcard/Download/setup.exe", "C:/dl/setup.exe", "pull",
                            INSTALLER, 58.0)
    assert str(result) == ("Pulled /sdcard/Download/setup.exe -> C:/dl/setup.exe  "
                           "(478.0 MB · 501,234,567 bytes in 58.00s, 8.2 MB/s)")
    folder = TransferResult("C:/photos", "/sdcard/DCIM", "push", 2048, 0.5, files=3)
    assert str(folder) == ("Pushed C:/photos -> /sdcard/DCIM  "
                           "(3 files, 2.0 KB · 2,048 bytes in 0.50s, 4.0 KB/s)")
    assert "1 byte in" in str(TransferResult("a", "b", "push", 1, 1.0))


class _Dev:
    """A device whose pull copies the installer."""

    def __init__(self):
        self.config = ADBConfig()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: True

    def pull(self, remote, local, on_progress=None, **_kw):
        return TransferResult(remote, local, "pull", INSTALLER, 58.0)


def test_the_cli_says_a_pulls_exact_bytes(monkeypatch, capsys):
    monkeypatch.setattr(cli, "adb_available", lambda *a, **k: True)
    monkeypatch.setattr(cli, "scrcpy_available", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_handler", lambda args, **kw: _Dev())
    rc = cli.main(["pull", "/sdcard/Download/setup.exe", "setup.exe"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "(478.0 MB · 501,234,567 bytes in 58.00s, 8.2 MB/s)" in out


# --------------------------------------------------------------------------- #
# a device folder's size: the sum of its files' sizes, not the space it takes
# --------------------------------------------------------------------------- #
class _Shell:
    def __init__(self, reply):
        self.reply = reply
        self.commands = []

    def shell(self, command, timeout=None, safe=None, **_kw):
        self.commands.append(command)
        return types.SimpleNamespace(stdout=self.reply)


def test_a_device_folder_measures_the_sum_of_its_files_sizes():
    """``du -sk`` counted the folder's disk blocks (4 KB for a file of 10
    bytes): the folder's size is what its files hold, as Explorer adds it up."""
    device = _Shell("@@0 S\n10\n4096\n3000000000\n@@0 E\n@@1 S\n@@1 E\n")
    result = measure_remote(device, ["/sdcard/DCIM/.", "/sdcard/empty"])
    assert result == {"/sdcard/DCIM/.": (3_000_004_106, True), "/sdcard/empty": (0, True)}
    command = device.commands[0]
    assert "find " in command and "-type f" in command and "stat -c %s" in command


def test_a_device_without_find_or_stat_gives_the_disk_space_as_an_estimate():
    device = _Shell("@@0 S\n12\n@@0 D 8\n@@1 S\n@@1 D\n")
    result = measure_remote(device, ["/sdcard/a", "/sdcard/b"])
    assert result == {"/sdcard/a": (8192, False)}  # "about", never a part sum


def test_an_unexpected_line_inside_a_folder_leaves_its_size_unknown():
    device = _Shell("@@0 S\n10\nfind: bad option\n20\n@@0 E\n@@1 F 7\n")
    assert measure_remote(device, ["/sdcard/a", "/sdcard/b.txt"]) == {"/sdcard/b.txt": (7, True)}


def test_a_report_says_the_exact_bytes_of_what_was_copied():
    log = TransferLog(clock=lambda: 100.0)
    [item_id] = log.add([("/sdcard/setup.exe", "C:/dl/setup.exe", "pull")])
    log.set_size(item_id, INSTALLER)
    log.start(item_id)
    log.finish(item_id, DONE, duration=58.0)
    report = log.report()
    assert "Transferred 478.0 MB of 478.0 MB · 501,234,567 bytes" in report
    assert "478.0 MB · 501,234,567 bytes" in report.splitlines()[-1]


def test_an_estimate_in_a_report_keeps_its_tilde_and_no_exact_bytes():
    log = TransferLog(clock=lambda: 100.0)
    [item_id] = log.add([("/sdcard/DCIM", "C:/dl", "pull")])
    log.set_size(item_id, 8192, exact=False)
    report = log.report()
    assert "~8.0 KB" in report and "8,192 bytes" not in report


@pytest.mark.parametrize("paths", [1, 150])
def test_every_measuring_command_defines_what_it_calls(paths):
    """The measuring is a shell function written once at the start of each
    command, so a command for 100 paths stays short."""
    device = _Shell("")
    measure_remote(device, [f"/sdcard/{i}" for i in range(paths)])
    for command in device.commands:
        name = tl._MEASURE_FUNCTION.split("(", 1)[0]
        assert command.startswith(tl._MEASURE_FUNCTION)
        assert command.count(f"; {name} ") <= tl._MEASURE_CHUNK
