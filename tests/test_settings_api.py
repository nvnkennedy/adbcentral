"""A program that holds ADB Central draws ADB Central's settings on its own
Settings page from ADB Central's description of them (settings_api), shows
their values, checks and saves them through ADB Central, and hears when one
changes; ADB Central keeps its settings file and its password vault.

Every setting in DEFAULTS is described (a new one without a description fails
here), a password never leaves the vault, a change is all or nothing, and the
host can hide ADB Central's own ways to its settings.  No device, no adb, no
real credential vault: ``keyring`` is a stand-in."""
import json
import os
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.request

import pytest

from adbcentral import __version__, tools
from adbcentral.gui import settings, settings_api


class _Vault:
    """keyring as this PC's credential vault would answer it."""

    def __init__(self):
        self.items = {}
        self.fail = False

    def get_password(self, service, user):
        return self.items.get((service, user))

    def set_password(self, service, user, value):
        if self.fail:
            raise RuntimeError("the vault is locked")
        self.items[(service, user)] = value

    def delete_password(self, service, user):
        if self.fail:
            raise RuntimeError("the vault is locked")
        if (service, user) not in self.items:
            raise KeyError("no such password")
        del self.items[(service, user)]


@pytest.fixture(autouse=True)
def vault(monkeypatch):
    """No test here reaches this PC's real credential vault."""
    fake = _Vault()
    module = types.ModuleType("keyring")
    module.get_password = fake.get_password
    module.set_password = fake.set_password
    module.delete_password = fake.delete_password
    monkeypatch.setitem(sys.modules, "keyring", module)
    return fake


@pytest.fixture(autouse=True)
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "_FILE", str(path))
    monkeypatch.setattr(settings, "_cache", None)
    monkeypatch.setattr(settings, "_unreadable", None)
    monkeypatch.setattr(settings, "_listeners", [])
    monkeypatch.setattr(settings_api, "_previewed", {})
    return path


