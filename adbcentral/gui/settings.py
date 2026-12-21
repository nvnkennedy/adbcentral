"""Persisted app settings (theme, fonts, defaults, tool paths) at
~/.adbcentral/settings.json."""

from __future__ import annotations

import contextlib
import os
import json
import shutil
import tempfile
import threading
import time
import warnings

from ..config import replace_file, user_dir, user_path

_DIR = user_dir()
_FILE = user_path("settings.json")
# The import-time values, so an explicit override of _DIR/_FILE (tests,
# embedders) can be told apart from "nobody touched them".
_DEFAULT_DIR, _DEFAULT_FILE = _DIR, _FILE


def settings_dir() -> str:
    """``~/.adbcentral`` resolved on call (see :func:`adbcentral.config.user_dir`).
    An explicit override of the module-level ``_DIR`` still wins."""
    return _DIR if _DIR != _DEFAULT_DIR else user_dir()


def settings_file() -> str:
    """Path of settings.json, resolved on call.

    The module-level ``_FILE`` used to be frozen at import time while the tool
    cache was recomputed per call, so a process whose HOME changed afterwards
    read its settings and its tools from two different directories. An explicit
    override of ``_FILE`` still wins."""
    return _FILE if _FILE != _DEFAULT_FILE else user_path("settings.json")

# One zoom range for every terminal/log view and the Settings dialog.
FONT_SIZE_MIN = 6
FONT_SIZE_MAX = 40

# Values of the "screen_backend" setting; the first is the default.
SCREEN_BACKENDS = ("scrcpy", "screencap")

# The screen starts scrcpy as it is started by hand: scrcpy's own video and
# renderer, and for its audio only on/off (a head unit's is car playback,
# ScrcpyOptions.use_automotive_audio).  The video and audio tuning older files
# hold (scrcpy_max_size, scrcpy_bit_rate, scrcpy_video_codec, scrcpy_audio_source
# and the other scrcpy_audio_* values) is no longer offered: read, and ignored.

DEFAULTS = {
    # Bumped when a stored value needs a one-time upgrade (see _load_cached).
    "settings_version": 7,
    "theme": "dark",  # key from adbcentral.gui.theme.THEMES
    # The most recent dark and light theme: the ribbon's dark/light toggle
    # returns to these (Black / White: the only two themes since 1.2.0).
    "theme_last_dark": "dark",
    "theme_last_light": "light",
    "term_font": "Consolas",
    "term_font_size": 11,
    # The Android shell runs on a device terminal (`adb shell -t -t`): the
    # device's own prompt and echo, streaming output and a real Ctrl+C.  Off:
    # plain pipes with an ADB Central prompt, where Stop reopens the shell.
    "android_shell_pty": True,
    # The Quick row above the Android terminal (gui/quick_commands.py): one-click
    # commands, each {"name": what its button says ("": the command), "command": …}.
    "terminal_quick_row": True,
    "terminal_quick_commands": [
        {"name": "", "command": "getprop"},
        {"name": "", "command": "logcat -d -t 200"},
        {"name": "", "command": "dumpsys activity top"},
        {"name": "", "command": "df -h"},
        {"name": "", "command": "ps -A"},
        {"name": "", "command": "ip addr"},
    ],
    "adb_path": "",  # blank = auto-detect
    "scrcpy_path": "",  # blank = auto-detect
    # A path above competes with ADB Central's own copies: the newest release runs.
    # Pinned, the path's copy runs even while a newer one is on the PC.
    "adb_path_pinned": False,
    "scrcpy_path_pinned": False,
    # The screen's sound (a head unit's as car playback, any other device's
    # as scrcpy forwards it by default).
    "scrcpy_audio": True,
    # Asked for only when ticked: scrcpy's own default is neither.
    "scrcpy_turn_screen_off": False,
    "scrcpy_stay_awake": False,
    # How many screens run at once, in all pages together (1 to 12), and
    # whether the third and later ones get smaller video (gui/screen_limit.py).
    "max_live_screens": 4,
    "lighter_screens": True,
    "logcat_format": "threadtime",
    # Pinned sessions side by side (gui/session_grid.py): "auto" (by the
    # window's size), "compact" (never: tabs) or "pinned" (always).  Which
    # sessions, the latest pinned last, and where the dividers are (shares of
    # the room, as text): remembered, not settings.
    "sessions_layout": "auto",
    "grid_sessions": [],
    "grid_shares": [],
    # Whether the session tree stands beside the pages: as the user left it
    # (its handle, Ctrl+B).  Older files hold "tree_pinned": read, and ignored.
    "sessions_shown": True,
    # How the Apps page lays out the packages: "list" (one column) or
    # "columns" (top to bottom, then across the page).
    "apps_view": "list",
    # The file type a log is saved as first (terminal, Logcat, the log panel):
    # "txt", "log", "html" (with its colours), "ansi", "rtf" or "zip" (the
    # .html in a .zip); the Save dialog offers all of them.
    "save_format": "html",
    # How a device screen is shown: "scrcpy" (fast video) or "screencap"
    # (periodic `adb screencap` frames for builds where scrcpy doesn't work).
    "screen_backend": "scrcpy",
    "make_shortcut_first_run": True,
    "auto_update": True,  # check GitHub for a newer ADB Central at launch
    "auto_update_tools": True,  # keep adb and scrcpy at their newest releases (once a day)
    # Ask whether a second open of the same device should create a terminal-only
    # tab.  The terminal session owns independent Android Shell/CMD/PowerShell
    # processes but does not duplicate the full device workspace.
    "duplicate_device_action": "full",  # full (no screen) | terminal | focus; "ask" reads as full
    # Add a device to Saved targets once its tab connects (USB by serial,
    # network by host:port, remote by server + serial), unless already saved.
    "auto_save_targets": True,
    # Closing ADB Central closes what it started: any scrcpy window, and the adb
    # server (unless this PC is sharing its devices with `adbcentral serve`).
    "stop_adb_on_exit": True,
    # Kept for the next start instead when this is on (starting it takes
    # about 5 s: adb's own start and USB scan), as after Android Studio.  On
    # by default from 1.1.0 to 1.6.3.
    "keep_adb_server": False,
    "recent_network_hosts": [],
    "recent_remote_hosts": [],
    # remembered admin login for the remote 'serve' deploy (ADB Server button).
    # The user is stored here; the PASSWORD goes in the OS credential vault.
    "deploy_user": "",
    "deploy_remember": True,
    "mute_popups_with_log": True,
    # What an app tile of the Device controls opens on a device model whose
    # app for it was not found: [{"model", "tile", "app"}] (gui/app_tiles.py)
    "app_tile_choices": [],
    # The user's own tiles in Apps & web: [{"name", "app"} or {"name", "url"}]
    "own_shortcuts": [],
    # Known Wi-Fi networks (their names; each password is in the OS vault), and
    # those of them kept as open networks (no password)
    "wifi_networks": [],
    "wifi_open_networks": [],
}

