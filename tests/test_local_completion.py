"""Tab completion in the PowerShell / CMD terminals.

It reads folders (the current one, every PATH entry), so it runs on a worker
thread: on a share whose server stopped answering each read stalled the whole
window.  A quoted path with spaces completes further (``cd "My Folder"\\su``).
"""
import os
import threading
import time

import pytest

pytest.importorskip("PySide6")

windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows path semantics")


@pytest.fixture
def widget(qapp, tmp_path):
    from adbcentral.gui.device_tab import _LocalShellWidget

    widget = _LocalShellWidget("cmd")
    widget._shell_cwd = str(tmp_path)
    yield widget
    widget.close_panel()
    widget.deleteLater()


def _wait_for_completion(qapp, widget, limit=10.0):
    deadline = time.monotonic() + limit
    while widget._completion_thread is not None and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()


@windows_only
def test_quoted_paths_with_spaces_complete_further(widget, tmp_path):
    (tmp_path / "My Folder" / "subdir").mkdir(parents=True)
    expected = ('cd "My Folder\\subdir"', [])
    assert widget._local_complete('cd "My Folder"\\su') == expected
    assert widget._local_complete('cd "My Folder\\su') == expected  # quote still open
    # a folder completion closed with its quote: Tab goes into that folder
    assert widget._local_complete('cd "My Folder"') == expected
    (tmp_path / "My Folder" / "subway").mkdir()
    line, options = widget._local_complete('cd "My Folder"\\su')
    assert line == 'cd "My Folder\\sub"'
    assert sorted(options) == ['"My Folder\\subdir"', '"My Folder\\subway"']


@windows_only
def test_tab_completes_on_a_worker_thread_with_the_folder_of_the_moment(qapp, widget, tmp_path,
                                                                        monkeypatch):
    (tmp_path / "target-alpha").mkdir()
    threads = []
    real = type(widget)._local_complete

    def spy(self, line, **kwargs):
        threads.append(threading.get_ident())
        return real(self, line, **kwargs)

    monkeypatch.setattr(type(widget), "_local_complete", spy)
    widget.term._set_line("cd tar")
    widget.term._do_complete()  # returns at once
    widget._shell_cwd = str(tmp_path / "elsewhere")  # a prompt moved on meanwhile
    _wait_for_completion(qapp, widget)
    assert threads and threads[0] != threading.get_ident()
    assert widget.term._line == "cd target-alpha\\"


def test_a_stale_result_never_replaces_newer_typing(qapp, widget):
    widget.term._set_line("adb dev")
    widget.term._do_complete()
    widget.term._set_line("adb devices -l")  # typed on before the result came
    _wait_for_completion(qapp, widget)
    assert widget.term._line == "adb devices -l"


def test_the_path_command_list_is_built_off_the_ui_thread(qapp, widget, tmp_path, monkeypatch):
    from adbcentral.gui.device_tab import _LocalShellWidget

    seen = []
    done = threading.Event()

    def record(cls, env=None):
        seen.append((threading.get_ident(), env))
        done.set()
        return set()

    monkeypatch.setattr(_LocalShellWidget, "_get_path_commands", classmethod(record))

    class Session:
        env = {"PATH": str(tmp_path)}

    widget._start_probes(Session())
    assert done.wait(5)
    assert seen[0][0] != threading.get_ident() and seen[0][1] == Session.env
    seen.clear()
    widget._start_probes(object())  # a stand-in session without an environment
    time.sleep(0.1)
    assert seen == []


# ---- every kind of entry, every position, as each shell completes it ---------
@pytest.fixture
def shells(qapp, tmp_path, monkeypatch):
    """A PowerShell and a CMD widget in a folder holding one of each kind:
    a folder, a folder with a space, a program, a script, a plain file.  The
    PATH is empty, so only the folder and the shells' own commands count."""
    from adbcentral.gui.device_tab import _LocalShellWidget

    (tmp_path / "pdf_Handler").mkdir()
    (tmp_path / "pdf docs").mkdir()
    (tmp_path / "pdftool.exe").write_bytes(b"")
    (tmp_path / "pdfrun.bat").write_text("@echo off\n")
    (tmp_path / "pdfnotes.txt").write_text("x")
    env = {"PATH": "", "PATHEXT": ".COM;.EXE;.BAT;.CMD"}
    made = {}
    for kind in ("powershell", "cmd"):
        widget = _LocalShellWidget(kind)
        widget._shell_cwd = str(tmp_path)
        made[kind] = widget
    monkeypatch.setattr(_LocalShellWidget, "_PS_COMMANDS", frozenset(("Get-ChildItem", "pdfx")))
    yield made, env
    for widget in made.values():
        widget.close_panel()
        widget.deleteLater()