def _saved(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _fields(schema=None):
    schema = schema or settings_api.settings_schema()
    return {f["key"]: f for s in schema["sections"] for f in s["fields"]}


# ---- the description ------------------------------------------------------------------
def test_every_setting_in_defaults_is_described():
    """A setting added to DEFAULTS without a description here fails this:
    the host's page would miss it."""
    described = {f["key"] for s in settings_api._sections() for f in s["fields"]}
    missing = set(settings.DEFAULTS) - described - set(settings_api.NOT_SETTINGS)
    assert not missing, f"describe these in settings_api._sections(): {sorted(missing)}"
    assert set(settings_api.NOT_SETTINGS) <= set(settings.DEFAULTS)
    assert not set(settings_api.NOT_SETTINGS) & described


def test_a_setting_nobody_described_still_reaches_the_host(monkeypatch):
    monkeypatch.setitem(settings.DEFAULTS, "brand_new_option", True)
    schema = settings_api.settings_schema()
    assert schema["sections"][-1]["key"] == "other"
    field = _fields(schema)["brand_new_option"]
    assert field["type"] == "bool" and field["default"] is True and field["scope"] == "user"
    assert settings_api._undescribed(
        {f["key"] for s in settings_api._sections() for f in s["fields"]}) == ["brand_new_option"]


def test_what_the_settings_dialog_offers_is_described(qapp):
    from adbcentral.gui.settings_dialog import SettingsDialog

    dialog = SettingsDialog()
    try:
        shown = set(dialog._dialog_values())
    finally:
        dialog.deleteLater()
    assert shown <= set(_fields())


def test_the_schema_has_one_shape():
    schema = settings_api.settings_schema()
    assert schema["schema_version"] == 1 and schema["tool_version"] == __version__
    json.dumps(schema)  # a host in any language reads it
    keys = []
    for section in schema["sections"]:
        assert set(section) == {"key", "title", "help", "fields"} and section["title"]
        for field in section["fields"]:
            keys.append(field["key"])
            assert {"key", "label", "help", "type", "default", "applies", "scope"} <= set(field)
            assert field["type"] in settings_api.TYPES and field["label"]
            assert field["applies"] in ("now", "next_start")
            assert field["scope"] in ("user", "host")
            assert ("choices" in field) == (field["type"] == "choice")
            assert ("list_fields" in field) == (field["type"] == "list")
            if field["type"] == "choice":
                values = [c["value"] for c in field["choices"]]
                assert all(set(c) == {"value", "label"} and c["label"] for c in field["choices"])
                assert field["default"] in values, field["key"]
            if field["type"] in ("int", "float"):
                assert field["min"] <= field["default"] <= field["max"], field["key"]
            if field["key"] in settings.DEFAULTS and field["type"] not in ("choice",):
                assert field["default"] == settings.DEFAULTS[field["key"]], field["key"]
            if field["type"] == "secret":
                assert field["default"] is None
    assert len(keys) == len(set(keys))
    host = {k for k, f in _fields(schema).items() if f["scope"] == "host"}
    assert host == {"theme", "theme_last_dark", "theme_last_light", "make_shortcut_first_run",
                    "auto_update", "auto_update_tools"}
    assert {a["key"] for a in schema["actions"]} >= {"detect_adb", "detect_scrcpy"}
    sections = {s["key"] for s in schema["sections"]}
    for action in schema["actions"]:
        assert set(action) == {"key", "label", "help", "section"}
        assert action["section"] in sections


def test_the_choices_are_the_ones_the_app_takes(qapp):
    from adbcentral.gui import apps_panel, log_export, theme
    from adbcentral.gui import main_window as mw
    from adbcentral.gui.scrollback import Scrollback

    fields = _fields()

    def values(key):
        return [c["value"] for c in fields[key]["choices"]]

    assert values("theme") == list(theme.theme_names())
    assert values("theme_last_dark") and not any(theme.is_light(t) for t in values("theme_last_dark"))
    assert values("theme_last_light") and all(theme.is_light(t) for t in values("theme_last_light"))
    assert values("screen_backend") == list(settings.SCREEN_BACKENDS)
    assert values("apps_view") == list(apps_panel.VIEWS)
    assert values("layout") == [key for key, _text, _tip in mw.MainWindow._LAYOUTS]
    assert values("save_format") == list(log_export.FORMATS)
    assert fields["save_format"]["default"] == "html"
    assert fields["history_limit_mb"]["default"] == Scrollback.HISTORY_LIMIT_MB
    assert [(c["value"], c["label"]) for c in fields["duplicate_device_action"]["choices"]] == [
        ("full", "Another session without the screen"), ("terminal", "Terminal only"),
        ("focus", "Go to the open tab")]
    assert fields["duplicate_device_action"]["default"] == "full"
    size = fields["term_font_size"]
    assert (size["min"], size["max"], size["unit"]) == (settings.FONT_SIZE_MIN,
                                                        settings.FONT_SIZE_MAX, "pt")
    assert fields["adb_path"]["type"] == "file" and fields["term_font"]["type"] == "font"
    assert fields["deploy_password"]["type"] == "secret"
    assert fields["auto_update"]["applies"] == "next_start"


def test_reading_the_schema_needs_no_qt():
    """A host may read it from ADB Central's package without a window."""
    code = ("import sys, types; sys.modules['keyring'] = types.ModuleType('keyring'); "  # no vault
            "from adbcentral.gui import settings_api; "
            "settings_api.settings_schema(); settings_api.get_settings(); "
            "print(any(m.startswith('PySide6') for m in sys.modules))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=120, env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "False"


# ---- values -------------------------------------------------------------------------
def test_the_values_are_those_adb_central_uses_and_a_password_is_never_read_back(
        settings_file, vault):
    settings_file.write_text(json.dumps({
        "term_font_size": 15, "theme": "forest-dark", "duplicate_device_action": "ask",
        "logcat_format": "nonsense", "layout": "compact", "adb_path": r"C:\old\adb.exe",
    }), encoding="utf-8")
    settings.set_deploy_password("hunter2")
    values = settings_api.get_settings()
    assert set(values) == set(_fields())
    assert values["term_font_size"] == 15
    assert values["theme"] == "dark"  # a retired theme opens as its kind's default
    assert values["duplicate_device_action"] == "full"  # 1.1.0: "ask" reads as full
    assert values["logcat_format"] == "threadtime"  # not a format: the default
    assert values["layout"] == "compact" and values["adb_path"] == r"C:\old\adb.exe"
    assert values["tree_pinned"] is False and values["history_limit_mb"] == 1024
    assert values["deploy_password"] == {"set": True}
    assert "hunter2" not in json.dumps(values)
    settings.set_deploy_password("")
    assert settings_api.get_settings()["deploy_password"] == {"set": False}


# ---- checking and saving ----------------------------------------------------------------
def test_one_wrong_value_and_nothing_is_saved(settings_file):
    result = settings_api.apply_settings({
        "term_font_size": 15, "logcat_format": "nope", "no_such_thing": 1, "scrcpy_audio": "yes",
    })
    assert result["ok"] is False and result["applied"] == [] and result["next_start"] == []
    assert set(result["errors"]) == {"logcat_format", "no_such_thing", "scrcpy_audio"}
    assert "threadtime" in result["errors"]["logcat_format"]
    assert result["errors"]["scrcpy_audio"] == "must be true or false"
    assert not settings_file.exists()
    assert settings.get("term_font_size") == settings.DEFAULTS["term_font_size"]


@pytest.mark.parametrize("key, value, reason", [
    ("term_font_size", 99, "must be from 6 to 40 pt"),
    ("term_font_size", 12.5, "must be a whole number"),
    ("term_font_size", "12", "must be a number"),
    ("term_font_size", True, "must be a number"),
    ("history_limit_mb", -1, "must be from 0 to"),
    ("android_shell_pty", 1, "must be true or false"),
    ("screen_backend", "vnc", "must be one of: scrcpy, screencap"),
    ("theme_last_dark", "light", "must be one of"),
    ("theme", "no-such-theme", "must be one of"),
    ("deploy_user", 5, "must be text"),
    ("deploy_user", "x" * 5000, "is too long"),
    ("adb_path", r"Z:\nowhere\adb.exe", "there is no adb at"),
    ("scrcpy_path", r"Z:\nowhere", "there is no scrcpy at"),
    ("term_font", "", "must name a font"),
])
def test_a_wrong_value_says_why(key, value, reason):
    result = settings_api.apply_settings({key: value})
    assert result["ok"] is False and list(result["errors"]) == [key]
    assert reason in result["errors"][key]


def test_a_path_must_name_the_tool(tmp_path):
    other = tmp_path / ("notepad.exe" if os.name == "nt" else "notepad")
    other.write_text("")
    result = settings_api.apply_settings({"adb_path": str(other)})
    assert result["errors"] == {"adb_path": f"{other} is not adb"}
    folder = tmp_path / "platform-tools"
    folder.mkdir()
    (folder / ("adb.exe" if os.name == "nt" else "adb")).write_text("")
    # the file, or the folder it is in (as Settings › Tools takes them)
    assert settings_api.apply_settings({"adb_path": str(folder)})["ok"]
    assert settings.get("adb_path") == str(folder)
    assert settings_api.apply_settings({"adb_path": ""})["ok"]  # blank: ADB Central finds it


def test_a_font_must_be_on_this_pc(monkeypatch):
    monkeypatch.setattr(settings_api, "_installed_fonts", lambda: {"consolas": "Consolas"})
    assert settings_api.apply_settings({"term_font": "Comic Mono"})["errors"] == {
        "term_font": "there is no font called 'Comic Mono' on this PC"}
    assert settings_api.apply_settings({"term_font": "consolas"})["ok"]
    assert settings.get("term_font") == "Consolas"  # as the PC names it


def test_saved_values_say_which_wait_for_the_next_start(settings_file):
    result = settings_api.apply_settings({"term_font_size": 15, "auto_update": False,
                                          "apps_view": "columns", "layout": "compact"})
    assert result == {"ok": True, "applied": ["term_font_size", "auto_update", "apps_view",
                                              "layout"],
                      "errors": {}, "next_start": ["auto_update"]}
    saved = _saved(settings_file)
    assert (saved["term_font_size"], saved["auto_update"], saved["apps_view"],
            saved["layout"]) == (15, False, "columns", "compact")
    # the same values again: nothing waits for a start
    assert settings_api.apply_settings({"auto_update": False})["next_start"] == []


def test_null_is_the_default(settings_file):
    settings_api.apply_settings({"term_font_size": 20, "layout": "compact"})
    assert settings_api.apply_settings({"term_font_size": None, "layout": None})["ok"]
    assert settings.get("term_font_size") == settings.DEFAULTS["term_font_size"]
    assert _saved(settings_file)["layout"] == "standard"


def test_an_older_value_is_taken_as_what_it_stands_for(settings_file):
    assert settings_api.apply_settings({"duplicate_device_action": "ask"})["ok"]
    assert _saved(settings_file)["duplicate_device_action"] == "full"


def test_a_theme_is_remembered_for_its_kind_as_the_themes_menu_does(settings_file):
    assert settings_api.apply_settings({"theme": "ocean-light"})["ok"]
    saved = _saved(settings_file)
    assert (saved["theme"], saved["theme_last_light"], saved["theme_last_dark"]) == (
        "ocean-light", "ocean-light", "dark")


# ---- the password -------------------------------------------------------------------
def test_the_password_goes_to_the_vault_never_to_the_file(settings_file, vault):
    result = settings_api.apply_settings({"deploy_user": r"EU\me", "deploy_password": "s3cret"})
    assert result["ok"] and result["applied"] == ["deploy_user", "deploy_password"]
    assert vault.items == {settings._KR_DEPLOY: "s3cret"}
    assert "s3cret" not in settings_file.read_text(encoding="utf-8")
    assert _saved(settings_file)["deploy_user"] == r"EU\me"
    assert settings_api.apply_settings({"deploy_password": ""})["ok"]  # empty: forget it
    assert vault.items == {}


def test_a_vault_that_does_not_take_it_saves_nothing(settings_file, vault):
    vault.fail = True
    result = settings_api.apply_settings({"deploy_user": "admin", "deploy_password": "pw"})
    assert result["ok"] is False
    assert result["errors"] == {"deploy_password": "this PC's credential vault did not take it"}
    assert not settings_file.exists()


def test_a_file_that_cannot_be_written_puts_the_old_password_back(monkeypatch, vault):
    settings.set_deploy_password("old")

    def refuse(_changes):
        raise OSError("the disk is full")

    monkeypatch.setattr(settings, "update", refuse)
    result = settings_api.apply_settings({"deploy_user": "admin", "deploy_password": "new"})
    assert result["ok"] is False
    assert result["errors"] == {"deploy_user": "could not be saved: the disk is full"}
    assert vault.items == {settings._KR_DEPLOY: "old"}


# ---- shown at once, and previews ------------------------------------------------------
def test_a_change_is_shown_and_a_preview_saves_nothing(settings_file):
    shown = []

    def live(changes, previous):
        shown.append(dict(changes))
        return list(changes)

    result = settings_api.apply_settings({"theme": "ocean-dark", "term_font_size": 18,
                                          "logcat_format": "brief"}, persist=False, live=live)
    # only what the window can show at once is previewed; nothing is written
    assert result == {"ok": True, "applied": ["theme", "term_font_size"], "errors": {},
                      "next_start": []}
    assert shown == [{"theme": "ocean-dark", "term_font_size": 18}]
    assert not settings_file.exists()
    # a wrong value is refused in a preview too
    assert settings_api.apply_settings({"term_font_size": 2}, persist=False, live=live)["ok"] is False
    # saving the theme the file already has shows it again: the window shows the preview
    assert settings_api.apply_settings({"theme": "dark", "term_font_size": 18}, live=live)["ok"]
    assert shown[-1] == {"theme": "dark", "term_font_size": 18}
    # unchanged and not previewed: nothing to show
    assert settings_api.apply_settings({"theme": "dark"}, live=live)["ok"]
    assert len(shown) == 2


# ---- the change listener (settings.py) -------------------------------------------------
def test_listeners_hear_the_keys_a_save_changed(settings_file):
    heard = []
    settings.add_listener(heard.append)
    settings.set("term_font_size", 13)
    settings.set("term_font_size", 13)  # the same value: nothing changed
    settings.update({"layout": "compact", "logcat_format": "brief"})
    settings.set_deploy_password("pw")
    settings.remove_listener(heard.append)
    settings.set("term_font_size", 14)
    assert [sorted(keys) for keys in heard] == [["term_font_size"], ["layout", "logcat_format"],
                                                ["deploy_password"]]


def test_a_listener_that_fails_never_fails_a_save(settings_file):
    def broken(_keys):
        raise RuntimeError("bug")

    settings.add_listener(broken)
    settings.set("term_font_size", 13)
    assert _saved(settings_file)["term_font_size"] == 13


# ---- actions --------------------------------------------------------------------------
def test_detect_fills_in_the_path_and_saves_nothing(tmp_path, monkeypatch, settings_file):
    folder = tmp_path / "tools"
    adb = folder / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
    adb.parent.mkdir(parents=True)
    adb.write_text("")
    monkeypatch.setattr(tools, "managed_tools_dir", lambda: str(folder))
    monkeypatch.setattr(tools, "tool_version", lambda name, path, timeout=15.0: "36.0.0")
    done = settings_api.run_settings_action("detect_adb")
    assert done["ok"] is True and done["values"] == {"adb_path": str(adb)}
    assert "36.0.0" in done["message"] and str(adb) in done["message"]
    assert not settings_file.exists()


def test_detect_says_when_there_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "managed_tools_dir", lambda: str(tmp_path / "empty"))
    monkeypatch.setattr(tools, "_bundled_candidates", lambda name: [])
    monkeypatch.setattr(tools, "_on_path", lambda name: None)
    monkeypatch.setattr(tools, "_sdk_candidates", lambda name: [])
    done = settings_api.run_settings_action("detect_scrcpy")
    assert done["ok"] is False and done["values"] == {}
    assert "No scrcpy was found" in done["message"]
    with pytest.raises(ValueError, match="no action called"):
        settings_api.run_settings_action("format_c")


# ---- the control API --------------------------------------------------------------------
@pytest.fixture
def api(qapp):
    from PySide6.QtWidgets import QTabWidget, QWidget

    from adbcentral.gui import control_api, embedding

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.tabs = QTabWidget()
            self._live_devices = []
            self.shown = []

        def ui_parts(self):
            return {part: True for part in embedding.HIDE_PARTS}

        def apply_settings_live(self, changes, previous):
            self.shown.append((dict(changes), threading.current_thread() is threading.main_thread()))
            return list(changes)

    window = Window()
    made = control_api.ControlApi(window, token="secret")
    made.start()
    yield made
    made.stop()
    window.deleteLater()
    qapp.processEvents()


def _off_thread(qapp, work):
    """*work* on another thread while the window's thread runs."""
    box = {}

    def go():
        try:
            box["value"] = work()
        except BaseException as exc:
            box["error"] = exc

    worker = threading.Thread(target=go)
    worker.start()
    deadline = time.monotonic() + 30
    while worker.is_alive() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.003)
    worker.join(1)
    if "error" in box:
        raise box["error"]
    return box["value"]


