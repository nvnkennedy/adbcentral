"""Tab in the Android shell reads the line as the shell does.

The line used to be split on spaces: a name with a space in it broke the
command, the word after ``;`` or ``|`` was looked up as a file, Tab after a
space did nothing, and built-ins such as ``cd`` were never offered.

No device is used: the "device" prints what its ``ls`` would.
"""
import pytest

pytest.importorskip("PySide6")

from adbcentral.results import CommandResult, OperationResult  # noqa: E402


@pytest.mark.parametrize("line, start, text, command, quote", [
    ("da", 0, "da", True, None),
    ("/da", 0, "/da", False, None),
    ("ls da", 3, "da", False, None),
    ("ls /da", 3, "/da", False, None),
    ("ls; da", 4, "da", True, None),
    ("ls;da", 3, "da", True, None),
    ("ls | gr", 5, "gr", True, None),
    ("ls|gr", 3, "gr", True, None),
    ("true && da", 8, "da", True, None),
    ("false || da", 9, "da", True, None),
    ("sleep 1 & da", 10, "da", True, None),
    ("echo $(da", 7, "da", True, None),
    ("ls > da", 5, "da", False, None),
    ("ls >da", 4, "da", False, None),
    ("cat < da", 6, "da", False, None),
    ("ls 2>/da", 5, "/da", False, None),
    ("ls ", 3, "", False, None),
    ("ls; ", 4, "", True, None),
    ("ls >", 4, "", False, None),
    ("FOO=1 da", 6, "da", True, None),
    ("> out da", 6, "da", True, None),
    ("ls; /da", 4, "/da", False, None),
    (r"cd /sdcard/My\ Fo", 3, "/sdcard/My Fo", False, None),
    ('cd "/sdcard/My Fo', 3, "/sdcard/My Fo", False, '"'),
    ("cd '/sdcard/My Fo", 3, "/sdcard/My Fo", False, "'"),
    ('cd "/sdcard/My Folder"/su', 3, "/sdcard/My Folder/su", False, None),
    ("echo 'a;b' da", 11, "da", False, None),
    (r"echo a\;b da", 10, "da", False, None),
    (r'cd "a\"b', 3, 'a"b', False, '"'),
])
def test_the_word_being_typed_is_read_as_the_shell_reads_it(line, start, text, command, quote):
    from adbcentral.gui.device_tab import _last_shell_word

    assert tuple(_last_shell_word(line)) == (start, text, command, quote)


@pytest.mark.parametrize("text, quote, closed, written", [
    ("/sdcard/My Folder/", None, False, r"/sdcard/My\ Folder/"),
    ("it's (1) & $x", None, False, r"it\'s\ \(1\)\ \&\ \$x"),
    ("/sdcard/My Folder/", '"', False, '"/sdcard/My Folder/'),
    ("My File", '"', True, '"My File"'),
    ('a"b$c', '"', True, '"a\\"b\\$c"'),
    ("it's", "'", True, "'it'\\''s'"),
    ("plain-name_1.txt", None, False, "plain-name_1.txt"),
])
def test_a_name_goes_on_the_line_as_one_word(text, quote, closed, written):
    from adbcentral.gui.device_tab import _word_for_line

    assert _word_for_line(text, quote, closed=closed) == written


class _Device:
    """A device whose ``ls`` prints *listing*."""

    serial = "PHONE1"
    config = None

    def __init__(self, listing=""):
        self.listing = listing
        self.commands = []

    def shell(self, command, timeout=None, safe=None, **_kw):
        self.commands.append(command)
        return OperationResult(True, "shell", value=CommandResult(command, 0, self.listing, "", 0.0))


@pytest.fixture
def complete(qapp):
    """``complete(line, listing)``: the device's answer to Tab on *line*."""
    from adbcentral.gui.device_tab import _TerminalWidgetBase

    widgets = []

    def run(line, listing="", cwd="/"):
        device = _Device(listing)
        widget = _TerminalWidgetBase(device)
        widgets.append(widget)
        run.device = device
        return widget._query_android_completion(line, cwd)

    yield run
    for widget in widgets:
        widget.deleteLater()


