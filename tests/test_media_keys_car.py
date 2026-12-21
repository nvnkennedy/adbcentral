"""Media keys on a car head unit: the key goes as the steering wheel sends it
(``cmd car_service inject-key``), else as a key event, else to the media
session; and only the app the key went to counts as having taken it (a radio
that changed by itself is no proof).  No device: a scripted one."""
import pytest

from adbcentral import ADBError, mediakeys as mk

APP = "com.maker.youtube"
RADIO = "com.maker.radio"


class _Car:
    """A head unit: sessions {package: [state, what is on]}; *refuses*: the
    first words of the ways that are refused; *reaches*: the ways the key
    reaches the app by."""

    def __init__(self, sessions, refuses=(), reaches=("car_service",), radio_changes=False):
        self.sessions = {name: list(value) for name, value in sessions.items()}
        self.refuses, self.reaches, self.radio_changes = refuses, reaches, radio_changes
        self.sent, self.now = [], [0.0]

    def ask(self):
        out = ["  Sessions Stack - have 2 sessions:"]
        for package, (state, on) in self.sessions.items():
            number = {"PLAYING": 3, "PAUSED": 2}[state]
            out += [f"      package={package}", "      active=true",
                    f"      state=PlaybackState {{state={state}({number}), position=5000, "
                    "active item id=1}", f"      metadata: size=4, description={on}, null"]
        out += ["@@A", "@@W", f"  mCurrentFocus=Window{{1 u10 {APP}/{APP}.Main}}", "@@I",
                "  mInputShown=false"]
        return "\n".join(out)

    def run(self, words):
        way = words[1] if words[0] == "cmd" else words[0]
        if way in self.refuses:
            return False
        self.sent.append(list(words))
        if self.radio_changes and RADIO in self.sessions:  # (by itself, not by the key)
            radio = self.sessions[RADIO]
            radio[0] = {"PLAYING": "PAUSED", "PAUSED": "PLAYING"}[radio[0]]
            radio[1] = "the next song"
        if way in self.reaches:
            app = self.sessions[APP]
            code = words[-1]
            if code in ("85", "126", "127", "play-pause", "play", "pause"):
                app[0] = {"PLAYING": "PAUSED", "PAUSED": "PLAYING"}[app[0]]
            else:
                app[1] = "another video"
        return True

    def press(self, action, car=True):
        now = self.now
        return mk.press(self.ask, self.run, action, wait=lambda s: now.__setitem__(0, now[0] + s),
                        clock=lambda: now[0], car=car)


@pytest.mark.parametrize("action, code", [("play-pause", "85"), ("next", "87"),
                                          ("previous", "88"), ("pause", "127")])
def test_on_a_car_the_key_goes_as_the_steering_wheel_sends_it(action, code):
    car = _Car({APP: ["PLAYING", "a video"]})
    assert car.press(action) == f"{APP}"
    assert car.sent == [["cmd", "car_service", "inject-key", code]]


def test_a_refused_car_service_falls_back_to_a_key_event_then_the_session():
    car = _Car({APP: ["PLAYING", "a video"]}, refuses=("car_service",), reaches=("input",))
    assert car.press("next") == APP
    assert car.sent == [["input", "keyevent", "87"]]
    car = _Car({APP: ["PLAYING", "a video"]}, refuses=("car_service", "input"),
               reaches=("media_session",))
    assert car.press("next") == APP
    assert car.sent == [["cmd", "media_session", "dispatch", "next"]]


def test_a_key_every_way_refuses_is_an_error():
    car = _Car({APP: ["PLAYING", "a video"]}, refuses=("car_service", "input", "media_session"))
    with pytest.raises(ADBError, match="refused"):
        car.press("play-pause")


def test_not_a_car_dispatches_to_the_session_as_before():
    car = _Car({APP: ["PLAYING", "a video"]}, reaches=("media_session",))
    assert car.press("next", car=False) == APP
    assert car.sent == [["cmd", "media_session", "dispatch", "next"]]


def test_a_key_that_reached_nothing_is_not_taken_for_the_radios_change():
    """The bench's case: "even though play pause shows success, it was not"."""
    car = _Car({APP: ["PLAYING", "a video"], RADIO: ["PAUSED", "a song"]}, reaches=(),
               radio_changes=True)
    said = car.press("play-pause")
    assert said == f"sent to {APP}, not confirmed (no change seen in 1.6 s)"
    car = _Car({APP: ["PLAYING", "a video"], RADIO: ["PAUSED", "a song"]}, reaches=(),
               radio_changes=True)
    assert car.press("next") == f"sent to {APP}, not confirmed (no change seen in 1.6 s)"


def test_play_is_not_taken_for_another_app_that_starts_by_itself():
    car = _Car({APP: ["PAUSED", "a video"], RADIO: ["PAUSED", "a song"]}, reaches=(),
               radio_changes=True)
    assert car.press("play") == f"sent to {APP}, not confirmed (no change seen in 1.6 s)"


def test_the_engine_asks_once_whether_it_is_a_car(fake_adb):
    from test_engine_cli_features import handler

    fake_adb.add("has-feature", stdout="true\n")
    device = handler()
    device.media("play-pause")
    device.media("next")
    asked = [call for call in fake_adb.calls if "has-feature" in " ".join(call)]
    assert len(asked) == 1
