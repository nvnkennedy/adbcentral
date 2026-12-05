"""Terminal colours: a device's ``ls`` listing in the theme's colours, and
saving a log with the colours its view shows.

The terminal draws the colour codes toybox ``ls --color`` sends (folders
blue, links cyan, programs green, devices yellow, sockets magenta) in the
theme's 16 colours.  A save offers six formats (log_export): plain text, a
log, coloured HTML, ANSI colour text, RTF and zipped HTML, the default one
first (the ``save_format`` setting, Coloured HTML unless it says otherwise).
The terminal's history keeps the colour codes programs sent and a mark where
each prompt ends, so a coloured save shows the whole history as the terminal
showed it, not only the part on screen; without its colours every format
holds exactly the plain text a ``.log`` save writes."""

import html
import io
import os
import re
import zipfile

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QFont  # noqa: E402

from adbcentral.gui import log_export, shell_colors, theme  # noqa: E402

THREADTIME = "09-29 16:42:56.210  5927  5927 {} Finsky  : message {}"
LISTING = ("\x1b[1;34macct\x1b[0m  \x1b[1;36md\x1b[0m  \x1b[1;32mbin\x1b[0m  "
           "\x1b[1;33mnull\x1b[0m  \x1b[1;35msocket\x1b[0m  \x1b[33mfifo\x1b[0m  init.rc")


def _console(pty=True):
    from adbcentral.gui.console import AnsiConsole

    term = AnsiConsole(send_fn=lambda _data: None)
    term.set_emulate_prompt(not pty)
    if pty:
        term.set_screen_input(lambda _data: True)
    term.resize(900, 500)
    return term


def _render(term):
    while term._inq:
        term._drain_tick()


def _close(term):
    term.close_archive()
    term.deleteLater()


def _color(value):
    return QColor(value).name()


def _view_looks(term, line_no):
    """``(character, colour, bold)`` of each character of a line of the view."""
    block = term.document().findBlockByNumber(line_no)
    looks = []
    it = block.begin()
    while not it.atEnd():
        fragment = it.fragment()
        if fragment.isValid():
            fmt = fragment.charFormat()
            for ch in fragment.text():
                looks.append((ch, fmt.foreground().color().name(), fmt.fontWeight() > QFont.Normal))
        it += 1
    return looks


def _ansi(code, bold=True):
    return _color(theme.ANSI_FG[code]), bold


def _shown(term, line_no, word):
    looks = _view_looks(term, line_no)
    text = "".join(ch for ch, _c, _b in looks)
    start = text.index(word)
    found = {(c, b) for _ch, c, b in looks[start:start + len(word)]}
    assert len(found) == 1, (word, found)
    return found.pop()


def _html_looks(text):
    """The lines of a coloured HTML save as ``(character, colour, bold)``."""
    style = re.search(r"<style>(.*?)</style>", text, re.S).group(1)
    default = re.search(r"pre\{[^}]*?(?<![-\w])color:(#[0-9a-f]{6})", style).group(1)
    classes = {}
    for name, rules in re.findall(r"\.(\w+)\{([^}]*)\}", style):
        colour = re.search(r"(?<![-\w])color:(#[0-9a-f]{6})", rules)
        classes[name] = (colour.group(1) if colour else default, "font-weight:bold" in rules)
    body = text[text.index("<pre>\n") + 6:text.rindex("</pre>")]
    lines, line = [], []
    look = (default, False)
    for token in re.split(r"(<span class=\w+>|</span>)", body):
        if token.startswith("<span"):
            look = classes[token[12:-1]]
        elif token == "</span>":
            look = (default, False)
        else:
            for ch in html.unescape(token):
                if ch == "\n":
                    lines.append(line)
                    line = []
                else:
                    line.append((ch, look[0], look[1]))
    if line:
        lines.append(line)
    return lines


def _html_text(text):
    body = text[text.index("<pre>\n") + 6:text.rindex("</pre>")]
    return html.unescape(re.sub(r"<[^>]+>", "", body))


