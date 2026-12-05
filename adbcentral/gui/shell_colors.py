"""What the terminal colours by itself: what output means, device prompts and
logcat lines.

Colour is kept for what matters.  In plain output only the words that say
something went wrong (an error, "Permission denied", "blocked"), needs
attention (a warning) or worked ("Success", "3 files pushed") are coloured
(:func:`meaning_spans`); a listing or a file's text stays in the default
colour.  A device shell on a terminal prints its own plain prompt
(``[N|]host:/path $``), which the console draws in one quiet colour, red
where it means something (a failed command's status, root's ``#``).  Of
``adb logcat``'s lines only warnings, errors and fatal ones are coloured.
The console asks this module where these are, and paints them in the
theme's colours.  Pure Python with no Qt import, so it is tested on its own.

Only lines that clearly are logcat lines count: each of logcat's formats
(threadtime, time, brief, tag, process, thread and long, with the uid,
year, usec/nsec, zone, epoch and monotonic variants) has its own exact
shape, so ``ls -l``, ``dmesg`` or an ``I/O error:`` message is left alone.

A saved history keeps these colours too (:func:`terminal_runs`): the
console's history file holds the colour codes programs sent (``ls``'s, a
coloured prompt's) and :data:`PROMPT_MARK` where a prompt ends; the rules
above are applied again to its lines, as the console applied them.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

# logcat's priority letters (A: an assert, from older Androids).
LEVELS = "VDIWEFA"

_L = f"[{LEVELS}]"
# month-day time with milli, micro or nano seconds, an optional year and zone;
# or seconds since the epoch / boot (-v epoch, -v monotonic)
_STAMP = r"(?:(?:\d{4}-)?\d\d-\d\d \d\d:\d\d:\d\d\.\d{3,9}(?: [+-]\d{4})?| *\d+\.\d{3,9})"
# -v uid puts "name:" or "10123:" (%5s:) in front of the pid
_UID = r"(?: *[^\s:()]+:)?"
# a pid or tid, which logcat prints as %5d
_ID = r"(?: {4}\d| {3}\d\d| {2}\d{3}| \d{4}|\d{5,})"
_LOGCAT_LINE = re.compile(
    # threadtime: 09-29 16:42:56.210  5927  5927 I Finsky  : message
    rf"{_STAMP} {_UID}{_ID} {_ID} (?P<threadtime>{_L}) "
    # time: 09-29 16:42:56.210 I/Finsky  ( 5927): message
    rf"|{_STAMP} (?P<time>{_L})/[^\n]*?\({_UID}{_ID}\): "
    # long: [ 09-29 16:42:56.210  5927: 5927 I/Finsky  ]  (the message follows)
    rf"|\[ {_STAMP} {_UID}{_ID}:{_ID} (?P<long>{_L})/[^\n]* \]$"
    # brief: I/Finsky  ( 5927): message
    rf"|(?P<brief>{_L})/[^\n]*?\({_UID}{_ID}\): "
    # thread: I( 5927: 5927) message
    rf"|(?P<thread>{_L})\({_UID}{_ID}:{_ID}\) "
    # process: I( 5927) message  (Finsky)
    rf"|(?P<process>{_L})\({_UID}{_ID}\) "
    # tag: I/Finsky  : message (a one-word tag, padded to 8: checked below)
    rf"|(?P<tag>{_L})/[^\s:()]+ *: "
)


def _match(line: str):
    match = _LOGCAT_LINE.match(line)
    if match is not None and match.lastgroup == "tag" and match.end() - 4 < 8:
        return None  # "E/x: …": logcat pads the tag to 8 characters
    return match


def logcat_level(line: str) -> Optional[str]:
    """The priority letter of *line* when it is a logcat line, else None."""
    match = _match(line)
    if match is None:
        return None
    return match.group(match.lastgroup)


def is_long_header(line: str) -> bool:
    """Whether *line* opens an entry of ``logcat -v long`` (its message lines
    follow, up to an empty line, and share its priority)."""
    match = _match(line)
    return match is not None and match.lastgroup == "long"


class LogcatLines:
    """Follows logcat lines one complete line at a time: :meth:`level` gives
    a line's priority, carrying a ``-v long`` header's to its message lines."""

    def __init__(self):
        self._carry = None

    def reset(self) -> None:
        self._carry = None

    def level(self, line: str) -> Optional[str]:
        match = _match(line)
        if match is not None:
            level = match.group(match.lastgroup)
            self._carry = level if match.lastgroup == "long" else None
            return level
        if self._carry is not None:
            if not line.strip():
                self._carry = None  # the empty line that ends a long entry
                return None
            return self._carry
        return None


# logcat's priorities that are coloured in a terminal: the rest are routine
COLOURED_LEVELS = "WEFA"


# ------------------------------------------------------------------- meaning
# The words that say what happened, as the terminal colours them: something
# failed or was refused, needs attention, or worked.  Matched as words of
# their own and in any case, the longest phrase first: "not found" is a
# failure (not "found"), "0 errors" a success (not "errors").
MEANING_KINDS = ("error", "warning", "success")
_ERROR_PHRASES = (
    "permission denied", "permission denial", "access denied", "access is denied",
    "operation not permitted", "not permitted", "read-only file system",
    "no such file or directory", "no such file", "no such device", "no such process",
    "no space left on device", "out of memory", "is a directory", "not a directory",
    "directory not empty", "resource busy",
    "does not exist", "not found", "not recognized", "not recognised", "not installed",
    "not connected", "not allowed", "not authorized", "not responding", "unknown command",
    "unknown option", "connection refused", "connection reset", "no route to host",
    "network is unreachable", "unreachable", "timed out", "offline", "unauthorized",
    "unauthorised", "forbidden", "denied", "blocked", "refused", "rejected", "fail", "fails",
    "failed", "failure", "failures", "fatal", "error", "errors", "exception", "cannot",
    "can't", "could not", "couldn't", "unable to", "invalid", "illegal",
    "segmentation fault", "core dumped", "aborted", "crashed", "killed", "panic",
)
_WARNING_PHRASES = (
    "warning", "warnings", "warn", "deprecated", "retrying", "not supported",
    "unsupported", "disconnected",
)
_SUCCESS_PHRASES = (
    "success", "successful", "successfully", "succeeded", "0 errors", "no errors",
    "without errors", "without error", "0 failed", "0 failures", "0 warnings", "no warnings",
    "connected to", "already connected to", "completed", "done", "installed", "passed",
    "pushed", "pulled", "copied",
)


def _trie(phrases) -> str:
    """A pattern for any of *phrases* (lower case; a space in one matches any
    blanks) as a tree of their letters: a line is read letter by letter, not
    phrase by phrase, which keeps a flood of output fast.  Where one phrase
    goes on from another, the longer one is tried first."""
    heads = {}
    for phrase in phrases:
        if phrase:
            heads.setdefault(phrase[0], []).append(phrase[1:])
    if not heads:
        return ""
    branches = [(r"\s+" if head == " " else re.escape(head)) + _trie(tails)
                for head, tails in sorted(heads.items())]
    body = branches[0] if len(branches) == 1 else "(?:" + "|".join(branches) + ")"
    return f"(?:{body})?" if "" in phrases else body


# what each phrase says (see MEANING_KINDS)
_KIND = {phrase: kind for kind, phrases in (
    ("error", _ERROR_PHRASES), ("warning", _WARNING_PHRASES), ("success", _SUCCESS_PHRASES),
) for phrase in phrases}

# A word of its own: not part of another word, an identifier, a path, a file
# name or an option ("mFailed", "fail_count", "/data/fail", "error.log",
# "--no-error", "non-fatal"), and not a setting's name ("granted=true").
_BEFORE = r"(?<![\w/\\.@$-])"
_AFTER = r"(?![\w/\\@$=-])(?!\.\w)"
_MEANING = re.compile(
    rf"{_BEFORE}(?:(?P<phrase>{_trie(_KIND)})|(?-i:(?P<ok>OK))){_AFTER}"
    # errors by name, in the case they are written in ("onError" is none): an
    # exception's class (IOException, java.lang.OutOfMemoryError) and a
    # package manager's failure (INSTALL_FAILED_VERSION_DOWNGRADE)
    r"|(?-i:(?<![\w.$])(?:[a-z_$][\w$]*\.)*[A-Z][\w$]*(?:Exception|Error)\b(?!\.\w)"
    r"|\b[A-Z]+(?:_[A-Z]+)*_FAILED(?:_[A-Z0-9]+)*\b)",
    re.IGNORECASE,
)

# Words too common in output to tell a line apart: a phrase is looked for by
# one of its other words ("no such device" by "such").
_COMMON = frozenset((
    "access", "already", "connection", "device", "does", "file", "network", "operation",
    "process", "resource", "unknown", "without",
))


def _triggers(phrases) -> Tuple[str, ...]:
    """A word of each phrase, the longest one that is not common, leaving out
    those another one is part of ("errors" is found by looking for "error")."""
    words = set()
    for phrase in phrases:
        split = phrase.lower().split()
        words.add(max([w for w in split if w not in _COMMON] or split, key=len))
    return tuple(sorted(w for w in words if not any(o != w and o in w for o in words)))


# A line is searched only when one of these is in it (lower-cased): most
# output says none of it, so a flood of text or a long listing costs little.
_TRIGGERS = _triggers(_ERROR_PHRASES + _WARNING_PHRASES + _SUCCESS_PHRASES)
_TRIGGER = re.compile(_trie(_TRIGGERS))
_LONGEST = 4096  # a longer line is not searched (a binary dump, minified text)


def _lower(text: str) -> str:
    """*text* in the lower case the phrases are written in.  In any case
    their "i" also stands for the Turkish "İ" and "ı" (what Java's
    toUpperCase() and toLowerCase() make of it where the locale is Turkish)
    and their "s" for the long "ſ", which ``str.lower`` leaves as they are."""
    text = text.lower()
    if not text.isascii():
        text = text.replace("i\u0307", "i").replace("\u0131", "i").replace("\u017f", "s")
    return text


def may_mean(line: str) -> bool:
    """Whether *line* may have words :func:`meaning_spans` finds: a quick look
    that rules out most output without searching it."""
    if len(line) > _LONGEST:
        return False
    return "OK" in line or _TRIGGER.search(_lower(line)) is not None


def meaning_spans(line: str, sure: bool = False) -> List[Tuple[int, int, str]]:
    """``(start, end, kind)`` of the words in *line* that say something went
    wrong or was refused (``"error"``), needs attention (``"warning"``) or
    worked (``"success"``), in order.  See :data:`MEANING_KINDS`.  *sure*:
    the caller had the quick look (:func:`may_mean`) at all of *line* itself."""
    if not line or not (sure or may_mean(line)):
        return []
    spans = []
    for match in _MEANING.finditer(line):
        phrase = match.group("phrase")
        if phrase is not None:
            kind = _KIND.get(" ".join(_lower(phrase).split()))
            if kind is None:
                continue  # a letter the search takes for a phrase's, and _lower does not
        else:
            kind = "success" if match.group("ok") else "error"
        spans.append((match.start(), match.end(), kind))
    return spans


# A device shell prompt at the start of a line: mksh's "[N|]host:/path $ "
# ("#" as root), with user@ in front on some builds, busybox's "/path # ", a
# bare "$ ".  Whatever follows the marker and its space is the command.
_PROMPT = re.compile(
    r"(?P<status>\d+\|)?"
    r"(?:(?P<user>[^\s@:/|$#]+@)?(?P<host>[^\s@:/|$#]+)(?P<colon>:))?"
    r"(?P<path>[/~][^\n]*?)?"
    r" ?(?P<mark>[$#])(?= |$)"
)
PROMPT_PARTS = ("status", "user", "host", "colon", "path", "mark")


def prompt_spans(line: str) -> Optional[List[Tuple[int, int, str]]]:
    """``(start, end, part)`` for each part of the prompt that starts *line*
    (see :data:`PROMPT_PARTS`), or None when the line starts with none.  The
    marker's part is ``"mark"`` for ``$`` and ``"root"`` for ``#``."""
    match = _PROMPT.match(line)
    if match is None:
        return None
    spans = []
    for part in PROMPT_PARTS:
        if match.group(part):
            name = part
            if part == "mark" and match.group(part) == "#":
                name = "root"
            spans.append((match.start(part), match.end(part), name))
    return spans


