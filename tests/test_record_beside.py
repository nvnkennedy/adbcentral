"""Record leaves the running screen alone: a second scrcpy without a window
records beside it.  A device that does not do that is recorded by the screen's
own scrcpy, which starts again for it, as before.

The recorder is a real process (the fake scrcpy of fakescrcpy); no adb, no device."""
import os
import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from adbcentral.gui import mirror_panel as mp  # noqa: E402
from adbcentral.scrcpy import launch_scrcpy  # noqa: E402
from fakescrcpy import FakeScrcpy  # noqa: E402
from test_record_bar import _Session, _pump, _shown, rec  # noqa: E402,F401  (a fixture)

CONNECTED = "[server] INFO: Device: [Acme] Head Unit (Android 14)"


@pytest.fixture
def fake(tmp_path, monkeypatch):
    made = FakeScrcpy(tmp_path / "fake", monkeypatch)
    made.adb = str(tmp_path / "adb.exe")
    (tmp_path / "adb.exe").write_text("")
    return made


@pytest.fixture
def live(rec, fake, monkeypatch):  # noqa: F811
    """A panel with a picture on it, and a handler that starts the fake scrcpy."""
    def mirror(opts, log_path=None, safe=True):
        return launch_scrcpy("SER1", opts, scrcpy_path=fake.path, adb_path=fake.adb, log_path=log_path)

    handler = types.SimpleNamespace(serial="SER1", config=None, mirror=mirror)
    panel = _shown(mp.MirrorPanel(handler, {"name": "phone"}))
    panel.start()
    QApplication.processEvents()
    session = _Session()
    rec.launches[-1].done.emit(session)
    panel._mon.stop()
    panel._became_ready = True
    logged = []
    panel.log.connect(logged.append)
    yield types.SimpleNamespace(panel=panel, screen=session, log=logged)
    panel._scrcpy = None
    panel.close_panel()
    _pump(QApplication.instance(), lambda: not panel.recording_threads(), 20)
    panel.deleteLater()


def _recorder_args(fake):
    return fake.calls()[-1]["args"]


def test_the_screen_goes_on_while_it_is_recorded_and_after(rec, live, fake, qapp):  # noqa: F811
    fake.play({"lines": [CONNECTED], "wav": True})
    panel = live.panel
    panel._begin_record()
    assert panel._rec_mode == "beside" and panel._recording
    assert _pump(qapp, lambda: panel._rec_began is not None)
    assert len(rec.launches) == 1 and panel._scrcpy is live.screen and live.screen.running
    args = _recorder_args(fake)
    assert {"--no-window", "--no-control"} <= set(args)
    assert args[args.index("--record") + 1] == rec.path
    # nothing that would change the device or fail for its sound
    assert not {"--turn-screen-off", "--stay-awake", "--require-audio"} & set(args)
    assert rec.events[0][0] == "recording_started" and panel._rec_bar.isVisibleTo(panel)
    panel._stop_record()
    assert _pump(qapp, lambda: not panel._record_finalizing)
    with open(rec.path, "rb") as fh:  # ended by request (Ctrl+Break): its header has the sizes
        assert int.from_bytes(fh.read(44)[40:44], "little") == os.path.getsize(rec.path) - 44 > 0
    assert rec.events[-1][0] == "recording_stopped"
    assert len(rec.launches) == 1 and panel._scrcpy is live.screen and live.screen.running
    assert panel._rec_mode is None and panel.btn_record.isEnabled()


@pytest.mark.parametrize("delay", [0.05, 1.8])
def test_a_device_that_refuses_is_recorded_by_the_screen_itself(rec, live, fake, qapp, delay):  # noqa: F811
    # (scrcpy says that it records before the device has sent a picture)
    fake.play({"lines": [CONNECTED, "INFO: Recording started to mp4 file: drive.mp4",
                         "[server] ERROR: Could not create encoder"], "exit": 1, "line_delay": delay})
    panel = live.panel
    panel._begin_record()
    assert _pump(qapp, lambda: panel._rec_mode == "integrated")
    assert panel._recording and panel._beside_refused
    assert any("starts again and records itself: Could not create" in line.replace("[server] ERROR: ", "")
               for line in live.log)
    assert not panel._rec_bar.isVisibleTo(panel)  # (nothing is recorded yet)
    # and the next one does not ask the device again
    assert not panel._can_record_beside()


def test_a_recording_without_sound_goes_on_and_says_so(rec, live, fake, qapp):  # noqa: F811
    fake.play({"lines": [CONNECTED, "[server] ERROR: Failed to start audio capture"], "wav": True})
    panel = live.panel
    panel._begin_record()
    assert _pump(qapp, lambda: panel._rec_began is not None)
    assert _pump(qapp, lambda: any("the recording has no sound" in line for line in live.log), 5)
    panel._stop_record()
    assert _pump(qapp, lambda: not panel._record_finalizing)


def test_stopped_before_the_first_picture_leaves_the_screen_alone(rec, live, fake, qapp):  # noqa: F811
    fake.play({"lines": [CONNECTED]})
    panel = live.panel
    panel._begin_record()
    _pump(qapp, lambda: bool(fake.calls()), 10)
    panel._stop_record()
    assert _pump(qapp, lambda: not panel._record_finalizing)
    assert len(rec.launches) == 1 and panel._scrcpy is live.screen and live.screen.running


def test_a_screen_that_ends_meanwhile_is_recorded_its_own_way_next_time(rec, live, fake, qapp):  # noqa: F811
    fake.play({"lines": [CONNECTED], "wav": True})
    panel = live.panel
    panel._begin_record()
    assert _pump(qapp, lambda: panel._rec_began is not None)
    live.screen.running = False
    panel._check_alive()
    assert panel._beside_refused and panel._recording  # (the recording itself goes on)
    panel._stop_record()
    assert _pump(qapp, lambda: not panel._record_finalizing)


def test_the_camera_and_a_screen_without_a_picture_yet_record_themselves(live):
    panel = live.panel
    assert panel._can_record_beside()
    panel._became_ready = False
    assert not panel._can_record_beside()
    panel._became_ready = True
    panel._launch_spec = {"camera": "front"}
    assert not panel._can_record_beside()