def _rtf_text(text):
    """The text of an RTF save (only what log_export writes is understood)."""
    body = text[text.index("\\cf1\n") + 5:text.rindex("}")]
    out, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch in "{}\n":
            i += 1
        elif ch == "\\":
            nxt = body[i + 1]
            if nxt in "\\{}":
                out.append(nxt)
                i += 2
                continue
            word = re.match(r"\\([a-z]+)(-?\d+)? ?", body[i:])
            name, number = word.group(1), word.group(2)
            i += word.end()
            if name == "par":
                out.append("\n")
            elif name == "tab":
                out.append("\t")
            elif name == "u":
                out.append(chr(int(number) % 0x10000))
                i += 1  # the ? stand-in
        else:
            out.append(ch)
            i += 1
    return "".join(out).encode("utf-16", "surrogatepass").decode("utf-16")


def _session(term):
    """A device terminal session like a real one: the intro, prompts the
    owner recognised, a listing toybox coloured, logcat, errors, successes."""
    term.banner("\x1b[90m┌── \x1b[1;94m• ADB Central •\x1b[0m\x1b[90m ──┐\x1b[0m\n"
                "\x1b[90m│\x1b[0m \x1b[1;97;44m USB session \x1b[0m \x1b[90m│\x1b[0m\n\n")
    term.feed("V2318:/ $ ")
    term.mark_prompt()
    term._submit_line("ls")
    term.feed(LISTING + "\r\n")
    term.feed("V2318:/ $ ")
    term.mark_prompt()
    term._submit_line("logcat -d")
    for level in "VDIWEF":
        term.feed(THREADTIME.format(level, "<a> & b") + "\r\n")
    term.feed("/system/bin/sh: adb: inaccessible or not found\r\n")
    term.feed("Success\r\n/data $ 5 is not a prompt\r\n")
    term.feed("127|V2318:/ $ ")
    term.mark_prompt()
    term._submit_line("echo failed")
    term.feed("failed\r\n")
    term.feed("V2318:/ # ")
    term.mark_prompt()
    _render(term)


def _save(term, tmp_path, fmt):
    path = tmp_path / ("saved" + log_export.EXTENSIONS[fmt])
    term.save_output(str(path), fmt)
    return path


# --------------------------------------------------------------------------- #
# ls in colour
# --------------------------------------------------------------------------- #
def test_a_toybox_listing_is_drawn_in_the_themes_colours(qapp):
    """toybox ls --color: folders bold blue, links bold cyan, programs bold
    green, devices bold yellow, sockets bold magenta, fifos yellow, files plain."""
    term = _console()
    try:
        term.feed(LISTING + "\r\n")
        _render(term)
        assert _shown(term, 0, "acct") == _ansi(34)
        assert _shown(term, 0, "d") == _ansi(36)
        assert _shown(term, 0, "bin") == _ansi(32)
        assert _shown(term, 0, "null") == _ansi(33)
        assert _shown(term, 0, "socket") == _ansi(35)
        assert _shown(term, 0, "fifo") == _ansi(33, bold=False)
        assert _shown(term, 0, "init.rc") == (_color(theme.TERM_FG), False)
    finally:
        _close(term)


def test_the_colours_toybox_ls_uses_read_on_the_terminal():
    for code in (32, 33, 34, 35, 36):
        colour = theme.ANSI_FG[code]
        lighter, darker = sorted((log_export._luminance(colour),
                                  log_export._luminance(theme.TERM_BG)), reverse=True)
        assert (lighter + 0.05) / (darker + 0.05) >= 4.5, code


def test_a_listing_with_a_file_named_like_an_error_has_no_word_coloured(qapp):
    term = _console()
    try:
        term.feed("\x1b[1;34mlogs\x1b[0m  failed  error\r\n")
        _render(term)
        assert _shown(term, 0, "failed") == (_color(theme.TERM_FG), False)
        assert _shown(term, 0, "error") == (_color(theme.TERM_FG), False)
    finally:
        _close(term)


