"""ADB Central's settings, described for a program that holds it (since 1.1.0).

A program that embeds ADB Central (EMBEDDING.md) may have one Settings page
for all its tools.  It draws ADB Central's part of that page from
:func:`settings_schema`, shows the values of :func:`get_settings`, and saves
through :func:`apply_settings`, which checks every value first and then
applies all of them or none.  ADB Central stays the owner of its settings file
(``~/.adbcentral/settings.json``) and of the password it keeps in this PC's
credential vault: the host never writes either itself.  A setting added to
ADB Central later reaches the host's page with it, no change needed there.

The control API serves these as ``GET /v1/settings/schema``, ``GET
/v1/settings``, ``PUT /v1/settings`` and ``POST /v1/settings/action``, and
says ``settings_changed`` whenever a value changes (see
:func:`adbcentral.gui.settings.add_listener`).

No Qt here: the window shows a change through the *live* callback that
:func:`apply_settings` is given (``MainWindow.apply_settings_live``).
"""

from __future__ import annotations

import copy
import logging
import math
import os
import sys
import threading
import unicodedata

from .. import __version__
from . import settings as settings_mod

SCHEMA_VERSION = 1
TOOL = "ADB Central"
TYPES = ("bool", "int", "float", "text", "choice", "file", "folder", "font", "secret", "list")
APPLIES = ("now", "next_start")
SCOPES = ("user", "host")

# Kept in settings.json, but not settings: bookkeeping and remembered lists.
NOT_SETTINGS = ("settings_version", "recent_network_hosts", "recent_remote_hosts",
                "grid_sessions", "grid_shares", "app_tile_choices", "own_shortcuts",
                "wifi_networks", "wifi_open_networks")

# What :func:`apply_settings` with ``persist=False`` shows the window at once
# without saving anything (a preview the host undoes by sending the saved
# values the same way).  Every other setting is read where it is used, so it
# takes effect only once saved.
PREVIEW = frozenset(("theme", "term_font_size", "layout", "sessions_layout", "sessions_shown",
                     "mute_popups_with_log", "apps_view", "terminal_quick_row",
                     "terminal_quick_commands"))

# Settings of earlier releases that mean nothing here: a host program that
# still sends one is not refused for it.
RETIRED = ("tree_pinned",)

# Older values a setting still accepts, and what they stand for now.
_ALIASES = {"duplicate_device_action": {"ask": "full"}}
# The file settings that name a tool: their value must be that tool.
_TOOL_OF = {"adb_path": "adb", "scrcpy_path": "scrcpy"}
_THEME_KEYS = ("theme", "theme_last_dark", "theme_last_light")
_TEXT_MAX = 4096

_log = logging.getLogger("adbcentral.gui")


# ---- the description -----------------------------------------------------------------
def _choices(*pairs) -> list:
    return [{"value": value, "label": label} for value, label in pairs]


def _theme_choices(kind=None) -> list:
    """The themes (only the dark or the light ones for *kind*), in the order
    ADB Central's Themes menu shows them."""
    from . import theme

    return [{"value": key, "label": theme.theme_label(key)}
            for key in theme.theme_names()
            if kind is None or theme.is_light(key) == (kind == "light")]


_SAVE_FORMATS = (("txt", "Plain text"), ("log", "Log, plain text"), ("html", "Coloured HTML"),
                 ("ansi", "ANSI colour text"), ("rtf", "RTF with colours, for Word and WordPad"),
                 ("zip", "Zipped coloured HTML"))


def _save_format_choices() -> list:
    try:
        from . import log_export

        return _choices(*((fmt, log_export.LABELS.get(fmt, fmt)) for fmt in log_export.FORMATS))
    except Exception:  # (log_export came with 1.1.0)
        return _choices(*_SAVE_FORMATS)


def _field(key, label, kind, help_text, *, default=None, applies="now", scope="user",
           choices=None, lo=None, hi=None, step=None, unit=None, list_fields=None) -> dict:
    """One field.  *default* is the one in DEFAULTS when DEFAULTS has *key*."""
    field = {"key": key, "label": label, "help": help_text, "type": kind,
             "default": default, "applies": applies, "scope": scope}
    if kind == "choice":
        field["choices"] = list(choices or [])
    if kind in ("int", "float"):
        field.update(min=lo, max=hi, step=step, unit=unit)
    elif unit is not None:
        field["unit"] = unit
    if kind == "list":
        field["list_fields"] = list(list_fields or [])
    if key in settings_mod.DEFAULTS:
        field["default"] = _stored(field, settings_mod.DEFAULTS[key])
    return field


