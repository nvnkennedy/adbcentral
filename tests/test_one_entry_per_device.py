"""One device is one entry in the session tree.

Connecting a device never saved it twice, but saving it by hand, Duplicate,
Import and `adbcentral targets add` looked at the name only: the same phone
stood there as "vivo V2318" and again under its serial.
"""
import json
import os

import pytest

from adbcentral.gui import sessions as ss

SERIAL = "R5CT30ABCDE"


@pytest.fixture
def file(tmp_path, monkeypatch):
    path = tmp_path / "sessions.json"
    monkeypatch.setattr(ss, "_FILE", str(path))

    def write(*targets):
        path.write_text(json.dumps(list(targets)), encoding="utf-8")
        return ss.SessionStore()

    write.path = path
    return write


def _usb(name, **more):
    return dict({"name": name, "type": "usb", "serial": SERIAL}, **more)


def _on_disk(file):
    return json.loads(file.path.read_text(encoding="utf-8"))


def _backups(file):
    return [n for n in os.listdir(file.path.parent) if n.startswith("sessions.json.before-merge-")]


@pytest.mark.parametrize("first, second", [("Pixel 8", SERIAL), (SERIAL, "Pixel 8")])
def test_a_file_with_the_device_twice_comes_out_with_one(file, first, second):
    store = file(_usb(first), {"name": "HU", "type": "network", "host": "192.168.1.50", "port": 5555},
                 _usb(second))
    assert store.names() == ["Pixel 8", "HU"]  # its name, at the first one's place
    assert _on_disk(file) == store.sessions
    (kept,) = _backups(file)
    assert [t["name"] for t in json.loads((file.path.parent / kept).read_text())] == [
        first, "HU", second]
    assert ss.SessionStore().names() == ["Pixel 8", "HU"] and len(_backups(file)) == 1


def test_the_pin_and_the_folder_of_either_stay(file):
    store = file(_usb("Pixel 8"), _usb(SERIAL, folder="Bench", pinned=True))
    assert store.sessions == [_usb("Pixel 8", folder="Bench", pinned=True)]
    assert ss.SessionStore().get("Pixel 8")["pinned"] is True


def test_a_number_behind_the_serial_is_no_name_either(file):
    assert file(_usb(f"{SERIAL} (2)"), _usb(SERIAL)).names() == [SERIAL]
    assert file(_usb(f"{SERIAL} (2)"), _usb("Pixel 8")).names() == ["Pixel 8"]


def test_two_names_of_the_users_own_keep_the_first(file):
    assert file(_usb("Left"), _usb("Right")).names() == ["Left"]


def test_a_wireless_serial_and_its_address_are_one_device(file):
    store = file({"name": "Pixel 8", "type": "network", "host": "192.168.1.50", "port": 5555},
                 {"name": "x", "type": "usb", "serial": "192.168.1.50:5555"})
    assert store.names() == ["Pixel 8"]


def test_other_devices_are_left_alone(file):
    targets = [_usb("A"), {"name": "B", "type": "usb", "serial": "OTHER"},
               {"name": "C", "type": "remote", "adb_host": "lab-pc-01", "adb_port": 5037,
                "serial": SERIAL},
               {"name": "D", "type": "network", "host": "192.168.1.50", "port": 5555},
               {"name": "E", "type": "network", "host": "192.168.1.50", "port": 5556}]
    store = file(*targets)
    assert store.names() == list("ABCDE") and not _backups(file)