# --------------------------------------------------------------------------- #
# the history keeps the colours
# --------------------------------------------------------------------------- #
def test_the_history_keeps_colour_codes_and_prompt_marks_and_a_plain_save_has_none(qapp, tmp_path):
    term = _console()
    try:
        term.feed("V2318:/ $ ")
        term.mark_prompt()
        term.feed("\x1b[2K\x1b[5G\x1b]0;title\x07" + LISTING + "\r\n")
        _render(term)
        kept = "".join(term._sb.lines_job()())
        assert "\x1b[1;34macct\x1b[0m" in kept and shell_colors.PROMPT_MARK in kept
        assert "\x1b[2K" not in kept and "\x1b[5G" not in kept and "title" not in kept
        plain = "V2318:/ $ acct  d  bin  null  socket  fifo  init.rc\n"
        assert term._sb.full_text() == plain
        out = _save(term, tmp_path, "log")
        assert out.read_text(encoding="utf-8") == plain
        assert "\x1b" not in term._sb.memory_text()
    finally:
        _close(term)


def test_a_plain_save_of_a_history_on_disk_has_no_colour_code_where_a_read_cuts_one(
        qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPlainTextEdit

    from adbcentral.gui import scrollback
    from adbcentral.gui.scrollback import Scrollback

    monkeypatch.setattr(scrollback, "_COPY_CHUNK", 7)  # every escape is cut somewhere
    edit = QPlainTextEdit()
    sb = Scrollback(edit, styled=True)
    sb._MEMORY_LIMIT = 8
    styled = "".join(f"\x1b[1;3{n % 8}mname{n}\x1b[0m  {shell_colors.PROMPT_MARK}x{n}\n"
                     for n in range(400))
    try:
        for start in range(0, len(styled), 333):
            sb.archive(styled[start:start + 333])
        plain = shell_colors.STYLE_ESC_RE.sub("", styled)
        out = tmp_path / "plain.log"
        sb.save_to(str(out))
        assert out.read_bytes().decode("utf-8") == plain
        assert sb.full_text() == plain
        assert list(sb.iter_lines()) == plain.splitlines()
        assert "".join(sb.lines_job()()) == styled
    finally:
        sb.close()


# --------------------------------------------------------------------------- #
# the coloured save looks like the terminal
# --------------------------------------------------------------------------- #
def test_the_coloured_save_shows_every_line_as_the_terminal_does(qapp, tmp_path):
    """Each character the terminal shows has the same colour and weight in
    the saved HTML (blanks aside: their colour does not show)."""
    term = _console()
    try:
        _session(term)
        saved = _html_looks(_save(term, tmp_path, "html").read_text(encoding="utf-8"))
        view = term.toPlainText().split("\n")
        assert ["".join(ch for ch, _c, _b in line) for line in saved] == view
        coloured = 0
        for number, line in enumerate(saved):
            shown = _view_looks(term, number)
            assert [(ch, c, b) for ch, c, b in line if not ch.isspace()] == \
                   [(ch, c, b) for ch, c, b in shown if not ch.isspace()], view[number]
            coloured += any(c != _color(theme.TERM_FG) for ch, c, _b in line if not ch.isspace())
        assert coloured >= 10  # the session's colours are there, not just the text
    finally:
        _close(term)


def test_the_saved_prompt_listing_logcat_and_words_have_their_colours(qapp, tmp_path):
    term = _console()
    try:
        _session(term)
        lines = _html_looks(_save(term, tmp_path, "html").read_text(encoding="utf-8"))
        text = ["".join(ch for ch, _c, _b in line) for line in lines]

        def look(line, word):
            start = text[line].index(word)
            found = {(c, b) for _ch, c, b in lines[line][start:start + len(word)]}
            assert len(found) == 1, (word, found)
            return found.pop()

        prompt = text.index("V2318:/ $ ls")
        assert look(prompt, "V2318") == (_color(theme.TERM_PROMPT_COLORS["host"][0]), True)
        assert look(prompt, "ls") == (_color(theme.TERM_FG), False)  # typed: untouched
        assert look(prompt + 1, "acct") == _ansi(34)
        assert look(prompt + 1, "bin") == _ansi(32)
        warning = text.index(THREADTIME.format("W", "<a> & b"))
        assert look(warning, "Finsky") == (_color(theme.LOGCAT_LEVELS["W"]), False)
        assert look(warning - 1, "Finsky") == (_color(theme.TERM_FG), False)  # I: routine
        assert look(warning + 2, "Finsky") == (_color(theme.LOGCAT_LEVELS["F"]), True)
        error = text.index("/system/bin/sh: adb: inaccessible or not found")
        assert look(error, "not found") == (_color(theme.TERM_MEANING_COLORS["error"][0]), True)
        assert look(error + 1, "Success") == (_color(theme.TERM_MEANING_COLORS["success"][0]), False)
        assert look(error + 2, "/data $ 5") == (_color(theme.TERM_FG), False)  # no prompt
        status = text.index("127|V2318:/ $ echo failed")
        assert look(status, "127|") == (_color(theme.TERM_PROMPT_COLORS["status"][0]), True)
        assert look(status, "failed") == (_color(theme.TERM_FG), False)  # typed
        assert look(status + 1, "failed") == (_color(theme.TERM_MEANING_COLORS["error"][0]), True)
        assert look(len(text) - 1, "#") == (_color(theme.TERM_PROMPT_COLORS["root"][0]), True)
        assert look(1, "USB session") == (_color(theme.ANSI_FG[97]), True)  # the intro
    finally:
        _close(term)


def test_the_html_is_compact_and_looks_like_the_terminal(qapp, tmp_path):
    term = _console()
    try:
        _session(term)
        text = _save(term, tmp_path, "html").read_text(encoding="utf-8")
        assert text.count("<style>") == 1 and "style=" not in text
        assert f"background-color:{theme.TERM_BG}" in text and f"color:{theme.TERM_FG}" in text
        assert "monospace" in text and f"font-size:{term.font_size()}pt" in text
        classes = re.findall(r"<span class=(\w+)>", text)
        assert classes and all(len(name) <= 2 for name in classes)
        body = text[text.index("<pre>"):]
        assert "\nSuccess" not in body  # a coloured word, in a span
        assert "\n09-29 16:42:56.210  5927  5927 I Finsky" in body  # a plain line: no span
        # neighbours of one look share one span: "V2318" is one, not five
        assert ">V2318</span>" in body
    finally:
        _close(term)


def _realistic_history(term, lines=3000):
    """Mostly logcat, with listings, prompts, errors and successes."""
    n = 0
    while n < lines:
        term.feed("V2318:/sdcard $ ")
        term.mark_prompt()
        term._submit_line("ls")
        for _ in range(4):
            term.feed("\x1b[1;34mAlarms\x1b[0m  \x1b[1;34mDCIM\x1b[0m  Download.zip  notes.txt  "
                      "\x1b[1;36mlink\x1b[0m  \x1b[1;32mrun.sh\x1b[0m  photo_0001.jpg\r\n")
        term.feed("V2318:/sdcard $ ")
        term.mark_prompt()
        term._submit_line("logcat -d")
        for i in range(40):
            level = "W" if i % 9 == 0 else "E" if i % 23 == 0 else "IDV"[i % 3]
            term.feed(f"12-05 18:17:{i % 60:02d}.{i:03d}  1234  5678 {level} ActivityManager: "
                      f"Start proc {i}:com.example.app/u0a123 for service {{com.example/.Sync}}\r\n")
        term.feed("rm: /system/app: Read-only file system\r\nSuccess\r\n")
        n += 50
    _render(term)


def test_the_html_of_a_realistic_history_stays_close_to_the_plain_size(qapp, tmp_path):
    term = _console()
    try:
        _realistic_history(term)
        plain = _save(term, tmp_path, "log").stat().st_size
        coloured = _save(term, tmp_path, "html").stat().st_size
        assert coloured < 1.3 * plain, (plain, coloured)
        assert _save(term, tmp_path, "zip").stat().st_size < plain / 5
    finally:
        _close(term)


def test_a_line_typed_or_only_looking_like_a_prompt_is_drawn_and_saved_alike(qapp, tmp_path):
    """Over pipes the console draws the prompt: saved in its colours; a line
    that only looks like a prompt is not; a typed line has no words coloured."""
    term = _console(pty=False)
    try:
        term.set_prompt("shell@V2318")
        term.show_prompt()
        term._submit_line("echo error")
        term.feed("error\n$ not a prompt\n")
        _render(term)
        lines = _html_looks(_save(term, tmp_path, "html").read_text(encoding="utf-8"))
        text = ["".join(ch for ch, _c, _b in line) for line in lines]
        assert text[:3] == ["shell@V2318:/ $ echo error", "error", "$ not a prompt"]
        for number in range(3):
            shown = _view_looks(term, number)
            assert [x for x in lines[number] if not x[0].isspace()] == \
                   [x for x in shown if not x[0].isspace()]
        assert lines[0][0][1] == _color(theme.TERM_PROMPT_COLORS["user"][0])
        assert lines[0][-1][1] == _color(theme.TERM_FG)  # "error" typed
        assert lines[1][0][1] == _color(theme.TERM_MEANING_COLORS["error"][0])
        assert {c for _ch, c, _b in lines[2]} == {_color(theme.TERM_FG)}
    finally:
        _close(term)


def test_a_colour_left_on_ends_with_its_stream_in_the_save(qapp, tmp_path):
    term = _console()
    try:
        term.feed("\x1b[31mred, never reset\r\n")
        term.notice("[shell reopened]")
        term.feed("plain again\r\n")
        _render(term)
        lines = _html_looks(_save(term, tmp_path, "html").read_text(encoding="utf-8"))
        assert lines[0][0][1] == _color(theme.ANSI_FG[31])
        assert "".join(ch for ch, _c, _b in lines[1]) == "plain again"  # notices: not saved
        assert {c for _ch, c, _b in lines[1]} == {_color(theme.TERM_FG)}
    finally:
        _close(term)


def test_a_history_that_spilled_to_disk_keeps_its_colours(qapp, tmp_path):
    term = _console()
    term._sb._MEMORY_LIMIT = 64
    try:
        for n in range(200):
            term.feed(f"\x1b[1;34mfolder{n}\x1b[0m  file{n}\r\n")
        _render(term)
        assert term._sb._writer is not None  # on disk
        lines = _html_looks(_save(term, tmp_path, "html").read_text(encoding="utf-8"))
        assert len(lines) == 200
        assert all(line[0][1:] == _ansi(34) and line[-1][1] == _color(theme.TERM_FG)
                   for line in lines)
    finally:
        _close(term)


# --------------------------------------------------------------------------- #
# every format holds the plain text
# --------------------------------------------------------------------------- #
def _plain_of(fmt, path):
    if fmt == "zip":
        with zipfile.ZipFile(path) as archive:
            assert archive.namelist() == [path.stem + ".html"]
            return _html_text(archive.read(path.stem + ".html").decode("utf-8"))
    text = path.read_bytes().decode("utf-8")
    if fmt == "html":
        return _html_text(text)
    if fmt == "ansi":
        return re.sub(r"\x1b\[[0-9;]*m", "", text)
    if fmt == "rtf":
        return _rtf_text(text)
    return text


@pytest.mark.parametrize("fmt", ["txt", "html", "ansi", "rtf", "zip"])
def test_every_format_holds_the_plain_text(qapp, tmp_path, fmt):
    term = _console()
    try:
        _session(term)
        term.feed("tab\there, braces {x} \\ back, ünïcødé, emoji 😀\r\n")
        _render(term)
        plain = _save(term, tmp_path, "log").read_text(encoding="utf-8")
        assert _plain_of(fmt, _save(term, tmp_path, fmt)) == plain
    finally:
        _close(term)


def test_ansi_text_uses_the_terminals_codes(qapp, tmp_path):
    term = _console()
    try:
        _session(term)
        text = _save(term, tmp_path, "ansi").read_text(encoding="utf-8")
        assert "\x1b[1;34macct\x1b[0m" in text  # one of the 16 colours: its code
        assert "\x1b[1;32mV2318\x1b[0m" in text  # the device's green: one of the 16
        red, green, blue = (int(theme.TERM_PROMPT[i:i + 2], 16) for i in (1, 3, 5))
        assert f"\x1b[38;2;{red};{green};{blue}m/\x1b[0m" in text  # any other: true colour
        assert "\n09-29 16:42:56.210  5927  5927 I Finsky" in text  # a plain line as it is
    finally:
        _close(term)


def test_rtf_colours_read_on_white_paper(qapp, tmp_path):
    term = _console()
    try:
        _session(term)
        text = _save(term, tmp_path, "rtf").read_text(encoding="ascii")
        assert text.startswith("{\\rtf1\\ansi") and text.rstrip().endswith("}")
        assert "{\\fonttbl{\\f0\\fmodern\\fcharset0 " + term.font().family() + ";}}" in text
        table = re.search(r"\{\\colortbl;(.*?)\}", text).group(1)
        colours = ["#%02x%02x%02x" % tuple(map(int, rgb))
                   for rgb in re.findall(r"\\red(\d+)\\green(\d+)\\blue(\d+);", table)]
        backgrounds = {int(n) for n in re.findall(r"\\highlight(\d+)", text)}
        texts = {int(n) for n in re.findall(r"\\cf(\d+)", text)}
        for number in texts:
            if any(f"\\highlight{b}\\cf{number}" in text for b in backgrounds):
                continue  # on its own background, in the terminal's colours
            assert 1.05 / (log_export._luminance(colours[number - 1]) + 0.05) >= 4.5
        assert "\\u9484?" in text  # "┌", as RTF writes what is not ASCII
    finally:
        _close(term)


# --------------------------------------------------------------------------- #
# the save dialog and the setting
# --------------------------------------------------------------------------- #
def _setting(monkeypatch, value):
    from adbcentral.gui import settings as settings_mod

    real = settings_mod.get
    monkeypatch.setattr(settings_mod, "get",
                        lambda key, default=None: value if key == "save_format" else real(key, default))


@pytest.mark.parametrize("value, fmt", [(None, "html"), ("html", "html"), ("rtf", "rtf"),
                                        ("txt", "txt"), ("log", "log"), ("ansi", "ansi"),
                                        ("zip", "zip"), ("pdf", "html")])
def test_the_save_dialog_offers_the_default_format_first(qapp, monkeypatch, value, fmt):
    from PySide6.QtWidgets import QFileDialog

    _setting(monkeypatch, value)
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *args, **_kw: asked.append(args) or ("", "")))
    term = _console()
    try:
        term._save_output()
    finally:
        _close(term)
    _parent, title, path, filters = asked[0]
    assert title == "Save terminal output"
    assert os.path.basename(path).startswith("adbcentral-shell-")
    assert path.endswith(log_export.EXTENSIONS[fmt])
    types = filters.split(";;")
    assert len(types) == 6 and types[0] == f"{log_export.LABELS[fmt]} (*{log_export.EXTENSIONS[fmt]})"
    assert [t[t.index("(*") + 2:-1] for t in types][1:] == \
           [log_export.EXTENSIONS[f] for f in log_export.FORMATS if f != fmt]