def _ask(qapp, api, method, path, body=None):
    def go():
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(f"http://127.0.0.1:{api.port}{path}", data=data,
                                     method=method)
        req.add_header("Authorization", "Bearer secret")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    return _off_thread(qapp, go)


def _events(qapp, api, after=0):
    status, body = _ask(qapp, api, "GET", f"/v1/events?after={after}")
    assert status == 200
    return body["result"]["events"]


def test_the_api_serves_the_schema_and_the_values(qapp, api, vault):
    status, body = _ask(qapp, api, "GET", "/v1/settings/schema")
    assert status == 200 and body["result"] == settings_api.settings_schema()
    settings.set_deploy_password("pw")
    status, body = _ask(qapp, api, "GET", "/v1/settings")
    assert status == 200 and body["result"]["deploy_password"] == {"set": True}
    assert body["result"]["term_font_size"] == settings.DEFAULTS["term_font_size"]
    status, body = _ask(qapp, api, "GET", "/v1/info")
    assert body["result"]["settings_schema"] == 1 and "settings" in body["result"]["ui_parts"]
    assert _ask(qapp, api, "POST", "/v1/settings", {})[0] == 405


def test_a_put_saves_shows_it_on_the_window_thread_and_says_so(qapp, api, settings_file):
    after = api.events.last
    status, body = _ask(qapp, api, "PUT", "/v1/settings",
                        {"changes": {"term_font_size": 16, "auto_update": False}})
    assert status == 200
    assert body["result"] == {"ok": True, "applied": ["term_font_size", "auto_update"],
                              "errors": {}, "next_start": ["auto_update"]}
    assert _saved(settings_file)["term_font_size"] == 16
    assert api.window.shown == [({"term_font_size": 16, "auto_update": False}, True)]
    changed = [e for e in _events(qapp, api, after) if e["type"] == "settings_changed"]
    assert [e["keys"] for e in changed] == [["auto_update", "term_font_size"]]