def test_a_file_that_cannot_be_written_still_shows_one(file, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError("read only")

    monkeypatch.setattr(ss, "_atomic_write_json", refuse)
    assert file(_usb("Pixel 8"), _usb(SERIAL)).names() == ["Pixel 8"]
    assert len(_on_disk(file)) == 2


def test_a_damaged_entry_is_not_dropped_by_the_merge(file):
    with pytest.warns(RuntimeWarning):
        store = file(_usb("Pixel 8"), _usb(SERIAL), {"name": "", "type": "usb"})
    assert store.names() == ["Pixel 8"]
    assert len(_on_disk(file)) == 3  # (only a change of the user's writes such a file)


def test_saving_a_device_again_renames_its_entry(file):
    store = file(_usb(SERIAL, folder="Bench", pinned=True), {"name": "B", "type": "usb", "serial": "B1"})
    store.save(_usb("My phone"))
    assert store.sessions[0] == _usb("My phone", folder="Bench", pinned=True)
    assert store.names() == ["My phone", "B"]


def test_editing_a_target_onto_another_device_takes_its_entry_over(file):
    store = file(_usb("Phone"), {"name": "B", "type": "usb", "serial": "B1", "pinned": True})
    store.save({"name": "B", "type": "usb", "serial": SERIAL}, previous_name="B")
    assert store.names() == ["B"] and store.sessions[0]["serial"] == SERIAL


def test_an_import_adds_no_second_entry(file, tmp_path):
    store = file(_usb("Pixel 8"))
    other = tmp_path / "other.json"
    other.write_text(json.dumps([_usb(SERIAL), {"name": "B", "type": "usb", "serial": "B1"}]))
    assert store.import_from(str(other)) == 2
    assert store.names() == ["Pixel 8", "B"]


def test_a_device_that_says_its_name_later_gets_it(file):
    store = file(_usb(SERIAL, pinned=True))
    assert store.remember(_usb("Pixel 8"))[0] == "renamed"
    assert store.sessions == [_usb("Pixel 8", pinned=True)]
    assert store.remember(_usb("Other name"))[0] == "known"  # a name is never taken away
    assert ss.SessionStore().names() == ["Pixel 8"]


def test_the_name_it_lost_still_finds_the_target(file):
    """`adbcentral -s @R5CT30ABCDE` in a script goes on working."""
    assert file(_usb("Pixel 8"), _usb(SERIAL)).get(SERIAL)["name"] == "Pixel 8"


def test_the_cli_says_that_the_device_was_saved_already(file, capsys):
    from adbcentral import cli

    file(_usb("Pixel 8"))
    assert cli.main(["targets", "add", "My phone", "usb", SERIAL]) == 0
    assert "'Pixel 8'" in capsys.readouterr().out
    assert ss.SessionStore().names() == ["My phone"]


# ---- in the window ----
pytest.importorskip("PySide6")

from adbcentral.devices import Device  # noqa: E402
from adbcentral.gui import main_window as mw  # noqa: E402
from test_pinned_sessions import sessions_json  # noqa: E402,F401
from test_session_panel import _fill, _seconds, _shown, win, window  # noqa: E402,F401

PHONE = Device(serial=SERIAL, state="device", model="Pixel_8")


def test_every_row_shows_the_serial_under_the_name(win):  # noqa: F811
    _fill(win, _usb("Pixel 8"), devices=(PHONE, Device(serial="EMU1", state="device", model="Q")))
    assert _seconds(win.session_list) == {"Pixel 8": f"{SERIAL} · USB · connected"}
    assert _seconds(win.live_list)["Q"] == "EMU1 · USB · connected"
    win.store.save(_usb(SERIAL))
    win.refresh_sessions()
    assert _seconds(win.session_list) == {SERIAL: "USB · connected"}  # (not twice in a row)


def test_recent_calls_a_device_by_its_name(win):  # noqa: F811
    _fill(win, _usb("Pixel 8"), devices=(PHONE,))
    win._remember_recent(_usb(SERIAL), SERIAL, True)
    win._remember_recent(_usb(SERIAL), f"{SERIAL} (2)", False)
    assert _shown(win.recent_list) == ["Pixel 8", "Pixel 8 · Terminal"]
    assert all(second.startswith(f"{SERIAL} · USB · ") for second in _seconds(win.recent_list).values())
    win.store.save(_usb("My phone"))
    win.refresh_sessions()
    assert _shown(win.recent_list) == ["My phone", "My phone · Terminal"]
    win.store.delete("My phone")
    win.refresh_sessions()
    assert _shown(win.recent_list)[0] == win._live_session(SERIAL)[1] != SERIAL  # its model


@pytest.mark.parametrize("answer, names", [("Yes", ["My phone"]), ("No", ["Pixel 8"])])
def test_the_dialog_asks_before_it_renames_the_device(win, monkeypatch, answer, names):  # noqa: F811
    _fill(win, _usb("Pixel 8"))
    asked = []
    monkeypatch.setattr(mw.QMessageBox, "question", lambda *a: (
        asked.append(a[2]), getattr(mw.QMessageBox, answer))[1])

    def typed(dialog):
        dialog.name.setText("My phone")
        dialog.serial.setEditText(SERIAL)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(mw.SessionDialog, "exec", typed)
    win.new_session()
    assert len(asked) == 1 and "'Pixel 8'" in asked[0]
    assert win.store.names() == names