@pytest.mark.parametrize("name, fmt", [("a.txt", "txt"), ("a.log", "log"), ("a.HTML", "html"),
                                       ("a.htm", "html"), ("a.ansi", "ansi"), ("a.rtf", "rtf"),
                                       ("a.zip", "zip"), ("a.dat", "log")])
def test_the_file_is_written_in_the_format_its_extension_names(name, fmt):
    assert log_export.format_for_path(os.path.join("C:\\out", name)) == fmt


def test_the_type_picked_in_the_dialog_decides_the_format(qapp, monkeypatch, tmp_path):
    """The dialog makes the extension follow the type picked: the file is
    written in the format of the name it returns."""
    from adbcentral.gui import fileutil

    _setting(monkeypatch, "html")
    calls = []
    monkeypatch.setattr(fileutil, "save_output",
                        lambda parent, title, name, write, **kw: calls.append((name, write, kw)))
    term = _console()
    try:
        _session(term)
        term._save_output()
        name, write, kw = calls[0]
        assert name.endswith(".html") and kw["suffix"] == ".html"
        assert kw["file_filter"].startswith("Coloured HTML (*.html);;")
        write(str(tmp_path / "picked.rtf"))
        assert (tmp_path / "picked.rtf").read_text(encoding="ascii").startswith("{\\rtf1")
    finally:
        _close(term)