_PIN_HELP = ("Run exactly the copy named above, even while a newer one is on this PC "
             "(ADB Central's own, kept up to date). Off: the newest of the two runs.")


def _sections() -> list:
    """Every setting, by section: what the host's page shows (scope "user")
    and what the host itself sets (scope "host")."""
    font_size = (settings_mod.FONT_SIZE_MIN, settings_mod.FONT_SIZE_MAX)
    return [
        {"key": "appearance", "title": "Terminal", "help": "Terminals and the Android shell.",
         "fields": [
             _field("term_font", "Terminal font", "font",
                    "The font of terminal tabs opened afterwards (a fixed-width font reads best)."),
             _field("term_font_size", "Terminal font size", "int",
                    "Every terminal and Logcat page at once, as A+ / A- and Ctrl+wheel change it.",
                    lo=font_size[0], hi=font_size[1], step=1, unit="pt"),
             _field("android_shell_pty", "Run the Android shell on a device terminal (PTY)", "bool",
                    "The device prints its own prompt, output such as ping or logcat | grep shows "
                    "as it comes, programs that wait for input work, and Stop sends Ctrl+C. Off: "
                    "plain pipes with an ADB Central prompt, where Stop reopens the shell. A device "
                    "or adb that gives no terminal uses pipes by itself. Applies to shells opened "
                    "afterwards."),
             _field("terminal_quick_row", "Quick commands above the Android terminal", "bool",
                    "A slim row of buttons, each running one command in the device's shell. Where "
                    "the terminal is too low for the row, Quick commands in its toolbar has them."),
             _field("terminal_quick_commands", "Quick commands", "list",
                    "The buttons, in order: what each says (blank: its command) and what it runs.",
                    list_fields=[
                        _field("name", "Name", "text", "What the button says; blank: its command.",
                               default=""),
                        _field("command", "Command", "text",
                               "One line, run as if it had been typed in the terminal.",
                               default=""),
                    ]),
         ]},
        {"key": "window", "title": "Window", "help": "How ADB Central's window is laid out.",
         "fields": [
             _field("layout", "Layout", "choice",
                    "Standard: the pages and actions of a device tab with their names. Compact: "
                    "icons only (the names in their tooltips) and slimmer rows: the most room for "
                    "the pages.",
                    default="standard", choices=_choices(("standard", "Standard"),
                                                         ("compact", "Compact"))),
             _field("sessions_layout", "Sessions side by side", "choice",
                    "The sessions chosen with a device tab's \"Show side by side\", up to four, "
                    "share one tab. Automatic: while ADB Central's area is at least 1500 x 820 "
                    "(logical pixels; inside a host program, the host's area); in less room the "
                    "same sessions are tabs. Always: at any size that shows every session's page "
                    "whole.",
                    choices=_choices(("auto", "Automatic (by window size)"),
                                     ("compact", "Never (tabs)"), ("pinned", "Always"))),
             _field("sessions_shown", "Show the session tree beside the pages", "bool",
                    "As the handle at the tree's edge and Ctrl+B leave it. Where the window is too "
                    "narrow for both, the tree is out of the way, and the handle lays it over the "
                    "page."),
             _field("theme", "Theme", "choice",
                    "ADB Central's colours. A host sets it to match its own (also POST /v1/ui "
                    "{\"theme\"}).", scope="host", choices=_theme_choices()),
             _field("theme_last_dark", "Dark theme of the light / dark toggle", "choice",
                    "The dark theme the toggle returns to; set with the theme when it is a "
                    "dark one.", scope="host", choices=_theme_choices("dark")),
             _field("theme_last_light", "Light theme of the light / dark toggle", "choice",
                    "The light theme the toggle returns to; set with the theme when it is a "
                    "light one.", scope="host", choices=_theme_choices("light")),
         ]},
        {"key": "tools", "title": "adb and scrcpy",
         "help": "Which copies of adb and scrcpy ADB Central runs. Leave a path blank to let "
                 "ADB Central find, download and update the tool itself.",
         "fields": [
             _field("adb_path", "adb path", "file",
                    "Blank: ADB Central's newest copy (kept up to date). With a path, the newest "
                    "release of that copy and ADB Central's own runs, so an update still takes "
                    "effect. New device tabs use it; the adb server already running keeps its "
                    "adb until it is restarted."),
             _field("adb_path_pinned", "adb: use exactly this copy", "bool", _PIN_HELP),
             _field("scrcpy_path", "scrcpy path", "file",
                    "Blank: ADB Central's newest copy (kept up to date). With a path, the newest "
                    "release of that copy and ADB Central's own runs. Screens started afterwards "
                    "use it."),
             _field("scrcpy_path_pinned", "scrcpy: use exactly this copy", "bool", _PIN_HELP),
             _field("auto_update_tools", "Keep adb and scrcpy at their newest releases", "bool",
                    "Looked at once a day, without stopping the adb server.", scope="host"),
         ]},
        {"key": "screen", "title": "Screen",
         "help": "The device screen in Remote Control. Video, renderer and audio are scrcpy's "
                 "own defaults, as when scrcpy is started by hand.",
         "fields": [
             _field("screen_backend", "Screen renderer", "choice",
                    "Screencap mode picks the display through dumpsys display, captures it with "
                    "adb screencap and supports touch; Record then records on the device "
                    "(screenrecord). Open screens switch over at once.",
                    choices=_choices(
                        ("scrcpy", "scrcpy (fast, recommended)"),
                        ("screencap", "ADB screencap (slower fallback for builds where scrcpy "
                                      "doesn't work)"))),
             _field("scrcpy_stay_awake", "Keep device awake while mirroring", "bool",
                    "From the next screen start."),
             _field("scrcpy_turn_screen_off", "Turn device screen off while mirroring", "bool",
                    "From the next screen start."),
             _field("scrcpy_audio", "Forward device audio to this PC", "bool",
                    "A head unit's sound is forwarded as car playback (--audio-source=playback "
                    "--audio-dup --require-audio); any other device's as scrcpy forwards it by "
                    "default. Needs Android 11+. A running screen starts again with it, in "
                    "place."),
             _field("max_live_screens", "Screens at once", "int",
                    "How many device screens run at the same time, in all tabs together. A start "
                    "beyond that pauses a screen you do not see; it starts again when its page "
                    "shows. A screen that records, has its sound turned on or runs in a separate "
                    "window is never paused. With none to pause, the start is refused. From the "
                    "next screen start.", lo=1, hi=12, step=1),
             _field("lighter_screens", "Lighter video from the third screen on", "bool",
                    "While two screens run, each further one starts with less resolution and 30 "
                    "frames a second, never below 720 lines, so that all of them stay smooth. "
                    "The first two, separate windows and recordings keep scrcpy's own video. "
                    "From the next screen start."),
         ]},
        {"key": "logcat", "title": "Logcat", "help": "The Logcat page.",
         "fields": [
             _field("logcat_format", "Logcat format", "choice",
                    "'threadtime' shows the pid/tid + timestamp most logcat filters expect. "
                    "Logcat started afterwards uses it.",
                    choices=_choices(("threadtime", "threadtime (date, time, pid, tid)"),
                                     ("brief", "brief"), ("time", "time"), ("long", "long"),
                                     ("tag", "tag"))),
         ]},
        {"key": "pages", "title": "Device pages", "help": "The pages of a device tab.",
         "fields": [
             _field("apps_view", "Apps page layout", "choice",
                    "List: one package a row. Columns: top to bottom, then across the page.",
                    choices=_choices(("list", "List"), ("columns", "Columns"))),
             _field("phone_page_on_head_units", "Show the Phone page on head units", "bool",
                    "A head unit's tab opens without its Phone page unless this is on (More › "
                    "Phone page shows it for one tab). Device tabs opened afterwards.",
                    default=False),
         ]},
        {"key": "logs", "title": "Logs and saving",
         "help": "ADB Central's log, and saving what a terminal or a log shows.",
         "fields": [
             _field("save_format", "Save as", "choice",
                    "The file type a Save dialog offers first (terminal, Logcat, the log); it "
                    "offers all of them.", default="html", choices=_save_format_choices()),
             _field("history_limit_mb", "History kept per terminal", "int",
                    "Save writes a terminal's whole history; its file is kept to this size (less "
                    "while the disk is nearly full). 0: no limit. Terminals opened afterwards.",
                    default=1024, lo=0, hi=1048576, step=64, unit="MB"),
             _field("mute_popups_with_log", "Silent: no error popups while the log shows", "bool",
                    "Error popups do not interrupt you while ADB Central's log is on screen."),
         ]},
        {"key": "startup", "title": "Startup and sessions",
         "help": "Starting and closing ADB Central, and the device tabs it opens.",
         "fields": [
             _field("auto_save_targets", "Add connected devices to Saved targets automatically",
                    "bool",
                    "When a device tab connects, save it (USB by serial, network by host:port, "
                    "remote by server and serial) unless a saved target already points at it."),
             _field("stop_adb_on_exit", "Close ADB and scrcpy when ADB Central closes", "bool",
                    "On exit, close any scrcpy window ADB Central opened, and the adb server "
                    "ADB Central started unless keep_adb_server keeps it for the next start. A "
                    "server it did not start (Android Studio, a script, one already running) and "
                    "one shared with other machines (adbcentral serve) are left alone."),
             _field("keep_adb_server", "Keep the adb server running for the next start", "bool",
                    "Starting the adb server takes about 5 seconds (adb's own start and its USB "
                    "scan). Left running, the next start shows the devices with the window. "
                    "Off: the server ADB Central started stops when it closes. Only while "
                    "stop_adb_on_exit is on (off, nothing is stopped). Shared with the "
                    "user's own ADB Central: a program holding ADB Central keeps the server "
                    "for its own with ADBCENTRAL_KEEP_ADB_SERVER=1 instead."),
             _field("duplicate_device_action", "A saved target that is open", "choice",
                    "Another session without the screen: every page except Remote Control, "
                    "opened without asking. Terminal only: Android Shell, PowerShell and Command "
                    "Prompt. Go to the open tab: no second session.",
                    choices=_choices(("full", "Another session without the screen"),
                                     ("terminal", "Terminal only"),
                                     ("focus", "Go to the open tab"))),
             _field("make_shortcut_first_run", "Keep the Desktop and Start-menu shortcuts",
                    "bool",
                    "Recreated at every launch of ADB Central's own window (never inside another "
                    "program's).", applies="next_start", scope="host"),
             _field("auto_update", "Check GitHub for a newer ADB Central at launch", "bool",
                    "Only a line in the log: it never installs anything by itself.",
                    applies="next_start", scope="host"),
         ]},
        {"key": "deploy", "title": "Remote deploy",
         "help": "The admin login remembered for Deploy 'serve' to remote machines (WinRM).",
         "fields": [
             _field("deploy_user", "Admin user", "text", "DOMAIN\\user, as the deploy asks for it."),
             _field("deploy_remember", "Remember the login", "bool",
                    "The user is kept in the settings and the password in this PC's credential "
                    "vault (Windows Credential Manager), never in a file. Off: the next deploy "
                    "forgets them."),
             _field("deploy_password", "Admin password", "secret",
                    "Kept in this PC's credential vault, never in a file, and never read back: "
                    "its value is {\"set\": true or false}. Empty: forget it."),
         ]},
    ]