# Lists of records ({...}) whose default is an empty list.
_RECORD_LISTS = frozenset(("app_tile_choices", "own_shortcuts"))

# Serialises every read-modify-write so concurrent set()/save() calls (UI
# thread, workers, debounced writes) never lose each other's updates *in this
# process*; _file_lock() below adds the cross-process half.
_LOCK = threading.RLock()
# (path, (mtime_ns, size), data) of the last parsed/written file.
_cache = None
# (path, (mtime_ns, size), error, not opened) of a settings file that exists but
# could not be read, so the next save keeps a copy of it (see keep_unreadable).
_unreadable = None
# lock-file path -> [depth, handle] for the locks this process currently holds.
_held: dict = {}


# The remote-deploy (ADB Server) admin password lives in the OS credential vault
# (Windows Credential Manager) via keyring — never in settings.json; retyping it on
# every deploy was a constant annoyance.  Degrades gracefully (no-op / "") if
# keyring isn't available.
_KR_DEPLOY = ("adbcentral-deploy", "::default")


def deploy_password() -> str:
    try:
        import keyring

        return keyring.get_password(*_KR_DEPLOY) or ""
    except Exception:
        return ""


def set_deploy_password(value: str) -> None:
    try:
        import keyring

        if value:
            keyring.set_password(_KR_DEPLOY[0], _KR_DEPLOY[1], value)
        else:
            try:
                keyring.delete_password(_KR_DEPLOY[0], _KR_DEPLOY[1])
            except Exception:
                pass
    except Exception:
        pass
    else:
        notify(("deploy_password",))


# ---- who is told when settings change (the control API's settings_changed) ----
_listeners: list = []


def add_listener(fn):
    """Call ``fn(keys)`` with the keys whose values a save changed, right after
    the file is written: :func:`set`, :func:`update`, :func:`save`, the
    debounced writes, and ``deploy_password`` once the vault has taken one.
    Called on the thread that saved, maybe with the settings lock held: keep
    it short and never wait for another thread.  Returns *fn*."""
    if fn not in _listeners:
        _listeners.append(fn)
    return fn


def remove_listener(fn) -> None:
    try:
        _listeners.remove(fn)
    except ValueError:
        pass