def test_settings_offers_save_logs_as_with_six_choices(qapp, monkeypatch):
    from adbcentral.gui.settings_dialog import SettingsDialog

    _setting(monkeypatch, None)
    dialog = SettingsDialog()
    try:
        box = dialog.save_format
        assert [box.itemData(i) for i in range(box.count())] == list(log_export.FORMATS)
        assert box.currentData() == "html"
        assert dialog.changed_settings() == {}
        box.setCurrentIndex(box.findData("rtf"))
        assert dialog.changed_settings() == {"save_format": "rtf"}
    finally:
        dialog.deleteLater()


# --------------------------------------------------------------------------- #
# Logcat's and the log's saves
# --------------------------------------------------------------------------- #
def test_logcat_saves_each_line_in_its_prioritys_colour(qapp, monkeypatch, tmp_path):
    from adbcentral.gui.logcat_view import LogcatPanel

    panel = LogcatPanel(None)
    try:
        lines = [THREADTIME.format(level, n) for n, level in enumerate("VDIWEF")]
        panel._capture.add(lines + ["plain text"])
        write = panel.save_job()
        write(str(tmp_path / "logcat.log"), "log")
        write(str(tmp_path / "logcat.html"), "html")
        assert (tmp_path / "logcat.log").read_text(encoding="utf-8") == "\n".join(lines) + "\nplain text\n"
        text = (tmp_path / "logcat.html").read_text(encoding="utf-8")
        assert _html_text(text) == (tmp_path / "logcat.log").read_text(encoding="utf-8")
        looks = _html_looks(text)
        for line, level in zip(looks, "VDIWEF"):
            assert {c for _ch, c, _b in line} == {_color(theme.LOGCAT_LEVELS[level])}
        assert {c for _ch, c, _b in looks[-1]} == {_color(theme.LOGCAT_DEFAULT)}
    finally:
        panel.close_panel()


