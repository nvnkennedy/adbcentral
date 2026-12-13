"""Saved device-target store with one validated on-disk format.

Targets are user-editable JSON, so all data is normalised at the boundary.  A
bad imported port must never make opening a device tab raise in the GUI.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import warnings
from typing import Optional

from ..config import format_host_port, parse_host_port, user_dir, user_path, validate_port
from .settings import _atomic_write_json, _file_lock, keep_unreadable

_DIR = user_dir()
_FILE = user_path("sessions.json")
# The import-time values, so an explicit override (tests, embedders) of the
# module-level names can be told apart from "nobody touched them".
_DEFAULT_DIR, _DEFAULT_FILE = _DIR, _FILE
_TYPES = {"usb", "network", "remote"}
# The " (2)" SessionStore.unique_name() appends to a name another target has.
_NUMBERED = re.compile(r" \(\d+\)$")


def sessions_file() -> str:
    """Path of sessions.json, resolved on call (see
    :func:`adbcentral.config.user_dir`) so a changed HOME can't leave targets and
    settings in two different directories. An override of ``_FILE`` still wins."""
    return _FILE if _FILE != _DEFAULT_FILE else user_path("sessions.json")


def _text(value, field: str, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} is required")
    return value


def _port(value, field: str, default: int) -> int:
    """*value* checked as the engine checks every port; *default* when unset."""
    if value in (None, ""):
        return default
    return validate_port(value, field)


def normalize_session(session: dict) -> dict:
    """Return a safe canonical target dictionary or raise ``ValueError``.

    The defaults retain compatibility with older saved sessions that omitted a
    port or type, while invalid endpoint data is rejected before it reaches
    ``ADBConfig``.
    """
    if not isinstance(session, dict):
        raise ValueError("a saved target must be an object")

    name = _text(session.get("name"), "name", required=True)
    kind = _text(session.get("type", "usb"), "type", required=True).lower()
    if kind not in _TYPES:
        raise ValueError("type must be usb, network, or remote")

    normalized = {"name": name, "type": kind}
    if kind == "usb":
        normalized["serial"] = _text(session.get("serial"), "serial")
    elif kind == "network":
        normalized["host"] = _text(session.get("host"), "host", required=True)
        normalized["port"] = _port(session.get("port"), "port", 5555)
    else:
        normalized["adb_host"] = _text(
            session.get("adb_host"), "adb_host", required=True
        )
        normalized["adb_port"] = _port(session.get("adb_port"), "adb_port", 5037)
        normalized["serial"] = _text(session.get("serial"), "serial")
    # The folder it sits in, in the session tree (7.0.0); none: the top level.
    folder = _text(session.get("folder"), "folder")
    if folder:
        normalized["folder"] = folder
    # Pinned: first in the session panel (1.3.0).  Only a plain true counts; an
    # odd value is no reason to refuse the target.
    if session.get("pinned") is True:
        normalized["pinned"] = True
    return normalized


def _keep_pin(session: dict, replaced: dict) -> dict:
    """*session* pinned when the target it replaces was: the Edit dialog, the
    CLI and an imported file know nothing of pins (set_pinned takes one off)."""
    return dict(session, pinned=True) if replaced.get("pinned") else session


def session_identity(session) -> Optional[tuple]:
    """The device a target points at, independent of its editable name.

    ``("usb", serial)``, ``("network", host, port)`` or
    ``("remote", adb_host, adb_port, serial)`` — hosts lower-cased and without
    IPv6 brackets, ports as text. An empty serial means "the only device".
    ``None`` for anything that is not a target dictionary.
    """
    if not isinstance(session, dict):
        return None
    kind = str(session.get("type") or "usb").strip().lower()
    serial = str(session.get("serial") or "").strip()
    if kind == "remote":
        return (
            "remote",
            str(session.get("adb_host") or "").strip().strip("[]").lower(),
            str(session.get("adb_port") or 5037),
            serial,
        )
    host = str(session.get("host") or "").strip().strip("[]").lower()
    if kind == "network" or host:
        return ("network", host, str(session.get("port") or 5555))
    return ("usb", serial)


# ---- one device, one entry ---------------------------------------------------
def device_key(session) -> Optional[tuple]:
    """:func:`session_identity`, with a USB target whose serial is a network
    address (``host:port``) as the network device it is."""
    identity = session_identity(session)
    if identity and identity[0] == "usb" and ":" in identity[1]:
        try:
            host, port = parse_host_port(identity[1], None)
        except ValueError:
            return identity
        if host and port is not None:
            return ("network", host.strip("[]").lower(), str(port))
    return identity


def names_the_device(session: dict) -> bool:
    """Whether the target's name says which device it is, rather than
    repeating its serial or address (numbered or not)."""
    name = _NUMBERED.sub("", str(session.get("name") or "")).strip().casefold()
    host, port = session.get("host"), session.get("port")
    addresses = {"", str(session.get("serial") or "").casefold()}
    if host:
        addresses |= {str(host).casefold(), f"[{host}]".casefold(),
                      format_host_port(str(host), int(port or 5555)).casefold()}
    return name not in addresses


def _merged(first: dict, second: dict) -> dict:
    """One entry of two for the same device: *first*, with the name of the one
    that has a name and the pin and the folder of either."""
    named = first if names_the_device(first) or not names_the_device(second) else second
    out = dict(first, name=named["name"])
    if not names_the_device(out):
        out["name"] = _NUMBERED.sub("", out["name"])
    if second.get("folder") and not out.get("folder"):
        out["folder"] = second["folder"]
    if second.get("pinned"):
        out["pinned"] = True
    return out


def one_per_device(targets: list) -> list:
    """*targets* with one entry per device, at the place of its first one."""
    places, out = {}, []
    for target in targets:
        key = device_key(target)
        if key in places:
            out[places[key]] = _merged(out[places[key]], target)
        else:
            places[key] = len(out)
            out.append(target)
    # (a name taken over may be another device's: names are unique)
    taken = set()
    for target in out:
        name, number = target["name"], 2
        while target["name"].casefold() in taken:
            target["name"] = f"{name} ({number})"
            number += 1
        taken.add(target["name"].casefold())
    return out


def _keep_before_merging(path: str) -> None:
    """A copy of *path* as ``.before-merge-<time>``; OSError when it failed."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup, number = f"{path}.before-merge-{stamp}", 2
    while os.path.exists(backup):
        backup, number = f"{path}.before-merge-{stamp}-{number}", number + 1
    shutil.copy2(path, backup)