ACTIONS = (
    {"key": "detect_adb", "label": "Detect adb", "section": "tools",
     "help": "Find the adb ADB Central runs with a blank path (its own copy, else one on this "
             "PC: PATH, the Android SDK). Its values fill in the path; saving keeps it."},
    {"key": "detect_scrcpy", "label": "Detect scrcpy", "section": "tools",
     "help": "Find the scrcpy ADB Central runs with a blank path (its own copy, else one on "
             "this PC). Its values fill in the path; saving keeps it."},
)


def _undescribed(described) -> list:
    """Keys of DEFAULTS no section describes (none: a test makes sure)."""
    return [key for key in settings_mod.DEFAULTS
            if key not in described and key not in NOT_SETTINGS]


def _generic_field(key) -> dict:
    """A plain field for a setting this module forgot, so a host still shows it."""
    default = settings_mod.DEFAULTS[key]
    if isinstance(default, bool):
        kind = "bool"
    elif isinstance(default, int):
        kind = "int"
    elif isinstance(default, float):
        kind = "float"
    else:
        kind = "text"
    return _field(key, key.replace("_", " ").capitalize(), kind, "")


def _all_sections() -> list:
    sections = _sections()
    described = {f["key"] for s in sections for f in s["fields"]}
    extra = _undescribed(described)
    if extra:
        sections.append({"key": "other", "title": "More", "help": "",
                         "fields": [_generic_field(key) for key in extra]})
    return sections


