"""Why a copy failed, in one plain line.

adb says it in its own words and names both paths in full
(``adb: error: failed to copy 'C:\\…\\clip.mp4' to '/vendor/clip.mp4': remote
couldn't create file: Read-only file system``), once per file of a folder.
:func:`plain_reason` says what that means; adb's own words stay in the log and
in the row's tooltip.
"""
from __future__ import annotations

import posixpath
import re

# What ends every copy to this device, not only the one that met it.
STOPS_ALL = ("unauthorized",)

_KINDS = (
    ("unauthorized", r"device unauthorized|unauthorized\b|vendor_keys"),
    ("offline", r"device offline|device is offline"),
    ("gone", r"device '[^']*' not found|no devices(?:/emulators)? found|device not found|"
             r"device is not connected|device still connecting"),
    ("cut", r"connection reset|connection closed|protocol fault|read: unexpected eof|"
            r"broken pipe|connect failed: closed"),
    ("space", r"no space left on device|not enough space|disk full|disk quota"),
    ("readonly", r"read-only file system"),
    ("denied", r"permission denied|operation not permitted|access is denied"),
    ("missing", r"does not exist|no such file or directory|cannot stat|failed to stat"),
    ("folder", r"is a directory"),
    ("notfolder", r"not a directory"),
    ("toolong", r"file name too long|filename too long"),
    ("big", r"file too large"),
    ("stalled", r"timed out|nothing was copied for"),
)
_KINDS = tuple((kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in _KINDS)
# The message without the paths: a folder called "read-only" is no reason.
_QUOTED_RE = re.compile(r"'(?:[^'\n]*)'(?=\s+to\s+'|\s*:|\s+does\b|\s+is\b|$)")


_DRIVE_RE = re.compile(r"the PC's drive \S+ did not keep .+")
# A folder that was copied in part (core._finish_folder), one file to a line.
_PARTLY_RE = re.compile(r"(\d+) of (\d+) files were copied, (\d+) (?:was|were) not:\n(.*)", re.S)
_ROW_RE = re.compile(r"^  (.+?): (.+)$", re.M)


def refused_files(error, direction: str, device_path: str = "") -> list:
    """``[(file, why)]`` of a folder that was copied in part, else ``[]``."""
    partly = _PARTLY_RE.search(str(error or ""))
    if partly is None:
        return []
    return [(name, plain_reason(words, direction,
                                posixpath.join(device_path.rstrip("/.") or "/", name)) or words)
            for name, words in _ROW_RE.findall(partly.group(4))]


def _partly(partly, direction, device_path) -> str:
    rows = refused_files(partly.group(0), direction, device_path)
    kinds = {reason_kind(words) for _name, words in _ROW_RE.findall(partly.group(4))}
    head = f"{partly.group(1)} of {partly.group(2)} files copied"
    if len(kinds) == 1 and rows and "" not in kinds:
        names = ", ".join(name for name, _why in rows[:2])
        count = int(partly.group(3))
        more = f" and {count - 2} more" if count > 2 else ""
        return f"{head}, not {names}{more}: {rows[0][1]}"
    return f"{head}, {partly.group(3)} not (the log names them)"


def reason_kind(error) -> str:
    """Which of the known reasons *error* (adb's words) gives, or ``""``."""
    text = _QUOTED_RE.sub("''", re.sub(r"device '[^']*' not found", "device not found", str(error or "")))
    for kind, pattern in _KINDS:
        if pattern.search(text):
            return kind
    return ""


def plain_reason(error, direction: str, device_path: str = "", *, here: bool = False) -> str:
    """One plain line for *error*, or ``""`` when it is none we know.

    *direction* is ``push`` or ``pull``, *device_path* the path on the device;
    *here* says that this PC refused, not the device."""
    text = str(error or "")
    kept = _DRIVE_RE.search(text)
    if kept:
        return kept.group(0)
    partly = _PARTLY_RE.search(text)
    if partly:
        return _partly(partly, direction, device_path)
    push = direction == "push"
    folder = posixpath.dirname((device_path or "").rstrip("/")) or "/"
    if push and (device_path or "").endswith("/"):
        folder = device_path.rstrip("/") or "/"
    kind = reason_kind(error)
    if kind == "unauthorized":
        return "the device has not allowed this PC yet: accept the question on its screen"
    if kind == "offline":
        return "the device is offline"
    if kind == "gone":
        return "the device is not connected"
    if kind == "cut":
        return "the connection to the device broke off"
    if kind == "space":
        return ("no space left on the device" if push else "no space left on this PC")
    if kind == "readonly":
        return f"{folder} is read-only on the device" if push else "the folder on this PC is read-only"
    if kind == "denied":
        if here:
            return ("this PC may not read the file" if push
                    else "this PC may not write to the folder")
        return (f"the device does not allow writing to {folder}" if push
                else "the device does not allow reading it")
    if kind == "missing":
        return (f"{folder} is not there on the device" if push
                else "it is not there on the device any more")
    if kind == "folder":
        return "a folder of that name is in the way"
    if kind == "notfolder":
        return "a file is in the way where a folder is needed"
    if kind == "toolong":
        return "the file name is too long"
    if kind == "big":
        return "the file is too large for the storage it goes to"
    if kind == "stalled":
        return "the copy stopped moving"
    return ""