def notify(keys) -> None:
    """Tell every listener that *keys* changed (nothing for none)."""
    keys = list(keys)
    if not keys:
        return
    for fn in list(_listeners):
        try:
            fn(list(keys))
        except Exception:  # a listener never fails a save
            pass



def add_recent(key: str, value: str, cap: int = 10) -> None:
    """Push *value* to the front of a recent-list setting (de-duped, capped)."""
    if not value:
        return
    with _LOCK, _file_lock(settings_file()):
        data = _load_for_change()
        lst = [x for x in (data.get(key) or []) if x != value]
        lst.insert(0, value)
        data[key] = lst[:cap]
        save(data)


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


def _coerce(key: str, value):
    """Return *value* converted to the type of ``DEFAULTS[key]``.

    settings.json is hand-editable; a string "false" or a float font size must
    not reach ``bool()``/``QFont`` as the wrong type.  Unconvertible values fall
    back to the default (with a warning)."""
    default = DEFAULTS[key]
    try:
        if isinstance(default, bool):
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)) and value in (0, 1):
                return bool(value)
            if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
                return value.strip().lower() in _TRUE
        elif isinstance(default, int):
            if isinstance(value, bool):
                raise ValueError("boolean is not a number")
            if isinstance(value, (int, float)) and float(value).is_integer():
                return int(value)
            if isinstance(value, str) and value.strip().lstrip("-").isdigit():
                return int(value.strip())
        elif isinstance(default, str):
            if isinstance(value, str):
                return value
            if value is None:
                return default
        elif isinstance(default, list):
            if isinstance(value, list):
                records = key in _RECORD_LISTS or (default and isinstance(default[0], dict))
                kind = dict if records else str
                return _copy_value([x for x in value if isinstance(x, kind)])
        else:  # pragma: no cover - every default is one of the types above
            return value
    except (TypeError, ValueError, OverflowError):
        pass
    warnings.warn(
        f"ADB Central ignored invalid setting {key}={value!r}; using {default!r}.",
        RuntimeWarning,
        stacklevel=3,
    )
    return _copy_value(default)


def _copy_value(value):
    if isinstance(value, list):  # (the rows of terminal_quick_commands too)
        return [dict(x) if isinstance(x, dict) else x for x in value]
    return value


def _copy(data: dict) -> dict:
    return {k: _copy_value(v) for k, v in data.items()}