def _fields_by_key() -> dict:
    return {f["key"]: f for s in _all_sections() for f in s["fields"]}


_KEYS: list = []


def setting_keys() -> frozenset:
    """Every setting the schema describes (they never change while running)."""
    if not _KEYS:
        _KEYS.append(frozenset(_fields_by_key()))
    return _KEYS[0]


def settings_schema() -> dict:
    """How ADB Central's settings page is drawn: ``{"schema_version", "tool",
    "tool_version", "sections": [{"key", "title", "help", "fields"}],
    "actions"}``; EMBEDDING.md ("Settings") describes a field."""
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "tool_version": __version__,
        "sections": copy.deepcopy(_all_sections()),
        "actions": copy.deepcopy(list(ACTIONS)),
    }


# ---- values -------------------------------------------------------------------------
def _number(field, value):
    """*value* as the field's kind of number, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if field["type"] == "int":
        if float(value) != int(value):
            return None
        return int(value)
    return float(value)


def _alias(field, value):
    if field["key"] in _THEME_KEYS and isinstance(value, str):
        from . import theme

        return theme.resolve_name(value, None) or value
    return _ALIASES.get(field["key"], {}).get(value, value)


def _stored(field, value):
    """A value read from settings.json as ADB Central uses it: one it would
    not use (not a choice, the wrong type) is the default; a number out of
    range is the nearest it takes."""
    kind, default = field["type"], field.get("default")
    if kind == "bool":
        if isinstance(value, bool):
            return value
        coerced = _number({"type": "int"}, value)
        return bool(coerced) if coerced in (0, 1) else default
    if kind in ("int", "float"):
        number = _number(field, value)
        if number is None:
            return default
        if field.get("min") is not None:
            number = max(field["min"], number)
        if field.get("max") is not None:
            number = min(field["max"], number)
        return number
    if kind == "choice":
        value = _alias(field, value)
        return value if value in [c["value"] for c in field["choices"]] else default
    if kind == "list":
        return value if isinstance(value, list) else copy.deepcopy(default)
    if kind == "secret":
        return None
    return value if isinstance(value, str) else default


def _secret_value(key: str) -> str:
    if key == "deploy_password":
        return settings_mod.deploy_password() or ""
    return ""


def get_settings() -> dict:
    """``{key: value}`` of every setting the schema describes, as ADB Central
    uses it now.  A secret is never read back: ``{"set": true|false}``."""
    data = settings_mod.load()
    out = {}
    for key, field in _fields_by_key().items():
        if field["type"] == "secret":
            out[key] = {"set": bool(_secret_value(key))}
        else:
            out[key] = _stored(field, data.get(key, field["default"]))
    return out


# ---- checking a value ------------------------------------------------------------------
def _installed_fonts():
    """``{folded name: name}`` of this PC's font families, or None without
    Qt's GUI in this process (then any name is taken)."""
    gui = sys.modules.get("PySide6.QtGui")
    if gui is None:
        return None
    try:
        if gui.QGuiApplication.instance() is None:
            return None
        return {name.casefold(): name for name in gui.QFontDatabase.families()}  # thread-safe
    except Exception:
        return None