# ---- names with spaces -------------------------------------------------------
def test_a_name_with_a_space_is_escaped_on_the_line(complete):
    assert complete("ls /sdcard/My", "/sdcard/My Folder/\n") == (r"ls /sdcard/My\ Folder/", [])


def test_a_typed_escape_is_searched_for_as_the_name_it_means(complete):
    answer = complete(r"cat /sdcard/My\ Fo", "/sdcard/My Folder/\n")
    assert answer == (r"cat /sdcard/My\ Folder/", [])
    command = complete.device.commands[0]
    assert "cd '/sdcard/' 2>/dev/null || exit 0; p='/sdcard/'; for f in 'My Fo'*" in command


def test_an_open_quote_stays_open_for_a_folder(complete):
    assert complete('cd "/sdcard/My', "/sdcard/My Folder/\n") == ('cd "/sdcard/My Folder/', [])


def test_an_open_quote_closes_on_a_file(complete):
    # (and a space after it, as bash writes a completed file)
    assert complete("cat '/sdcard/My", "/sdcard/My File.txt\n") == ("cat '/sdcard/My File.txt' ", [])


def test_a_quote_in_a_name_cannot_break_out_of_the_listing_command(complete):
    complete(r"cat it\'s", "")
    assert "for f in 'it'\\''s'*" in complete.device.commands[0]


def test_an_unescaped_apostrophe_opens_a_quote_as_it_does_in_a_shell(complete):
    complete("cat it's", "")
    assert "for f in 'its'*" in complete.device.commands[0]


def test_several_names_with_spaces(complete):
    line, options = complete("ls /sdcard/My", "/sdcard/My Files/\n/sdcard/My Folder/\n")
    assert line == r"ls /sdcard/My\ F"
    assert options == [r"/sdcard/My\ Files/", r"/sdcard/My\ Folder/"]
    assert [o.display for o in options] == ["My Files/", "My Folder/"]
    assert {o.start for o in options} == {3}


# ---- commands and files in their places --------------------------------------
@pytest.mark.parametrize("line, completed", [
    ("ls; logc", "ls; logcat "),
    ("ls;logc", "ls;logcat "),
    ("cat x | logc", "cat x | logcat "),
    ("true && logc", "true && logcat "),
])
def test_after_a_separator_the_word_is_a_command(complete, line, completed):
    assert complete(line, "/system/bin/logcat\n") == (completed, [])
    assert "for d in $PATH" in complete.device.commands[0]  # the device's own PATH


def test_after_a_redirect_the_word_is_a_file(complete):
    assert complete("ls > /sd", "/sdcard/\n") == ("ls > /sdcard/", [])
    assert "cd '/' 2>/dev/null || exit 0; p='/'; for f in 'sd'*" in complete.device.commands[0]


def test_a_path_as_first_word_is_a_path(complete):
    line, options = complete("/da", "/data/\n/data_mirror/\n")
    assert (line, options) == ("/data", ["/data/", "/data_mirror/"])
    assert "/system/bin" not in complete.device.commands[0]


# ---- Tab after a space -------------------------------------------------------
def test_tab_after_a_space_lists_the_folder(complete):
    line, options = complete("ls ", "Download/\nnotes.txt\n", cwd="/sdcard")
    assert line is None and options == ["Download/", "notes.txt"]
    from adbcentral.gui.device_tab import _marked_entries

    assert complete.device.commands[0] == (
        "cd '/sdcard' 2>/dev/null; p=''; " + _marked_entries("''*", "$p"))
    assert {o.start for o in options} == {3}


def test_tab_after_a_space_with_one_entry_completes_it(complete):
    assert complete("cat ", "only.txt\n") == ("cat only.txt ", [])


def test_an_empty_line_still_asks_the_device_nothing(complete):
    assert complete("   ", "x\n") == (None, [])
    assert complete.device.commands == []


# ---- built-ins ---------------------------------------------------------------
def test_a_builtin_with_no_file_is_offered(complete):
    assert complete("ali", "") == ("alias ", [])


def test_builtins_and_files_are_listed_together(complete):
    line, options = complete("c", "/system/bin/cat\n/system/bin/chmod\n")
    assert "cd" in options and "cat" in options and "chmod" in options
    assert options == sorted(options) and line is None