def test_a_wrong_value_is_a_400_with_every_reason(qapp, api, settings_file):
    status, body = _ask(qapp, api, "PUT", "/v1/settings",
                        {"changes": {"term_font_size": 99, "layout": "compact"}})
    assert status == 400 and body["ok"] is False
    assert body["error"] == "term_font_size: must be from 6 to 40 pt"
    assert body["result"]["errors"] == {"term_font_size": "must be from 6 to 40 pt"}
    assert not settings_file.exists() and api.window.shown == []


@pytest.mark.parametrize("body, reason", [
    ({}, '"changes" must be an object'),
    ({"changes": [1]}, '"changes" must be an object'),
    ({"changes": {}, "persist": "yes"}, '"persist" must be true or false'),
    ({"changes": {}, "save": True}, "no field called 'save'"),
])
def test_a_put_that_is_not_one(qapp, api, body, reason):
    status, answer = _ask(qapp, api, "PUT", "/v1/settings", body)
    assert status == 400 and reason in answer["error"]


def test_a_preview_through_the_api_saves_nothing(qapp, api, settings_file):
    status, body = _ask(qapp, api, "PUT", "/v1/settings",
                        {"changes": {"theme": "ocean-dark", "adb_path_pinned": True},
                         "persist": False})
    assert status == 200 and body["result"]["applied"] == ["theme"]
    assert api.window.shown == [({"theme": "ocean-dark"}, True)]
    assert not settings_file.exists()