def _tool_problem(name: str, value: str):
    """Why *value* does not name the *name* executable, or None."""
    from .. import tools

    found = tools._path_candidate(name, value)
    if not found:
        return f"there is no {name} at {value} (an executable, or a folder with one in it)"
    stem = os.path.splitext(os.path.basename(found))[0].lower()
    if name not in stem:
        return f"{found} is not {name}"
    return None


def _range_text(field) -> str:
    lo, hi = field.get("min"), field.get("max")
    unit = f" {field['unit']}" if field.get("unit") else ""
    if lo is not None and hi is not None:
        return f"must be from {lo} to {hi}{unit}"
    if lo is not None:
        return f"must be {lo}{unit} or more"
    return f"must be {hi}{unit} or less"


def check_value(field: dict, value):
    """``(the value to keep, None)`` when *value* suits *field*, else
    ``(None, why not)``.  None stands for the default (for a secret: forget it)."""
    kind, key = field["type"], field["key"]
    if value is None:
        return ("", None) if kind == "secret" else (copy.deepcopy(field.get("default")), None)
    if kind == "bool":
        return (value, None) if isinstance(value, bool) else (None, "must be true or false")
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, "must be a number"
        number = _number(field, value)
        if number is None:
            return None, "must be a whole number" if kind == "int" else "must be a number"
        lo, hi = field.get("min"), field.get("max")
        if (lo is not None and number < lo) or (hi is not None and number > hi):
            return None, _range_text(field)
        return number, None
    if kind == "list":
        return _check_list(field, value)
    if not isinstance(value, str):
        return None, "must be text"
    if len(value) > _TEXT_MAX:
        return None, f"is too long (at most {_TEXT_MAX} characters)"
    if kind == "secret":
        return value, None
    value = value.strip()
    if kind == "choice":
        value = _alias(field, value)
        allowed = [c["value"] for c in field["choices"]]
        if value not in allowed:
            return None, f"must be one of: {', '.join(allowed)}"
        return value, None
    if kind == "font":
        if not value:
            return None, "must name a font"
        installed = _installed_fonts()
        if installed is not None:
            if value.casefold() not in installed:
                return None, f"there is no font called {value!r} on this PC"
            value = installed[value.casefold()]
        return value, None
    if kind == "file" and value:
        tool = _TOOL_OF.get(key)
        problem = (_tool_problem(tool, value) if tool
                   else None if os.path.isfile(os.path.expanduser(value))
                   else f"there is no file {value}")
        return (None, problem) if problem else (value, None)
    if kind == "folder" and value and not os.path.isdir(os.path.expanduser(value)):
        return None, f"there is no folder {value}"
    return value, None