def _read_file(path: str, *, io_errors: bool = False):
    """Parse the store file: ``(targets, error_text_or_None)``. Never raises —
    an unreadable or invalid file yields no targets and a reason — except with
    *io_errors*, when a file that could not be opened or read at all raises
    its OSError (that says nothing about what the file holds)."""
    sessions, unreadable, invalid = _read_parts(path, io_errors=io_errors)
    return sessions, unreadable or invalid


def _read_parts(path: str, *, io_errors: bool = False):
    """:func:`_read_file` with its two kinds of error apart: ``(targets,
    unreadable, invalid)``, where *unreadable* says why the file as a whole
    is not a list of targets (None when it is) and *invalid* which of its
    entries were left out (None when none was)."""
    try:
        # utf-8-sig: with or without a byte order mark (see settings._load_cached)
        with open(path, "r", encoding="utf-8-sig") as fh:
            raw_sessions = json.load(fh)
        if not isinstance(raw_sessions, list):
            raise ValueError("sessions file must contain a list of objects")
    except FileNotFoundError:
        return [], None, None
    except OSError as exc:
        if io_errors:
            raise
        return [], str(exc), None
    except (ValueError, json.JSONDecodeError) as exc:
        return [], str(exc), None
    sessions, errors = [], []
    for index, session in enumerate(raw_sessions, start=1):
        try:
            sessions.append(normalize_session(session))
        except ValueError as exc:
            errors.append(f"entry {index}: {exc}")
    return sessions, None, ("; ".join(errors) if errors else None)


# A read-modify-write tries a file it could not open this often.
_READ_ATTEMPTS = 6


def _retry_pause(attempt: int) -> None:
    time.sleep(0.05 * (attempt + 1))


def _read_for_update(path: str):
    """:func:`_read_parts` for a read-modify-write.  A file that could not be
    opened or read at all is tried again: taken for "no targets", the write
    after it replaced every saved target with the one being saved.  Raises
    OSError (nothing is written) when it keeps failing."""
    for attempt in range(_READ_ATTEMPTS):
        try:
            return _read_parts(path, io_errors=True)
        except OSError as exc:
            if attempt == _READ_ATTEMPTS - 1:
                raise OSError(
                    f"{path} could not be read ({exc}); the change was not saved") from exc
            _retry_pause(attempt)