def test_a_change_made_inside_adb_central_is_said_too(qapp, api):
    after = api.events.last
    settings.update({"logcat_format": "brief"})  # its own Settings dialog saves like this
    settings.add_recent("recent_network_hosts", "10.0.0.5:5555")  # no setting: not said
    settings.set_later("term_font_size", 19, delay=60.0)  # a zoom with Ctrl+wheel
    settings.flush_pending()  # (written now, not in a minute)
    changed = [e["keys"] for e in _events(qapp, api, after) if e["type"] == "settings_changed"]
    assert changed == [["logcat_format"], ["term_font_size"]]
    api.stop()  # (stopped again by the fixture: harmless)
    settings.set("logcat_format", "long")
    assert [e for e in api.events.after(after)[0] if e["type"] == "settings_changed"][2:] == []


def test_an_action_through_the_api(qapp, api, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "managed_tools_dir", lambda: str(tmp_path / "none"))
    monkeypatch.setattr(tools, "_bundled_candidates", lambda name: [])
    monkeypatch.setattr(tools, "_on_path", lambda name: None)
    monkeypatch.setattr(tools, "_sdk_candidates", lambda name: [])
    status, body = _ask(qapp, api, "POST", "/v1/settings/action", {"key": "detect_adb"})
    assert status == 200 and body["result"]["ok"] is False and body["result"]["values"] == {}
    status, body = _ask(qapp, api, "POST", "/v1/settings/action", {"key": "nope"})
    assert status == 400 and "no action called 'nope'" in body["error"]