def quick_command_problem(row: dict):
    """Why *row* (``name``, ``command``) is no quick command, or None.  A command
    of several lines is not joined to one: that would be another command."""
    name, command = str(row.get("name") or ""), str(row.get("command") or "")
    if not command.strip():
        return "command is empty"
    for key, text in (("command", command), ("name", name)):
        if len(text.splitlines()) > 1 or text != text.rstrip("\r\n\u2028\u2029\x85\x0b\x0c"):
            return f"{key} must be one line"
        if any(unicodedata.category(char) == "Cc" for char in text):
            return f"{key} has a control character (a tab, Esc, Ctrl+C)"
    return None


def _check_list(field, value):
    if not isinstance(value, list):
        return None, "must be a list"
    subs = {f["key"]: f for f in field.get("list_fields") or []}
    rows = []
    for number, item in enumerate(value, 1):
        if not isinstance(item, dict):
            return None, f"item {number} must be an object"
        unknown = sorted(str(k) for k in item if k not in subs)
        if unknown:
            return None, f"item {number} has no field called {unknown[0]}"
        row = {}
        for sub_key, sub in subs.items():
            kept, problem = check_value(sub, item.get(sub_key))
            if problem:
                return None, f"item {number}: {sub_key} {problem}"
            row[sub_key] = kept
        if field["key"] == "terminal_quick_commands":
            problem = quick_command_problem(item)  # (as sent: the checks above strip it)
            if problem:
                return None, f"item {number}: {problem}"
        rows.append(row)
    return rows, None


# ---- applying -------------------------------------------------------------------------
# Values a preview (persist=False) showed and nothing has saved since: a save
# of the saved value shows it again (the window still shows the preview).
_previewed: dict = {}
_previewed_lock = threading.Lock()


def _store_secret(key: str, value: str):
    """Put *value* in the credential vault ("" forgets it); why not, or None."""
    if key != "deploy_password":
        return "ADB Central keeps no such secret"
    settings_mod.set_deploy_password(value)
    if _secret_value(key) != value:
        return ("this PC's credential vault did not take it" if value
                else "this PC's credential vault did not forget it")
    return None


def _show(live, values: dict, previous: dict) -> list:
    """Have the window show *values* (see ``MainWindow.apply_settings_live``);
    the keys it showed."""
    if live is None or not values:
        return []
    try:
        shown = live(dict(values), dict(previous))
    except Exception as exc:  # saved all the same: in use from where it is read
        _log.warning("settings: the window could not show %s: %s", ", ".join(values), exc)
        return []
    return [key for key in values if shown is None or key in shown]


