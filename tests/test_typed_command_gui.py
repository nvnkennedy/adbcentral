"""Typed device commands in the window: a quick command, a line typed at the
device prompt and Run on all devices read "adb root" as "root" and "adb shell
X" as "X", and say what runs.  Headless (Qt offscreen); no device."""
from __future__ import annotations

import types

import pytest

pytest.importorskip("PySide6")

from adbcentral.results import CommandResult, OperationResult  # noqa: E402
from adbcentral.typed_command import read  # noqa: E402

from test_adb_processes import _close, _connect, _Device, _pump, _tab  # noqa: E402


def _android(qapp):
    from adbcentral.gui.device_tab import _AndroidShellWidget

    from test_android_shell_lifecycle import _Handler

    handler = _Handler()
    handler.serial = "SER1"
    widget = _AndroidShellWidget(handler, device_name="mock", info={"kind": "phone"},
                                 autostart=False)
    ran, to_pc, typed_adb = [], [], []
    widget.session = types.SimpleNamespace(running=True)
    widget._waits_for_a_command = lambda: True
    widget.term.run_line = lambda command, at_prompt: ran.append(command) or True
    widget.pc_command.connect(to_pc.append)
    widget.adb_typed.connect(typed_adb.append)
    return widget, ran, to_pc, typed_adb


@pytest.mark.parametrize("command, line", [("ls /sdcard", "ls /sdcard"),
                                           ("adb shell ls /sdcard", "ls /sdcard"),
                                           ("adb -s SER1 shell cmd wifi status", "cmd wifi status")])
def test_a_quick_command_runs_in_the_terminal_without_adb_shell(qapp, command, line):
    widget, ran, to_pc, _typed = _android(qapp)
    try:
        assert widget.run_quick_command(command) is True
        assert ran == [line] and to_pc == []
    finally:
        widget.close()
        widget.deleteLater()


@pytest.mark.parametrize("command, args", [("adb root", ("root",)), ("root", ("root",)),
                                           ("devices", ("devices",))])
def test_a_quick_adb_command_runs_on_the_pc(qapp, command, args):
    widget, ran, to_pc, _typed = _android(qapp)
    try:
        assert widget.run_quick_command(command) is True
        assert ran == [] and [(t.kind, t.args, t.serial) for t in to_pc] == [("adb", args, "SER1")]
    finally:
        widget.close()
        widget.deleteLater()


def test_a_quick_command_for_another_device_runs_there(qapp):
    widget, ran, to_pc, _typed = _android(qapp)
    try:
        widget.run_quick_command("adb -s OTHER shell ls")
        assert ran == [] and to_pc[0].runs() == "adb -s OTHER shell ls"
    finally:
        widget.close()
        widget.deleteLater()


def test_adb_typed_at_the_device_prompt_is_noted_and_still_sent(qapp):
    widget, _ran, _to_pc, typed_adb = _android(qapp)
    sent = []
    widget._write = sent.append
    widget._pty = False
    try:
        widget._send(b"adb root\n")
        assert sent == [b"adb root\n"]  # (typing is never held)
        assert [t.runs() for t in typed_adb] == ["adb -s SER1 root"]
        widget._send(b"ls\n")
        assert len(typed_adb) == 1
    finally:
        widget.close()
        widget.deleteLater()


def test_the_quick_commands_dialog_says_what_runs(qapp):
    from adbcentral.gui.quick_commands import QuickCommandsDialog

    dialog = QuickCommandsDialog([{"name": "Wi-Fi", "command": "adb shell cmd wifi status"},
                                  {"name": "Root", "command": "root"}], serial="SER1")
    try:
        assert dialog.runs.text() == "Runs: adb -s SER1 shell cmd wifi status"
        dialog.table.selectRow(1)
        assert dialog.runs.text() == ("Runs: adb -s SER1 root\n'root' is a command of adb on "
                                      "this PC: it runs as adb -s SER1 root.")
        assert dialog.commands()[1]["command"] == "root"  # (kept as typed)
    finally:
        dialog.deleteLater()


@pytest.fixture
def tab(qapp):
    device = _Device()
    device.serial = "FAKE123"
    tab = _tab(qapp)
    try:
        _connect(tab, device)
        yield tab
    finally:
        _close(qapp, tab)


def test_the_device_tab_runs_adb_root_its_own_way_and_others_by_adb(qapp, tab, monkeypatch):
    restarts, runs, logs = [], [], []
    monkeypatch.setattr(tab, "_adbd_from_files", restarts.append)
    tab.log.connect(logs.append)
    tab.handler.run_adb = lambda args, serial=None, timeout=30.0, safe=None: (
        runs.append((tuple(args), serial)),
        OperationResult(True, "run_adb", value="List of devices attached\nFAKE123\tdevice"))[1]
    tab.run_typed_on_pc(read("adb root", "FAKE123"))
    tab.run_typed_on_pc(read("root", "FAKE123"))
    assert restarts == ["root", "root"]
    tab.run_typed_on_pc(read("devices", "FAKE123"))
    assert _pump(qapp, lambda: runs == [(("devices",), "FAKE123")])
    assert _pump(qapp, lambda: any(line.startswith("[OK] adb -s FAKE123 devices:")
                                   for line in logs))
    tab.run_typed_on_pc(read("adb logcat", "FAKE123"))
    assert logs[-1] == ("[WARNING] adb logcat: adb logcat's output is the Logcat page's (its "
                        "history choices dump the buffer too)")