def _keep_before_writing(path: str, error) -> None:
    """Before *path* is written, copy it aside as ``.corrupt-<time>``
    (:func:`keep_unreadable`) when it could not be read (*error*; None when
    it could): the write would otherwise drop what it holds.  Raises
    ValueError, and nothing may be written, when that copy failed."""
    if not error:
        return
    backup = keep_unreadable(path, error)
    if backup is None and os.path.exists(path):
        raise ValueError(
            f"{path} could not be read ({error}) or copied aside; it was left untouched")


# ---- the pins, kept a second time -------------------------------------------
# An ADB Central before 1.3.0 writes sessions.json without the "pinned" it does
# not know.  session-pins.json names the pinned targets as well, by name and
# by what they point at, and such a target is pinned again when it is read.
# Both files change together under the lock of sessions.json.
def _pins_file(path: str) -> str:
    return os.path.join(os.path.dirname(path), "session-pins.json")


def _pin_key(session: dict) -> tuple:
    return (session["name"],) + session_identity(session)


def _read_pins(path: str) -> set:
    """The pins beside the targets file *path*; none when there is no such
    file or it cannot be read (the targets' own "pinned" still counts)."""
    try:
        with open(_pins_file(path), "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return set()
    return {tuple(map(str, entry)) for entry in (data if isinstance(data, list) else ())
            if isinstance(entry, list)}


def _pin_again(targets: list, pins: set) -> None:
    for target in targets:
        if _pin_key(target) in pins:
            target["pinned"] = True


def _write_targets(path: str, targets: list, pins: set) -> None:
    """Write *targets* and their pins (*pins*: what the pins file holds).  The
    pins go first: with the targets alone written, a pin just taken off would
    come back.  A failure leaves both files as they were."""
    wanted = {_pin_key(target) for target in targets if target.get("pinned")}
    changed = wanted != pins
    if changed:
        _atomic_write_json(_pins_file(path), sorted(map(list, wanted)))
    try:
        _atomic_write_json(path, targets)
    except BaseException:
        if changed:
            _atomic_write_json(_pins_file(path), sorted(map(list, pins)))
        raise


def _forget_gone_pins(path: str) -> None:
    """Drop the pins of targets that are gone (an older ADB Central deleted
    them): saved again later, such a target is not pinned."""
    try:
        with _file_lock(path):
            targets, error = _read_file(path, io_errors=True)
            pins = _read_pins(path)
            left = pins & {_pin_key(target) for target in targets}
            if not error and os.path.exists(path) and left != pins:
                _atomic_write_json(_pins_file(path), sorted(map(list, left)))
    except (OSError, ValueError):
        pass  # (tried again at the next start)


class SessionStore:
    def __init__(self):
        self.sessions: list[dict] = []
        self.load_error: Optional[str] = None
        self.load()

    def load(self):
        path = sessions_file()
        sessions, error = _read_file(path)
        pins = _read_pins(path)
        _pin_again(sessions, pins)
        merged = one_per_device(sessions)
        if len(merged) < len(sessions):
            self.sessions, self.load_error = merged, error
            if not error:
                try:
                    self._update(lambda targets: None)  # (it merges them in the file)
                    return
                except (OSError, ValueError):
                    pass  # shown once all the same, and tried again at the next start
        sessions = merged
        if not error and pins - {_pin_key(target) for target in sessions}:
            _forget_gone_pins(path)
        self.sessions = sessions
        self.load_error = error
        if error and sessions:
            warnings.warn(
                f"ADB Central ignored invalid saved target(s) in {path}: {error}.",
                RuntimeWarning,
                stacklevel=2,
            )
        elif error:
            warnings.warn(
                f"ADB Central could not load saved targets from {path}: {error}. "
                "No targets were loaded.",
                RuntimeWarning,
                stacklevel=2,
            )

    def _update(self, change) -> None:
        """Apply *change* to the targets ON DISK, write them, and adopt them.

        The file is the truth.  A long-running GUI holds the list it read at
        start-up while the CLI or another window may have added, renamed or
        deleted targets since; writing that snapshot back resurrected deleted
        targets and reverted their edits.  *change* edits the freshly read list
        in place, so only this call's own change is applied, and the whole
        read-change-write runs under the cross-process lock the settings file
        uses.  A file that can't be read is copied aside first
        (:func:`keep_unreadable`): writing would otherwise drop what it holds.
        One that can't even be opened (a sharing violation while a scanner has
        it) is tried again, and never taken for "no targets"."""
        path = sessions_file()
        with _file_lock(path):
            disk, unreadable, invalid = _read_for_update(path)
            _keep_before_writing(path, unreadable or invalid)
            pins = _read_pins(path)
            _pin_again(disk, pins)
            disk = self._one_per_device(path, disk)
            change(disk)
            disk = one_per_device(disk)
            _write_targets(path, disk, pins)
            self.sessions = disk

    @staticmethod
    def _one_per_device(path: str, disk: list) -> list:
        """The targets just read, each device once.  Two entries become one
        with the next write, so the file is copied aside before."""
        merged = one_per_device(disk)
        if len(merged) < len(disk):
            _keep_before_merging(path)
        return merged

    def names(self) -> list:
        return [s["name"] for s in self.sessions]

    def get(self, name: str) -> Optional[dict]:
        for session in self.sessions:
            if session["name"] == name:
                return dict(session)
        # A device saved twice had an entry named by its serial: a script
        # that uses that name still gets the device.
        for session in self.sessions:
            if name and name == session.get("serial") and session["type"] == "usb":
                return dict(session)
        return None

    def find_device(self, session) -> Optional[dict]:
        """The saved target of the device *session* points at, or None."""
        key = device_key(session)
        return next((dict(s) for s in self.sessions if device_key(s) == key), None)

    def save(self, session: dict, previous_name: Optional[str] = None):
        """Create or replace a target.

        When *previous_name* (or a ``"previous_name"`` key, as returned by
        ``SessionDialog.result_session()`` for an edited target) names a
        different existing target, the target is RENAMED in place instead of
        leaving the old entry behind as an accidental copy.

        One device is one entry: an entry of the same device under another
        name gives its place, pin and folder to this one and goes.
        """
        if previous_name is None and isinstance(session, dict):
            previous_name = session.get("previous_name")
        normalized = normalize_session(session)
        name = normalized["name"]
        old = previous_name if previous_name and previous_name != name else None

        def change(targets):
            # The renamed entry keeps its place; when another window renamed
            # or deleted it meanwhile, this saves under the new name instead.
            index = next((i for i, s in enumerate(targets) if s["name"] == (old or name)), None)
            if index is None and old:
                index = next((i for i, s in enumerate(targets) if s["name"] == name), None)
            session = normalized
            if index is None:
                targets.append(session)
            else:
                session = targets[index] = _keep_pin(session, targets[index])
            # A rename onto another existing name replaces that target.
            targets[:] = [s for s in targets if s is session or s["name"] != name]
            key = device_key(session)
            for other in [s for s in targets if s is not session and device_key(s) == key]:
                place, mine = targets.index(other), targets.index(session)
                session.update({k: v for k, v in _merged(session, other).items() if k != "name"})
                targets.remove(other)
                if place < mine:
                    targets.remove(session)
                    targets.insert(place, session)

        self._update(change)

    def delete(self, name: str):
        def change(targets):
            targets[:] = [s for s in targets if s["name"] != name]

        self._update(change)

    def set_pinned(self, name: str, pinned: bool) -> None:
        """Pin the target *name*, or take its pin off."""

        def change(targets):
            for target in targets:
                if target["name"] == name:
                    if pinned:
                        target["pinned"] = True
                    else:
                        target.pop("pinned", None)

        self._update(change)

    def set_folder(self, name: str, folder: str = "") -> None:
        """Put the target *name* in *folder* ("" for none)."""
        folder = _text(folder, "folder")

        def change(targets):
            for target in targets:
                if target["name"] == name:
                    if folder:
                        target["folder"] = folder
                    else:
                        target.pop("folder", None)

        self._update(change)

    def rename_folder(self, folder: str, new: str = "") -> None:
        """Rename *folder* to *new* for every target in it; ``new=""`` takes
        them out of the folder (it is gone, the targets stay)."""
        new = _text(new, "folder")

        def change(targets):
            for target in targets:
                if target.get("folder") == folder:
                    if new:
                        target["folder"] = new
                    else:
                        target.pop("folder", None)

        self._update(change)

    def find_identity(self, identity) -> Optional[dict]:
        """The first saved target pointing at *identity* (see
        :func:`session_identity`), or None."""
        if identity is None:
            return None
        for session in self.sessions:
            if session_identity(session) == identity:
                return dict(session)
        return None

    def unique_name(self, name: str) -> str:
        """*name*, or ``name (2)``, ``name (3)``… when a target already has it."""
        taken = {s["name"].casefold() for s in self.sessions}
        if name.casefold() not in taken:
            return name
        number = 2
        while f"{name} ({number})".casefold() in taken:
            number += 1
        return f"{name} ({number})"

    def remember(self, session: dict, *, also=()):
        """Save a connected device as a target unless one already points at it.

        Returns ``(outcome, target)``: ``"known"`` with the existing target,
        ``"renamed"`` when that one was named by its serial or address and the
        device has told its name since,
        ``"updated"`` when a network target of the same device (same host and
        name) only had another port — Android's wireless debugging picks a new
        port each time, and one phone must not pile up as "(2)", "(3)"… — or
        ``"added"`` with the new target.

        Targets match by :func:`session_identity`, never by name; *also* lists
        further identities that count as already saved (the target a device
        tab was opened from, say). A new target whose name is taken by another
        device gets a numbered name instead of replacing that target.

        Under the same lock as every save, the FILE is the truth: this store's
        own edits were all written when they were made, while another window
        or the CLI may have renamed or deleted targets since this list was
        read — writing the old list back resurrected them.  A file with some
        invalid entries is handled as :meth:`save` handles it: a copy is kept
        (``.corrupt-<time>``) and the valid targets are written back with the
        new one.  Refusing it left every connect logging "could not be read"
        and nothing was saved until the file was mended by hand.

        Raises ``ValueError`` for an invalid target, or when the file on disk
        is not a list of targets at all (a device that connected is no reason
        to replace it), and OSError when it cannot be opened.
        """
        session = normalize_session(session)
        identity = session_identity(session)
        identities = {identity}
        identities.update(item for item in also if item is not None)
        path = sessions_file()
        with _file_lock(path):
            disk, unreadable, invalid = _read_for_update(path)
            if unreadable:
                raise ValueError(
                    f"{path} could not be read ({unreadable}); it was left untouched"
                )
            pins = _read_pins(path)
            _pin_again(disk, pins)
            self.sessions = disk = one_per_device(disk)
            keys = {device_key(session)} | identities
            for existing in disk:
                if session_identity(existing) in identities or device_key(existing) in keys:
                    if (not invalid and device_key(existing) == device_key(session)
                            and names_the_device(session) and not names_the_device(existing)):
                        self._one_per_device(path, _read_for_update(path)[0])
                        existing["name"] = self.unique_name(session["name"])
                        _write_targets(path, disk, pins)
                        return "renamed", dict(existing)
                    return "known", dict(existing)
            if session["type"] == "network":
                name = session["name"].casefold()
                for index, existing in enumerate(disk):
                    # The saved name may carry the number unique_name() gave it
                    # ("vivo V2318 (2)" when the same phone was saved over USB).
                    if (
                        existing["type"] == "network"
                        and session_identity(existing)[1] == identity[1]
                        and _NUMBERED.sub("", existing["name"]).casefold() == name
                    ):
                        _keep_before_writing(path, invalid)
                        self.sessions[index] = dict(existing, port=session["port"])
                        _write_targets(path, self.sessions, pins)
                        return "updated", dict(self.sessions[index])
            session["name"] = self.unique_name(session["name"])
            _keep_before_writing(path, invalid)
            self.sessions.append(session)
            _write_targets(path, self.sessions, pins)
        return "added", dict(session)

    def add_if_new(self, session: dict, *, also=()) -> Optional[dict]:
        """:meth:`remember`, returning the saved (added or updated) target, or
        None when the device was already saved."""
        outcome, target = self.remember(session, also=also)
        return None if outcome == "known" else target

    def export_to(self, path: str) -> int:
        """Write all saved targets to *path* as JSON. Returns the count.

        Exports what the file holds now (another window or the CLI may have
        changed it since this store read it), unless it can't be read."""
        disk, error = _read_file(sessions_file())
        if not error:
            _pin_again(disk, _read_pins(sessions_file()))
            self.sessions = disk
        _atomic_write_json(path, self.sessions)
        return len(self.sessions)

    def import_from(self, path: str) -> int:
        """Merge a validated targets file, atomically from the user's view.

        Every entry is checked before any existing target is replaced.  This
        avoids a partially imported file leaving a later GUI action to fail.
        """
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError("not an ADB Central targets file (expected a JSON list)")
        validated = []
        for index, session in enumerate(data, start=1):
            try:
                validated.append(normalize_session(session))
            except ValueError as exc:
                raise ValueError(f"invalid target at entry {index}: {exc}") from exc

        def change(targets):
            for session in validated:
                for index, existing in enumerate(targets):
                    if existing["name"] == session["name"]:
                        targets[index] = _keep_pin(session, existing)
                        break
                    if device_key(existing) == device_key(session):
                        targets[index] = _merged(existing, session)
                        break
                else:
                    targets.append(session)

        if validated:
            self._update(change)
        return len(validated)