def test_the_python_client(qapp, api, settings_file):
    from adbcentral import embed

    client = embed.Client(api.port, "secret")
    schema = _off_thread(qapp, client.settings_schema)
    assert schema["schema_version"] == 1
    assert _off_thread(qapp, client.settings)["layout"] == "standard"
    refused = _off_thread(qapp, lambda: client.apply_settings({"layout": "tiles"}))
    assert refused["ok"] is False and "layout" in refused["errors"]  # an answer, not an error
    done = _off_thread(qapp, lambda: client.apply_settings({"layout": "compact"}))
    assert done["ok"] is True and _saved(settings_file)["layout"] == "compact"
    action = _off_thread(qapp, lambda: client.run_settings_action("detect_scrcpy"))
    assert set(action) == {"ok", "message", "values"}
    with pytest.raises(embed.ADBCentralError) as raised:
        _off_thread(qapp, lambda: client.run_settings_action("nope"))
    assert raised.value.status == 400


# ---- the window: hiding ADB Central's own settings, showing a change ------------------------
def test_hide_settings_is_a_part_on_every_way_in():
    from adbcentral.gui import embedding

    assert "settings" in embedding.HIDE_PARTS
    assert embedding.parse(["--hide", "settings,menubar"]).hide == ("settings", "menubar")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    import adbcentral.gui.main_window as mw
    from PySide6.QtCore import QThread, Signal

    class Quiet(QThread):
        result = Signal(list)
        failed = Signal(str)
        ready = Signal(bool, str)
        note = Signal(str)

        def __init__(self, *a, **k):
            super().__init__()

        def stop(self):
            pass

        def run(self):
            pass

    for name in ("_DeviceTracker", "_DevicesPoll", "_AdbInitThread"):
        monkeypatch.setattr(mw, name, Quiet)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools", "_download_adb_first", "_begin_adb_startup"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    monkeypatch.setattr(mw, "user_path", lambda name: str(tmp_path / name))
    logged = []
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: logged.append(text))
    win = mw.MainWindow()
    win._logged = logged
    yield win
    win.close()
    win.deleteLater()


