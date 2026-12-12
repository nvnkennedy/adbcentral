"""Pinned sessions in sessions.json (the panel that shows them: test_session_panel.py)."""
import json
import warnings

import pytest

from adbcentral.gui import sessions as sessions_mod
from adbcentral.gui.sessions import SessionStore, normalize_session

HU = {"name": "Head unit, bench 2", "type": "network", "host": "192.168.1.40", "port": 5555}
PIXEL = {"name": "Pixel 8 Pro", "type": "usb", "serial": "R58M12345"}
CLUSTER = {"name": "Cluster", "type": "usb", "serial": "7d2f91c0"}
PASSENGER = {"name": "Passenger screen", "type": "network", "host": "192.168.1.41", "port": 5555}


@pytest.fixture
def sessions_json(tmp_path, monkeypatch):
    path = tmp_path / "sessions.json"
    monkeypatch.setattr(sessions_mod, "_DIR", str(tmp_path))
    monkeypatch.setattr(sessions_mod, "_FILE", str(path))
    return path


def _written(path):
    return json.loads(path.read_text(encoding="utf-8"))


# ---- the sessions file ----------------------------------------------------------
def test_a_pin_is_saved_and_read_again(sessions_json):
    store = SessionStore()
    store.save(HU)
    store.save(PIXEL)
    store.set_pinned("Pixel 8 Pro", True)
    assert _written(sessions_json) == [HU, dict(PIXEL, pinned=True)]
    again = SessionStore()
    assert again.get("Pixel 8 Pro")["pinned"] is True and "pinned" not in again.get(HU["name"])
    again.set_pinned("Pixel 8 Pro", False)
    assert _written(sessions_json) == [HU, PIXEL]  # as a file without pins is


def test_an_old_file_reads_as_before_with_nothing_pinned(sessions_json):
    old = [dict(HU, folder="Bench"), PIXEL]
    sessions_json.write_text(json.dumps(old), encoding="utf-8")
    store = SessionStore()
    assert store.load_error is None and store.sessions == old


@pytest.mark.parametrize("odd", ["yes", 1, None, [], False])
def test_an_odd_pin_never_costs_the_target(sessions_json, odd):
    sessions_json.write_text(json.dumps([dict(PIXEL, pinned=odd)]), encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert SessionStore().sessions == [PIXEL]


def test_a_target_saved_again_renamed_or_imported_keeps_its_pin(sessions_json, tmp_path):
    """The Edit dialog, ``adbcentral targets add`` and an imported file know
    nothing of pins."""
    store = SessionStore()
    store.save(dict(PIXEL, pinned=True))
    store.save(dict(PIXEL, serial="OTHER"))
    assert store.get("Pixel 8 Pro") == dict(PIXEL, serial="OTHER", pinned=True)
    store.save(dict(PIXEL, name="Phone"), previous_name="Pixel 8 Pro")
    assert store.sessions == [dict(PIXEL, name="Phone", pinned=True)]
    given = tmp_path / "given.json"
    given.write_text(json.dumps([dict(PIXEL, name="Phone"), HU]), encoding="utf-8")
    store.import_from(str(given))
    assert store.sessions == [dict(PIXEL, name="Phone", pinned=True), HU]


def test_a_new_port_of_a_pinned_network_device_keeps_the_pin(sessions_json):
    store = SessionStore()
    store.save(dict(HU, pinned=True))
    outcome, target = store.remember(dict(HU, port=41234))
    assert outcome == "updated" and target == dict(HU, port=41234, pinned=True)


def test_a_pin_is_no_part_of_what_a_target_points_at():
    assert (sessions_mod.session_identity(normalize_session(dict(HU, pinned=True)))
            == sessions_mod.session_identity(HU))