def test_a_builtin_that_is_also_a_file_is_listed_once(complete):
    _line, options = complete("pw", "/system/bin/pwd\n")
    assert options == [] and _line == "pwd "


def test_a_builtin_after_a_separator(complete):
    assert complete("ls; expor", "") == ("ls; export ", [])


# ---- the list ----------------------------------------------------------------
def test_the_list_shows_the_last_part_of_a_path(complete):
    from adbcentral.gui.console import AnsiConsole

    _line, options = complete("ls /da", "/data/\n/data_mirror/\n/date.txt\n")
    text = AnsiConsole._format_columns(options, width=200)
    assert "📁 data/" in text and "📁 data_mirror/" in text and "date.txt" in text
    assert "/data" not in text


def test_a_plain_option_shows_itself():
    from adbcentral.gui.console import AnsiConsole, Completion

    assert AnsiConsole._format_columns(["cat"]) == "cat"
    assert AnsiConsole._format_columns(["C:\\Users\\"]) == "📁 C:\\Users\\"
    assert AnsiConsole._format_columns([Completion("a\\ b/", "a b/")]) == "📁 a b/"


def test_a_second_tab_replaces_the_whole_word(qapp):
    """It was found by searching the line for the text after the last space, so
    the second Tab wrote the whole path over only the end of an escaped name."""
    from adbcentral.gui.console import AnsiConsole, Completion

    console = AnsiConsole()
    try:
        console._alive = True
        console.set_completion_fn(lambda line: (None, []))
        console._set_line(r"ls /sdcard/My\ F")
        options = [Completion(r"/sdcard/My\ Files/", "My Files/", 3),
                   Completion(r"/sdcard/My\ Folder/", "My Folder/", 3)]
        console._apply_completion_result(None, options)
        console._do_complete()
        assert console._line == r"ls /sdcard/My\ Files/"
        console._do_complete()
        assert console._line == r"ls /sdcard/My\ Folder/"
    finally:
        console.deleteLater()


# ---- programs ----------------------------------------------------------------
def test_a_program_in_the_folder_is_offered_as_dot_slash(complete):
    """The shell runs a program in its folder only as ./name, and Tab on the
    first word offered only the commands on PATH."""
    answer = complete("pdf", "./pdf_Handler\n", cwd="/data/local/tmp")
    assert answer == ("./pdf_Handler ", [])
    assert "cd '/data/local/tmp'" in complete.device.commands[0]
    assert '[ -x "$f" ]' in complete.device.commands[0]


def test_a_folder_in_the_folder_completes_as_a_first_word(complete):
    """`cd /tmp`, `pdf` + Tab, where pdf_Handler is a folder: nothing came,
    as only commands and programs were looked for.  Bash gives pdf_Handler/,
    and the line stays open to go on into it."""
    answer = complete("pdf", "pdf_Handler/\n", cwd="/tmp")
    assert answer == ("pdf_Handler/", [])
    command = complete.device.commands[0]
    assert "cd '/tmp'" in command and '[ -d "$f" ]' in command and '"$f/"' in command


def test_folders_commands_and_programs_are_listed_together(complete):
    line, options = complete(
        "pd", "/system/bin/pdfcheck\npdf_Handler/\npdf docs/\n./pdftool\n", cwd="/tmp")
    assert [(o.display, o.kind) for o in options] == [
        ("pdfcheck", ""), ("pdf docs/", "dir"), ("pdf_Handler/", "dir"), ("./pdftool", "exec")]
    assert line == "pdf"  # what the command and the folders share
    spaced = [o for o in options if o.display == "pdf docs/"][0]
    assert str(spaced) == "pdf\\ docs/"  # one word on the line, left open


def test_the_files_here_are_offered_on_a_first_word_too(complete):
    """`re` + Tab listed read, readlink… but not requirements.txt beside them,
    and `requi` + Tab found nothing."""
    assert complete("requi", "requirements.txt\n", cwd="/tmp/pdf_Handler") == (
        "requirements.txt ", [])
    line, options = complete(
        "re", "/system/bin/readlink\n/system/bin/reboot\nrequirements.txt\nreports/\n",
        cwd="/tmp/pdf_Handler")
    assert [(o.display, o.kind) for o in options] == [
        ("read", ""), ("readlink", ""), ("readonly", ""), ("reboot", ""), ("return", ""),
        ("reports/", "dir"), ("requirements.txt", "file")]
    assert 'else printf' in complete.device.commands[0]  # (the files: the loop's last branch)