def test_hiding_settings_hides_adb_centrals_own_ways_to_them(window):
    assert window.ui_parts()["settings"] is True
    parts = window.set_ui_parts(settings=False)
    assert parts["settings"] is False
    assert not window._settings_action.isVisible()
    assert not window._theme_menu.menuAction().isVisible()
    assert not window._theme_toggle_action.isVisible()
    assert parts["menubar"] is True  # the rest of the menu bar stays
    # the dialog itself is still there for a host that asks for it
    from adbcentral.gui import control_api

    assert callable(getattr(window, control_api.DIALOGS["settings"]))
    assert window.set_ui_parts(settings=True)["settings"] is True
    assert window._theme_menu.menuAction().isVisible()


def test_the_window_shows_a_change_without_saving_it(window, settings_file):
    from adbcentral.gui import theme
    from adbcentral.gui.console import AnsiConsole

    console = AnsiConsole()
    try:
        shown = window.apply_settings_live(
            {"term_font_size": 21, "layout": "compact", "tree_pinned": True,
             "mute_popups_with_log": False, "theme": "ocean-dark"}, {})
        assert set(shown) == {"term_font_size", "layout", "tree_pinned",
                              "mute_popups_with_log", "theme"}
        assert console._font_size == 21
        assert window.layout_mode() == "compact"
        assert window._tree_pin.isChecked()
        assert window.log_panel.chk_silent.isChecked() is False
        assert theme._ACTIVE_NAME == "ocean-dark"
        assert not settings_file.exists()  # shown only: the API saved (or not) already
    finally:
        window.apply_settings_live({"theme": "dark", "layout": "standard"}, {})
        console.deleteLater()


def test_a_new_adb_path_is_named_in_the_log_without_a_question(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a) or QMessageBox.No)
    window.apply_settings_live({"adb_path": ""}, {"adb_path": r"C:\old\adb.exe"})
    assert asked == []
    assert any("adb server keeps the adb" in line for line in window._logged)


def test_the_qt_widget_passes_settings_changed_on(qapp):
    from adbcentral.embed_qt import ADBCentralWidget

    view = ADBCentralWidget(autostart=False)
    heard, events = [], []
    view.settings_changed.connect(heard.append)
    view.event_received.connect(events.append)
    view._on_result(("event", {"type": "settings_changed", "keys": ["theme"], "id": 3}))
    view._on_result(("event", {"type": "log", "text": "hello", "id": 4}))
    assert heard == [["theme"]] and [e["type"] for e in events] == ["settings_changed", "log"]
    view.deleteLater()