def apply_settings(changes, persist: bool = True, live=None) -> dict:
    """Check every value of *changes* (``{key: value}``), then apply all of
    them or none: ``{"ok", "applied": [keys], "errors": {key: reason},
    "next_start": [keys]}``.

    Saved as ADB Central saves its own Settings (the password in the
    credential vault), and shown at once where the window can (*live*:
    ``fn(changes, previous values) -> keys shown``, run by the caller on the
    window's thread).  *next_start* lists the changed ones that take effect
    from ADB Central's next start.  With ``persist=False`` nothing is saved:
    the values are only checked, and those in :data:`PREVIEW` shown (a
    preview; *applied* lists them)."""
    result = {"ok": False, "applied": [], "errors": {}, "next_start": []}
    errors = result["errors"]
    if not isinstance(changes, dict):
        errors["changes"] = "must be an object: {\"setting\": value, …}"
        return result
    fields = _fields_by_key()
    checked = {}
    for key, value in changes.items():
        if key in RETIRED:
            continue
        field = fields.get(key) if isinstance(key, str) else None
        if field is None:
            errors[str(key)] = "is not a setting of ADB Central (GET /v1/settings/schema lists them)"
            continue
        kept, problem = check_value(field, value)
        if problem:
            errors[key] = problem
        else:
            checked[key] = kept
    if errors:
        return result
    secrets = {k: v for k, v in checked.items() if fields[k]["type"] == "secret"}
    plain = {k: v for k, v in checked.items() if k not in secrets}
    previous = settings_mod.load()
    if not persist:
        shown = _show(live, {k: v for k, v in plain.items() if k in PREVIEW}, previous)
        with _previewed_lock:
            _previewed.update({k: plain[k] for k in shown})
        result.update(ok=True, applied=shown)
        return result

    replaced = {}
    for key, value in secrets.items():
        replaced[key] = _secret_value(key)
        problem = _store_secret(key, value)
        if problem:
            errors[key] = problem
            for done, old in replaced.items():
                _store_secret(done, old)
            return result
    writes = dict(plain)
    if "theme" in plain:
        from . import theme

        # As the Themes menu: the theme chosen (and the one left) becomes the
        # remembered one of its kind; a value given for those wins.
        writes = dict(theme.theme_choice(plain["theme"],
                                         previous=theme.resolve_name(previous.get("theme"))),
                      **plain)
    if writes:
        try:
            settings_mod.update(writes)
        except (OSError, ValueError) as exc:
            for key, old in replaced.items():
                _store_secret(key, old)
            for key in plain:
                errors[key] = f"could not be saved: {exc}"
            return result
    with _previewed_lock:
        previewed = {k: _previewed.pop(k) for k in list(_previewed) if k in plain}
    changed = {k: v for k, v in plain.items() if previous.get(k) != v}
    _show(live, dict({k: v for k, v in plain.items()
                      if k in previewed and previewed[k] != v}, **changed), previous)
    result.update(
        ok=True, applied=list(checked),
        next_start=[k for k in list(changed) + list(secrets)
                    if fields[k]["applies"] == "next_start"],
    )
    return result


# ---- actions --------------------------------------------------------------------------
def _detect(name: str) -> dict:
    """The *name* ADB Central runs with a blank path, as the value of its path."""
    from .. import tools

    path, source = tools._discover_with_source(name)
    if not path:
        return {"ok": False, "values": {},
                "message": f"No {name} was found on this PC. ADB Central downloads its own: "
                           f"Tools › adb & scrcpy, or adbcentral update {name}."}
    version = tools.tool_version(name, path)
    where = tools.SOURCE_TEXT.get(source, source)
    return {"ok": True, "values": {f"{name}_path": path},
            "message": f"Found {name} {version or '(release unknown)'} at {path} ({where})."}


def run_settings_action(key) -> dict:
    """Run the schema's action *key*: ``{"ok", "message", "values": {setting:
    value}}``.  An action saves nothing: *values* fill in the host's page, and
    :func:`apply_settings` saves them.  ValueError for no such action."""
    if key == "detect_adb":
        return _detect("adb")
    if key == "detect_scrcpy":
        return _detect("scrcpy")
    raise ValueError(f"no action called {key!r}: {', '.join(a['key'] for a in ACTIONS)}")