def test_a_program_and_a_file_here_stop_where_they_part(complete):
    """pdf + Tab wrote pdf_Handler.py where pdf_Handler.exe matched too."""
    line, options = complete("pdf", "./pdf_Handler.exe\npdf_Handler.py\n", cwd="/tmp/pdf_Handler")
    assert line == "pdf_Handler."
    assert [(o.display, o.kind) for o in options] == [
        ("./pdf_Handler.exe", "exec"), ("pdf_Handler.py", "file")]
    assert complete("pdf_Handler.e", "./pdf_Handler.exe\n", cwd="/tmp/pdf_Handler") == (
        "./pdf_Handler.exe ", [])


def test_a_folder_with_a_space_completes_escaped_and_open(complete):
    assert complete("my", "my docs/\n", cwd="/sdcard") == ("my\\ docs/", [])


def test_programs_follow_the_commands_marked_as_programs(complete):
    line, options = complete("p", "/system/bin/ping\n./pdf_Handler\n", cwd="/data/local/tmp")
    assert str(options[-1]) == "./pdf_Handler" and options[-1].kind == "exec"
    assert "ping" in options and all(o.kind == "" for o in options[:-1])


def test_a_listed_program_is_marked_and_written_without_its_star(complete):
    line, options = complete("ls pd", "pdf_Handler*\npdf_notes.txt\npdfs/\n")
    assert [(str(o), o.kind) for o in options] == [
        ("pdf_Handler", "exec"), ("pdf_notes.txt", "file"), ("pdfs/", "dir")]


def test_the_tab_list_marks_each_entry_by_its_type():
    from adbcentral.gui.console import AnsiConsole, Completion

    shown = AnsiConsole._format_columns([
        Completion("pdfs/", kind="dir"), Completion("./run", kind="exec"),
        Completion("build.sh", kind="exec"), Completion("tool.py", kind="file"),
        Completion("app.apk", kind="file"), Completion("notes.txt", kind="file"),
        Completion("odd.qqq", kind="file"), Completion("sdcard", kind="link"),
        Completion("ping")], width=400)
    for marked in ("📁 pdfs/", "🚀 ./run", "📜 build.sh", "🐍 tool.py", "📦 app.apk",
                   "📄 notes.txt", "📄 odd.qqq", "🔗 sdcard"):
        assert marked in shown
    assert "ping" in shown and " ping" not in shown.replace("  ping", "")  # a command: no mark


# ---- Tab as bash has it (the device's shell) --------------------------------------
def _bash_console(qapp, answers):
    """A console whose Tab asks *answers* (line -> (completed, options)),
    with Tab as bash has it; ``shown()`` counts the lists drawn."""
    from adbcentral.gui.console import AnsiConsole

    console = AnsiConsole()
    console._alive = True
    console.set_completion_fn(lambda line: answers.get(line, (None, [])), bash=True)
    lists = []
    real = console._show_completion_list
    console._show_completion_list = lambda opts: (lists.append(list(opts)), real(opts))
    console.shown = lists
    return console


def test_bash_tab_completes_and_lists_on_one_press(qapp):
    """One Tab on a word begun completes as far as the options agree and
    lists them (readline's show-all-if-ambiguous); more Tabs draw no second list."""
    from adbcentral.gui.console import Completion

    options = [Completion("./pdf_Handler.exe", "pdf_Handler.exe", 0, "exec"),
               Completion("./pdf_Handler.py", "pdf_Handler.py", 0, "file")]
    console = _bash_console(qapp, {"./pdf": ("./pdf_Handler.", options),
                                    "./pdf_Handler.": ("./pdf_Handler.", options)})
    try:
        console._set_line("./pdf")
        console._do_complete()  # one Tab: as far as they agree, and the list
        assert console._line == "./pdf_Handler." and len(console.shown) == 1
        assert sorted(console.shown[0]) == ["./pdf_Handler.exe", "./pdf_Handler.py"]
        console._do_complete()  # again: not drawn twice for the same line
        console._do_complete()
        assert len(console.shown) == 1 and console._line == "./pdf_Handler."
    finally:
        console.deleteLater()


