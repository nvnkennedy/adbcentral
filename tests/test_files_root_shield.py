"""The shield in the Files page's device pane: it says whether adbd runs as
root, and a click on it offers adb root / adb unroot (adb root only where the
build allows it, and it says so where it does not).

The device is simulated under a real :class:`ADBHandler` (see
test_files_after_reboot).  Headless (Qt offscreen); no adb, no device."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from adbcentral.gui import file_browser as fb  # noqa: E402

from test_adb_processes import _close, _connect, _pump, _tab  # noqa: E402
from test_files_after_reboot import _Bench, _names, _report  # noqa: E402


class _Rootable(_Bench):
    """A device whose adbd restarts as root when the build allows it."""

    def __init__(self, debuggable: str):
        super().__init__()
        self.debuggable = debuggable
        self.restarts = []

    def answer(self, args):
        if self.state == "device" and args in (["root"], ["unroot"]):
            self.restarts.append(args[0])
            if args == ["root"]:
                if self.debuggable != "1":
                    return 1, "adbd cannot run as root in production builds\n", ""
                self.uid = 0
                return 0, "restarting adbd as root\n", ""
            self.uid = 2000
            return 0, "restarting adbd as non root\n", ""
        command = args[-1] if args else ""
        if self.state == "device" and "@@" in command and "id -u" in command:
            flag = "1" if self.booted else ""
            boot = f"{self.boot:08d}-0000-4000-8000-000000000000"
            return 0, f"@@{self.uid}|{self.verity}|{flag}|{boot}|{self.debuggable}\n", ""
        if self.state == "device" and command == "-u":  # `id -u`: who adbd is now
            return 0, f"{self.uid}\n", ""
        return super().answer(args)

    def root(self, safe=None):
        return self.engine.root(safe=safe)

    def unroot(self, safe=None):
        return self.engine.unroot(safe=safe)


@pytest.fixture(params=["1"])
def rooting(qapp, monkeypatch, request):
    """``(device, tab, Files page)`` on a build where ro.debuggable is *param*."""
    monkeypatch.setattr(fb.FileBrowser, "LIST_LIMIT_S", 1.0, raising=False)
    monkeypatch.setattr(fb.FileBrowser, "RELIST_MS", 30, raising=False)
    device = _Rootable(request.param)
    tab = _tab(qapp)
    try:
        _connect(tab, device)
        _report(tab, "device")
        tab.show()
        tab.show_subtab("files")
        assert _pump(qapp, lambda: tab._built_page("files") is not None)
        page = tab._built_page("files")
        assert _pump(qapp, lambda: _names(page) == ["Download"])
        assert _pump(qapp, lambda: not page.device_state.isHidden())
        yield device, tab, page
        assert device.on_the_window == []  # the window never waited for the device
    finally:
        device.closed = True
        _close(qapp, tab)


def _choices(page):
    """The shield's menu as it opens: {text: action}."""
    menu = page.device_state.menu()
    assert menu is not None, "a click on the shield does nothing"
    menu.aboutToShow.emit()
    return {action.text(): action for action in menu.actions() if not action.isSeparator()}


def test_a_click_on_the_shield_runs_adb_root_and_the_shield_follows(qapp, rooting):
    device, tab, page = rooting
    assert page.device_state.toolTip().startswith("adbd does not run as root")
    choices = _choices(page)
    assert choices["adb root"].isEnabled() and not choices["adb root"].isChecked()
    assert choices["adb unroot"].isChecked() and not choices["adb unroot"].isEnabled()
    assert "Make files writable…" in choices
    choices["adb root"].trigger()
    assert _pump(qapp, lambda: device.uid == 0)
    assert _pump(qapp, lambda: page.device_state.toolTip().startswith("adbd runs as root"))
    assert _pump(qapp, lambda: _names(page) == ["Download"])
    choices = _choices(page)
    assert choices["adb root"].isChecked() and not choices["adb root"].isEnabled()
    assert choices["adb unroot"].isEnabled()
    choices["adb unroot"].trigger()
    assert _pump(qapp, lambda: device.uid == 2000)
    assert _pump(qapp, lambda: page.device_state.toolTip().startswith("adbd does not run"))
    assert device.restarts == ["root", "unroot"]


@pytest.mark.parametrize("rooting", ["0"], indirect=True)
def test_on_a_build_without_adb_root_the_shield_says_so(qapp, rooting):
    device, _tab, page = rooting
    choices = _choices(page)
    assert not choices["adb root"].isEnabled()
    said = [text for text in choices if "does not allow adb root" in text]
    assert said == ["This build does not allow adb root (ro.debuggable is not 1)"]
    assert "This build does not allow adb root" in page.device_state.toolTip()
    choices["adb root"].trigger()  # (a disabled action does nothing)
    qapp.processEvents()
    assert device.restarts == []
