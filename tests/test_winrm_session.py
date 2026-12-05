"""The WinRM session behind "Deploy serve".

The endpoint was built as ``http://HOST:PORT/wsman``, so an IPv6 host's colons
ran into the port's; it goes in brackets now.  The runner strips what the remote
printed, or keeps it as printed for output read line by line.
"""
import sys
import types

import pytest

from adbcentral import remote_deploy


@pytest.fixture
def fake_winrm(monkeypatch):
    """A pywinrm stand-in that records the endpoint of every session."""
    endpoints = []

    class Session:
        def __init__(self, endpoint, **_kwargs):
            endpoints.append(endpoint)

    monkeypatch.setitem(sys.modules, "winrm", types.SimpleNamespace(Session=Session))
    return endpoints


@pytest.mark.parametrize("host, ssl, endpoint", [
    ("10.0.0.5", False, "http://10.0.0.5:5985/wsman"),
    ("lab-pc.corp.local", True, "https://lab-pc.corp.local:5986/wsman"),
    ("fd00::5", False, "http://[fd00::5]:5985/wsman"),
    ("[fd00::5]", True, "https://[fd00::5]:5986/wsman"),
])
def test_the_endpoint_keeps_an_ipv6_host_in_brackets(fake_winrm, host, ssl, endpoint):
    remote_deploy._session(host, "DOMAIN\\user", "pw", winrm_port=5986 if ssl else 5985,
                           use_ssl=ssl)
    assert fake_winrm == [endpoint]


@pytest.fixture
def replies(monkeypatch):
    """Every WinRM session answers with padded output."""
    ran = []

    class Session:
        def run_ps(self, script):
            ran.append(script)
            return types.SimpleNamespace(status_code=0, std_out=b"  FFMPEG:C:\\ff.exe\r\n\r\n",
                                         std_err=b" warning \n")

    monkeypatch.setattr(remote_deploy, "_session", lambda *a, **k: Session())
    return ran


def test_the_deploy_strips_what_the_remote_printed(replies):
    code, out, err = remote_deploy._run_ps("pc", "u", "p", "'x'", winrm_port=5985)
    assert (code, out, err) == (0, "FFMPEG:C:\\ff.exe", "warning")


def test_output_read_line_by_line_is_kept_as_printed(replies):
    code, out, err = remote_deploy._run_ps("pc", "u", "p", "Get-Command ffmpeg",
                                           winrm_port=5985, strip=False)
    assert replies == ["Get-Command ffmpeg"]
    assert (code, out, err) == (0, "  FFMPEG:C:\\ff.exe\r\n\r\n", " warning \n")