def test_one_tab_lists_a_folder_s_firmware_and_fs(qapp):
    """As reported: in a folder with firmware/ and fs/, "cd f" + Tab
    showed nothing and only a second Tab listed both."""
    from adbcentral.gui.console import Completion

    options = [Completion("firmware/", "firmware/", 3, "dir"), Completion("fs/", "fs/", 3, "dir")]
    console = _bash_console(qapp, {"cd f": (None, options)})
    try:
        console._set_line("cd f")
        console._do_complete()
        assert console._line == "cd f"  # nothing in common past "f"
        assert len(console.shown) == 1 and sorted(o.display for o in console.shown[0]) == ["firmware/", "fs/"]
    finally:
        console.deleteLater()


def test_one_tab_lists_what_the_device_answers_later(qapp):
    """The device's answer comes after the Tab: it is listed when it comes."""
    from adbcentral.gui.console import Completion

    options = [Completion("firmware/", "firmware/", 0, "dir"), Completion("fs/", "fs/", 0, "dir")]
    console = _bash_console(qapp, {})  # (an answer that comes later)
    try:
        console._set_line("f")
        console._do_complete()
        assert console.shown == []
        assert console.apply_completion_result("f", None, options)
        assert len(console.shown) == 1 and console._line == "f"
    finally:
        console.deleteLater()


def test_bash_tab_after_a_finished_word_lists_once_on_the_second_press(qapp):
    """`./pdf_Handler.exe ` + Tab listed the whole folder at once, and every
    further Tab drew the list again."""
    from adbcentral.gui.console import Completion

    folder = [Completion(n, n, 18, "file") for n in ("README.md", "files/", "pdf_Handler.py")]
    line = "./pdf_Handler.exe "
    console = _bash_console(qapp, {line: (None, folder)})
    try:
        console._set_line(line)
        console._do_complete()
        assert console.shown == [] and console._line == line  # nothing yet, as bash
        console._do_complete()
        console._do_complete()
        assert len(console.shown) == 1
        console._set_line(line + "R")  # typed on: a first Tab again
        console._do_complete()
        assert len(console.shown) == 1
    finally:
        console.deleteLater()


def test_bash_tab_pressed_while_the_device_answers_lists_once_it_has(qapp):
    """A quick Tab Tab: the device answers the first; the second shows its list."""
    from adbcentral.gui.console import Completion

    options = [Completion("a1", "a1", 0), Completion("a2", "a2", 0)]
    console = _bash_console(qapp, {})  # (an answer that comes later)
    try:
        console._set_line("a")
        console._do_complete()
        console._do_complete()  # pressed again before the answer
        assert console.shown == []
        assert console.apply_completion_result("a", None, options)
        assert len(console.shown) == 1
    finally:
        console.deleteLater()


def test_powershell_and_cmd_keep_their_own_tab(qapp):
    """They go through the options, as PowerShell and CMD do; bash's Tab is
    the Android shell's (see test_android_shell_pty)."""
    from adbcentral.gui.device_tab import _LocalShellWidget

    for kind in ("powershell", "cmd"):
        widget = _LocalShellWidget(kind)
        try:
            assert widget.term._bash_tab is False
        finally:
            widget.close_panel()
            widget.deleteLater()


def test_ctrl_u_and_ctrl_k_clear_the_line_as_in_bash(qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from adbcentral.gui.console import AnsiConsole

    console = AnsiConsole()
    try:
        console._alive = True
        console._send = lambda data: True  # (a shell to type to, as a terminal has)
        console._set_line("ls /sdcard/Download")
        console._cpos = 3
        console.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_K, Qt.ControlModifier, "\x0b"))
        assert console._line == "ls "
        console.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_U, Qt.ControlModifier, "\x15"))
        assert console._line == "" and console._cpos == 0
    finally:
        console.deleteLater()
