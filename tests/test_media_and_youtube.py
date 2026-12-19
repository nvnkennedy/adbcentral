"""A media key reaches what plays, a web page too, and is an error when nothing
took it; YouTube opens in its app, else its web app, else the browser."""
import pytest

from adbcentral import ADBError, mediakeys as mk
from test_engine_cli_features import handler

BROWSER = "org.chromium.webview_shell"


class _Device:
    """*session*: [package, state, what is on]; *page*: the state of a page's
    player in the app in front; *hears*: the ways the page listens to."""

    def __init__(self, session=None, page=None, front=BROWSER, hears=(), typing=False, owner=None,
                 late=0.0, position=None):
        self.session, self.page, self.front, self.hears = session, page, front, hears
        self.typing, self.sent, self.piid = typing, [], 55
        # *owner*: the app whose process plays the page's sound (None: the device does not say)
        self.owner, self.late, self.position = owner, late, position
        self.now, self.changes = [0.0], []

    def ask(self):
        for at, change in list(self.changes):  # (a player that reacts late)
            if self.now[0] >= at:
                change()
                self.changes.remove((at, change))
        out = ["MEDIA SESSION SERVICE (dumpsys media_session)", "  Sessions Stack - have 1 sessions:"]
        if self.session:
            package, state, on = self.session[:3]
            number = {"PLAYING": 3, "PAUSED": 2}[state]
            position = self.position if self.position is not None else 1
            out += [f"    Session {package}/x (userId=10)", f"      package={package}", "      active=true",
                    f"      state=PlaybackState {{state={state}({number}), position={position}, "
                    "active item id=1}",
                    f"      metadata: size=4, description={on}, null"]
        out.append("@@A")
        if self.page:
            out.append(f"  AudioPlaybackConfiguration piid:{self.piid} deviceIds:[3] "
                       f"type:android.media.AudioTrack u/pid:1010130/4242 state:{self.page} attr:x")
        if self.owner is not None:
            out += ["@@P", f"4242 {self.owner}"]
        out += ["@@W", f"  mCurrentFocus=Window{{1f2 u10 {self.front}/{self.front}.Main}}", "@@I",
                f"  mInputShown={'true' if self.typing else 'false'}"]
        return "\n".join(out)

    def run(self, words):
        self.sent.append(words[:3] if words[0] == "cmd" else words)
        toggles = {"started": "paused", "paused": "started"}
        if words[:2] == ["cmd", "media_session"]:
            if self.session:
                if words[3] == "previous" and self.position is not None:
                    change = lambda: setattr(self, "position", 0)  # noqa: E731 (the same track again)
                elif words[3] in ("next", "previous"):
                    change = lambda: self.session.__setitem__(2, "another")  # noqa: E731
                else:
                    change = lambda: self.session.__setitem__(  # noqa: E731
                        1, {"PLAYING": "PAUSED", "PAUSED": "PLAYING"}[self.session[1]])
                self.changes.append((self.now[0] + self.late, change))
        elif self.page and " ".join(words[1:]) in self.hears:
            if words[1] == "keycombination" or words[2] in ("87", "88"):
                self.piid += 1
            else:
                self.page = toggles[self.page]
        return True

    def press(self, action, youtube=()):
        now = self.now
        return mk.press(self.ask, self.run, action, wait=lambda s: now.__setitem__(0, now[0] + s),
                        clock=lambda: now[0], youtube=youtube)


@pytest.mark.parametrize("action", ["play-pause", "pause", "next", "previous"])
def test_an_app_with_media_controls_gets_the_key(action):
    device = _Device(session=["com.spotify.music", "PLAYING", "a song"])
    assert device.press(action) == "com.spotify.music"
    assert device.sent == [["cmd", "media_session", "dispatch"]]


@pytest.mark.parametrize("action, key", [("play-pause", "keyevent 39"), ("pause", "keyevent 39"),
                                         ("next", "keycombination 59 42"), ("previous", "keycombination 59 44")])
def test_youtube_in_a_web_page_gets_its_own_key_and_only_that(action, key):
    """(bench, 16.12.: Android said OK to a media session that was not there)
    The browser ADB Central opened YouTube in counts as YouTube."""
    device = _Device(page="started", hears=(key,))
    assert device.press(action, youtube={BROWSER}) == BROWSER
    assert device.sent == [["input", *key.split()]]


def test_another_page_gets_the_media_key_and_no_letter():
    device = _Device(page="started", hears=("keyevent 85",))
    assert device.press("play-pause") == BROWSER and device.sent == [["input", "keyevent", "85"]]


def test_a_paused_radio_is_not_started_instead_of_the_page():
    device = _Device(session=["com.radio", "PAUSED", "FM"], page="started", hears=("keyevent 39",))
    assert device.press("play-pause", youtube={BROWSER}) == BROWSER and device.session[1] == "PAUSED"


