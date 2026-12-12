"""What the Android terminal shows right after it starts.

Opening it runs a setup line in the device's shell.  That line's echo, what a
shell that cannot run part of it says, adb's and the linker's own chatter and
a shell's remarks about job control are no output of the user's: none of it
may reach the screen, however slow or cut down the device is.  What the device
does have to say (its login banner, a refusal, a lost connection) is shown.
"""

import os
import re
import shutil
import subprocess

import pytest

pytest.importorskip("PySide6")

from test_android_shell_pty import (  # noqa: E402
    _Handler,
    _Mksh,
    _after_banner,
    _close,
    _enter,
    _pump,
    _settle,
    _widget,
)
from test_android_shell_fallback import _Ends, _pipes  # noqa: E402

PROMPT = "PD2318:/ $ "


class _Device(_Mksh):
    """A device terminal whose shell runs the setup lines as *setup* says: a
    list, one entry per line, of what that line prints before the next prompt
    (``None``: nothing comes at all until :meth:`answer`)."""

    def __init__(self, setup, intro="", editor=False):
        self.setup = list(setup)
        self.lines = []
        super().__init__(True, prompt_first=False)
        self.editor = editor
        self.emit(intro + self.prompt())

    def _line(self, line):
        if "7718" in line or "77\"\"18" in line:
            self.lines.append(line)
            says = self.setup.pop(0) if self.setup else ""
            if says is not None:
                self.emit(says + self.prompt())
            return
        super()._line(line)


def _osc(word="ready", rest=""):
    return f"\x1b]7718;{word}{rest}\x07"


@pytest.fixture
def quick(monkeypatch):
    """The waits of a start, shortened."""
    from adbcentral.gui.device_tab import _AndroidShellWidget

    monkeypatch.setattr(_AndroidShellWidget, "INIT_WAIT_MS", 200)
    monkeypatch.setattr(_AndroidShellWidget, "SETUP_RETRY_MS", 60, raising=False)


def _clean(widget):
    text = widget.term.toPlainText()
    for noise in ("stty", "7718", "77\"\"18", "set +o", "_tc", "daemon", "linker", "job control"):
        assert noise not in text, (noise, text[-600:])


def _open(qapp, make):
    widget, handler = _widget(qapp, _Handler(make))
    widget.seen_trace = []
    if hasattr(widget, "trace"):
        widget.trace.connect(widget.seen_trace.append)
    return widget, handler