def _signature(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def keep_unreadable(path: str, error: str):
    """Copy a settings or targets file that can't be read to
    ``<file>.corrupt-<time>`` before it is rewritten, and say so.

    A trailing comma typed by hand used to cost every saved setting (or
    target) at the next save, because the unreadable file was replaced by the
    defaults.  Returns the copy's path, or None when there is no file or the
    copy failed — the caller must then leave the file alone."""
    if not os.path.exists(path):
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup, number = f"{path}.corrupt-{stamp}", 2
    while os.path.exists(backup):
        backup, number = f"{path}.corrupt-{stamp}-{number}", number + 1
    try:
        shutil.copy2(path, backup)
    except OSError:
        return None
    warnings.warn(
        f"ADB Central could not read {path} ({error}); it kept a copy as {backup} "
        "before writing the file again.",
        RuntimeWarning,
        stacklevel=3,
    )
    return backup


def load_problem():
    """Why settings.json could not be read (defaults are in use), or None."""
    with _LOCK:
        _load_cached()
        bad = _unreadable
        if bad is not None and bad[0] == settings_file():
            return bad[2]
    return None


def _cached_if_current():
    """The cached settings when settings.json has not changed since they were
    read, else None. Needs no lock: ``_cache`` is one tuple, replaced whole.

    :func:`get` and :func:`load` answer from here without ``_LOCK``, which a
    write holds across the cross-process file lock (up to 5 s while another
    ADB Central has it), an fsync and the replace retries; a settings read on the
    UI thread used to wait out all of that behind a debounced zoom save."""
    path = settings_file()
    cached = _cache
    if cached is not None and cached[0] == path and cached[1] == _signature(path):
        return cached[2]
    return None


def _load_cached() -> dict:
    """The parsed settings (shared, do not mutate) — re-read only when the
    file's mtime/size changed, so frequent get() calls don't hit the disk."""
    global _cache, _unreadable
    path = settings_file()
    sig = _signature(path)
    cached = _cache
    if cached is not None and cached[0] == path and cached[1] == sig:
        return cached[2]
    data = dict(DEFAULTS)
    try:
        # utf-8-sig: a file edited by hand may start with a byte order mark
        # (PowerShell 5.1's -Encoding UTF8, an editor's "UTF-8 with BOM")
        with open(path, "r", encoding="utf-8-sig") as fh:
            saved = json.load(fh)
        if saved is not None:
            if not isinstance(saved, dict):
                raise ValueError("settings file must contain a JSON object")
            for key, value in saved.items():
                data[key] = _coerce(key, value) if key in DEFAULTS else value
            version = saved.get("settings_version")
            if not isinstance(version, int):
                version = 0
            if version < DEFAULTS["settings_version"]:
                # Older files store every default, so these values are the old
                # defaults rather than choices; move them to the current ones.
                # The terminal font's default was 10 pt below version 4 and
                # 12 pt in versions 4 and 5; any other size is the user's own
                # choice and stays (12 pt too, in a file of the 10 pt time).
                if data.get("term_font_size") == (10 if version < 4 else 12) and version < 6:
                    data["term_font_size"] = DEFAULTS["term_font_size"]
                # "Keep device awake" was on by default until the screen
                # started scrcpy as it is started by hand (scrcpy: off).
                if version < 5 and data.get("scrcpy_stay_awake") is True:
                    data["scrcpy_stay_awake"] = DEFAULTS["scrcpy_stay_awake"]
                # Closing ADB Central kept the adb server it started, by
                # default, until it was made to close what it started.
                if version < 7 and data.get("keep_adb_server") is True:
                    data["keep_adb_server"] = DEFAULTS["keep_adb_server"]
                # Record the upgrade so the next save stores the current version
                # and a value chosen afterwards is never reset again.
                data["settings_version"] = DEFAULTS["settings_version"]
        _unreadable = None
    except FileNotFoundError:
        _unreadable = None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        # Remembered so the next save copies the file aside first instead of
        # replacing the user's settings with these defaults.  The last item
        # says the file could not be opened or read at all (maybe only for a
        # moment), as opposed to holding text that does not parse.
        _unreadable = (path, sig, str(exc), isinstance(exc, OSError))
        warnings.warn(
            f"ADB Central could not load settings from {path}: {exc}. Using defaults.",
            RuntimeWarning,
            stacklevel=3,
        )
        if isinstance(exc, OSError):
            return data  # maybe a passing sharing violation: read again next time
    _cache = (path, sig, data)
    return data


def load() -> dict:
    """A fresh, mutable copy of all settings (defaults filled in)."""
    loaded = _cached_if_current()
    if loaded is None:
        with _LOCK:
            loaded = _load_cached()
    return _copy(loaded)


# A read-modify-write tries a read that failed this often before giving up.
_READ_ATTEMPTS = 6


def _retry_pause(attempt: int) -> None:
    time.sleep(0.05 * (attempt + 1))


def _load_for_change() -> dict:
    """:func:`load` for a read-modify-write (:func:`update`, :func:`add_recent`).

    A read that could not open the file at all (Windows reports a sharing
    violation while an antivirus scanner or indexer has it open) gives the
    defaults, and writing those back replaced every setting the user had
    chosen.  Such a read is tried again; one that keeps failing raises
    OSError, so nothing is written.  Call with ``_LOCK`` held."""
    for attempt in range(_READ_ATTEMPTS):
        data = load()
        bad = _unreadable
        if bad is None or bad[0] != settings_file() or not bad[3]:
            return data
        if attempt < _READ_ATTEMPTS - 1:
            _retry_pause(attempt)
    raise OSError(f"{bad[0]} could not be read ({bad[2]}); the change was not saved")


def _lock_acquire(path: str, timeout: float):
    """Take an exclusive OS lock on *path*, or return None if we can't.

    Windows has no flock, so the first byte of the lock file is locked with
    ``msvcrt.locking``; everywhere else ``fcntl.flock``."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        handle = open(path, "a+b")
    except OSError:
        return None
    if os.name == "nt":
        import msvcrt

        def take():
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        def take():
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    deadline = time.monotonic() + timeout
    while True:
        try:
            take()
            return handle
        except OSError:
            if time.monotonic() >= deadline:
                # Never fail a save just because another process is slow: this
                # is the old, lock-free behaviour, not a regression.
                handle.close()
                return None
            time.sleep(0.02)


def _lock_release(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        try:
            handle.close()
        except OSError:
            pass


@contextlib.contextmanager
def _file_lock(path: str, timeout: float = 5.0):
    """Hold ``<path>.lock`` for a whole load-modify-replace, across processes.

    ``_LOCK`` only serialises threads inside ONE process, yet
    :func:`~adbcentral.config.replace_file` already anticipates a second ADB Central (a CLI
    run, another window) touching the same file: both could read, modify and
    atomically replace, and one set of changes would vanish. Re-entrant per
    path, since :func:`update` holds it while :func:`save` takes it again."""
    key = os.path.abspath(path) + ".lock"
    with _LOCK:  # also guards _held, and is what makes re-entry safe
        entry = _held.get(key)
        if entry is not None:
            entry[0] += 1
            try:
                yield
            finally:
                entry[0] -= 1
            return
        handle = _lock_acquire(key, timeout)
        _held[key] = [1, handle]
        try:
            yield
        finally:
            _held.pop(key, None)
            if handle is not None:
                _lock_release(handle)


def _atomic_write_json(path: str, value) -> None:
    """Durably replace *path* without leaving a half-written JSON file behind."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".adbcentral-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(value, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        replace_file(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def save(data: dict) -> None:
    global _cache, _unreadable
    if not isinstance(data, dict):
        raise ValueError("settings must be a dictionary")
    merged = dict(DEFAULTS)
    for key, value in data.items():
        merged[key] = _coerce(key, value) if key in DEFAULTS else value
    path = settings_file()
    with _LOCK, _file_lock(path):
        before = _load_cached()  # notices a file that stopped parsing since it was read
        bad = _unreadable
        if bad is not None and bad[0] == path and os.path.exists(path):
            if keep_unreadable(path, bad[2]) is None:
                raise ValueError(
                    f"{path} could not be read ({bad[2]}) or copied aside; "
                    "it was left untouched")
        _atomic_write_json(path, merged)
        _cache = (path, _signature(path), _copy(merged))
        _unreadable = None
    notify([k for k in merged if k not in before or before[k] != merged[k]]
           + [k for k in before if k not in merged])


def get(key: str, default=None):
    # A value set for later is already this value (see set_later).  Read
    # without the lock: a read never waits for a write (one held up by another
    # process holds the lock), and one look into a dict is whole by itself.
    waiting = _pending.get(key, _NOT_SET)
    if waiting is not _NOT_SET:
        return _copy_value(waiting)
    loaded = _cached_if_current()
    if loaded is None:
        with _LOCK:
            loaded = _load_cached()
    if key in loaded:
        return _copy_value(loaded[key])
    if default is not None:
        return default
    return _copy_value(DEFAULTS.get(key))


def update(changes: dict) -> None:
    """Persist several settings at once, merged into the CURRENT file under the
    lock (never a stale snapshot taken when a dialog opened).

    The lock spans the read AND the write, and is held across processes, so a
    second ADB Central editing other keys at the same moment cannot be overwritten.
    """
    if not changes:
        return
    with _LOCK, _file_lock(settings_file()):
        for key, value in changes.items():  # (a value set now wins over one set for later)
            if _pending.get(key, _NOT_SET) is not value:
                _pending.pop(key, None)
        data = _load_for_change()
        data.update(changes)
        save(data)


def set(key: str, value) -> None:
    """Persist a single setting value."""
    update({key: value})


# ---- debounced writes (e.g. Ctrl+wheel zoom: many notches, one fsync) ----
_pending: dict = {}
_NOT_SET = object()
_pending_timer = None
_PENDING_DELAY_S = 0.6


def set_later(key: str, value, delay: float = _PENDING_DELAY_S) -> None:
    """Persist *key* after *delay* seconds of quiet, off the calling thread.

    Repeated calls coalesce into a single write, so zooming a terminal with
    the mouse wheel no longer fsyncs settings.json on the UI thread per notch.
    :func:`get` returns the new value at once.
    """
    global _pending_timer
    with _LOCK:
        _pending[key] = value
        if _pending_timer is not None:
            _pending_timer.cancel()
        _pending_timer = threading.Timer(delay, flush_pending)
        _pending_timer.daemon = True
        _pending_timer.start()


def flush_pending() -> None:
    """Write any debounced settings now (also runs at interpreter exit)."""
    global _pending_timer
    with _LOCK:
        if _pending_timer is not None:
            _pending_timer.cancel()
            _pending_timer = None
        changes = dict(_pending)
    if not changes:
        return
    try:
        update(changes)
    except (OSError, ValueError) as exc:
        warnings.warn(f"ADB Central could not save settings: {exc}", RuntimeWarning, stacklevel=2)
    finally:
        # (only now: until it is in the file, get reads it from here; one set
        # again meanwhile stays for its own write)
        with _LOCK:
            for key, value in changes.items():
                if _pending.get(key, _NOT_SET) is value:
                    del _pending[key]


import atexit  # noqa: E402  (registered after flush_pending exists)

atexit.register(flush_pending)