def test_no_letter_goes_where_something_is_typed():
    device = _Device(page="started", hears=("keyevent 39",), typing=True)
    said = device.press("play-pause", youtube={BROWSER})
    assert said.startswith(f"sent to {BROWSER}, not confirmed")
    assert device.sent == [["input", "keyevent", "85"]]


def test_only_nothing_to_take_it_is_an_error():
    with pytest.raises(ADBError, match="no app plays or has media controls now"):
        _Device(front="com.home").press("next")
    with pytest.raises(ADBError, match="nothing is playing"):
        _Device().press("pause")
    assert _Device(session=["a.b", "PLAYING", "x"]).press("play") == "it plays already"


# ---- one key per press (the user, 18.12.: never a second key; not confirmed is a warning)
def test_the_logs_case_goes_to_youtube_and_not_to_the_home_screen():
    """Bench 17.12. 09:18:06: the home screen in front, YouTube paused: the home
    got the media key and YouTube's own key, then YouTube's session; red."""
    device = _Device(session=["com.maker.youtube", "PAUSED", "a video"], page="paused",
                     front="com.maker.home", owner="com.maker.youtube", hears=("keyevent 85", "keyevent 39"))
    assert device.press("previous") == "com.maker.youtube"
    assert device.sent == [["cmd", "media_session", "dispatch"]]


def test_a_late_player_gets_one_key_and_a_warning():
    device = _Device(session=["com.maker.youtube", "PLAYING", "a video"], late=5.0)
    said = device.press("play-pause")
    assert said == "sent to com.maker.youtube, not confirmed (no change seen in 1.6 s)"
    assert device.sent == [["cmd", "media_session", "dispatch"]]  # (one key: never a second)


def test_previous_that_starts_the_same_video_again_is_taken():
    device = _Device(session=["com.maker.youtube", "PLAYING", "a video"], position=93000)
    assert device.press("previous") == "com.maker.youtube"
    assert len(device.sent) == 1


def test_the_question_is_lighter():
    """The session list is cut down on the device: only the lines read here."""
    assert "dumpsys media_session | grep" in mk.ASK


def test_the_panel_says_a_warning_for_not_confirmed():
    pytest.importorskip("PySide6")
    from adbcentral.gui.controls_panel import ControlsPanel

    said = ControlsPanel._result_msg("Previous track", "sent to com.x, not confirmed (no change seen in 1.6 s)")
    assert said == "[WARNING] Previous track: sent to com.x, not confirmed (no change seen in 1.6 s)"
    assert ControlsPanel._result_msg("Next track", "→ com.x") == "[OK] Next track → com.x"


def test_a_device_that_tells_nothing_is_asked_as_before(fake_adb):
    assert handler().media("play-pause") is True
    assert any("media_session dispatch" in " ".join(call) for call in
               [fake_adb.argv_after_adb(i) for i in range(len(fake_adb.calls))])


# ---- YouTube -----------------------------------------------------------------------------
def _opens(fake_adb, takes=(), starts=()):
    """The commands that open YouTube on a device with a test browser for every link."""
    anyone = f"  {BROWSER}/.Main"
    fake_adb.add("@@B", stdout="\n".join(
        [anyone, *(f"  {c}" for c in takes), "@@B", anyone, "@@L", anyone, *(f"  {c}" for c in starts), "@@E"]))
    fake_adb.add("am start", stdout="Starting: Intent { }")
    assert handler().open_url("youtube") is True
    sent = [" ".join(fake_adb.argv_after_adb(i)) for i in range(len(fake_adb.calls))]
    return [line for line in sent if "am start" in line]


def test_the_youtube_app_comes_first(fake_adb):
    (sent,) = _opens(fake_adb, ["com.google.android.youtube/.UrlActivity", "org.chromium.webapk.a1/x.Main"])
    assert sent.endswith("-p com.google.android.youtube")


def test_then_its_web_app(fake_adb):
    (sent,) = _opens(fake_adb, ["org.chromium.webapk.a1/x.Main"])
    assert sent.endswith("-p org.chromium.webapk.a1")


def test_a_web_app_that_is_only_an_icon_is_started(fake_adb):
    (sent,) = _opens(fake_adb, starts=["com.maker.webapps/com.maker.webapps.YouTubeActivity"])
    assert sent.endswith("-n com.maker.webapps/com.maker.webapps.YouTubeActivity")


def test_the_browser_only_when_there_is_neither(fake_adb):
    (sent,) = _opens(fake_adb)
    assert sent.endswith("https://www.youtube.com") and "-p" not in sent.split()


def test_the_browser_that_got_youtube_counts_as_youtube(fake_adb):
    """Its media keys then are YouTube's own (the page in it has no session)."""
    from test_engine_cli_features import handler as make

    anyone = f"  {BROWSER}/.Main"
    fake_adb.add("@@B", stdout="\n".join([anyone, "@@B", anyone, "@@L", anyone, "@@E"]))
    fake_adb.add("am start", stdout="Starting: Intent { }")
    device = make()
    assert device.open_url("youtube") is True
    assert BROWSER in device._youtube_pages
