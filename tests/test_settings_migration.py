"""One-time settings upgrades."""
import json

from adbcentral.gui import settings as settings_mod


def _use_file(monkeypatch, tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    monkeypatch.setattr(settings_mod, "_FILE", str(path))
    monkeypatch.setattr(settings_mod, "_cache", None)
    return path


def test_terminal_font_defaults_to_11pt_and_only_an_old_default_moves(monkeypatch, tmp_path):
    assert settings_mod.DEFAULTS["term_font_size"] == 11
    # (stored size, stored version) -> size used
    cases = (
        ((10, None), 11),  # the first default (10 pt) and the second (12 pt) move once
        ((10, 3), 11),
        ((12, 4), 11),
        ((12, 5), 11),
        ((10, 4), 10),  # 10 pt chosen while 12 was the default stays
        ((12, 2), 12),  # ... and 12 pt chosen while 10 was
        ((12, 6), 12),  # ... and 12 pt chosen while 11 is
        ((13, 5), 13),
        ((14, 3), 14),  # any other size is the user's choice
        ((9, None), 9),
    )
    for (stored, version), expected in cases:
        content = {"term_font_size": stored}
        if version is not None:
            content["settings_version"] = version
        _use_file(monkeypatch, tmp_path, content)
        assert settings_mod.get("term_font_size") == expected, (stored, version)


def test_a_new_install_uses_11pt_terminals_and_the_scrcpy_renderer(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_mod, "_FILE", str(tmp_path / "missing.json"))
    monkeypatch.setattr(settings_mod, "_cache", None)
    assert settings_mod.get("term_font_size") == 11
    assert settings_mod.get("screen_backend") == "scrcpy"


def test_the_old_keep_awake_default_moves_to_scrcpys_own(monkeypatch, tmp_path):
    """Older files wrote every default, "keep the device awake" (on) too: the
    screen now starts scrcpy as it is started by hand, which leaves it off."""
    _use_file(monkeypatch, tmp_path, {"settings_version": 4, "scrcpy_stay_awake": True})
    assert settings_mod.get("scrcpy_stay_awake") is False
    _use_file(monkeypatch, tmp_path, {"settings_version": 5, "scrcpy_stay_awake": True})
    assert settings_mod.get("scrcpy_stay_awake") is True  # ticked since: kept


def test_the_old_keep_the_adb_server_default_moves_to_stopping_it(monkeypatch, tmp_path):
    """1.7.0: closing ADB Central stops the adb server it started.  Older
    files wrote every default, "keep it for the next start" (on) too."""
    assert settings_mod.DEFAULTS["keep_adb_server"] is False
    _use_file(monkeypatch, tmp_path, {"settings_version": 6, "keep_adb_server": True})
    assert settings_mod.get("keep_adb_server") is False
    _use_file(monkeypatch, tmp_path, {"settings_version": 7, "keep_adb_server": True})
    assert settings_mod.get("keep_adb_server") is True  # ticked since: kept


def test_current_file_keeps_chosen_values(monkeypatch, tmp_path):
    path = _use_file(
        monkeypatch, tmp_path,
        {"settings_version": 3, "term_font_size": 13, "scrcpy_bit_rate": "8M"},
    )
    assert settings_mod.get("term_font_size") == 13
    assert settings_mod.get("scrcpy_bit_rate") == "8M"  # (no longer used: left as it is)
    settings_mod.set("theme", "light")
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["settings_version"] == settings_mod.DEFAULTS["settings_version"]
    assert stored["term_font_size"] == 13


def test_upgrade_is_recorded_so_a_later_choice_sticks(monkeypatch, tmp_path):
    path = _use_file(monkeypatch, tmp_path, {"settings_version": 2, "term_font_size": 10,
                                             "scrcpy_stay_awake": True})
    assert settings_mod.get("term_font_size") == 11
    assert settings_mod.get("scrcpy_stay_awake") is False
    settings_mod.set("theme", "dark")
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["settings_version"] == settings_mod.DEFAULTS["settings_version"] == 7
    settings_mod.set("scrcpy_stay_awake", True)
    settings_mod.set("term_font_size", 10)
    monkeypatch.setattr(settings_mod, "_cache", None)
    assert settings_mod.get("scrcpy_stay_awake") is True
    assert settings_mod.get("term_font_size") == 10
