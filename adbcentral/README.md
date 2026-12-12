# ADB Central

**An Android ADB + scrcpy device toolkit for automotive/embedded Android
(Android Automotive OS / IVI head units) and general Android work.**

ADB Central wraps Google's `adb` and `scrcpy` behind one robust, structured layer
you can drive three ways from a single install:

1. **Python API** — `import adbcentral` for scripts and test frameworks.
2. **CLI** — `adbcentral …`, fully argument-driven (argparse).
3. **Desktop GUI** — `adbcentral-gui`, a full PySide6 (Qt 6) app shipped as a
   prebuilt Windows `.exe` (PySide6 baked in) so it runs even where PySide6 has no
   wheel — **no PySide6 install required**.

Every action returns a structured result (`CommandResult` / `TransferResult` /
`StreamResult`), with a **safe mode** that returns an `OperationResult` instead
of raising, and a typed exception hierarchy (`ADBError` base). All blocking work
can run on background threads, so it never blocks or crashes the caller.

---

## Table of contents

- [Install](#install)
- [The GUI](#the-gui)
- [Quick start (API)](#quick-start-api)
- [Connecting — USB vs network (Wi-Fi / Ethernet)](#connecting--usb-vs-network-wifi--ethernet)
- [Running shell commands](#running-shell-commands)
- [Live logcat (continuous logs)](#live-logcat-continuous-logs)
- [File transfer (push / pull)](#file-transfer-push--pull)
- [App management](#app-management)
- [Media — screenshot & screen record](#media--screenshot--screen-record)
- [Port forwarding (forward / reverse)](#port-forwarding-forward--reverse)
- [scrcpy mirroring (the visual session)](#scrcpy-mirroring-the-visual-session)
- [Embedding the GUI in your own program](#embedding-the-gui-in-your-own-program)
- [Automotive (Android Automotive OS / IVI)](#automotive-android-automotive-os--ivi)
- [Result objects & error handling](#result-objects--error-handling)
- [CLI reference](#cli-reference)
- [API map](#api-map)
- [Building the GUI exe & releasing](#building-the-gui-exe--releasing)
- [License](#license)

---

## Install

```bash
pip install adbcentral
```

That gives you the Python API, the `adbcentral` CLI and `adbcentral-gui`. On Windows
the wheel bundles the GUI executable, so `adbcentral-gui` works without PySide6. To
run the GUI from the Python package instead, install the optional GUI dependency:
`pip install "adbcentral[gui]"`. ADB Central is on PyPI; each GitHub Release has the same wheel and the standalone executable.

ADB Central needs Google's **platform-tools (`adb`)** and, for mirroring,
**`scrcpy`**. It auto-detects them on your `PATH`, in the Android SDK, or in
common install locations. If they're missing, **let ADB Central fetch them for you**:

```bash
adbcentral fetch-tools     # installs adb and scrcpy
adbcentral doctor          # shows where adb / scrcpy were found
```

**It's automatic, too.** ADB Central ships neither tool. The first time you run it,
it installs what is missing: through **winget** on Windows (`Google.PlatformTools`
and `Genymobile.scrcpy`, no administrator prompt), and where there is no winget or
it fails, from Google and GitHub into a per-user cache (`~/.adbcentral/tools/`).
Disable with **`ADBCENTRAL_AUTO_FETCH=0`** (for offline/CI/locked-down machines),
then install manually with `adbcentral fetch-tools`.

- **GUI:** installs automatically on launch (progress bar), or use
  **Tools → adb & scrcpy (versions, updates)…** to update or reinstall them.
- **Python:** `adbcentral.fetch_tools()` (explicit) or it happens on first device use.

> Why not at `pip install` time? Wheels don't run code on install, and
> downloading during install breaks offline/CI/proxy setups and can hang pip.
> A first-run install (the Playwright model) gives the same "just works" result.

- `adb`: <https://developer.android.com/tools/releases/platform-tools>
- `scrcpy`: <https://github.com/Genymobile/scrcpy>
  (Windows: `winget install scrcpy` · macOS: `brew install scrcpy` · Linux: `apt install scrcpy`)

Override detection any time with `ADBConfig(adb_path=..., scrcpy_path=...)`,
the `ADBCENTRAL_ADB` / `ADBCENTRAL_SCRCPY` environment variables, or the GUI's
Settings dialog.

---

## The GUI

```bash
adbcentral-gui            # or: python -m adbcentral.gui   (from source)
adbcentral-shortcut       # make a Desktop shortcut (Windows)
```

A tabbed, multi-device workspace:

- **One tab row** — **Sessions** (the session tree), the device tabs, **New ▾**
  (connect a device, save a target, discover Wi-Fi devices, pair, restart the ADB
  server), **Quick connect** and **⛶** (F11: only the tabs and their pages). Tabs
  are closable and movable; a tab's icon says what the device is, with a dot for
  its state. Everything else is in the menus (File, View, Themes, Device, Tools,
  Help) and the status bar's ADB server chip.
- **Session tree** — **Pinned** sessions first (one click opens them), the other saved
  targets in folders, a LIVE list of the connected devices that are not saved, and
  **Recent** sessions; a dot and a second line say where each is and whether it is
  connected. Right-click menu (New / Open / Pin / Edit / Duplicate / Move to folder /
  Delete). Double-click a live device to
  open it. Connected devices are saved as targets automatically (Settings →
  Startup). It stands beside the start page and folds away while a device tab is
  open: **Sessions** (or Ctrl+B) brings it over the page, the panel button in its
  header keeps it beside the pages.
- **Device pages** — listed down the left edge of each device tab, under the
  device's name, with **Split** (pages side by side, stacked or in a grid) and
  **More ▾** (device health, build details, root and mount, go wireless,
  bugreport, a head unit's Phone page) at the bottom. **Screen ▾**, **Screenshot**
  and **Reboot ▾** sit at the top right of the page. **View › Layout**: Standard
  (names under the icons) or Compact (icons only, slimmer rows). Icons are
  colour-coded per section and follow the theme.
- **Per-device panels (tabs):**
  - **Terminal** — the Android shell, or **PowerShell** / **CMD** on this PC
    (ADB Central's adb first on PATH, `ANDROID_SERIAL` set), each under a framed
    intro naming ADB Central and the session (the Android one shows the device type). Type
    straight into the terminal; **one Enter runs the command**
    (reliable cooked line-editing, with Up/Down history and Ctrl+C). The
    Android shell runs on a device terminal (`adb shell -t -t`), so output
    streams and Stop sends a real Ctrl+C that keeps the shell, as it does
    inside an `adb shell` typed in PowerShell / CMD. Full
    **native text selection + copy/paste**, **save output to file**, a right-click
    menu (Copy / Paste / Save / Send-key: Tab/Esc/Ctrl-C/D/Z…), scrollback, and
    **auto-reconnect** — after a reboot or unplug it detects the dropped shell and
    reconnects when the device comes back.
  - **Logcat** — live viewer with level, history, tag, regex filter and
    highlight, a Crashes preset, pause, clear, save, and **instant stop**.
  - **Files** — **This PC** and **Device** panes with **Push** / **Pull**, drag
    and drop, open in the PC's own apps (a device file's saves go back to the
    device), new folder / file, a built-in editor, copy / paste, rename, delete
    (Recycle Bin locally, Shift+Delete for good), and a **Transfers** panel:
    overall progress, speed and time left, plus each file's size, progress and
    error, with Retry failed and a copyable report. **New tab** (Ctrl+Shift+T)
    opens more Files tabs on the same device. Rows use the system's own file
    icons. Select with a drag beside the names or Ctrl+A; a refused change
    offers **adb root**, **disable-verity** and **remount**, then retries.
  - **Apps** — install (incl. split APKs), list, uninstall, clear, start, stop.
  - **Device Control** — the device screen (Start screen, or open it in a
    separate window) beside a control centre: Back / Home / Recents, power,
    notifications and settings; volume and **media** (via the active media
    session); one tile each for Wi-Fi / Bluetooth / Mobile data / Airplane /
    Hotspot with On and Off; screen on/off, battery and reboot; **app & web
    shortcuts** (open any URL, web-search, launch Browser / YouTube / Spotify /
    Maps / Play Store / Gallery / Calculator / Camera); and a **text-send box
    that types into the device's focused field** — a keyboard for head units /
    devices with no on-screen keyboard.
  - **Phone** — a **dialler** with a keypad (call / end / answer / open in dialler)
    and a live call-state pill, colour-coded **recent calls** with call back, and
    **SMS messages** with a compose box that opens a draft in the device's
    Messages app, all over adb.
  - **IVI Displays** (cars and multi-display devices) — every display side by
    side and controllable, each stopped until you start it (or Start all, which
    starts them one after another), with Stop all / Rescan, and Maximize /
    Restore on each display.
  - **More ▾ → Root and mount** — `adb root`, `remount`, **Make files
    writable…** (root, disable-verity and remount with the reboots they need),
    `mount -o remount,rw /`,
    `disable-verity` (auto sync + reboot prompt).
  - **Screen** — scrcpy as it runs when started by hand, with a named display picker, shown
    inside Device Control (Windows) or in a separate window from the **Screen ▾**
    menu.
- **Tools → Check for updates / Upgrade** updates ADB Central from GitHub Releases when a newer
  version exists (then refreshes adb/scrcpy and restarts); otherwise it checks
  adb/scrcpy and downloads **only if a newer version exists**.
- A dark, color-coded **log dock** at the bottom. With it closed, every action
  still shows in the status bar and a small toast, and errors show a large red
  toast with an alert sound.
- **Settings** (persisted to `~/.adbcentral/settings.json`, applied live):
  theme, terminal font + size, default scrcpy video and audio options,
  adb/scrcpy paths, logcat format, startup behaviour, and the screen
  renderer (scrcpy, or ADB screencap for builds where scrcpy can't run). The
  themes are Black (the default: a black page, white text, vivid colours) and White
  (a white page, near-black text); View › Toggle dark / light
  theme switches between them, and terminal and log views stay dark in both. The status bar is coloured by state (connected, errors,
  warnings, the ADB server and devices).
- **Crash-proof:** a startup-failure native popup + crash log, a global
  exception hook that logs and shows a non-fatal popup, and clean thread
  shutdown when a tab closes.

The window/app icon is an automotive **speedometer** fused with the **Android
robot** and a terminal prompt.

---

## Quick start (API)

```python
from adbcentral import ADBHandler, ADBConfig

# USB: the only attached device (or pass serial="..." to pick one)
with ADBHandler() as dev:
    print(dev.shell("getprop ro.build.version.release").text)
    dev.push("app.apk", "/data/local/tmp/app.apk")
    dev.install("app.apk", grant_perms=True)

    # live logs, with a regex match + tee to a file
    dev.logcat(tag="ActivityManager", match=r"ANR|FATAL",
               on_line=print, save_to="boot.log", stop_on_match=True)

    dev.screenshot("shot.png")
    dev.mirror(max_size=1280)            # launch scrcpy
```

The raw adb path is always available at `dev.adb_path`, and any adb command is a
call away: `dev.adb("shell", "wm", "size")`.

---

## Connecting — USB vs network (Wi-Fi / Ethernet)

**USB (local):**

```python
from adbcentral import ADBHandler, ADBConfig, list_devices

for d in list_devices():
    print(d)                              # serial, state, model…

with ADBHandler(ADBConfig(serial="emulator-5554")) as dev:
    ...
```

**Network (remote head unit / IVI on the bench LAN):**

```python
# Enable TCP mode once while on USB, then connect wirelessly:
with ADBHandler() as usb:
    usb.tcpip(5555)

with ADBHandler(ADBConfig(host="192.168.1.50", port=5555)) as hu:
    print(hu.shell("getprop ro.build.characteristics").text)
```

**Remote machine (device plugged into another PC — e.g. an RDP/bench host):**

Drive a device that's physically attached to a *different* machine by talking to
that machine's adb server — you see and control the devices attached over there,
with your local files used for push/pull.

```bash
# 1) ON the machine with the device, expose its adb server once:
adb -a nodaemon server start          # listens on all interfaces (port 5037)

# 2) From your machine, point ADB Central at it:
adbcentral devices --adb-host 192.168.1.20            # 'adb devices' THERE
adbcentral -s SERIAL --adb-host 192.168.1.20 shell -- getprop ro.product.model
adbcentral -s SERIAL --adb-host 192.168.1.20 logcat --match "ANR|FATAL"
```

```python
from adbcentral import ADBHandler, ADBConfig, remote_devices

print(remote_devices("192.168.1.20"))          # devices on that machine
with ADBHandler(ADBConfig(adb_server_host="192.168.1.20", serial="SERIAL")) as dev:
    print(dev.shell("getprop ro.product.model").text)
    dev.logcat(match="ANR|FATAL", on_line=print)
    dev.mirror()                               # scrcpy via the remote server
```

In the **GUI**: **New ▾ → Connect to a device…** → **Remote** — enter the
machine's IP, press **Scan devices there**, pick a device, and it opens a full
tab (Terminal / Logcat / Files / Device Control / Apps …) driven through that
server. Tick **Save this target** to keep it in the session tree. (Keep it on a
trusted network/VPN — the adb server is unauthenticated; or tunnel 5037 over SSH.)

**Android 11+ wireless pairing:**

```python
dev = ADBHandler(ADBConfig(host="192.168.1.50", port=5555))
dev.pair("192.168.1.50", 37123, "482913")    # host:pairing_port + code
dev.connect()
```

`connect()` auto-runs `adb connect host:port` for network targets, waits for the
device, and verifies it's `device` (not `unauthorized`/`offline`) with a clear,
actionable error if not. A device that has not authorised this PC yet is waited
for (up to `connect_timeout`) while you accept its "Allow USB debugging?" prompt.

---

## Running shell commands

```python
res = dev.shell("pm list packages -3")
print(res.ok, res.exit_code, res.duration)
for line in res.lines:
    print(line)

dev.shell("settings put global development_settings_enabled 1", check=True)
dev.shell("svc power stayon true", su=True)      # as root, through the device's su

# an interactive shell session (used by the GUI terminal, usable in scripts)
sh = dev.open_shell()
sh.send_line("top -n 1")
import time; time.sleep(1)
print(sh.read().decode(errors="replace"))
sh.close()
```

---

## Live logcat (continuous logs)

Stream logcat **live, line by line**, cleanly formatted, with regex matching,
match callbacks, stop-on-match, and tee-to-file — plus tag/priority filters and
buffer selection.

```python
# tag + minimum priority, collect ANR/FATAL, save everything, stop on first hit
res = dev.logcat(tag="ActivityManager", priority="I",
                 match=r"ANR|FATAL", on_match=lambda l: print("HIT:", l),
                 save_to="session.log", stop_on_match=True,
                 buffers=["main", "system", "crash"], clear_first=True)
print(res.lines, "lines,", len(res.matches), "matches")

# arbitrary streaming command + a stop event from another thread
import threading
stop = threading.Event()
dev.logcat(on_line=print, stop_event=stop)       # stop.set() to end

dev.logcat_clear()                                # adb logcat -c
```

`fmt=` sets the `-v` format (default `threadtime`); `dump=True` does `-d`
(dump current buffer and exit); `tag="A, B"` takes several tags (each exact,
everything else silenced); `filterspecs=[...]` passes explicit `TAG:LEVEL`
specs as logcat takes them (add `"*:S"` to silence the other tags);
`package=`/`pid=` keep one app's lines (Android 7+). Lines are ANSI/control-char
cleaned by default (`clean=True`). If adb logcat itself fails before printing a
line, `logcat()` raises `ADBCommandError` with adb's message; a later failure is
on the result (`res.exit_code`, `res.stderr`), and `grep=` never hides it.
`ADBHandler.logcat_args(...)` returns the argument list without running
anything.

---

## File transfer (push / pull)

Files **and** folders, with a live percent callback (the GUI shows a progress
bar):

```python
dev.push("local_dir/", "/sdcard/local_dir", on_progress=lambda p: print(p, "%"))
dev.pull("/sdcard/Download", "out/", on_progress=print)

tr = dev.push("big.bin", "/data/local/tmp/big.bin")
print(tr.human_size, tr.human_speed, tr.duration)   # 12.0 MB 48.0 MB/s 0.25
```

---

## App management

```python
dev.install("app.apk", replace=True, grant_perms=True)        # adb install -r -g
dev.install_multiple(["base.apk", "split_config.en.apk"])     # split APKs
dev.uninstall("com.example.app", keep_data=False)

dev.list_packages(third_party=True)              # -> ["com.foo", ...]
dev.clear_app("com.example.app")                 # pm clear
dev.start_app("com.example.app")                 # launcher intent
dev.start_activity("com.example.app/.MainActivity")
dev.stop_app("com.example.app")                  # am force-stop
dev.grant("com.example.app", "android.permission.CAMERA")
dev.revoke("com.example.app", "android.permission.CAMERA")
print(dev.current_activity())                    # foreground component
```

---

## Media — screenshot & screen record

```python
dev.screenshot("shot.png")                       # exec-out screencap -p
png_bytes = dev.screenshot()                     # raw PNG bytes if no path

# record on-device, then pull it (stop early with a stop_event)
dev.screen_record("clip.mp4", time_limit=20, size="1280x720", bit_rate="8M")
```

---

## Port forwarding (forward / reverse)

Stoppable handles (`adb forward` / `adb reverse`):

```python
fwd = dev.forward("tcp:9222", "localabstract:chrome_devtools_remote")
# ... use 127.0.0.1:9222 on the host ...
fwd.close()                                       # adb forward --remove

with dev.reverse("tcp:8000", "tcp:8000"):         # device reaches your PC:8000
    ...
print(dev.list_forwards())
```

---

## scrcpy mirroring (the visual session)

Launch real-time screen mirroring + control — the visual analog of opening a
remote desktop for a host:

```python
from adbcentral import ScrcpyOptions

sess = dev.mirror(max_size=1280, bit_rate="8M", stay_awake=True)
# ... a scrcpy window is now mirroring & controlling the device ...
sess.stop()

# full control via ScrcpyOptions (crop is great for IVI displays):
opts = ScrcpyOptions(crop="1920x1080:0:0", display_id=0,
                     record="drive.mp4", turn_screen_off=True)
dev.mirror(opts)
```

---

## Embedding the GUI in your own program

The whole ADB Central app can live inside a window of your own program and be driven
from it through a small control API (JSON over HTTP on 127.0.0.1, with a token):
PyQt5, PySide6, PyQt6, Qt C++, Python Tk, wxPython, C# WinForms and WPF, Win32,
Delphi or Electron. It runs as a process of its own, fills the area you give it,
follows its size, keeps its dialogs in front of your window and closes with it.
It has been tested inside PyQt5, PySide6, PyQt6, Tk, wxPython, WinForms, WPF,
plain Win32 and Electron programs.

```python
from adbcentral.embed_qt import ADBCentralWidget      # PyQt5, PySide6, PyQt6 or PySide2

view = ADBCentralWidget(hide=("menubar",))
view.started.connect(lambda: view.client.open("R58M12345", page="files"))
layout.addWidget(view)
```

From another language, start `ADBCentral.exe --embed-into <window handle>
--api-port 0 --handshake-file <file>` and call the API. [EMBEDDING.md](https://github.com/NVNKENNEDY/adbcentral/blob/main/EMBEDDING.md) has the
whole API, and examples for Python, Delphi and C#.

## Automotive (Android Automotive OS / IVI)

```python
with ADBHandler(ADBConfig(host="192.168.1.50")) as hu:
    info = hu.device_info()
    print(info["manufacturer"], info["model"], "Android", info["android_version"])
    if hu.is_automotive():
        print("This is an Android Automotive OS head unit.")

    # head units expose several displays (center stack, cluster, passenger):
    for d in hu.list_displays():
        print("display", d["id"], d["size"])
    hu.mirror(display_id=2)                  # mirror a specific IVI display

    # the head unit's sound as car playback, as its own batch files start scrcpy
    # (--audio-source=playback --audio-dup --require-audio):
    hu.mirror(ScrcpyOptions().use_automotive_audio())
```

`device_info()` includes an `automotive` flag and a `kind` from `device_kind()`:
`automotive` (the Android Automotive feature or build characteristic),
`headunit` (ordinary Android with no telephony and a landscape display), `tv`,
`watch`, `tablet` or `phone`, with the evidence in `kind_reason`. Both car kinds
set `automotive`, so you can branch IVI-specific flows; the GUI forwards such a
screen's sound as car playback and shows the type in the terminal's intro.

**In the GUI**, automotive devices (and any device with several displays) get an
**IVI Displays** tab that shows every discovered display side by side.
Each tile is a real, controllable screen with Start / Stop, Separate window,
Screenshot and Record. Every display starts stopped — opening the tab, a rescan
or a newly found display never starts one — so start the ones you need, or
**Start all** to start them one after another; **Maximize** shows one display (Esc restores), and **Start all**, **Stop all** and
**Rescan** sit at the top (**Device Control → Options → All displays** opens it).
The Device Control display picker lists every display with its name and size as
soon as the device connects. The screen starts scrcpy as it runs when it is
started by hand: its own video, renderer and audio defaults (audio is on or off;
a head unit's is car playback). If a mirror fails, the log window shows scrcpy's
own error and the exact command.

**Why scrcpy sometimes fails on IVI — and what ADB Central does about it**

| Symptom on a head unit                    | ADB Central's fix                                   |
|-------------------------------------------|--------------------------------------------------|
| Black screen / wrong screen mirrored      | `list_displays()` + `display_id=` to pick the right one |
| "Could not open video stream" / encoder error | scrcpy's own error is shown; scrcpy retries at a smaller size by itself; `video_codec="h264"` when you want to try it |
| Audio capture is unavailable on Android <11 | ADB Central continues with video; disable Audio or use an Android 11+ device |
| Bandwidth/lag over Wi-Fi                   | `max_size=`, `bit_rate=`, `max_fps=`             |

---

## Result objects & error handling

Every operation returns a structured result:

| Result          | Key fields / props                                              |
|-----------------|----------------------------------------------------------------|
| `CommandResult` | `.ok`, `.exit_code`, `.stdout`, `.stderr`, `.duration`, `.text`, `.lines` |
| `TransferResult`| `.size_bytes`, `.duration`, `.files`, `.human_size`, `.human_speed` |
| `StreamResult`  | `.lines`, `.matches`, `.matched`, `.saved_to`                  |
| `OperationResult`| `.success`/`bool`, `.value`, `.error`, `.unwrap()` (safe mode) |

**Raise mode (default)** — great for test automation:

```python
try:
    dev.shell("false", check=True)
except ADBError as exc:
    print("failed:", exc)
```

**Safe mode** — great for GUIs (never throws):

```python
dev = ADBHandler(cfg, safe=True)
res = dev.install("app.apk")
if res:                      # OperationResult is falsy on failure
    print("ok:", res.value)
else:
    print("error:", res.error)
```

Exception hierarchy (catch `ADBError` for everything):
`ADBNotFoundError`, `ADBConnectionError`, `ADBTimeoutError`,
`ADBNotConnectedError`, `ADBCommandError`, `ADBTransferError`,
`ADBInstallError`, `ScrcpyError`. A command that runs out of time keeps what it
printed: `ADBTimeoutError.result` is its `CommandResult` (exit code -1).

---

## CLI reference

The complete reference, with every option and example, is at
<https://github.com/NVNKENNEDY/adbcentral/blob/main/CLI.md> and
<https://nvnkennedy.github.io/adbcentral/cli.html>.

```
adbcentral doctor                      # is adb / scrcpy installed?
adbcentral fetch-tools [--adb-only|--scrcpy-only --force]   # download into the cache
adbcentral upgrade-tools [--check]     # update adb/scrcpy only if a newer version exists
adbcentral devices                     # list attached/known devices
adbcentral info        [-s S]          # device identity / build / automotive flag
adbcentral state | serialno | ip | wait [SECONDS]   [-s S]
adbcentral targets list | add NAME usb|network|remote ADDRESS [SERIAL] | remove NAME | export F | import F
adbcentral shell       [-s S] [-- CMD…] [--su --all --batch FILE --keep-going]   # no CMD: interactive
adbcentral adb         [-s S] -- ARGS…     # any adb command for this device
adbcentral logcat      [-s S] [--tag T --priority I --filter TAG:LEVEL --crashes --grep RE --match RE --save F --clear --dump --tail N]
adbcentral logcat-clear[-s S]
adbcentral push        [-s S] LOCAL REMOTE
adbcentral pull        [-s S] REMOTE LOCAL
adbcentral ls [PATH] | mkdir PATH… | touch PATH… | rm [-r] PATH… | mv [-f] SRC DST | cp SRC DST | stat PATH   [-s S]
adbcentral edit        [-s S] PATH [--editor "code --wait"]   # edit a device text file locally
adbcentral install     [-s S] APK [APK…] [--grant --downgrade --no-replace --test]
adbcentral uninstall   [-s S] PKG [--keep-data]
adbcentral packages    [-s S] [--third-party --system --enabled --disabled --path] [FILTER]
adbcentral clear       [-s S] PKG
adbcentral start|stop  [-s S] PKG
adbcentral start-activity [-s S] PKG/.Activity [--action A --data URI --es K V --ei K V --ez K V]
adbcentral activity | grant PKG PERM | revoke PKG PERM   [-s S]
adbcentral displays    [-s S] [--method auto|adb|scrcpy]
adbcentral screenshot  [-s S] PATH [--display N]
adbcentral record      [-s S] PATH [--time-limit 30 --size 1280x720 --bit-rate 8M --display N --continuous]
adbcentral forward     [-s S] LOCAL REMOTE [--no-wait] | --list | --remove SPEC | --remove-all
adbcentral reverse     [-s S] REMOTE LOCAL [--no-wait] | --list | --remove SPEC | --remove-all
adbcentral scrcpy      [-s S] [--display-id N --automotive-audio --max-size 1280 --bit-rate 8M --record F --log F --wait …]
adbcentral connect     HOST:PORT
adbcentral restart-server               # kill+start adb server (device-not-visible fixes)
adbcentral disconnect  [HOST:PORT]
adbcentral tcpip       [-s S] [PORT]
adbcentral pair        HOST:PAIRPORT CODE
adbcentral wireless    [-s S] [PORT]           # USB device -> Wi-Fi adb in one step
adbcentral discover    [--connect]             # find wireless-debugging devices (mDNS)
adbcentral reboot      [-s S] [recovery|bootloader|fastboot|sideload] [--wait --wait-timeout 180]
adbcentral root | unroot | mount-rw [PATH]   [-s S]
# device controls (same as the GUI's Device controls panel):
adbcentral key         [-s S] KEY… [--longpress --display N]   # home|back|recents|vol_up|play_pause|…
adbcentral text        [-s S] [--display N] hello world        # type into the focused field
adbcentral tap         [-s S] [X Y] [--display N]
adbcentral swipe       [-s S] X1 Y1 X2 Y2 [--ms 200 --display N]
adbcentral scroll      [-s S] up|down|left|right [--display N]
adbcentral media       [-s S] play-pause|next|previous|stop
adbcentral brightness  [-s S] 0.6 | --get | --level N | --step N
adbcentral notifications [-s S] expand|collapse
adbcentral wifi|bluetooth|airplane|hotspot|mobile-data|screen  [-s S] on|off
adbcentral open        [-s S] youtube.com | youtube|maps|spotify|browser|play-store
adbcentral search      [-s S] weather today
adbcentral settings | camera | gallery | calculator | close-apps   [-s S]
adbcentral battery | health [--full -o F] | build-info [--full -o F] | getprop [NAME]   [-s S]
adbcentral bugreport   [-s S] [PATH]
adbcentral remount | disable-verity [--reboot] | enable-verity [--reboot]   [-s S]
adbcentral tap-burst X Y [--count N] [--rate R] [--duration S] [--method auto|input|events]
adbcentral touch-device | access | make-writable | stop-server                  [-s S]
# phone:
adbcentral dial NUMBER | call NUMBER | answer | end-call | call-state   [-s S]
adbcentral call-log [--limit N] | sms [--limit N] | send-sms NUMBER message…  [-s S]
adbcentral phone-support [-s S]          # telephony + the dialler / call / SMS apps it has
# sharing and maintenance:
adbcentral serve [--startup-task | --uninstall-startup | --status | --stop]   # share this PC's devices
adbcentral deploy-serve HOST [HOST…] -u USER [--ssl --test --password-stdin]  # adbcentral[winrm]
adbcentral self-update [--check]        # upgrade ADB Central, then adb/scrcpy
adbcentral shortcut                     # desktop / Start-menu shortcut (Windows)
adbcentral gui                          # launch the desktop GUI
```

`-s` accepts a USB serial, a `host:port` network target, or `@NAME` for a saved
target. `--timeout` also sets how long a push or pull may go without progress,
and `--scrcpy-path` picks the scrcpy executable. Add `--json` for machine-readable output. Examples:

```bash
adbcentral -s 192.168.1.50:5555 shell -- dumpsys power | findstr mWakefulness
adbcentral logcat --tag ActivityManager --priority I --match "ANR|FATAL" --save boot.log
adbcentral install base.apk split_config.en.apk --grant
adbcentral screenshot dash.png
adbcentral scrcpy --max-size 1280 --bit-rate 8M
```

Other console scripts: `adbcentral-gui`, `adbcentral-docs`, `adbcentral-shortcut`.

---

## API map

```
adbcentral
├── ADBHandler(config=ADBConfig|None, *, serial=, safe=, quiet=, log_callback=)
│   ├── connect() / disconnect() / is_connected / get_state() / wait_for_device()
│   ├── tcpip(port) / connect_tcp(host, port) / pair(host, port, code)
│   ├── reboot(mode) / root() / unroot() / remount()
│   ├── getprop(name?) / device_info() / device_kind() / is_automotive()
│   ├── shell(cmd, su=, check=) / shell_many() / open_shell() -> ShellSession
│   ├── iter_lines(args) / stream(args, …) / logcat(…) / logcat_clear()
│   ├── push(local, remote, on_progress=) / pull(remote, local, on_progress=)
│   ├── install() / install_multiple() / uninstall() / list_packages()
│   ├── clear_app() / start_app() / start_activity() / stop_app()
│   ├── grant() / revoke() / current_activity()
│   ├── keyevent(name|code) / input_text(text) / tap() / swipe()
│   ├── set_wifi() / set_bluetooth() / set_airplane() / set_hotspot() / screen_on/off()
│   ├── remount() / mount_rw() / disable_verity() / enable_verity()
│   ├── screenshot(path?) / screen_record(path, …)
│   ├── forward(local, remote) / reverse(remote, local) -> ForwardHandle
│   ├── list_forwards() / remove_all_forwards()
│   ├── list_displays()  ·  mirror(options?|**opts) -> ScrcpySession
│   └── adb(*args)  ·  adb_path  ·  serial
├── ADBConfig / ScrcpyOptions
├── Device / list_devices() / first_online()
├── launch_scrcpy() / ScrcpySession
├── find_adb() / find_scrcpy() / adb_available() / scrcpy_available() / diagnose()
├── fetch_tools() / download_platform_tools() / download_scrcpy() / tools_dir()
├── CommandResult / TransferResult / StreamResult / OperationResult / strip_ansi
└── ADBError + ADBNotFoundError / ADBConnectionError / ADBTimeoutError /
    ADBNotConnectedError / ADBCommandError / ADBTransferError /
    ADBInstallError / ScrcpyError
```

---

## Building the GUI app & releasing

```bash
python scripts/make_icon.py        # (re)generate the icon
python scripts/build_exe.py        # -> dist/ADBCentral/ (one folder) and dist/ADBCentral-<version>-win64.zip
# release.py bundles that zip into the wheel (building it when dist/ has none):
python scripts/release.py patch    # bump -> test -> app -> build -> twine check
```

`adbcentral-gui` runs from the installed package when PySide6 is available
(`adbcentral[gui]`), in this Python's own `pythonw.exe`, and otherwise starts the app
bundled in the wheel (`adbcentral/bin/adbcentral-gui.zip`, one folder, unpacked once
per version to `%LOCALAPPDATA%\ADB Central\app-<version>\`). Nothing unpacks itself
on every start and no program file is copied or rewritten: antivirus programs report
those as threats. The same zip is attached to the GitHub Release, whose page shows
that version's section of `CHANGELOG.md` (`python scripts/release_notes.py` prints
it). Pushing a `v*` tag builds the app, the wheel and the source archive (both carry
the zip) and attaches them to that release. `scripts/release.py` builds the same files
locally; it supports `--rebuild-exe` to rebuild the app first, and `--no-exe` for a
lean package.

---

## Troubleshooting (incl. Remote Desktop / RDP)

**Running ADB Central on a machine you reach over RDP**

- **adb works over RDP** — it's just a local process on the RDP host. But a device
  plugged into *your* laptop is **not** visible on the remote host unless USB is
  redirected. Easiest path — in the GUI use **New ▾ → Connect to a device…**
  → **Network** (or `adbcentral connect HOST:5555`):
  - **Network adb** (recommended for IVI/head units): on the device do
    `adb tcpip 5555` once over USB, then connect by IP from the RDP host — no USB
    redirection needed. Android 11+: **New ▾ → Pair device (Android 11+)…**.
  - If a device is plugged into the remote host but shows offline/missing, use
    **New ▾ → Restart ADB server** (or `adbcentral restart-server`) — that clears
    the common adb-version-mismatch that hides devices.
  - Or enable **USB redirection** in your RDP client (mstsc → Local Resources →
    More → your device).
- **scrcpy over RDP** runs as scrcpy does by itself, at the display's full size. If
  it cannot use the session's graphics (scrcpy says it could not create its
  renderer), tick **Options → Software rendering**, or open it in a separate window.

**"scrcpy won't work" on a head unit** → pick the right display from the display
picker in Device Control (see the automotive table above); the log window shows
scrcpy's own error and the exact command, the same scrcpy you can start by hand.

**adb not found / outdated** → `adbcentral doctor` shows what's resolved;
`adbcentral upgrade-tools` updates to the latest only if newer; set
`ADBCENTRAL_AUTO_FETCH=0` to stop automatic downloads.

## License

Copyright © 2026 Naveen Daniel Kennedy. ADB Central is free software under the
[GNU General Public License version 3](https://github.com/NVNKENNEDY/adbcentral/blob/main/LICENSE), with no warranty. The Windows app
contains PySide6, Shiboken6 and Qt 6 (GNU LGPL v3); see the
[third-party notices](https://github.com/NVNKENNEDY/adbcentral/blob/main/adbcentral/licenses/THIRD-PARTY-NOTICES.md).