# ------------------------------------------------------------ saved history
# What the console's history file keeps besides the text (see console.py's
# _archive_text): the SGR colour codes a program sent, at most this many
# characters of parameters each, and PROMPT_MARK where a prompt the console
# coloured ends (or where a line typed into the terminal starts).  OSC 133's
# "B" is what a terminal's shell integration writes there.  A plain read
# leaves both out (STYLE_ESC_RE).
SGR_KEEP_MAX = 64
PROMPT_MARK = "\x1b]133;B\x07"
STYLE_ESC_RE = re.compile(r"\x1b(?:\[[0-9;:]*m|\]133;B\x07)")
STYLE_ESC_BYTES_RE = re.compile(rb"\x1b(?:\[[0-9;:]*m|\]133;B\x07)")
_TOKEN_RE = re.compile(r"\x1b\[([0-9;:]*)m|\x1b\]133;B\x07")

# A run's look: ``(foreground, background, bold)``, colours as "#rrggbb" or
# None for the terminal's own; None is the default look.
Style = Optional[Tuple[Optional[str], Optional[str], bool]]
Runs = List[Tuple[str, Style]]

# xterm 256-colour cube levels (indices 16-231), as the console uses them.
_CUBE = (0, 95, 135, 175, 215, 255)


def _hex(red: int, green: int, blue: int) -> str:
    return "#%02x%02x%02x" % (red, green, blue)