def test_adb_typed_in_the_terminal_offers_to_run_it_on_the_pc(qapp, tab, monkeypatch):
    from adbcentral.gui import fileutil

    toasts, ran = [], []
    monkeypatch.setattr(fileutil, "activity_toast",
                        lambda parent, message, **kwargs: toasts.append((message, kwargs)))
    monkeypatch.setattr(tab, "run_typed_on_pc", ran.append)
    tab._on_adb_typed(read("adb root", "FAKE123"))
    message, kwargs = toasts[-1]
    assert message == "'adb root' runs on this PC, not in the device's shell"
    assert kwargs["detail"] == "Runs: adb -s FAKE123 root"
    assert kwargs["action_text"] == "Run on this PC"
    kwargs["action"]()
    assert [t.args for t in ran] == [("root",)]


def test_run_on_all_devices_says_what_runs_on_each(qapp):
    from adbcentral.gui.main_window import _RunOnAllDialog

    dialog = _RunOnAllDialog(3)
    try:
        dialog.command.setText("adb shell getprop ro.product.model")
        assert dialog.runs.text() == ("Runs on each device: adb -s SERIAL shell getprop "
                                      "ro.product.model")
        assert dialog.ok.isEnabled()
        dialog.command.setText("adb -s ONE shell ls")
        assert not dialog.ok.isEnabled() and "names one device" in dialog.runs.text()
        dialog.command.setText("root")
        assert dialog.ok.isEnabled() and "runs as adb -s SERIAL root" in dialog.runs.text()
    finally:
        dialog.deleteLater()


def test_run_on_all_devices_runs_adb_commands_as_adb(qapp, monkeypatch):
    from adbcentral import core
    from adbcentral.gui import main_window as mw

    shells, adbs = [], []
    monkeypatch.setattr(core.ADBHandler, "shell", lambda self, command, **_kw: (
        shells.append((self.serial, command)), CommandResult(command, 0, "x", "", 0.1))[1])
    monkeypatch.setattr(core.ADBHandler, "run_adb", lambda self, args, **_kw: (
        adbs.append((self.serial, tuple(args))), "restarting adbd as root")[1])
    for command in ("adb shell getprop x", "adb root"):
        worker = mw._BroadcastThread(["A", "B"], command)
        lines = []
        worker.line.connect(lines.append)
        worker.run()
        assert len(lines) == 2 and all(line.startswith("[OK]") for line in lines)
    assert sorted(shells) == [("A", "getprop x"), ("B", "getprop x")]
    assert sorted(adbs) == [("A", ("root",)), ("B", ("root",))]


def test_a_typed_reboot_is_asked_about_with_its_mode(qapp, tab, monkeypatch):
    reboots, runs = [], []
    monkeypatch.setattr(tab, "reboot", lambda mode=None: reboots.append(mode))
    tab.handler.run_adb = lambda args, serial=None, safe=None: runs.append(args)
    for text in ("adb reboot", "adb reboot bootloader", "adb reboot recovery"):
        tab.run_typed_on_pc(read(text, "FAKE123"))
    assert reboots == [None, "bootloader", "recovery"] and runs == []


def test_adb_shell_alone_runs_nothing(qapp, tab, monkeypatch):
    runs, logs = [], []
    tab.log.connect(logs.append)
    tab.handler.run_adb = lambda args, serial=None, safe=None: (
        runs.append(tuple(args)), OperationResult(True, "run_adb", value="a log line"))[1]
    tab.run_typed_on_pc(read("adb shell", "FAKE123"))
    assert runs == [] and logs[-1].startswith("[WARNING] adb shell: adb shell alone opens a shell")


def test_reboot_bootloader_by_its_other_name_is_asked_about_too(qapp, tab, monkeypatch):
    reboots, runs = [], []
    monkeypatch.setattr(tab, "reboot", lambda mode=None: reboots.append(mode))
    tab.handler.run_adb = lambda args, serial=None, safe=None: runs.append(args)
    tab.run_typed_on_pc(read("adb reboot-bootloader", "FAKE123"))
    assert reboots == ["bootloader"] and runs == []


def test_no_form_of_adb_logcat_floods_the_log(qapp, tab, monkeypatch):
    runs, logs = [], []
    tab.log.connect(logs.append)
    tab.handler.run_adb = lambda args, serial=None, safe=None: runs.append(args)
    for text in ("adb logcat", "adb logcat -d", "adb logcat -t 200"):
        tab.run_typed_on_pc(read(text, "FAKE123"))
    qapp.processEvents()
    assert runs == [] and all("the Logcat page" in line for line in logs[-3:])


@pytest.mark.parametrize("text, limit", [("adb install big.apk", None), ("push a /sdcard/", None),
                                         ("adb sideload ota.zip", None), ("devices", 30.0)])
def test_long_adb_commands_are_not_cut_off(qapp, tab, text, limit):
    timeouts = []
    tab.handler.run_adb = lambda args, serial=None, timeout=30.0, safe=None: (
        timeouts.append(timeout), OperationResult(True, "run_adb", value="ok"))[1]
    tab.run_typed_on_pc(read(text, "FAKE123"))
    assert _pump(qapp, lambda: timeouts == [limit])
