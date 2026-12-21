<div align="center">
  <img src="https://raw.githubusercontent.com/NVNKENNEDY/adbcentral/main/adbcentral/assets/icon.png" alt="ADB Central" width="96" height="96">

  # ADB Central

  **One pip package for driving Android over ADB + scrcpy — a Python API, a full
  CLI, and a desktop GUI. Built for Android Automotive / IVI head units and
  regular phones alike.**

  [![PyPI](https://img.shields.io/pypi/v/adbcentral.svg?label=PyPI)](https://pypi.org/project/adbcentral/)
  [![Release](https://img.shields.io/github/v/release/NVNKENNEDY/adbcentral.svg)](https://github.com/NVNKENNEDY/adbcentral/releases/latest)
  [![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
  [![License: GPL v3](https://img.shields.io/badge/license-GPL%20v3-blue.svg)](https://github.com/NVNKENNEDY/adbcentral/blob/main/LICENSE)

  **[📦 PyPI](https://pypi.org/project/adbcentral/) · [🌐 Website](https://nvnkennedy.github.io/adbcentral/) · [⤓ Download for Windows](https://github.com/NVNKENNEDY/adbcentral/releases/latest) · [💬 Discussions](https://github.com/NVNKENNEDY/adbcentral/discussions)**
</div>

---

> **New in 1.3.0:** up to four **sessions side by side** on a big screen, **pinned sessions**
> beside the start page, pages and actions apart in every device tab, and quick commands above
> the terminal. A hung scrcpy is closed after a few seconds, a dead adb server is started again,
> several causes of sudden exits are gone, and File Transfer comes back by itself after
> `adb root` or a reboot.

> **ADB Central is the successor of TurboADB.** Version 1.1.0 brings **Screens** (every
> connected device's screen side by side), **split view across devices**, **another
> session** of a device that is open, **Copy all** and logs saved **in colour** (HTML,
> ANSI, RTF and more), `ls` in colour, a File Transfer page (Files before) that gives the lists the room, Apps in
> columns, toolbars that fit, new toasts, a new icon, and one settings API for a program
> that holds ADB Central. A program that used TurboADB
> changes its names (`turboadb` → `adbcentral`); the
> [changelog](https://github.com/NVNKENNEDY/adbcentral/blob/main/CHANGELOG.md) lists them.

ADB Central wraps `adb` and `scrcpy` so you don't have to remember their flags. The
same engine powers all three front-ends, so **every feature below works three
ways** — click it in the GUI, run it as a one-line CLI command, or call it from
Python. `adb` and `scrcpy` install themselves on the first run (through winget on
Windows), so there is nothing else to install. It drives
devices on *another* machine's adb server (handy over RDP / in a lab), and knows
the quirks of Android Automotive head units.

The rest of this README is a hands-on guide: for each feature you get the **GUI**
steps, the **CLI** command, and the **Python** call.

## Contents

- [Install](#install)
- [First, target a device](#first-target-a-device) — the `-s` / config every command needs
- [The app at a glance](#the-app-at-a-glance) — tab row, sessions, device pages, layout, themes
- **Feature guide**
  - [Interactive shell](#interactive-shell) · [Logcat](#logcat) · [File transfer](#file-transfer-pushpull) · [Apps](#apps)
  - [Device controls](#device-controls): [keys](#keys--input) · [media & connectivity](#media--connectivity) · [screen & launchers](#screen--app-launchers) · [keyboard](#on-screen-keyboard)
  - [Mirroring (scrcpy)](#mirroring-scrcpy) · [Screenshots & recording](#screenshots--recording)
  - [Telephony](#telephony) · [Root & mount](#root--mount) · [Reboot](#reboot) · [Device info](#device-info)
  - [Remote devices](#remote-devices) · [Share devices (serve)](#share-devices-serve) · [Deploy serve over WinRM](#deploy-serve-over-winrm)
  - [Keep things up to date](#keep-things-up-to-date)
- [CLI cheatsheet](#cli-cheatsheet) — full [CLI reference](https://github.com/NVNKENNEDY/adbcentral/blob/main/CLI.md)
- [Python API notes](#python-api-notes): [adb ends with your program](#adb-ends-with-your-program) · [cancel and timeouts](#cancel-and-timeouts) · [non-English Windows](#output-on-a-non-english-windows) · [device problems](#device-problems) · [waiting for a boot](#waiting-for-a-boot) · [UI tree](#ui-tree)
- [Embedding in your own program](#embedding-in-your-own-program) — ADB Central inside a PySide6, PyQt5, Delphi or C# window, driven by its API
- [Android Automotive / IVI tips](#android-automotive--ivi-tips)
- [Build from source](#build-from-source)
- [Community](#community)
- [License](#license)

## Install

Pick whichever fits — both give you the full GUI.

### A · Windows app — no Python needed

1. Download **`ADBCentral-1.3.0-win64.zip`** from the
   **[latest GitHub Release](https://github.com/NVNKENNEDY/adbcentral/releases/latest)**
   (also linked from the [website](https://nvnkennedy.github.io/adbcentral/)), and unzip it
   into a folder of its own.
2. Double-click `ADBCentral.exe` in it. The first run installs `adb` and `scrcpy` through
   winget, with no administrator prompt, and it adds a desktop shortcut. From then on
   ADB Central keeps them at their newest releases by itself, once a day.

### B · With pip — CLI, Python API, and GUI

ADB Central is on PyPI:

```bash
pip install adbcentral
```

On Windows this already includes the app: the package carries the same
executable (which is why the download is about 37 MB), so `adbcentral-gui` starts
it even without PySide6 (from a copy in `~/.adbcentral/gui`, so an upgrade can
replace the packaged file). To run the GUI from the Python code instead — on
Linux or macOS, for example — add the GUI extra:

```bash
pip install "adbcentral[gui]"
```

Each [GitHub Release](https://github.com/NVNKENNEDY/adbcentral/releases/latest) has
the same wheel too.

Then use any of: `adbcentral-gui` (the app), `adbcentral <command>` (the CLI), or
`import adbcentral` (the API). The other optional extras go in the same place:
`winrm` for the remote 'serve' deploy over WinRM, and `all` for GUI + WinRM support.

Upgrade any time with `adbcentral self-update`.

`adb` and `scrcpy` install themselves on first use, so they never need to be on your
PATH: on Windows through winget (without winget, into `~/.adbcentral/tools`), and adb
into `~/.adbcentral/tools` on macOS and x86-64 Linux. Elsewhere, and for scrcpy on
macOS and Linux, install them with the system's package manager; ADB Central finds
them on PATH.

## First, target a device

Everything operates on one device. How you point at it is the only thing that
changes between local, network, and remote.

**In the GUI** — click **New session → Connect to a device…** (or **Connect a device** on
the start page) and choose how it is connected: **USB**, **Network** (IP and port)
or **Remote** (a device on another PC's adb server). Attached devices also show
live under **Connected** in the session tree; double-click one to open it in a tab.
**New session → Discover Wi-Fi devices** and **Pair device** find and pair
wireless-debugging devices (Android 11+), and a USB device can switch itself to
Wi-Fi with **More ▾ → Go wireless (USB → Wi-Fi)**. **Quick connect** at the right
of the tab row finds a saved target as you type, or connects to a host you type.

**CLI** — list first, then pass `-s`:

```bash
adbcentral devices                                  # what's attached here
adbcentral -s R5CT30ABCDE info                  # a USB serial
adbcentral -s 192.168.1.50:5555 info                # a network device
adbcentral connect 192.168.1.50:5555                # adb connect first if needed
adbcentral -s SERIAL wireless                       # USB device -> Wi-Fi adb in one step
adbcentral discover                                 # find wireless-debugging devices
adbcentral --adb-host lab-pc-01 devices             # devices on ANOTHER pc's server
adbcentral --adb-host lab-pc-01 -s DEVICE info      # …and drive one of them
```

**Python** — build an `ADBConfig`, then `connect()`:

```python
from adbcentral import ADBHandler, ADBConfig

# USB (omit serial if it's the only device)
dev = ADBHandler(ADBConfig(serial="R5CT30ABCDE"))

# network device
dev = ADBHandler(ADBConfig(host="192.168.1.50", port=5555))

# a device on a remote machine's adb server
dev = ADBHandler(ADBConfig(adb_server_host="lab-pc-01", adb_server_port=5037,
                           serial="DEVICE"))
dev.connect()
```

Pass `safe=True` to the handler (the GUI does) to get an `OperationResult` back
instead of an exception on failure — handy when you don't want one bad call to
abort a run.

## The app at a glance

- **Menu bar and tab row** — the menus, and under them one row:
  **New session** (connect a device, save a target,
  discover Wi-Fi devices, pair, restart the ADB server), the device tabs, **Quick connect** and
  **⛶**. **F11** (or **⛶**) leaves only the device tabs and their pages until you
  press it again. Everything else is in the menus: **Device** (screen, screenshot,
  **Split pages**, **Run a command on ALL devices…**, share this PC's devices,
  deploy `serve`), **Tools** (updates, adb & scrcpy, settings), and the ADB server
  chip in the status bar opens the server's menu.
- **Closing ADB Central closes ADB and scrcpy** — any mirror window it opened is
  closed and the adb server it started is stopped, so nothing keeps the device
  busy after you quit. A server it did not start (Android Studio's, a
  script's) or one shared with other machines (`adbcentral serve`) is left
  alone, and **Settings → Startup** turns this off (separate mirror windows
  then stay open too).
- **Session tree** — **Pinned** sessions first (the pin at a row's right end, or
  right-click → **Pin**; one click opens them, or goes to the open tab), then the **Other saved** ones,
  **Connected** devices that are not saved yet and **Recent** sessions. Each row
  shows its state as a dot, and under its name where it is and whether it is
  connected. Every branch opens and closes. One device is one entry. Every device you connect
  is saved as a target automatically (named after the device; turn
  this off in **Settings → Startup**); right-click a target → **Move to folder** to
  sort targets into folders. A click on the handle between the tree and
  the page (or Ctrl+B, or **View → Sessions**) hides and shows the tree, and it stays as
  you left it, also after a restart. In a window too narrow for both, the tree opens
  over the page.
- **Device tabs** — a tab's icon says what the device is (phone, head unit,
  tablet, TV, emulator, terminal session) with a dot for its state. Its pages are
  listed down the left edge, under **Pages**: **Terminal**, **Logcat**,
  **Transfer**, **Remote**, **Apps** and **Phone**, plus **IVI Displays** on
  cars (**Displays** on other multi-display devices). A head unit opens without its
  **Phone** page; **More ▾ → Phone page** shows it. Below them
  are the device's **Actions**, round buttons: **Screen** opens Remote Control and starts the
  screen; **Split ▾** puts Terminal, Remote Control, File Transfer and Logcat side by
  side, stacked or in a grid; **Reboot ▾**; **More ▾** holds **New Transfer tab**, **New
  terminal session**, the screen in a separate window, **Device health…**, **Build
  details…**, **Go wireless (USB → Wi-Fi)**, **Capture bugreport…** and **Root and mount**
  (plus **Phone page** on a head unit).
- **Sessions side by side** — right-click a device tab → **Show side by side**: up to four
  sessions share the **Pinned** tab, each in a cell with its name, its pages as icons and
  **More** (⋯). The session goes on running as it is. ⛶ in a cell's head (or a double-click
  there) lets it fill the tab, the pin takes it back to a tab; **Ctrl+1** to **Ctrl+4** go to
  a cell, and a double-click on a divider evens the cells out. Sessions opened again go back
  to their cells. In less room than about 1500 x 820 the same sessions are ordinary tabs;
  **View → Layout → Sessions side by side** (also in **Settings → Appearance**) changes that
  to never or always. To see single pages together instead, use **Split ▾**. (The pin in the
  session tree is another one: it marks a favourite.)
- **Layout** — **View → Layout → Standard** shows each page and action with its name;
  **Compact** shows icons only and slims every row. At 1366 × 768 a terminal shows
  33 rows × 153 columns under the Quick row (Compact 33 × 163).
- **Device type** — ADB Central detects Android Automotive, an infotainment head
  unit, TV, watch, tablet or phone; the device tab's icon shows it, and `adbcentral
  info` / `device_kind()` report it. Cars get their screen's sound as car playback and
  the **IVI Displays** page.
- **Themes** — **Black** (the default) and **White**: white text and vivid colours
  on a black page, or near-black text on a white one. **View → Toggle dark / light theme** (or the theme button) switches
  between them; the **Themes** menu and **Settings → Appearance** pick one directly.
- **Notifications** — every action shows in the status bar and a small toast;
  errors show a red popup with a sound and a **Copy** button. A toast shows all
  of its text: beyond the window's height it scrolls inside the toast. The status bar
  is coloured by state: a green **Connected**, a red **Error** or amber
  **Warning** banner, and chips for the ADB server (click: its menu), the devices
  (click: the session tree) and the version (click: check for updates). The log panel
  (**View → Log**) filters
  Normal, Verbose, Warnings + Errors or Errors only.
- **Latest** — the log, Logcat and the terminals follow their newest line. Scroll
  up to read and they stay put while lines keep coming; **↓ Latest** (it shows how
  many came meanwhile), Ctrl+End or scrolling back down follows again.
- **Settings** — Appearance (terminal font, Android shell on a device terminal),
  Tools (adb / scrcpy paths), scrcpy (screen renderer, keep awake, screen off,
  audio), Logcat, Themes and Startup.
- **Menu bar** — File (new target, save output, export / import saved targets),
  View (layout, theme, log panel), Themes, Device (including **Run a command
  on ALL devices…**), Tools and Help.

---

# Feature guide

## Interactive shell

A real terminal, not a one-shot: history, `Tab` completion (as bash's: one Tab on
a word begun completes as far as the choices agree and lists them), copy/paste, and a
**Stop** button that actually stops a runaway command like `logcat`. The Android
shell runs on a device terminal (`adb shell -t -t`), so the device prints its own
prompt, output such as `ping`, `logcat | grep` or a `sed` pipeline shows as it
comes, programs that ask for input (`read`, `su`) work, and `ls` fits its columns
to the window. **Stop** (or Ctrl+C) sends a real Ctrl+C: `ping` prints its
summary and you stay in the same shell (a program that answers it, such as
`sqlite3`, keeps running). A command that ignores it is ended by reopening the
shell in the same folder after 3 s, or at once when you press Stop again;
**Restart shell** always opens a fresh one. Full-screen programs such as
`top`, `vi` and `less` redraw in place and get every key.

If the device or adb gives no terminal (an old adb, a locked-down build),
ADB Central falls back to plain pipes and draws the prompt itself; there Stop always
reopens the shell, keeping your folder. **Settings → Terminal → Android shell**
turns the device terminal off.

**In the GUI** — open a device → **Terminal** → start typing. A framed intro at
the top names ADB Central and the session: USB, Wi-Fi or remote, the device, its
Android version and CPU, and its serial or address, in colour. Right-click for Copy / Paste / **Send key** / **Save full output
to file…**; **Stop** (or Ctrl+C) halts whatever is running. **A−** / **A+** (or
Ctrl + mouse wheel) resize every terminal together (12 pt by default).

The **Quick** row above the Android shell runs a command with one click (`getprop`,
`logcat -d -t 200`, `dumpsys activity top`, `df -h`, `ps -A`, `ip addr`). The pencil edits
the list, × hides the row; the flash in the toolbar has the same commands and shows the
row again. A command is run only at the shell's prompt, and what you were typing stays.

The **Android / PowerShell / CMD** switcher at the left of the terminal's toolbar opens
PowerShell or Command Prompt on this PC, with ADB Central's `adb` first on PATH and
`ANDROID_SERIAL` set to the device. They behave like a normal console: Python,
Node, Git, `where` and programs in the current folder all work, and output such
as `ping` or a Python script shows as it comes (`adb logcat | findstr word`
too). **Stop** (or Ctrl+C) presses a real Ctrl+C in the shell: `ping` prints
its summary, a script or batch file stops as in a console window, and the shell
keeps its folder and variables. A program that answers the Ctrl+C (a `python`
or `node` prompt showing KeyboardInterrupt) keeps running. A command that
ignores Ctrl+C has its processes ended, and the shell stays; only one that
still won't end, or a shell that is still waiting for an answer three seconds
later (`pause`, `Read-Host`, a `-Confirm` question — Stop never answers for
you), gets a fresh shell in the same folder, at once when you press Stop
again. Stop also drops the lines of a paste that have not run yet. At an idle
prompt Ctrl+C just starts a new line. Inside an `adb shell` typed there, Stop
sends Ctrl+C to the device instead: only the device command stops and you stay
in adb shell. If that command ignores it, Stop again reopens adb shell in the
same device folder.

Need a second terminal on the same device? **More ▾ → New terminal session**,
or right-click **Terminal** in the page list, opens another terminal page with its
own Android shell, PowerShell and Command Prompt.

**CLI** — one-shot commands (everything after `--` goes to the device):

```bash
adbcentral -s SERIAL shell -- getprop ro.build.version.release
adbcentral -s SERIAL shell --su -- "cat /data/misc/file"   # as root, through su
```

**Python** — `shell()` for one-shots, `open_shell()` for an interactive session:

```python
import time

r = dev.shell("getprop ro.product.model")
print(r.stdout, r.exit_code, r.ok)

sess = dev.open_shell()          # persistent ShellSession
sess.send("ls /sdcard\n")
time.sleep(0.5)                  # read() never waits: it returns what has arrived
print(sess.read())
sess.close()
```

## Logcat

Filter by level, tag, app, or live regex; pause/clear; save the **complete** log
(even under a flood, or while the tab is hidden, the on-screen view trims to stay
responsive, but every line is kept on disk). So that an unattended capture can't
fill the disk, each capture's history file (and each terminal's) is kept under
1 GB: once it is full its oldest half goes (sooner while the disk is nearly
full), and a save starts with a line saying what was dropped.
`"history_limit_mb"` in `~/.adbcentral/settings.json` changes the limit (`0`:
none).

**In the GUI** — **Logcat** page → pick the level and how much history to include
(**Live from now**, **Last 1,000 + live**, …), optionally **Tag(s)** (exact,
comma-separated), an **App** (package name or PID, Android 7+), a live **Filter**
regex or a **Highlight** pattern such as `error|anr` → **Start**. The Filter
ignores case unless **Aa** is on, matches text that isn't a valid regex (or a
pattern that would take too long to search a long line) as plain text, and
searches the whole capture, not just what is on screen. Changing Tag,
Level or App restarts a running capture where it left off, and a live capture
resumes by itself after a reboot, an ADB restart or a reconnect. **Crashes** is
a one-click preset, **Pause** / **Clear** do what they say, and **Save…** writes
everything captured.

**CLI**:

```bash
adbcentral -s SERIAL logcat --tag ActivityManager --priority W
adbcentral -s SERIAL logcat --match "ANR|FATAL" --save crash.log
adbcentral -s SERIAL logcat --dump                  # dump current buffer and exit
adbcentral -s SERIAL logcat-clear                   # clear the buffers
```

**Python** — `logcat()` streams via an `on_line` callback (and tees to a file);
`iter_lines()` is a plain generator if you'd rather loop:

```python
dev.logcat(tag="ActivityManager", match="ANR", on_line=print, save_to="crash.log")

for line in dev.iter_lines(["logcat", "-v", "threadtime"]):
    if "FATAL" in line:
        break
```

## File transfer (push/pull)

**In the GUI** — the **File Transfer** page (**Transfer** in the page list): **This PC** on one side, **Device** on the other.
Select files and press **Push** or **Pull**, or drag and drop between the panes
(also from Explorer). Both panes have **New folder**, **New file**, **Open**,
**Edit** (F4, a built-in editor), **Copy** / **Paste**, **Rename** (F2) and
**Delete**, plus quick folders such as Downloads and `/sdcard`.

**Double-click** a file (or press **Enter**) to open it in its app on this PC:
pictures in Photos, videos in Media Player, text in Notepad, or any app you pick
with **Open with…**. A device file opens as a copy, and each time you save it in
that app it goes back to the device, keeping its permissions (ADB Central asks
first if the device file changed meanwhile). Programs are never started from
here; scripts and text files no app opens go to the built-in editor, which
asks the same before it saves over a device file that changed since you
opened it.

Selecting works like a file manager: drag beside the names for a block of files,
**Ctrl+A** for all of them, **Enter** to open, **Backspace** to go up,
**Ctrl+Shift+N** for a new folder. On Windows **Delete** moves local files to the
Recycle Bin and **Shift+Delete** deletes them for good; device files always go
for good. Each pane shows what it holds and what is selected. A PC file or
folder whose name ends in a dot or a space (made by WSL, Git Bash or a Linux
drive) is left alone, with a message saying why: Windows cannot address it by
its path. When the device refuses a change, ADB Central offers **adb root**, **adb
disable-verity** and **adb remount** and retries afterwards (see Root & mount).

The **Transfers** panel under the panes follows every copy: an overall bar with
the files and bytes done, the speed and the time left, and under **Details** a
row per file with its size, progress, speed and adb's exact error if it
failed. **Retry failed**, **Clear finished** and **Copy** / **Save report…**
are in its menu; right-click a row to retry it or open its folder.

To browse two folders at once, press **New tab** (or **Ctrl+Shift+T**). The
new Transfer tab starts in the same folders and has its own selection and
transfers. You can open up to eight, and split view shows two side by side.
Rows show the system's own file icons.

**CLI**:

```bash
adbcentral -s SERIAL push app.apk /data/local/tmp/
adbcentral -s SERIAL pull /sdcard/Download/log.txt .
```

**Python**:

```python
dev.push("app.apk", "/data/local/tmp/")
dev.pull("/sdcard/Download/log.txt", "log.txt")
```

## Apps

List, install (single or split APKs), uninstall, clear data, start/stop.

**In the GUI** — **Apps** page: **Install APK(s)…**, or filter the package list
(**Third-party only**) and select one for **Start**, **Stop**, **Clear data** or
**Uninstall**.

**CLI**:

```bash
adbcentral -s SERIAL packages --third-party
adbcentral -s SERIAL install app.apk --grant            # grant all permissions
adbcentral -s SERIAL install base.apk split_config.apk  # split install
adbcentral -s SERIAL uninstall com.example.app
adbcentral -s SERIAL clear com.example.app              # wipe app data
adbcentral -s SERIAL start com.example.app
adbcentral -s SERIAL stop com.example.app
```

**Python**:

```python
for pkg in dev.list_packages(third_party=True):
    print(pkg)
dev.install("app.apk", grant_perms=True)
dev.install_multiple(["base.apk", "split_config.apk"])
dev.uninstall("com.example.app")
dev.clear_app("com.example.app")
dev.start_app("com.example.app")
dev.stop_app("com.example.app")
```

## Device controls

The **Remote Control** page has a **Device controls** panel beside the screen with
one-click actions. Each is also a CLI command and an API call.

### Keys & input

**GUI** — Device controls → **Navigation** (Back, Home, Recents, Power,
Notifications, Settings).

```bash
adbcentral -s SERIAL key home          # back, home, recents, power, notifications…
adbcentral -s SERIAL scroll down       # up | down | left | right
adbcentral -s SERIAL tap                # tap the centre of the screen
```

```python
dev.keyevent("home")
dev.scroll("down")
dev.tap_center()
```

### Rapid taps (soak and stress testing)

Thousands of taps on one point, as one loop **on the device** — no tap waits for
the PC. With `--method events` (what `auto` picks when the adb shell may write to
the touchscreen) the taps go straight to the touch device and run several times
faster than `input tap`, which starts a JVM per tap. `--rate` caps taps per
second, and `--duration` taps for a while instead of counting.

**GUI** — not in the GUI: this is a command-line and API tool.

```bash
adbcentral -s SERIAL tap-burst 540 1200 --count 5000
adbcentral -s SERIAL tap-burst 540 1200 --rate 20 --duration 60
adbcentral -s SERIAL touch-device        # which touchscreen, and may the shell write to it?
```

```python
report = dev.tap_burst(540, 1200, count=5000)          # {'method': 'events', 'taps': 5000, …}
dev.tap_burst(540, 1200, rate=20, duration=60, on_progress=print)
dev.touch_device()
```

### Media & connectivity

**GUI** — Device controls → **Media & volume** and **Quick settings** (Wi-Fi,
Bluetooth, Mobile data, Airplane mode, Hotspot, each with On and Off).
Wi-Fi's **Connect** joins a known network with one click (**Add a network…**
keeps its name in the settings and its password in Windows Credential Manager;
the password goes to the device on adb's input, never on a command line or into
the log). Bluetooth's **Connect** switches it on and opens its page, where a
paired device connects with one tap. The hotspot is the device's own, as set
up on it.

```bash
adbcentral -s SERIAL media play-pause   # previous | next | play-pause
adbcentral -s SERIAL wifi on            # on | off
adbcentral -s SERIAL bluetooth off
adbcentral -s SERIAL airplane on
adbcentral -s SERIAL hotspot on         # best-effort (see IVI tips)
```

```python
dev.media("play-pause")
dev.connect_wifi("Office", password)    # "connected to Office"
dev.set_wifi(True)
dev.set_bluetooth(False)
dev.set_airplane(True)
dev.set_hotspot(True)
```

### Screen & app launchers

**GUI** — Device controls → **Screen & power** and **Apps & web** (a URL or
search box plus Browser, YouTube, Spotify, Maps, App store, Gallery, Calculator
and Camera tiles, and shortcuts of your own: **Add**, then right-click one to
edit or remove it). A tile opens the device's own app: the App store is Play,
else another app store, and never a web page; YouTube, Spotify and Maps open
their app, else the web in the device's browser. A device that has none (a head
unit whose app store has a name of its own) is asked about once: you pick the app,
ADB Central keeps it for that device model, and a right-click on the tile changes
or forgets it.

```bash
adbcentral -s SERIAL screen off         # on | off
adbcentral -s SERIAL settings           # open the Settings app
adbcentral -s SERIAL open https://maps.google.com
adbcentral -s SERIAL search "nearest charger"
adbcentral -s SERIAL camera             # also: gallery, calculator
```

```python
dev.screen_off()
dev.open_settings()
dev.open_url("https://maps.google.com")
dev.web_search("nearest charger")
dev.open_camera()        # open_gallery(), open_calculator()
```

### On-screen keyboard

Type into the focused field (useful when the unit has no soft keyboard).

**GUI** — Device controls → **Keyboard**: type, then **Send** (Enter, Backspace,
Space, Tab, Esc and Search keys are next to it). While the screen is showing you
can also click it and type on your PC keyboard, or use **Options → Type or paste
text…**.

```bash
adbcentral -s SERIAL text "hello world"
adbcentral -s SERIAL key enter
```

```python
dev.input_text("hello world")
dev.keyevent("enter")
```

## Mirroring (scrcpy)

Mirror in its own window or embedded in the tab, also through a remote adb
server. ADB Central starts scrcpy as it runs when you start it by hand: scrcpy's
own video, renderer and audio defaults. It adds only the device's serial, the
display you picked (none for the default display), the window flags that let
it place an embedded screen (`--window-title`, `--window-borderless`,
`--window-x/-y`, and `--raw-key-events` so digits and punctuation typed into an
embedded window reach the device)
and the audio below. Every start says in the log which scrcpy and adb run and
the audio options it gave scrcpy. A start that fails is tried once more with
the very same command, then scrcpy's own error is shown.

**GUI** — open **Remote Control**, pick a display, then press **Start screen**
to show it in the tab or **Open in separate window** (**Screen** under **Actions**
does the same from any page). Click the screen and type on your PC keyboard.
The toolbar also has **Stop screen**, **Screenshot**, **Record**, **Audio on / off**,
**Options**, **Maximize view** and **Hide controls** (hides the controls without
stopping the screen; it works while maximized too). The controls sit beside the screen or in a strip below it,
whichever shows the screen larger for your window and the screen's shape.

**Zoom**: the zoom buttons and menu (Fit, Fill, Actual pixels, 200 % to 400 %), or
**Ctrl + mouse wheel** over the screen, which zooms where the pointer is. Move a zoomed
picture with **Ctrl + drag** (or a middle-button drag around it), with the wheel around
it, or with its scroll bars. Clicks and touches still land in the right place on the
device. While Ctrl is held over the screen the mouse is ADB Central's, so scrcpy's own
Ctrl + drag (a pinch on the device) works in a separate window.

The display picker lists every display by number, name and size (for example
`Display 2 · Instrument cluster · 1920x720`) as soon as the device connects.
ADB Central asks Android over adb for them, so connecting never starts scrcpy.
**Options** holds audio forwarding, software rendering (`--render-driver=software`,
only when ticked: for a PC with no usable graphics), the keyboard mode (Standard
SDK or UHID hardware keyboard), **Device camera** with Back / Front — the device's
own camera instead of its screen, needing scrcpy 2.2+ and Android 12+ — **Manage
displays…** and **All displays**. **Audio** is on or off (the speaker button, or
Options): on a head unit (Android Automotive, or an infotainment head unit) the
device's sound is forwarded as **car playback**, exactly `--audio-source=playback
--audio-dup --require-audio`, as head units are started by hand; on any other
device scrcpy forwards it by default (no audio option); off is `--no-audio`.
Changing it while the screen runs starts the screen again by itself, in place.
Audio needs Android 11+. An embedded screen that reaches the device but stays
black is started again once; its scrcpy log is kept in `~/.adbcentral/logs`.

**All displays at once** — cars, and any device with several displays, get an
**IVI Displays** page (**Displays** on other devices) that shows every display
side by side, each controllable with its own Start / Stop, Separate window,
screenshot and Record. Every display starts stopped: opening the page (or
**Options → All displays**), a rescan and a newly found display never start
one, and a display you stopped stays stopped. Start the ones you need, or press
**Start all** to start them one after another (it keeps going if you switch to
another tab; **Stop all** ends it). **Start all**, **Stop all** and **Rescan** are
at the top, and **Maximize** on a display shows only that one (**Restore** or
Esc brings the grid back). Each
display has its own Back, Home, Recents, volume, mute, power and screenshot
buttons, sent to that display.

**When scrcpy won't run** — some builds can't run scrcpy at all. **Settings →
scrcpy → Screen renderer → ADB screencap** (or **Options → Renderer** on one
screen) shows the device through `adb screencap` instead: it finds the display
through `dumpsys display`, streams frames over one adb connection (a few frames a
second), and still supports tap, drag, long-press, scrolling and typing.
With it, **Record** records on the device with `screenrecord`, so it works without scrcpy too.

**CLI**:

```bash
adbcentral -s SERIAL scrcpy                     # scrcpy's own defaults, as by hand
adbcentral -s SERIAL scrcpy --automotive-audio  # a head unit's car playback
adbcentral -s SERIAL scrcpy --max-size 1280 --bit-rate 8M   # only when you ask
adbcentral -s SERIAL scrcpy --video-source camera --camera-facing front
```

**Python**:

```python
from adbcentral import ScrcpyOptions
sess = dev.mirror(ScrcpyOptions(max_size=1280, bit_rate="8M"))
sess.wait()          # blocks until the scrcpy window closes
```

## Screenshots & recording

**GUI** — **Screenshot** and **Record** above the device's screen in **Remote
Control** (**More ▾ → Screenshot** takes one from any page).
Recording is scrcpy's own `--record`: Record starts the screen again with
`--record <file>.mp4` (video and sound in one MP4, as scrcpy records; with no
screen running it starts the screen recording), and **Stop recording** closes
that scrcpy, so the MP4 is finished, and starts the screen again without it.
While it records, a red line above the picture shows the running time and the
file, with **Stop and save**.
One scrcpy, one encoder on the device. With the ADB screencap renderer the
device records instead (`screenrecord`, no sound). Closing ADB Central while
a recording runs or is still being saved waits for it: a dialog names the
file, and **Close without saving** is the way out.

**CLI**:

```bash
adbcentral -s SERIAL screenshot shot.png
adbcentral -s SERIAL record clip.mp4 --time-limit 20 --size 1280x720
```

**Python**:

```python
dev.screenshot("shot.png")
dev.screen_record("clip.mp4", time_limit=20, size="1280x720")
```

> The CLI `record` command and `screen_record()` use device-side `screenrecord`
> and pull the file back, so they work over RDP without a video tunnel. Given a
> folder instead of a file, they save `recording-DATE-TIME.mp4` there.

## Telephony

**GUI** — open a device and pick its **Phone** page (on a head unit, **More ▾ → Phone
page** shows it first). Calls and messages load the first time you open the page,
never while connecting.

- **Dialler** — type or paste a number, or use the keypad (hold **0** for **+**).
  **Call** places the call, **End** hangs up or rejects (while the pill shows
  **Idle** it sends nothing: with no call Android takes the End key for the
  power button), **Answer** picks up a ringing call, and **Open in dialler**
  (or **Enter** in the number field) only opens the device dialler
  pre-filled. The toolbar pill shows **Idle**,
  **Ringing** or **In call**, **No telephony** on devices without it (e.g. IVI
  head units), or **Checking…** while the device does not answer (it is
  rebooting or unplugged): the page keeps asking and loads again once the
  device is back. **Refresh** reloads the call state, calls and messages.
- **Recent calls** — incoming, outgoing, missed and rejected calls with their
  time and duration. Double-click a call or press **Call back** to put its number
  in the dialler (it never calls by itself); **Message** starts a message to it.
- **Messages** — received and sent SMS with a one-line preview. Select one to
  address a reply, type under **New message** and press **Compose in Messages**:
  the device's Messages app opens with the draft, and you press Send there.

If the device refuses access to its call log or messages, the list says so in
place of the rows and the log gets one warning.

**Head units and other devices without a phone** — the page first checks what the
device has, so nothing shows as an error. Without telephony the pill shows a grey
**No telephony**; without a call log or SMS store the lists say so; and when no
standard phone app exists, Call, Open in dialler and Compose are disabled. If the
device has its own phone app (a customised head unit's Bluetooth phone, for
example), an **Open …** button starts it.

**CLI**:

```bash
adbcentral -s SERIAL dial 1800123456        # open the dialler pre-filled
adbcentral -s SERIAL call 1800123456        # place the call
adbcentral -s SERIAL answer
adbcentral -s SERIAL end-call
adbcentral -s SERIAL call-log --limit 20
adbcentral -s SERIAL sms --limit 20
adbcentral -s SERIAL send-sms 1800123456 "on my way"
adbcentral -s SERIAL phone-support          # telephony + dialler / call / SMS apps
```

**Python**:

```python
dev.dial("1800123456"); dev.call("1800123456")
dev.answer_call(); dev.end_call()
for c in dev.call_log(20): print(c)
for m in dev.sms_list(20): print(m)
dev.send_sms("1800123456", "on my way")
print(dev.phone_support())  # which dialler / SMS / phone apps exist (calls no one)
```

## Root & mount

For rooted / engineering builds.

**GUI** — **More ▾ → Root and mount** (the last of the device's actions).
After `adb root` or `adb unroot` (from that menu, or typed in PowerShell or
Command Prompt) every terminal follows: the Android shell reconnects with the new
prompt (`#` as root), and a PowerShell or CMD tab that was inside `adb shell`
opens it again in the same folder.

When File Transfer can't change a device file (permission denied or a read-only
file system), it asks which of **adb root**, **adb disable-verity** and **adb
remount** to run, runs them with any reboot they need, and then retries. **More
▾ → Root and mount → Make files writable…** opens the same choices at any time.

**CLI**:

```bash
adbcentral -s SERIAL root            # restart adbd as root  (unroot to undo)
adbcentral -s SERIAL remount         # adb remount
adbcentral -s SERIAL mount-rw        # mount -o remount,rw /
adbcentral -s SERIAL disable-verity --reboot  # then sync and reboot to apply it
adbcentral -s SERIAL access          # root, build type, verity, bootloader
adbcentral -s SERIAL make-writable   # root + remount, rebooting when needed
```

**Python**:

```python
dev.root(); dev.unroot()
dev.remount(); dev.mount_rw()
dev.disable_verity(); dev.enable_verity()
dev.session_state()                        # {'root': False, 'verity': 'enforcing', 'boot_id': …}
dev.access_status()                        # {'root': True, 'verity': 'enforcing', …}
dev.make_writable(disable_verity=True)     # root, disable-verity, reboot, root, remount
```

## Reboot

**GUI** — **Reboot ▾** (System / Recovery / Bootloader / Sideload — the risky
ones warn first, doubly so on automotive).

```bash
adbcentral -s SERIAL reboot
adbcentral -s SERIAL reboot recovery       # recovery | bootloader | sideload
```

```python
dev.reboot()
dev.reboot("recovery")
```

## Device info

**GUI** — the Android terminal's intro shows the connection (USB, Wi-Fi or remote),
the device's make and model, its Android version and CPU ("automotive" on a car) and
its serial or address. **More ▾ → Device health…**
and **Build details…** show the rest, and **Battery** is in Device controls →
Screen & power.

```bash
adbcentral -s SERIAL info --json      # includes kind, kind_label, display_size, telephony
adbcentral -s SERIAL build-info
adbcentral -s SERIAL battery
adbcentral -s SERIAL health           # battery, temperature, memory, CPU, uptime
adbcentral -s SERIAL bugreport        # save a full bug report zip
```

```python
d = dev.device_info()    # dict: manufacturer, model, android_version, sdk, abi, automotive, kind…
print(d["model"], d["android_version"], d["kind_label"])
kind = dev.device_kind() # {"kind": "phone" | "tablet" | "tv" | "watch" | "automotive" | "headunit", …}
print(kind["label"], "because", kind["reason"])
print(dev.battery())     # raw dumpsys battery text
print(dev.health())      # dict: battery, temperature, memory, CPU, uptime
```

The device type comes from the device itself: Android Automotive OS reports the
`android.hardware.type.automotive` feature (or `automotive` in
`ro.build.characteristics`); an infotainment head unit running ordinary Android
has no telephony feature and a natively landscape display; TVs, watches and
tablets report their own feature or characteristic. Both car kinds set
`automotive`, which gives a screen's sound as car playback in the GUI.

## Remote devices

Drive a device that's plugged into a **different** machine, over its adb server —
exactly what you want for a lab unit reached by RDP. Add `--adb-host` to any CLI
command, or set `adb_server_host` in the config. (The host machine has to be
sharing its adb server — see the next two sections.)

```bash
adbcentral --adb-host lab-pc-01 devices
adbcentral --adb-host lab-pc-01 -s DEVICE shell -- pm list packages
adbcentral --adb-host lab-pc-01 -s DEVICE scrcpy --max-size 1280
```

```python
dev = ADBHandler(ADBConfig(adb_server_host="lab-pc-01", serial="DEVICE"))
dev.connect()
```

## Share devices (serve)

Turn the machine a device is plugged into a host others can reach.

**GUI** — **Device → Share this PC's devices over the network…** (also in the menu
of the ADB server chip in the status bar): **Start once** or **Start + run at
login**; opening the firewall needs Administrator, and sharing ends on a warning
when the firewall may keep other machines out. **Device → Stop sharing & remove
auto-start** undoes it; removing the SYSTEM startup task
needs Administrator too, and ADB Central says so when that task is still
installed.

**CLI**:

```bash
adbcentral serve                    # start the shared server + open the firewall
adbcentral serve --startup-task     # …and keep it running headless across reboots
adbcentral serve --uninstall-startup
```

**Python**:

```python
from adbcentral.devices import start_shared_server, open_firewall, install_serve_task
print(start_shared_server())
print(open_firewall((5037, "27184-27199")))
install_serve_task()              # SYSTEM startup task, headless
```

The shared adb server has no password: anyone who can reach the port can control
the devices. The firewall rules therefore apply on **Domain and Private networks
only**: on a network Windows calls Public (a café or hotel Wi-Fi) nobody can
connect until you make that network Private (the status line names it).
`open_firewall(..., remote_ip="localsubnet")` narrows the rules further;
`profiles="any"` opens them everywhere. Stopping sharing deletes the rules again.
The startup task signs in to devices with your own adb key too, so devices you
already use need no new authorization. It runs as SYSTEM, so an adb that other
accounts could change (the downloaded one in `~/.adbcentral/tools`) is copied to
`Program Files\ADBCentral\adb`, where only administrators can change it, and the
task runs that copy; `serve --startup-task` warns when the Python it runs can
be changed without administrator rights.

## Deploy serve over WinRM

Push `serve` onto remote Windows hosts **from your machine** — one host or a whole
fleet — without logging into each. Uses pywinrm/NTLM, so domain credentials work
over plain WinRM.

**GUI** — **Device → Deploy ‘serve’ to remote machines (WinRM)…** (or **Deploy to
remote machine(s) (RDP / WinRM)…** in the ADB server chip's menu): enter
the host(s) + admin credentials, **Test connection**, then **Deploy**.

**CLI**:

```bash
adbcentral deploy-serve lab-pc-01 lab-pc-02 -u "DOMAIN\user"
adbcentral deploy-serve lab-pc-01 -u "DOMAIN\user" --test   # just check WinRM first
adbcentral deploy-serve lab-pc-01 -u "DOMAIN\user" --password-stdin < pw.txt  # never in argv
```

**Python**:

```python
from adbcentral.remote_deploy import deploy_serve
deploy_serve(["lab-pc-01", "lab-pc-02"], "DOMAIN\\user", "password",
             on_status=print)
```

> Each target needs WinRM enabled (`Enable-PSRemoting -Force` once), your account a
> local admin, and Python installed there for all users; the deploy installs or updates
> ADB Central there with pip (unless `--no-update`). A target without internet access gets
> the copy of your PC, sent over the same WinRM connection (about 40 MB). adb is downloaded
> there when the host has none; where it cannot be, install platform-tools there. The log
> says so when the target is on a network Windows calls Public, where nobody can connect.

## Keep things up to date

**GUI** — **Tools → Check for updates / Upgrade** (or a click on the version chip in
the status bar) checks GitHub Releases for a newer ADB Central,
updates it, refreshes `adb`/`scrcpy`, and restarts (with no newer ADB Central it
still checks the tools). The standalone Windows app and a source checkout,
which pip cannot update, are told when a newer version is out (at launch, on
the version chip and by this check) and how to get it. adb and scrcpy are then
checked in the **adb & scrcpy** window (also **Tools → adb & scrcpy (versions,
updates)…**): the
copy in use, its release and the newest, every other copy on the PC, Update /
Reinstall / Update all with progress and the real error. Updating never pauses
the device tabs.

adb and scrcpy also keep to their newest releases **by themselves**: once a day
ADB Central installs Google's and scrcpy's newest release into `~/.adbcentral/tools`
(also when it runs inside another program), while the adb server keeps running,
and the newest copy is the one it runs, also over an older one named in
**Settings → Tools** (tick **Use exactly this copy** there to keep that one).
Settings → Tools shows which adb and scrcpy run, and turns this off (as does
`ADBCENTRAL_AUTO_FETCH=0`). On a network that blocks or limits GitHub's API,
scrcpy's newest release is read from github.com's release page, and on Windows
through the Windows proxy settings when Python's own client gets no answer; a
check that still fails says why. Where winget is installed it is the other way:
a copy that came from winget is updated by winget, and so is one whose newest
release Google or GitHub could not name. `adbcentral tools doctor` shows, step by
step, why Google or GitHub can or cannot be reached from a PC.

```bash
adbcentral self-update      # upgrade ADB Central itself, then adb/scrcpy
adbcentral update           # bring adb and scrcpy to their newest releases now
adbcentral version          # the releases of ADB Central, adb and scrcpy, and where they are
adbcentral tools status     # which copies run, the newest releases, every other copy
adbcentral doctor           # report what's installed / missing
```

---

## CLI cheatsheet

Every command with all its options and examples is in the
**[CLI reference](https://github.com/NVNKENNEDY/adbcentral/blob/main/CLI.md)** (also
[on the website](https://nvnkennedy.github.io/adbcentral/cli.html), with search).
`adbcentral -h` lists everything; `adbcentral <command> -h` details one. Every
command takes `--json`. Target with `-s SERIAL` (or `-s @NAME` for a saved
target); add `--adb-host HOST` for a remote server.

```
devices  info  state  serialno  ip  wait  targets  connect  disconnect  pair
tcpip  wireless  discover  restart-server  stop-server
shell  adb  logcat  logcat-clear  bugreport
push  pull  ls  mkdir  touch  rm  mv  cp  stat  edit
packages  install  uninstall  clear  start  start-activity  activity  stop
grant  revoke  close-apps
displays  screenshot  record  scrcpy  audio  screen
key  text  tap  tap-burst  touch-device  swipe  scroll  media  brightness  notifications
wifi  bluetooth  airplane  hotspot  mobile-data
settings  open  search  camera  gallery  calculator
battery  health  build-info  getprop
dial  call  answer  end-call  call-state  call-log  sms  send-sms  phone-support
root  unroot  remount  access  make-writable  mount-rw  disable-verity  enable-verity  reboot
forward  reverse  serve  deploy-serve
doctor  fetch-tools  upgrade-tools  update  version  tools  self-update  shortcut  gui
```

## Python API notes

`import adbcentral` exposes the engine and its types. Calls return small
dataclasses — `CommandResult` (`.stdout`, `.stderr`, `.exit_code`, `.ok`),
`TransferResult`, `StreamResult`. Construct a handler with `safe=True` for
non-raising `OperationResult`s, or leave it default to get exceptions you can
catch (`ADBError` and friends). See [`examples/examples.py`](https://github.com/NVNKENNEDY/adbcentral/blob/main/examples/examples.py)
and [ARCHITECTURE.md](https://github.com/NVNKENNEDY/adbcentral/blob/main/ARCHITECTURE.md).

```python
from adbcentral import ADBHandler, ADBConfig, ScrcpyOptions

dev = ADBHandler(ADBConfig(serial="SERIAL"))
dev.connect()
assert dev.shell("getprop ro.build.version.release").ok
dev.install("app.apk", grant_perms=True)
dev.screenshot("after_install.png")
```

### adb ends with your program

Every adb client ADB Central starts (each `adb shell`, `push`, `logcat` …) runs in a
Windows job object that ends it when your program ends, also when it crashes: no
`adb.exe` is left behind. The adb **server** a client may start is never in the
job: it is shared with every other tool on the PC and keeps running. (On Linux and
macOS an adb client is an ordinary child process.)

### Cancel and timeouts

Every blocking call takes `cancel=`: a `threading.Event`, or a function that
returns True when the call should stop. It is looked at every 0.1 s; when it says
stop, the adb client (and only it) is ended at once. A timeout ends the client the
same way. Both are reported alike everywhere:

| | Exception | On the result | Exit code |
|---|---|---|---|
| Cancelled | `ADBCancelledError` | `cancelled=True` | 124 |
| Timed out | `ADBTimeoutError` | `timed_out=True` | 124 |

```python
import threading
from adbcentral import ADBCancelledError, ADBTimeoutError

stop = threading.Event()          # stop.set() from another thread (a Stop button)
try:
    dev.shell("ping -c 100 8.8.8.8", cancel=stop, timeout=60)
except ADBCancelledError as exc:
    print("stopped", exc.result.stdout)        # what it printed until then
except ADBTimeoutError as exc:
    print("timed out", exc.result.exit_code)   # 124

dev.push("big.bin", "/sdcard/", cancel=lambda: user_pressed_stop)
result = dev.logcat(tail=1, timeout=30)          # a stream returns instead:
result.timed_out, result.exit_code               # True, 124
```

In safe mode the `OperationResult` says it too: `.timed_out`, `.cancelled`. The
calls that take `cancel=` are `connect`, `adb()`, `shell()`, `push`, `pull`, `install`,
`install_multiple`, `uninstall`, `reboot`, `root`, `unroot`, `remount`,
`wait_for_device`, `wait_for_boot`, `get_state`, `logcat`, `stream`, `iter_lines`,
`bugreport` and `ui_dump`. `ADBCancelledError` is also an `ADBConnectionError` and an
`ADBTransferError`, so code that catches those around a connect, shell, push or pull
catches a cancel too.

### Output on a non-English Windows

adb's own messages, and Windows' around them, come in the OEM code page on a
German Windows (cp850). ADB Central reads each line as UTF-8 when it is valid UTF-8,
else in the OEM code page: "Zeitüberschreitung" arrives as it was written, and
reading never fails. `stdout` and `stderr` are always text, never None (or bytes,
with `binary=True`).

### Device problems

`ADBHandler.device_problem(text)` says what adb's text reports, as one kind;
every `ADBError`, a failed `CommandResult` and a failed `OperationResult` have it
as `.device_problem`:

| Kind | adb said |
|---|---|
| `"no-device"` | no devices/emulators found |
| `"not-found"` | the serial asked for is not listed |
| `"unauthorized"` | the device waits for "Allow USB debugging" (also while authorizing) |
| `"offline"` | listed, but not answering |
| `"more-than-one"` | several devices and no serial given |
| `"no-permissions"` | this user may not use the USB device (Linux udev rules) |
| `""` | none of these |

`unauthorized` and `more-than-one` say nothing about whether the device is on:
treat them as "can't tell", never as "the device is off".

### Waiting for a boot

```python
dev.reboot()
booted = dev.wait_for_boot(timeout=180, stable=2, interval=1.0, cancel=stop)
# {"ok": True, "seconds": 41.2, "state": "device", "boot_completed": True,
#  "first_seen": 1764151234.5, "timed_out": False, "cancelled": False}
```

It is done when the device is listed as `device` and `sys.boot_completed` is 1,
`stable` reads in a row. `first_seen` is when the device was listed again
(`time.time()`): the boot time is `first_seen` minus the moment of the reboot.
After `dev.reboot()` a read from the boot before it does not count: the device is
often still up for a moment after `adb reboot` returns, so ADB Central waits for a
new kernel boot id. Every look is bounded, so it never hangs. `get_state(cancel=None,
timeout=5)` reads the state from the device list (`adb devices`), which never waits
for a device as adb's own `get-state` can.

### UI tree

```python
xml = dev.ui_dump()                 # uiautomator dump, read back as text
xml2 = dev.ui_dump(display_id=2)    # one display of an IVI: <displays><display id="2">…
```

`ui_dump(display_id=None, *, tries=3, timeout=45, cancel=None)` tries again while
uiautomator says "could not get idle state" (the screen kept changing) or "null
root node". With `display_id`, every window is dumped (`--windows`) and only that
display's part returned.

## Embedding in your own program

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

## Android Automotive / IVI tips

- `device_info()` flags `automotive` for Android Automotive OS and for head units
  running ordinary Android (see `device_kind()` in Device info); the GUI then
  forwards the screen's sound as car playback and adds the **IVI Displays** page, which
  shows every display (centre stack, cluster, passenger) side by side, each
  stopped until you start it (or **Start all**).
- `list_displays()` names each display (`Instrument cluster`, `Passenger`) and
  asks Android over adb; pass `method="scrcpy"` for scrcpy's own list.
- The screen runs scrcpy exactly as it runs when started by hand; if it fails,
  the log panel shows scrcpy's own words and the exact command.
- `bootloader` / `sideload` reboots warn hard — many head units have no on-screen
  recovery UI and can get stuck.
- Calculator / Camera / Play Store are often absent; launchers fall back and the
  log says when nothing happened. The app tiles ask once which app to open.
- Hotspot can't always be toggled purely over adb (uid permissions) — ADB Central
  switches the device's own hotspot, else opens the tethering settings.
- Type a device command either way: "adb root" or "root", "adb shell cmd wifi status" or
  "cmd wifi status" (Quick commands, Run on all devices, the Android terminal). "Runs:" shows
  the exact line; adb's own commands run on this PC, never as `adb shell devices`.
- The shield beside a Files page's device folder shows whether adbd runs as root;
  click it for **adb root**, **adb unroot** or **Make files writable…** (adb root is
  off, and says so, on a build that does not allow it).
- On Android Automotive the driver is a secondary user: **Clear data**, `grant`
  and `revoke` act on the driver's copy of an app, not on the hidden system
  user's.

## Build from source

```bash
git clone https://github.com/NVNKENNEDY/adbcentral && cd adbcentral
pip install -r requirements.txt
python -m adbcentral.gui            # run the GUI from source
python scripts/build_exe.py       # build the versioned Windows exe in dist/
python tests/test_offline.py      # offline checks
```

See [ARCHITECTURE.md](https://github.com/NVNKENNEDY/adbcentral/blob/main/ARCHITECTURE.md) and [CHANGELOG.md](https://github.com/NVNKENNEDY/adbcentral/blob/main/CHANGELOG.md).

## Community

- **Questions and help:** [Discussions → Q&A](https://github.com/NVNKENNEDY/adbcentral/discussions/categories/q-a)
- **Ideas and feature requests:** [Discussions → Ideas](https://github.com/NVNKENNEDY/adbcentral/discussions/categories/ideas)
- **Show what you built:** [Discussions → Show and tell](https://github.com/NVNKENNEDY/adbcentral/discussions/categories/show-and-tell)
- **Bugs:** [open an issue](https://github.com/NVNKENNEDY/adbcentral/issues/new/choose), with the log from **Save log…**

## Developer

Created by Naveen Daniel Kennedy, Test Automation Lead & Architect, Automotive Infotainment:
[github.com/nvnkennedy](https://github.com/nvnkennedy) ·
[pypi.org/user/nvnkennedy](https://pypi.org/user/nvnkennedy)

## License

Copyright © 2026 Naveen Daniel Kennedy.

ADB Central is free software: you can use, change and share it under the
[GNU General Public License version 3](https://github.com/NVNKENNEDY/adbcentral/blob/main/LICENSE). It comes with no warranty. Anyone
who passes ADB Central on, changed or not, passes on its source under the same licence.

The Windows app, and the wheel and source package that carry it, also contain
PySide6, Shiboken6 and Qt 6. The source is in this repository and every release is
tagged. The [third-party notices](https://github.com/NVNKENNEDY/adbcentral/blob/main/adbcentral/licenses/THIRD-PARTY-NOTICES.md)
list everything the app contains and the terms each comes under.

ADB Central does not ship adb or scrcpy. They are installed on the first run, under
their own licences.