@windows_only
@pytest.mark.parametrize("shell, line, completed", [
    # a folder as the first word: Tab goes on into it
    ("powershell", "pdf_", ".\\pdf_Handler\\"),
    ("cmd", "pdf_", "pdf_Handler\\"),
    # after a separator the word is a command again
    ("powershell", "ls; pdf_", "ls; .\\pdf_Handler\\"),
    ("powershell", "ls | pdf_", "ls | .\\pdf_Handler\\"),
    ("cmd", "dir & pdf_", "dir & pdf_Handler\\"),
    ("cmd", "dir&&pdf_", "dir&&pdf_Handler\\"),
    # a program, a script and a plain file by their whole names
    ("powershell", "pdft", ".\\pdftool.exe "),
    ("cmd", "pdfr", "pdfrun.bat "),
    ("cmd", "pdfn", "pdfnotes.txt "),
    # an argument is a path; after cd only folders
    ("powershell", "Get-Content pdfn", "Get-Content pdfnotes.txt"),
    ("cmd", "cd pdf_", "cd pdf_Handler\\"),
    ("cmd", "cd pdft", None),
    # PowerShell's own quotes hold the space
    ("powershell", "cd 'pdf d", 'cd "pdf docs"'),
])
def test_each_kind_completes_as_the_shell_completes_it(shells, shell, line, completed):
    widgets, env = shells
    got, _options = widgets[shell]._local_complete(line, env=env)
    assert got == completed


@windows_only
def test_a_first_word_lists_folders_programs_and_files_marked(shells):
    widgets, env = shells
    line, options = widgets["cmd"]._local_complete("pdf", env=env)
    assert line is None or line.lower().startswith("pdf")
    assert {(o.display, o.kind) for o in options} == {
        ("pdf docs\\", "dir"), ("pdf_Handler\\", "dir"), ("pdftool.exe", "exec"),
        ("pdfrun.bat", "exec"), ("pdfnotes.txt", "file")}
    _line, options = widgets["powershell"]._local_complete("pdf", env=env)
    shown = {o.display for o in options}
    assert "pdfx" in shown  # PowerShell's own command, as PowerShell listed it
    assert ".\\pdf_Handler\\" in {str(o) for o in options}


# ---- PowerShell's and CMD's spacing ---------------------------------------------
def test_powershell_tables_lose_their_padding_and_blank_lines_come_one_at_a_time():
    from adbcentral.gui.device_tab import _tidy_shell_output

    raw = (b"\r\n\r\n    Directory: C:\\x\r\n\r\n\r\n"
           b"Mode                 LastWriteTime         Length Name" + b" " * 113 + b"\r\n"
           b"d-----        05-12-2026     21:39                AppData" + b" " * 113 + b"\r\n"
           b"\r\n\r\n")
    out, run = _tidy_shell_output(raw, 1)  # (after a command: its line ended)
    assert out == (b"\r\n    Directory: C:\\x\r\n\r\n"
                   b"Mode                 LastWriteTime         Length Name\r\n"
                   b"d-----        05-12-2026     21:39                AppData\r\n\r\n")
    assert run == 3  # (every break in a row counts, the dropped one too)
    # across chunks: the blank lines count on
    more, run = _tidy_shell_output(b"\r\n\r\nPS C:\\x> ", run)
    assert more == b"PS C:\\x> " and run == 0
    # a prompt's own space, and text without a line break, stay as they are
    assert _tidy_shell_output(b"C:\\x> ", 0) == (b"C:\\x> ", 0)
