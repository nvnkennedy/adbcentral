"""The program's side of the control API (adbcentral.embed): closing ADB Central
waits for its process, not for its closed port.  No Qt needed."""
import subprocess
import sys
import time

from adbcentral import embed


def _requests(client, monkeypatch):
    """Record each request; the API answers only the quit."""
    asked = []

    def request(method, path, body=None, timeout=None):
        asked.append(path)
        if path == "/quit":
            return {"quitting": True}
        raise embed.ADBCentralError(f"ADB Central did not answer {method} {path}")

    monkeypatch.setattr(client, "request", request)
    return asked


def test_closing_ends_when_the_process_has_ended(monkeypatch):
    """close() asked the API until a request failed, and on Windows a request
    to a port nothing listens on any more is refused only after about 2 s:
    a host waited that long for an ADB Central that had already gone."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(30)
    client = embed.Embedded(1, "token", pid=process.pid, window=0, parent=None, process=process)
    asked = _requests(client, monkeypatch)
    client.close(timeout=10)
    assert asked == ["/quit"]
    assert client.running() is False and asked == ["/quit"]


_HANDS_OVER = (
    "import subprocess, sys\n"
    "real = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(1.5)'])\n"
    "print(real.pid, flush=True)\n"
)


def test_closing_waits_for_the_adbcentral_a_launcher_handed_over_to(monkeypatch):
    """A launcher that started ADB Central and ended at once is not ADB
    Central: closing waits for the process the handshake names."""
    launcher = subprocess.Popen([sys.executable, "-c", _HANDS_OVER], stdout=subprocess.PIPE)
    real_pid = int(launcher.stdout.readline())
    launcher.wait(30)
    launcher.stdout.close()
    client = embed.Embedded(1, "token", pid=real_pid, window=0, parent=None, process=launcher)
    assert client._ended() is False  # the launcher has ended, ADB Central has not
    asked = _requests(client, monkeypatch)
    started = time.monotonic()
    client.close(timeout=30)
    assert client._ended() is True
    assert time.monotonic() - started >= 0.5  # it waited for the real one
    assert asked == ["/quit"]


def test_a_client_without_a_process_asks_the_api(monkeypatch):
    client = embed.Embedded(1, "token", pid=0, window=0, parent=None)
    assert client._ended() is None
    asked = _requests(client, monkeypatch)
    assert client.running() is False and asked == ["/info"]