def _sgr_int(value):
    if value in ("", None):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class SgrColours:
    """Follows SGR codes as AnsiConsole draws them (its ``_sgr_params``):
    bold, the 16 colours in the theme's shades, 256 colours and true colour,
    in their ``;`` and ``:`` forms.  Other attributes are not drawn, so they
    are not followed either.  *palette*: see :func:`terminal_runs`."""

    def __init__(self, palette: dict):
        self._default = (palette.get("fg") or "").lower()
        self._fg16 = palette.get("fg16", {})
        self._bg16 = palette.get("bg16", {})
        self.style: Style = None
        self._seen = {}  # (look, params) -> the look after them: a listing repeats a few codes

    def _colour256(self, index: int, background: bool):
        if index < 16:
            if index < 8:
                key = (40 if background else 30) + index
            else:
                key = (100 if background else 90) + index - 8
            return (self._bg16 if background else self._fg16).get(key)
        if index < 232:
            index -= 16
            return _hex(_CUBE[index // 36], _CUBE[(index // 6) % 6], _CUBE[index % 6])
        level = 8 + (index - 232) * 10
        return _hex(level, level, level)

    def apply(self, params: str) -> Style:
        """The look after the SGR code with *params* (``"1;34"``)."""
        key = (self.style, params)
        style = self._seen.get(key, self)
        if style is self:
            style = self._seen[key] = self._apply(params)
            if len(self._seen) > 4096:
                self._seen.clear()
        self.style = style
        return style

    def _apply(self, params: str) -> Style:
        fg, bg, bold = self.style or (None, None, False)
        parts = params.split(";") if params else ["0"]
        i = 0
        while i < len(parts):
            part = parts[i]
            target, mode, values = None, None, ()
            if ":" in part:
                fields = part.split(":")
                head = _sgr_int(fields[0])
                i += 1
                if head in (38, 48, 58) and len(fields) >= 3:
                    target, mode = head, _sgr_int(fields[1])
                    values = fields[2:3] if mode == 5 else (fields[-3:] if len(fields) >= 5 else ())
                elif head is not None:
                    fg, bg, bold = self._one(head, fg, bg, bold)
                    continue
            else:
                n = _sgr_int(part)
                if n in (38, 48, 58):
                    mode = _sgr_int(parts[i + 1]) if i + 1 < len(parts) else None
                    if mode == 5 and i + 2 < len(parts):
                        target, values = n, parts[i + 2:i + 3]
                        i += 3
                    elif mode == 2 and i + 4 < len(parts):
                        target, values = n, parts[i + 2:i + 5]
                        i += 5
                    else:
                        i += 2  # malformed: skipped, as the console skips it
                        continue
                else:
                    if n is not None:
                        fg, bg, bold = self._one(n, fg, bg, bold)
                    i += 1
                    continue
            numbers = [_sgr_int(v) for v in values]
            if target in (38, 48) and numbers and None not in numbers:
                colour = None
                if mode == 5 and len(numbers) == 1 and 0 <= numbers[0] <= 255:
                    colour = self._colour256(numbers[0], target == 48)
                elif mode == 2 and len(numbers) == 3:
                    colour = _hex(*(max(0, min(255, v)) for v in numbers))
                if colour is not None:
                    if target == 48:
                        bg = colour
                    else:
                        fg = colour
        if fg is not None and fg.lower() == self._default:
            fg = None  # the terminal's own colour (the console draws it plain)
        return None if (fg is None and bg is None and not bold) else (fg, bg, bold)

    def _one(self, n: int, fg, bg, bold):
        if n == 0:
            return None, None, False
        if n == 1:
            return fg, bg, True
        if n == 22:
            return fg, bg, False
        if n == 39:
            return None, bg, bold
        if n == 49:
            return fg, None, bold
        if n in self._fg16:
            return self._fg16[n], bg, bold
        if n in self._bg16:
            return fg, self._bg16[n], bold
        return fg, bg, bold


def _styles(table: Dict[str, Tuple[str, bool]]) -> Dict[str, Style]:
    return {key: (colour, None, bool(bold)) for key, (colour, bold) in table.items()}


def _with_prompt(text: str, end: int, prompt_styles) -> Runs:
    """*text* with the prompt that ends at *end* (if it is one) in its colours."""
    spans = prompt_spans(text[:end])
    if not spans:
        return [(text, None)]
    runs, pos = [], 0
    for start, stop, part in spans:
        if start > pos:
            runs.append((text[pos:start], None))
        runs.append((text[start:stop], prompt_styles[part]))
        pos = stop
    runs.append((text[pos:], None))
    return runs


def terminal_runs(lines: Iterable[str], palette: dict) -> Iterator[Tuple[Runs, str]]:
    """``(runs, line break)`` for each line of a console's history file, as
    the console showed it: *runs* are ``(text, style)`` (see :data:`Style`),
    the line break is ``"\\n"``, ``"\\r\\n"`` or ``""`` for a last line that
    never ended.  *lines* come with their line breaks.

    Colours a program sent are kept; a line without any is coloured by the
    console's own rules: a prompt that ends at :data:`PROMPT_MARK` in the
    prompt colours (the text after the mark was typed, and no words of the
    line are coloured), a warning, error or fatal logcat line in its
    priority's colour, else the words that say what happened.

    *palette*: ``fg`` (the terminal's text colour), ``fg16`` / ``bg16`` (SGR
    code -> colour), and ``(colour, bold)`` for each of ``prompt``'s parts
    (:data:`PROMPT_PARTS` and ``"root"``), ``meaning``'s kinds
    (:data:`MEANING_KINDS`) and ``levels`` (the priorities coloured, see
    :data:`COLOURED_LEVELS`)."""
    sgr = SgrColours(palette)
    prompt_styles = _styles(palette.get("prompt", {}))
    meaning = _styles(palette.get("meaning", {}))
    levels = _styles(palette.get("levels", {}))
    logcat = LogcatLines()
    for line in lines:
        if line.endswith("\n"):
            eol = "\r\n" if line.endswith("\r\n") else "\n"
            text = line[:-len(eol)]
        else:
            eol, text = "", line
        mark = None
        if "\x1b" in text:
            pieces, pos, length = [], 0, 0
            for match in _TOKEN_RE.finditer(text):
                if match.start() > pos:
                    pieces.append((text[pos:match.start()], sgr.style))
                    length += match.start() - pos
                if match.group(1) is None:
                    if mark is None:
                        mark = length
                else:
                    sgr.apply(match.group(1))
                pos = match.end()
            if pos < len(text):
                pieces.append((text[pos:], sgr.style))
            if any(style is not None for _text, style in pieces):
                logcat.reset()  # a line with colours of its own (the console's rule)
                if mark is not None and all(style is None for _t, style in _head(pieces, mark)):
                    head = "".join(t for t, _style in _head(pieces, mark))
                    pieces = _with_prompt(head, mark, prompt_styles) + _tail(pieces, mark)
                yield pieces, eol
                continue
            text = "".join(t for t, _style in pieces)
        elif sgr.style is not None:
            logcat.reset()
            yield [(text, sgr.style)], eol
            continue
        # plain text in the default look: the console's own colours
        if mark is not None:
            logcat.reset()
            yield _with_prompt(text, mark, prompt_styles), eol
            continue
        level = logcat.level(text)
        if level is not None:
            yield [(text, levels.get(level))], eol
            continue
        if eol and prompt_spans(text) is None:
            spans = meaning_spans(text)
            if spans:
                runs, pos = [], 0
                for start, stop, kind in spans:
                    if start > pos:
                        runs.append((text[pos:start], None))
                    runs.append((text[start:stop], meaning[kind]))
                    pos = stop
                runs.append((text[pos:], None))
                yield runs, eol
                continue
        yield [(text, None)], eol


def _head(pieces, end):
    """The pieces of a line up to character *end*."""
    out, pos = [], 0
    for text, style in pieces:
        if pos >= end:
            break
        out.append((text[:end - pos], style))
        pos += len(text)
    return out


def _tail(pieces, start):
    """The pieces of a line from character *start* on."""
    out, pos = [], 0
    for text, style in pieces:
        if pos + len(text) > start:
            out.append((text[max(0, start - pos):], style))
        pos += len(text)
    return out