# --------------------------------------------------------------------------- #
# slow devices
# --------------------------------------------------------------------------- #
def test_a_slow_devices_late_mark_leaves_nothing_of_the_setup_line(qapp, quick):
    """Over a slow hub or server the shell starts after the wait is over: the
    echoed setup line and the escapes of its editor came up then."""
    class Slow(_Mksh):
        def __init__(self):
            super().__init__(True, prompt_first=False)
            self.waiting = []

        def send(self, data):
            if self.waiting is None:
                return super().send(data)
            self.waiting.append(data)
            self.sent.append(bytes(data))
            return True

        def start(self):
            waiting, self.waiting = self.waiting, None
            self.emit(self.prompt())
            self.sent = []
            for data in waiting:
                super().send(data)

    widget, handler = _open(qapp, lambda tty: Slow())
    try:
        _enter(widget.term, "ls")  # typed ahead
        _pump(qapp, lambda: False, timeout=0.5)  # longer than the wait
        handler.sessions[0].start()
        _settle(qapp, widget, "cache\n" + PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == f"{PROMPT}ls\nacct\ncache\n{PROMPT}"
    finally:
        _close(widget)


def test_a_setup_line_that_runs_for_long_is_not_shown_meanwhile(qapp, quick):
    """The echo is out, the line still runs (its probes are slow)."""
    widget, handler = _open(qapp, lambda tty: _Device([None], editor=True))
    try:
        _pump(qapp, lambda: False, timeout=0.6)
        _clean(widget)
        assert _after_banner(widget.term) == ""
        session = handler.sessions[0]
        session.emit(_osc(rest=";/dev/pts/4") + session.prompt())
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == PROMPT
        assert widget._tty_name == "/dev/pts/4"
        assert len(session.lines) == 1  # nothing more was typed into it
    finally:
        _close(widget)


def test_a_connection_lost_during_the_start_does_not_show_the_setup_line(qapp):
    class Lost(_Device):
        def _line(self, line):
            self.emit("error: device offline\n")
            self.running = False

    widget, handler = _open(qapp, lambda tty: Lost([]))
    lost = []
    widget.disconnected.connect(lambda: lost.append(True))
    try:
        assert _pump(qapp, lambda: lost and "error: device offline" in widget.term.toPlainText())
        _clean(widget)
    finally:
        _close(widget)


# --------------------------------------------------------------------------- #
# shells that cannot run the setup line, or parts of it
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("says", [
    "/system/bin/sh: syntax error: '(' unexpected\n",           # no such functions
    "sh: set: Illegal option +o emacs\n",                       # ends the whole line
    "<stdin>[1]: printf: not found\n/system/bin/sh: tty: not found\n",
    "",                                                         # ends it, saying nothing
])
def test_a_shell_that_refuses_the_setup_line_gets_a_plainer_one(qapp, quick, says):
    """Its complaint and the echo came up after the wait.  The shell is asked
    again without the function that colours ls."""
    widget, handler = _open(qapp, lambda tty: _Device([says, _osc("again", ";/dev/pts/2")]))
    try:
        _enter(widget.term, "ls")
        _settle(qapp, widget, "cache\n" + PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == f"{PROMPT}ls\nacct\ncache\n{PROMPT}"
        session = handler.sessions[0]
        assert len(session.lines) == 2
        assert re.match(r" stty cols \d+ rows \d+ 2>/dev/null; ", session.lines[1])
        assert "ls()" in session.lines[0] and "ls()" not in session.lines[1]
        assert widget._tty_name == "/dev/pts/2"
        if says:
            traced = [line for line in widget.seen_trace if says.splitlines()[0] in line]
            assert len(traced) == 1  # what was dropped is in the log
    finally:
        _close(widget)


def test_a_shell_without_printf_says_the_mark_with_echo(qapp, quick):
    widget, handler = _open(qapp, lambda tty: _Device(["7718:ready;/dev/pts/6\n"]))
    try:
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == PROMPT
        line = handler.sessions[0].lines[0]
        assert len(handler.sessions[0].lines) == 1 and widget._tty_name == "/dev/pts/6"
        assert "7718:ready" not in line  # its echo is not the mark
    finally:
        _close(widget)


def test_a_shell_that_never_answers_gets_its_prompt_in_the_end(qapp, quick):
    broken = "/system/bin/sh: printf: inaccessible or not found\n"
    widget, handler = _open(qapp, lambda tty: _Device([broken, broken]))
    try:
        _enter(widget.term, "ls")
        _settle(qapp, widget, "cache\n" + PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == f"{PROMPT}ls\nacct\ncache\n{PROMPT}"
        assert widget.term.shell_at_prompt()
        assert len(handler.sessions[0].lines) == 2
    finally:
        _close(widget)


def test_a_mark_after_the_prompt_was_shown_draws_no_second_prompt(qapp, quick):
    widget, handler = _open(qapp, lambda tty: _Device(["", ""]))
    try:
        _settle(qapp, widget, PROMPT)
        session = handler.sessions[0]
        session.emit(_osc("again") + PROMPT)
        _pump(qapp, lambda: False, timeout=0.2)
        assert _after_banner(widget.term) == PROMPT
        _enter(widget.term, "ls")
        _settle(qapp, widget, "cache\n" + PROMPT)
        assert _after_banner(widget.term) == f"{PROMPT}ls\nacct\ncache\n{PROMPT}"
    finally:
        _close(widget)


def test_an_echo_wrapped_at_80_columns_is_still_the_setup_lines(qapp, quick):
    """An editor that cannot be switched off breaks the echo into rows."""
    class Wrapped(_Device):
        def send(self, data):
            if b"7718" in data:
                self.sent.append(bytes(data))
                line = data.decode()[:-1]
                text = self.prompt() + line
                rows = [text[i:i + 80] for i in range(0, len(text), 80)]
                self.emit("\n".join(rows)[len(self.prompt()):] + "\n")
                self._line(line)
                return True
            return super().send(data)

    widget, handler = _open(qapp, lambda tty: Wrapped(["sh: bad option\n", "sh: bad option\n"]))
    try:
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == PROMPT
    finally:
        _close(widget)


def test_an_echo_scrolled_sideways_is_still_the_setup_lines(qapp, quick):
    """What bash's editor leaves of a long line typed ahead on a terminal that
    cannot move its cursor: its last piece alone, behind a scroll mark."""
    class Scrolled(_Device):
        def emit(self, text):
            if "7718;" in text and "\x1b]" not in text:
                text = "\r<" + text.rstrip("\n")[-48:] + "\n"
            super().emit(text)

    widget, handler = _open(qapp, lambda tty: Scrolled([_osc()], intro="Head unit 4711\n"))
    try:
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == "Head unit 4711\n" + PROMPT
    finally:
        _close(widget)


# --------------------------------------------------------------------------- #
# before the first prompt: chatter goes, the device's words stay
# --------------------------------------------------------------------------- #
_CHATTER = [
    "* daemon not running; starting now at tcp:5037",
    "* daemon started successfully",
    "adb server version (41) doesn't match this client (39); killing...",
    "adb server is out of date.  killing...",
    "WARNING: linker: /system/lib64/libfoo.so: unused DT entry: type 0x6ffffef5 arg 0x1",
    "/system/bin/sh: No controlling tty: open /dev/tty: No such device or address",
    "/system/bin/sh: can't find tty fd",
    "/system/bin/sh: warning: won't have full job control",
    "sh: can't access tty; job control turned off",
    "bash: cannot set terminal process group (-1): Inappropriate ioctl for device",
    "bash: no job control in this shell",
    "warning: shell will be started without job control",
    "stdin is not a tty",
    "stdin: Not a typewriter",
]


def test_the_devices_login_banner_is_shown_and_the_chatter_is_not(qapp, quick):
    motd = "Head unit 4711\n  Authorised use only\n"
    intro = "\n".join(_CHATTER[:7]) + "\n" + motd + "\n".join(_CHATTER[7:]) + "\n"
    widget, handler = _open(qapp, lambda tty: _Device([_osc()], intro=intro, editor=True))
    try:
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == motd + PROMPT
        for line in _CHATTER:
            assert sum(line in entry for entry in widget.seen_trace) == 1
        count = len(widget.seen_trace)
        widget.restart_shell()  # the same again: the log has it already
        _settle(qapp, widget, PROMPT)
        assert _pump(qapp, lambda: len(handler.sessions) == 2)
        _pump(qapp, lambda: False, timeout=0.2)
        assert len(widget.seen_trace) == count
    finally:
        _close(widget)


def test_a_login_banner_that_cuts_the_echo_short_is_shown(qapp, quick):
    """The shell switches the terminal's echo off while the setup line still
    comes in: its banner goes on in the row of the echo."""
    class Cut(_Device):
        def send(self, data):
            if self.lines:
                return super().send(data)
            self.sent.append(bytes(data))
            self.emit(data.decode()[:150] + "Head unit 4711\n" + self.prompt())
            self._line(data.decode()[:-1])
            return True

    def make(tty):
        session = Cut([_osc()])
        session._out.clear()  # the prompt comes after the banner
        return session

    widget, _handler = _open(qapp, make)
    try:
        _settle(qapp, widget, PROMPT)
        _clean(widget)
        assert _after_banner(widget.term) == "Head unit 4711\n" + PROMPT
    finally:
        _close(widget)


def test_a_very_long_login_banner_is_shown_without_the_setup_line(qapp, quick):
    intro = "".join(f"notice {number:05d} {'-' * 60}\n" for number in range(1000))
    widget, _handler = _open(qapp, lambda tty: _Device([None], intro=intro))
    try:
        assert _pump(qapp, lambda: "notice 00999" in widget.term.toPlainText())
        _clean(widget)
        assert widget.term.toPlainText().count("notice 00500") == 1
    finally:
        _close(widget)


def test_a_question_before_the_shell_is_shown_and_can_be_answered(qapp, quick):
    """A device that asks for a password first: nothing else is typed into it."""
    class Login(_Mksh):
        def __init__(self):
            super().__init__(True, prompt_first=False)
            self.locked = True
            self.emit("Head unit 4711\nPassword: ")

        def send(self, data):
            if not self.locked:
                return super().send(data)
            self.sent.append(bytes(data))
            if data == b"secret\n":
                self.locked = False
                self.emit("\n" + self.prompt())
            return True

    widget, handler = _open(qapp, lambda tty: Login())
    try:
        _settle(qapp, widget, "Head unit 4711\nPassword: ")
        _enter(widget.term, "secret")
        _settle(qapp, widget, PROMPT)
        assert [data for data in handler.sessions[0].sent[1:]] == [b"secret\n"]
    finally:
        _close(widget)


def test_a_refusal_after_the_start_took_long_is_shown(qapp, quick):
    class Refused(_Device):
        def _line(self, line):
            self.emit("Shell access is disabled by the security policy\n")

    widget, _handler = _open(qapp, lambda tty: Refused([]))
    try:
        assert _pump(qapp, lambda: "disabled by the security policy" in widget.term.toPlainText())
        _clean(widget)
    finally:
        _close(widget)


def test_adbs_chatter_over_pipes_is_not_shown(qapp, monkeypatch):
    _pipes(monkeypatch)
    widget, handler = _open(qapp, lambda tty: _Mksh(tty))
    try:
        session = handler.sessions[0]
        _enter(widget.term, "ls")  # before adb's server is up
        with session._lock:
            session._out.clear()
        session.emit("* daemon not run")  # cut anywhere between two reads
        _pump(qapp, lambda: False, timeout=0.1)
        session.emit("ning; starting now at tcp:5037\n* daemon started successfully\nacct\ncache\n")
        assert _pump(qapp, lambda: "cache" in widget.term.toPlainText())
        session.emit("* daemon of mine\n")  # from here on it is a command's output
        assert _pump(qapp, lambda: "* daemon of mine" in widget.term.toPlainText())
        text = widget.term.toPlainText()
        assert "not running" not in text and "started successfully" not in text
        assert "acct\ncache\n" in text
    finally:
        _close(widget)


# --------------------------------------------------------------------------- #
# no device terminal
# --------------------------------------------------------------------------- #
def test_a_device_whose_every_shell_is_a_terminal_gets_no_notice_about_pipes(qapp):
    """Android 6 and older refuse ``-t`` and give a terminal without it."""
    refused = "error: target doesn't support PTY args -Tt\r\n"
    widget, handler = _open(
        qapp, lambda tty: _Ends(refused) if tty else _Mksh(tty, terminal=True))
    try:
        _settle(qapp, widget, PROMPT)
        assert handler.opened == [True, False] and widget._pty
        assert _after_banner(widget.term) == PROMPT
        assert any("PTY args" in line for line in widget.seen_trace)
    finally:
        _close(widget)


def test_the_notice_about_pipes_names_the_reason_not_the_setup_line(qapp):
    class Echoes(_Ends):
        def send(self, data):
            with self._lock:
                self._out.append(data.replace(b"\n", b"\r\n"))
            self._read = True
            return super().send(data)

    class Quiet(Echoes):
        def __init__(self):
            super().__init__("no terminals here\r\n")
            self._read = False

        @property
        def running(self):
            return not self.closed and not (self._read and not self._out)

        def read(self, size=65536):
            if not self.sent:
                return b""
            return super().read(size)

    widget, handler = _open(qapp, lambda tty: Quiet() if tty else _Mksh(tty))
    try:
        assert _pump(qapp, lambda: "No device terminal" in widget.term.toPlainText())
        assert "(no terminals here)" in widget.term.toPlainText()
        _clean(widget)
    finally:
        _close(widget)


# --------------------------------------------------------------------------- #
# the size in front of a command
# --------------------------------------------------------------------------- #
def test_a_device_without_stty_is_never_sent_one_again(qapp, quick):
    widget, handler = _open(qapp, lambda tty: _Device([_osc(rest=";/dev/pts/2;s\r\n")]))
    try:
        _settle(qapp, widget, PROMPT)
        assert widget._tty_name == "/dev/pts/2"
        widget.resize(1400, 500)
        _enter(widget.term, "ls")
        assert handler.sessions[0].sent[-1] == b"ls\n"
    finally:
        _close(widget)


def test_an_editor_that_stays_on_gets_no_size_that_would_wrap(qapp, quick):
    widget, handler = _open(qapp, lambda tty: _Device([_osc(rest=";/dev/pts/2;e")]))
    try:
        _settle(qapp, widget, PROMPT)
        widget.resize(1400, 500)
        cols = 70  # (the offscreen font is wide)
        widget._tty_size = (cols, 24)
        long = "echo " + "x" * (cols - 30)
        _enter(widget.term, long)
        _settle(qapp, widget, PROMPT)
        assert handler.sessions[0].sent[-1] == long.encode() + b"\n"
        _enter(widget.term, "ls")
        _settle(qapp, widget, PROMPT)
        assert handler.sessions[0].sent[-1].startswith(b" stty cols ")  # it fits
    finally:
        _close(widget)


def test_a_slow_echo_of_the_size_is_still_hidden(qapp, quick, monkeypatch):
    """The console stops waiting for an echo after two seconds; this one
    names a command the user never typed."""
    from adbcentral.gui import console

    monkeypatch.setattr(console, "_PENDING_ECHO_TTL_S", 0.05)
    held = []

    class Lagging(_Device):
        def send(self, data):
            if data.startswith(b" stty") and b"7718" not in data:
                held.append(data)
                self.sent.append(bytes(data))
                return True
            return super().send(data)

    widget, handler = _open(qapp, lambda tty: Lagging([_osc()]))
    try:
        _settle(qapp, widget, PROMPT)
        widget.resize(1400, 500)
        _enter(widget.term, "ls")
        assert _pump(qapp, lambda: held)
        _pump(qapp, lambda: False, timeout=0.2)
        _Mksh.send(handler.sessions[0], held[0])
        _settle(qapp, widget, "cache\n" + PROMPT)
        _clean(widget)
    finally:
        _close(widget)


# --------------------------------------------------------------------------- #
# the line itself, in real shells
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(os.name == "nt", reason="needs POSIX shells")
@pytest.mark.parametrize("shell", ["sh", "dash", "bash", "mksh", "ksh", "busybox"])
def test_the_setup_lines_end_with_their_mark_in_real_shells(qapp, shell):
    if not shutil.which(shell):
        pytest.skip(f"no {shell}")
    argv = ["busybox", "sh"] if shell == "busybox" else [shell]
    widget, _handler = _open(qapp, lambda tty: _Mksh(tty))
    try:
        for plain, word in ((False, b"ready"), (True, b"again")):
            line = widget._setup_line("/", (100, 30), plain=plain)
            done = subprocess.run(argv, input=line, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=30)
            assert done.stderr == b""
            assert done.stdout.startswith(b"\x1b]7718;" + word), done.stdout
            assert len(line) < widget._LINE_MAX
    finally:
        _close(widget)