def test_the_log_saves_in_its_tones_and_its_plain_text_as_before(qapp, monkeypatch, tmp_path):
    from adbcentral.gui import fileutil, log_panel

    panel = log_panel.LogPanel()
    writes = []
    monkeypatch.setattr(fileutil, "save_output",
                        lambda _parent, _title, name, write, **kw: writes.append((name, write)))
    _setting(monkeypatch, "html")
    try:
        panel.append("[WARNING] low battery")
        panel.append("[OK] pushed 3 files")
        panel._save()
        name, write = writes[0]
        assert name.startswith("adbcentral-log-") and name.endswith(".html")
        write(str(tmp_path / "log.log"))
        write(str(tmp_path / "log.html"))
        plain = (tmp_path / "log.log").read_text(encoding="utf-8").splitlines()
        assert [line[9:] for line in plain] == ["WARN low battery", "OK   pushed 3 files"]
        looks = _html_looks((tmp_path / "log.html").read_text(encoding="utf-8"))
        assert ["".join(ch for ch, _c, _b in line) for line in looks] == plain
        _rank, _badge, warn_badge, warn_text = log_panel._LEVELS["WARNING"]
        assert looks[0][0][1] == _color(theme.LOG_TIMESTAMP)
        assert looks[0][9][1:] == (_color(warn_badge), True)
        assert looks[0][-1][1:] == (_color(warn_text), False)
    finally:
        panel.deleteLater()


def test_writers_stream_a_body_bigger_than_memory_holds(monkeypatch):
    monkeypatch.setattr(log_export, "_SPOOL_MAX", 64)  # the body goes to a temporary file
    items = [([("line %d " % n, None), ("coloured", ("#ff0000", None, n % 2 == 0))], "\n")
             for n in range(2000)]
    page = log_export.Page("#d4d6da", "#0e0e10")
    out = io.StringIO()
    log_export.write_html(iter(items), out, page)
    assert _html_text(out.getvalue()) == "".join("line %d coloured\n" % n for n in range(2000))
    out = io.StringIO()
    log_export.write_rtf(iter(items), out, page)
    assert out.getvalue().count("\\par\n") == 2000
    assert _rtf_text(out.getvalue()) == "".join("line %d coloured\n" % n for n in range(2000))
