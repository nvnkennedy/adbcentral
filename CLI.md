# ADB Central command line reference

Every `adbcentral` command, with its options and examples. The same reference is
on the website: <https://nvnkennedy.github.io/adbcentral/cli.html>.

`adbcentral -h` lists the commands and `adbcentral <command> -h` shows one command's
options, straight from the installed version.

## Contents

- [Getting started](#getting-started)
- [Global options](#global-options) · [Output and exit codes](#output-and-exit-codes) · [Environment variables](#environment-variables)
- Commands:
  [Setup and tools](#setup-and-tools) ·
  [Devices and connection](#devices-and-connection) ·
  [Shell, logs and reports](#shell-logs-and-reports) ·
  [Files](#files) ·
  [Apps](#apps) ·
  [Screen, capture and mirroring](#screen-capture-and-mirroring) ·
  [Keys and input](#keys-and-input) ·
  [Connectivity](#connectivity) ·
  [Open apps and the web](#open-apps-and-the-web) ·
  [Device status](#device-status) ·
  [Phone and messages](#phone-and-messages) ·
  [Root and system](#root-and-system) ·
  [Port forwarding](#port-forwarding) ·
  [Sharing devices with other PCs](#sharing-devices-with-other-pcs)
- [Other console scripts](#other-console-scripts) · [Shell tab completion](#shell-tab-completion)

---

## Getting started

```bash
pip install adbcentral
adbcentral doctor                                   # are adb and scrcpy available?
adbcentral tools status                             # which adb / scrcpy run, and are they the newest?
adbcentral devices                                  # what's attached
adbcentral -s R5CT30ABCDE info                  # talk to one device by serial
adbcentral -s 192.168.1.50:5555 screenshot shot.png # …or a network device
adbcentral --adb-host lab-pc-01 -s DEVICE info      # …or a device on another PC
adbcentral targets add bench network 192.168.1.50   # save a target once…
adbcentral -s @bench info                           # …and use it by name
```

`adb` and `scrcpy` download themselves into `~/.adbcentral/tools` on first use, so
they don't need to be on your PATH: adb on Windows, macOS and x86-64 Linux,
scrcpy on Windows. Elsewhere ADB Central uses the ones it finds on PATH. Once a day
ADB Central brings them to the newest release by itself (see
[`update`](#adbcentral-update)), and the newest copy it has is the one it runs. Neither
is ever taken from the current folder: name one you keep there with its folder
(`--adb-path .\adb.exe`).

> **Git Bash on Windows** rewrites arguments that look like Unix paths, so
> `adbcentral ls /sdcard` reaches the device as `/C:/Program Files/Git/sdcard`. Run
> `export MSYS_NO_PATHCONV=1` first (or write `//sdcard`). PowerShell and Command
> Prompt are not affected.

## Global options

These work on every device command, **before or after** the command name
(`adbcentral -s SERIAL info` and `adbcentral info -s SERIAL` are the same) — but
before the words of `shell`, `adb`, `text`, `search` and `send-sms`, which take
everything after their first word as it is. `text`, `search` and `send-sms`
refuse an option found among their words (it would be typed on the device);
put `--` before the words to send them exactly as written.

| Option | Meaning |
|---|---|
| `-s`, `--serial SERIAL` | The device: a USB serial, or `host:port` for a network device. Omit it when only one device is attached. `-s @NAME` uses a saved target (see [`targets`](#adbcentral-targets)). |
| `--adb-host HOST` | Use the adb server on another machine, to drive a device plugged into that PC (it must share its server — see [`serve`](#adbcentral-serve)). |
| `--adb-port PORT` | adb server port (default `5037`). |
| `--adb-path PATH` | Use this adb executable (or the folder that holds it). A path with no adb is an error (exit `3`); ADB Central never falls back to another adb or downloads one instead. |
| `--scrcpy-path PATH` | Use this scrcpy executable. |
| `--timeout SECONDS` | Timeout for each command (default 60 s) and for `bugreport` (default 15 minutes). A push or pull fails only when nothing has moved for this long (default 600 s), however long it takes in all. `install`, `cp` and `rm` have longer limits of their own (5 minutes for an install or a delete, 10 for a split install or a copy, and more for a large APK): a longer `--timeout` extends them, a shorter one never cuts them. `0` means no limit. `shell -- COMMAND` and `adb -- ARGS` run as long as they take unless `--timeout` is given. |
| `--json` | Machine-readable output (see below). |
| `-V`, `--version` | Print the ADB Central version. |

`doctor`, `fetch-tools`, `upgrade-tools`, `update`, `version`, `tools`, `self-update`,
`shortcut`, `gui` and `deploy-serve` don't talk to a device, so of these options they take only
`--json` (before or after the command name, like everything else).

## Output and exit codes

With `--json`, every command prints **one** JSON document on stdout and nothing
else; progress and warnings go to stderr, so `adbcentral … --json | jq` always
works. Three commands follow something that goes on, and print one JSON object
per line (JSON Lines) instead: [`audio`](#adbcentral-audio) (one event a line; on
stderr when `--pcm-out -` puts the samples on stdout), [`update`](#adbcentral-update)
(progress, a result per tool, done) and [`scrcpy`](#adbcentral-scrcpy) (`started`
or `failed`, then with `--wait` `ended`).

Commands that return data print it as JSON (`devices`, `info`, `shell`, `adb`,
`push`, `pull`, `ls`, `stat`, `packages`, `displays`, `getprop`, `battery`,
`health`, `build-info`, `call-log`, `sms`, `phone-support`, `targets list`,
`forward --list`, `doctor`, `fetch-tools`, `upgrade-tools`, `update`, `version`,
`tools status`, `self-update` …).
Actions print `{"ok": true, "message": "…"}` (so do the `targets` actions, and
`forward` / `reverse` once Ctrl+C has removed the rule); commands that return a
value (`pair`, `disconnect`, `restart-server`, `connect` …) print
`{"ok": true, "result": …}`; commands that save a file
print `{"ok": true, "path": "…"}`. `health --full` and `build-info --full` print
`{"ok": true, "report": "…"}` unless `-o FILE` is given, `record` prints
`{"ok": true, "paths": [...]}` (every part of a `--continuous` recording),
`serve` prints `{"ok": …, "port": N, "messages": [...]}` (plus `"errors"` when a
step failed), and `logcat` streams plain lines.

| Exit code | Meaning |
|---|---|
| `0` | Success. |
| `1` | The action failed or the device refused it, an adb error, or invalid input (the reason is printed as one `ERROR:` line). |
| `2` | Wrong command-line usage (for example a missing argument). |
| `3` | adb could not be found — run `adbcentral fetch-tools` or set `ADBCENTRAL_ADB` — or `--adb-path` / `ADBCENTRAL_ADB` names no adb (correct it). The same for scrcpy (`scrcpy`, `audio`). |
| `4` | `scrcpy` / `audio`: the device gives no audio of that source (car playback needs Android 13), or capturing it failed: scrcpy's own words are printed. |
| `124` | `scrcpy` / `audio`: scrcpy did not reach the device within `--start-timeout`. |
| `130` | Stopped with Ctrl+C. |

`shell` and `adb` exit with the device command's own exit code.

## Environment variables

| Variable | Effect |
|---|---|
| `ADBCENTRAL_ADB` | Path to the adb executable to use. A path that names no adb is an error (exit 3), never a reason to use or download another one. |
| `ADBCENTRAL_SCRCPY` | Path to the scrcpy executable to use (the same rule). |
| `ADBCENTRAL_AUTO_FETCH=0` | Never install or update adb / scrcpy automatically (offline, CI or locked-down machines); `adbcentral update` still works. |
| `ADBCENTRAL_SYSTEM_FETCH=0` | On Windows, never read Google's or GitHub's pages through the Windows network settings (Windows PowerShell with the system proxy, also one from a configuration script, and this account's sign-in to it); only Python's own client. |
| `ADBCENTRAL_KEEP_ADB_SERVER` | `1`: the window leaves the adb server it started running when it closes; `0`: it stops it. Unset: Settings › Startup decides (stop, since 1.7.0). For a program that holds ADB Central and goes on using adb: the setting is the user's own. |
| `ADBCENTRAL_AUDIO_PIPE=0` | `adbcentral audio`: scrcpy records to a file ADB Central reads as it grows, not into a pipe. |
| `ANDROID_ADB_SERVER_PORT` | adb's own variable: moves the local adb server off port 5037. ADB Central follows it everywhere the default port applies (its server checks, the device list and `--adb-port 5037`). |
| `VISUAL`, `EDITOR` | The editor `adbcentral edit` opens. |
| `ADBCENTRAL_API_TOKEN` | The token of the control API that `adbcentral gui --api-port` starts (otherwise it makes one and writes it to the handshake file). ADB Central removes it from its environment, so nothing it starts inherits it. |

---

## Setup and tools

### `adbcentral doctor`
Report whether adb and scrcpy were found, and where; the running adb server
(its port, adb release, protocol and executable — asked without starting one),
with a warning when it is another adb's that ADB Central's adb would keep
restarting; and which ADB Central runs, with a warning when this Python has a
different copy installed (the one shortcuts and `self-update` use). When
`ADBCENTRAL_ADB` or `ADBCENTRAL_SCRCPY` names no executable it says so instead of
pointing to a download. With `--json` it prints the whole diagnosis as one
object (`adb_server` and `adbcentral` hold the new parts; `adb_error` and
`scrcpy_error` say why such a path is not used).
```bash
adbcentral doctor
adbcentral doctor --json
```

### `adbcentral fetch-tools`
Install adb and scrcpy: through winget on Windows, else into `~/.adbcentral/tools`. `--adb-only` and
`--scrcpy-only` are mutually exclusive — asking for both leaves nothing to
download. adb is downloaded where Google builds it for the machine (Windows,
macOS, Linux on x86-64) and scrcpy on Windows; a downloaded adb that does not
run on the machine is not installed, and the adb in use stays as it is.

| Option | Meaning |
|---|---|
| `--adb-only` | Only platform-tools (adb). |
| `--scrcpy-only` | Only scrcpy. |
| `--force` | Download again even if present. |
| `--json` | Print what was downloaded (and any errors) as one object. |

```bash
adbcentral fetch-tools
adbcentral fetch-tools --scrcpy-only --force
```

### `adbcentral upgrade-tools`
Update adb and scrcpy, downloading only when a newer version exists: the same
update as [`update all`](#adbcentral-update), with the older output.

| Option | Meaning |
|---|---|
| `--check` | Only report what would be updated. |
| `--json` | Print the version check (with `--check`) or what was updated. |

```bash
adbcentral upgrade-tools --check
adbcentral upgrade-tools --check --json
```

### `adbcentral update`
Bring ADB Central's own adb and/or scrcpy to the newest release: Google's
platform-tools (checked against Google's manifest) and scrcpy's latest GitHub
release (checked against its `SHA256SUMS`), into `~/.adbcentral/tools`, the place
ADB Central can always write to (also when it runs inside another program,
whose own folder may be read-only). The new copy is swapped in
while the adb server keeps running, so no device is dropped: the server runs
the new adb from its next start, every new adb command and every new scrcpy at
once. The newest copy is the one that runs: of ADB Central's own (its tools
folder's, winget's) and the one a path in Settings › Tools names, the newest
release, so an update takes over from an older copy chosen in Settings (and a
newer one chosen there runs instead of ADB Central's). Settings › Tools › "Use
exactly this copy" keeps the Settings one whatever else is newer. A release
older than the one installed is never installed.

scrcpy's newest release is read from GitHub's API, and where that is blocked or
its limit for the network is used up, from github.com's release page (its
redirect names the release; the zip and `SHA256SUMS.txt` are downloaded from
the release's own addresses). On Windows, what Python's own client cannot
reach is read once more through the Windows network settings: the system
proxy, also one from a configuration script or automatic detection, signed in
to as this Windows account (off with `ADBCENTRAL_SYSTEM_FETCH=0`). When neither
answers, the reason is said: an HTTP status, GitHub's limit and when it resets,
a proxy that asks for a sign-in, a name that could not be looked up, a
certificate a proxy replaced, a timeout.

**winget** (Windows, where winget is installed) is the other way: when the copy
that runs came from winget (`Google.PlatformTools`, `Genymobile.scrcpy`) and
winget has the newest release, or when Google / GitHub could not say which
release is the newest, the update goes through winget (`winget install --id …
--exact`, which also updates), then the newest copy runs as always. When winget
fails and Google / GitHub answered, their download is used instead. `update`
accepts winget's agreements as it updates (it is what you asked for); the
automatic update never does, and never runs winget while the adb server runs
from the copy winget would replace. winget downloads scrcpy from GitHub too,
so it helps when GitHub's API is the problem, not when GitHub itself is blocked.

ADB Central does the same by itself **once a day** (an hour later after a check
that could not reach Google or GitHub): the window at start and every hour
(also embedded in another program), and `scrcpy` and `audio` before they start.
Off with Settings › Tools › "Keep adb and scrcpy up to date by themselves", or
`ADBCENTRAL_AUTO_FETCH=0`. A tool whose path is set on purpose (`ADBCENTRAL_ADB`,
`ADBCENTRAL_SCRCPY`, or Settings › Tools with "Use exactly this copy") is not
updated by itself; `update` still updates ADB Central's own copy and says that the
chosen path is used instead.

| Option | Meaning |
|---|---|
| `TOOL` | `adb`, `scrcpy` or `all` (default). |
| `--check` | Only say whether a newer release exists; download nothing. |
| `--force` | Download and install it again even when it is the newest. |
| `--json` | One event per line: `{"event": "checking", "tool"}`, `{"event": "progress", "tool", "stage": "download", "percent"}` (every 5 %) and `{"event": "progress", "tool", "stage": "install"}`, then `{"event": "result", "tool", "state", "before", "after", "latest", "path", "source", "pinned", "error", "via", "latest_by_source", "source_errors", "note", …}` (`via`: where the update came from, `google`, `github` or `winget`; `latest_by_source`: the newest each source named, `null` when it could not say; `source_errors`: why, per source; `note`: e.g. "GitHub: … - updated through winget") and at the end `{"event": "done", "ok"}`. `state` is `updated`, `up-to-date`, `update-available` and `missing` (with `--check`), `unknown`, `failed`, `busy` or `not-downloadable`. |

Exit code `1` when an update failed or the newest release could not be read
(the copy that works is kept, and the reason is printed).

```bash
adbcentral update
adbcentral update scrcpy
adbcentral update --check --json
```

### `adbcentral version`
The release of ADB Central, and of the adb and scrcpy it runs, read from the
executables themselves (`adb version`, `scrcpy --version`), with where each one
is and where it came from.

| Option | Meaning |
|---|---|
| `TOOL` | `adb`, `scrcpy`, `adbcentral` or `all` (default). |
| `--json` | `{"version", "path", "source", "error", "pinned", "note"}` (for `all`: one per tool). `pinned`: it runs because it was set on purpose, whatever else is newer; `note`: why the Settings path's copy does not run (it names nothing, or another copy is newer). |

Exit code `3` when a tool is not found.

```bash
adbcentral version
adbcentral version scrcpy --json
```

### `adbcentral tools`
`adbcentral tools status`: for adb and scrcpy the copy ADB Central runs (its path, the
release it reports, where it came from), the newest release and whether it is
that, every other copy found on the PC with its release (older ones are never
used), the running adb server (asked without starting one) and the automatic
update (on or off, the last check, the next).

| Option | Meaning |
|---|---|
| `status --check` | Ask Google and GitHub for the newest releases now (otherwise what the last check found). |
| `--json` | The whole report as one object: `adbcentral`, `auto_update` (`enabled`, `why_off`, `interval_hours`, `last_check`, `next_check`), `adb_server` (`port`, `running`, `version`, `executable`, `same_as_adb`), and `tools`, a list with one object per tool (also as `adb` and `scrcpy`): `name`, `path`, `source`, `version`, `latest`, `state` (`up-to-date`, `update-available`, `older-in-use`: a path set on purpose while a newer one is out or on the PC, `not-found`, `unknown`: the newest not read yet, `not-downloadable`), `pinned`, `note`, `error` (why the copy can't run, else why the newest release could not be read), `latest_error` (why the newest release could not be read), `latest_by_source` and `source_errors` (each source's newest and why one could not say), `via` (where an update would come from), `winget` (whether this PC has it), and `copies` (every copy found: `path`, `source`, `version`, `in_use`, `relation`). |

`adbcentral tools doctor`: why updates can or cannot reach Google and GitHub from
this PC. It reads only. For GitHub's API, scrcpy's release page, the host GitHub
serves release files from (followed from a real release file) and Google's
platform-tools list, one line per step: the name lookup, a direct TCP connection
to port 443, the TLS handshake (whose certificate: a proxy that inspects HTTPS
shows here), the answer to Python's own client and to the Windows network
settings (HTTP status, GitHub's API requests left and when they reset, the proxy
each went through); then the proxy settings (environment, Python, WinINET with
its configuration script, WinHTTP; no password is shown), winget, and a verdict
("GitHub's API limit for this network is used up until 14:05", "the proxy asks
for a sign-in", "the name can't be looked up"…). Exit code `1` when adb or
scrcpy can't be updated from here by any way. `--json`: `targets` (each with
`what`, `host`, `url`, `steps`), `checks` (one row per step: `host`, `step`
`dns` / `tcp` / `tls` / `python` / `windows`, `ok`, `detail`, `ms`, and `status`,
`ratelimit_remaining`, `ratelimit_reset`, `proxy`, `location` where there are),
`proxy`, `winget`, `verdict` (lines) and `ok`.

`adbcentral tools --json` (since 1.1.0; no subcommand): only the adb and scrcpy
ADB Central runs, read now, for a program that holds ADB Central and runs adb itself
too (one adb for everything: two adb releases keep restarting each other's
server). The same order as ADB Central's window: `ADBCENTRAL_ADB` /
`ADBCENTRAL_SCRCPY`, then the newest release of the Settings path's copy and
ADB Central's own (the Settings one alone with "Use exactly this copy"), then one
on `PATH` or in the Android SDK. It needs no ADB Central window, and reads the
releases with `adb version` and `scrcpy --version`, which start no adb server. In
Python: `adbcentral.tools.resolved()`. Exit code `3` when adb or scrcpy is not
found. Without `--json`, `adbcentral tools` still asks for `status` or `doctor`.

```json
{"adb": {"path": "C:\\Users\\me\\.adbcentral\\tools\\platform-tools\\adb.exe",
         "version": "36.0.0", "source": "adbcentral", "error": null},
 "scrcpy": {"path": "C:\\Users\\me\\.adbcentral\\tools\\scrcpy\\scrcpy.exe",
            "version": "3.3.1", "source": "adbcentral", "error": null}}
```

`path` and `version` are `null` where none is found (`version` also when the
release can't be read), `source` says where the copy is (`env`, `setting`,
`adbcentral`, `winget`, `scrcpy-adb`, `bundled`, `path`, `sdk`), and `error` why a
path set on purpose (`ADBCENTRAL_ADB`) is not used.

```bash
adbcentral tools status
adbcentral tools status --check --json
adbcentral tools doctor
adbcentral tools doctor --json
adbcentral tools --json
```

### `adbcentral self-update`
Upgrade ADB Central itself from the newest GitHub Release, then adb and scrcpy. pip
installs that release's wheel; an update that leaves the old version in place
fails with that reason and nothing else changes. With no newer release it only
refreshes adb and scrcpy ("already up to date").
A source checkout, even one installed with `pip install -e`, is updated with
`git pull` instead, and the standalone executable by installing the new one.

| Option | Meaning |
|---|---|
| `--check` | Only report whether a newer ADB Central exists. |
| `--json` | Print `{"ok": …, "old": …, "new": …, "adb": …, "scrcpy": …, "error": …}` (or the version check, with `--check`). |

```bash
adbcentral self-update --check
adbcentral self-update
```

### `adbcentral shortcut`
Create Desktop and Start-menu shortcuts to the GUI (Windows). A shortcut starts
the ADB Central installed in this Python, so when another copy runs (a source
checkout started with `python main.py` while an older release is installed)
nothing is changed and the reason is printed, with the fix
(`pip install -e <checkout>`). A shortcut that could not be refreshed is an
error, not a success. Without PySide6 the shortcuts start `adbcentral-gui`, which
runs the app bundled in the wheel; where nothing could start the app (no PySide6
and no bundled app) no shortcut is written, and the command exits `1` and says
what to install.

| Option | Meaning |
|---|---|
| `--json` | Print the outcome as `{"ok": …, "message": "…"}`. |

```bash
adbcentral shortcut
```

### `adbcentral gui`
Launch the desktop app (the same as `adbcentral-gui`). The options below put it
inside another program's window and let that program drive it; see
[EMBEDDING.md](EMBEDDING.md). The standalone `ADBCentral.exe` (in a GitHub release's
`ADBCentral-x.y.z-win64.zip`) takes the same options.

| Option | Meaning |
|---|---|
| `--embed-into HWND` | Live inside this window of another program (its handle, decimal or `0x` hex): fill its client area, follow its size, close when it goes. |
| `--window-ties ON\|OFF` | `off`: leave the hidden ties between this program's windows and the host's as Windows makes them (also `ADBCENTRAL_WINDOW_TIES=0`; see EMBEDDING.md, "When something hangs"). |
| `--hosting HOW` | How to live there: `child` (a child window, the default) or `owned` (a window of its own laid over it, so that neither program can freeze the other). Windows only. |
| `--host-name NAME` | The name of the program ADB Central lives in, for what it says of that program ("NAME updates ADB Central"). |
| `--api-port PORT` | Start the control API on 127.0.0.1 at this port (`0`: any free one). |
| `--handshake-file FILE` | Write the control API's address and token to FILE once the window is up (as JSON). |
| `--hide PARTS` | Leave out parts of the window, comma separated: `menubar`, `ribbon` (the tab row's commands: New, Quick connect and ⛶; also `toolbar`), `sidebar` (the session tree; also `tree`), `statusbar`, `log`, `settings` (since 1.1.0: Tools › Settings…, the Themes menu and the theme toggle, for a program that shows ADB Central's settings on its own page; see EMBEDDING.md, "Settings"). |
| `--layout LAYOUT` | View › Layout for this run, `standard` or `compact`, from the first paint (since 1.2.0; not saved). |
| `--theme NAME` | The theme for this run, its key or its name (`dark` or `Black`, `light` or `White`), from the first paint (since 1.2.0; not saved). |
| `--json` | Accepted for symmetry; the GUI prints nothing. |

```bash
adbcentral gui
adbcentral gui --embed-into 0x40A1C --api-port 0 --handshake-file handshake.json --hide menubar
```

---

## Devices and connection

### `adbcentral devices`
List the devices on the local adb server, or on another PC's with `--adb-host`
(or `-s @NAME` for a saved remote target — the list comes from *that* server).
"No devices found" means the server answered with none: a missing adb exits
`3`, and an adb server that cannot be started (or reached) exits `1` with the
reason.
```bash
adbcentral devices
adbcentral --adb-host lab-pc-01 devices --json
adbcentral -s @lab-pc devices
```

### `adbcentral info`
Connect and print the device's identity and build, one `key: value` line each:
manufacturer, model, Android version, SDK, CPU, device type (`kind`: phone,
tablet, tv, watch, automotive, headunit), telephony and display size.
```bash
adbcentral -s SERIAL info
adbcentral -s SERIAL info --json
```

### `adbcentral connect`
`adb connect` to a network device.

| Argument | Meaning |
|---|---|
| `HOST:PORT` | The device's address, for example `192.168.1.50:5555`. |

```bash
adbcentral connect 192.168.1.50:5555
```

### `adbcentral disconnect`
`adb disconnect` one network device, or all of them when no address is given.
```bash
adbcentral disconnect 192.168.1.50:5555
adbcentral disconnect
```

### `adbcentral pair`
Pair with an Android 11+ device using Wireless debugging.

| Argument | Meaning |
|---|---|
| `HOST:PORT` | The pairing address shown on the device. |
| `CODE` | The six-digit pairing code shown on the device. |

```bash
adbcentral pair 192.168.1.50:37123 482913
```

### `adbcentral tcpip`
Restart adbd on a USB device in TCP mode.

| Argument | Meaning |
|---|---|
| `PORT` | Optional, default `5555`. |

```bash
adbcentral -s SERIAL tcpip 5555
```

### `adbcentral wireless`
Switch a USB device to Wi-Fi adb in one step: read its IP address, run
`adb tcpip`, then connect. Afterwards the cable can be unplugged.

| Argument | Meaning |
|---|---|
| `PORT` | Optional, default `5555`. |

```bash
adbcentral -s SERIAL wireless
```

### `adbcentral discover`
Find Android 11+ devices with Wireless debugging on the network (adb mDNS). The
adb server does the discovery, so with `--adb-host` (or `-s @NAME` for a saved
remote target) it lists the devices on *that* PC's network — the server
`--connect` then connects them through.

| Option | Meaning |
|---|---|
| `--connect` | Also connect every device that is ready to connect. |

```bash
adbcentral discover
adbcentral discover --connect
adbcentral --adb-host lab-pc-01 discover --connect
```

### `adbcentral stop-server`
Stop the adb server, leaving no adb daemon running (every shell and stream on it
ends). The GUI does the same when it closes, unless you turn that off in
**Settings → Startup**.
```bash
adbcentral stop-server
```

### `adbcentral restart-server`
Kill and start the adb server. Fixes devices that don't show up after an adb
version mismatch. It restarts this PC's server only: with `--adb-host` it
refuses, because adb cannot start a server on another machine (restart it
there, for example with `adbcentral serve`).
```bash
adbcentral restart-server
```

### `adbcentral wait`
Wait until the device is online (`adb wait-for-device`).

| Argument | Meaning |
|---|---|
| `SECONDS` | Optional: give up after this long (exit code `1`). |

```bash
adbcentral -s SERIAL wait 60
```

### `adbcentral state`
The device's adb state: `device`, `offline`, `unauthorized`, `recovery`,
`bootloader`, `sideload` or `unknown`. Works while the device is offline or
rebooting.
```bash
adbcentral -s SERIAL state
```

### `adbcentral serialno`
The device's serial number (`adb get-serialno`).
```bash
adbcentral -s 192.168.1.50:5555 serialno
```

### `adbcentral ip`
The device's Wi-Fi or Ethernet IP address.
```bash
adbcentral -s SERIAL ip
```

### `adbcentral targets`
Saved device targets — the same list as the GUI's session tree. Use one anywhere with
`-s @NAME`.

Every action takes `--json`: `list` prints the targets, the others
`{"ok": …, "message": "…"}`.

| Subcommand | Meaning |
|---|---|
| `list` | Show the saved targets (`--json` for JSON). |
| `add NAME usb [SERIAL]` | A USB device (no serial: the only attached device). |
| `add NAME network HOST[:PORT]` | A network device (port `5555` by default). |
| `add NAME remote ADBHOST[:PORT] [SERIAL]` | A device on another PC's shared adb server. |
| `remove NAME` | Delete a saved target. |
| `export FILE` | Write every target to a JSON file. |
| `import FILE` | Merge targets from a JSON file. |

```bash
adbcentral targets add bench network 192.168.1.50
adbcentral targets add lab remote lab-pc-01 R5CT30ABCDE
adbcentral -s @lab screenshot lab.png
adbcentral targets export targets.json
```

---

## Shell, logs and reports

### `adbcentral shell`
Run a command on the device. Put `--` before the command so its own options
aren't read as ADB Central options. With no command, it opens an interactive shell.

The command runs as `adb shell` runs it: its output appears as the device
writes it (a `ping`, `top` or `logcat` streams), it reads what you type, and
there is no time limit unless you give `--timeout`. With `--json` the output is
collected into the one JSON document instead (60 s limit by default), as it is
for `--all` and `--batch`. A command that runs out of time (other than in a
`--batch`) still gets its document, with what it printed until then,
`"timed_out": true` and the error (with `--all`, after the devices it had
finished), and exits `1`.

| Option | Meaning |
|---|---|
| `--su` | Run it as root: through the device's `su` (`su -c` for Magisk and SuperSU, `su 0 sh -c` for userdebug and eng builds), or as it is when adbd already runs as root. |
| `--all` | Run the command on every online device, one after another — on the adb server `--adb-host` or `-s @NAME` selects. |
| `--batch FILE` | Run each line of FILE as a command, in order (blank and `#` lines are skipped). Stops at the first failing command. The file is read as UTF-8, with or without a byte order mark, or as UTF-16 / UTF-32 when it starts with that mark (as Notepad and Windows PowerShell's `>` write it). |
| `--keep-going` | With `--batch`: carry on after a failing command. |
| `COMMAND…` | The command and its arguments. |

```bash
adbcentral -s SERIAL shell
adbcentral -s SERIAL shell -- getprop ro.build.version.release
adbcentral -s SERIAL shell -- ping 8.8.8.8
adbcentral -s SERIAL shell --su -- "cat /data/misc/file"
adbcentral shell --all -- getprop ro.product.model
adbcentral -s SERIAL shell --batch setup.txt --keep-going
```

### `adbcentral adb`
Run any adb command for the selected device, with `-s` and `--adb-host` added
for you. Everything after `--` goes to adb, which runs attached to your console
as it does on its own: output streams (`logcat`, a long `install`,
`wait-for-device`), `exec-out` output redirected to a file stays byte-exact, and
`adb -- shell` is interactive. `--timeout` ends it after that many seconds;
without it there is no limit. With `--json` the output is collected into one
document instead; one that runs out of time keeps what it printed until then,
with `"timed_out": true` and the error, and exits `1`.
```bash
adbcentral -s @bench adb -- get-devpath
adbcentral --adb-host lab-pc-01 -s DEVICE adb -- shell ls /sdcard
adbcentral -s SERIAL adb -- exec-out screencap -p > screen.png
```

### `adbcentral logcat`
Stream logcat live, with filters, and save it to a file.

| Option | Meaning |
|---|---|
| `--tag TAG` | Only this tag, or several separated by commas (`ActivityManager,CarService`). Tags are matched exactly and are case-sensitive; every other tag is silenced. |
| `--priority P` | Minimum level: `V`, `D`, `I`, `W`, `E` or `F`. |
| `--filter TAG:LEVEL` | A logcat filter spec, for example `ActivityManager:I`; repeat for several. Replaces `--tag` and `--priority`. As in logcat itself, specs don't silence the other tags: add `--filter '*:S'` to see only the tags you listed. |
| `--buffer NAME` | Buffer to read (`main`, `system`, `crash`, `radio`, `events`); repeat for several. |
| `--crashes` | Crashes and errors only: the `crash`, `main` and `system` buffers at level `E`. |
| `--pid PID` | Only the lines of this process (Android 7 and later). |
| `--package NAME` | Only the lines of this app. Its running process is looked up once, when the stream starts, so restart the command after the app restarts. |
| `--format FORMAT` | Output format (default `threadtime`). |
| `--grep REGEX` | Print only lines matching this regular expression (case-insensitive). adb's own error messages are never hidden. |
| `--match REGEX` | Count lines matching this regular expression (case-sensitive), and report the total at the end, after Ctrl+C too. |
| `--stop-on-match` | Stop at the first line matching `--match` (needs `--match`). |
| `--save FILE` | Also write the lines to a file. |
| `--clear` | Clear the buffers first (only once every option has been accepted). |
| `--dump` | Print the current buffer and exit instead of streaming. |
| `--tail N` | Only the last N lines (N is at least 1): with `--dump` the last N buffered lines; otherwise the live stream starts there. |

Every line is written out as it arrives, so piping into `findstr`, `grep` or
`tee`, or redirecting to a file, shows lines live; when the reader stops early
(`| head`), `logcat` ends quietly. If adb or logcat itself fails (the device is
offline, a buffer doesn't exist), `logcat` prints the reason as an `ERROR:` line
and exits with `1`, even when `--grep` matched nothing.

```bash
adbcentral -s SERIAL logcat --tag ActivityManager --priority W
adbcentral -s SERIAL logcat --filter ActivityManager:I --filter CarService:D --filter '*:S'
adbcentral -s SERIAL logcat --crashes --dump
adbcentral -s SERIAL logcat --package com.example.app --priority W
adbcentral -s SERIAL logcat --grep "bluetooth|a2dp" --save bt.log
adbcentral -s SERIAL logcat --match "ANR|FATAL" --stop-on-match
adbcentral -s SERIAL logcat --dump --tail 500
```

### `adbcentral logcat-clear`
Clear the logcat buffers (`logcat -c`).
```bash
adbcentral -s SERIAL logcat-clear
```

### `adbcentral bugreport`
Capture a full `adb bugreport`. It is slow — a few minutes is normal. `--timeout`
sets how long it may take (default 15 minutes; `0` for no limit).

| Argument | Meaning |
|---|---|
| `PATH` | Optional output file (`.zip` is added when the name lacks it) or an existing folder (the file gets the name the device gives it). The command prints the file that was saved. |

```bash
adbcentral -s SERIAL bugreport
adbcentral -s SERIAL bugreport reports/head-unit.zip --timeout 1800
```

---

## Files

Device paths are checked before anything changes: a missing path, or a folder
without `-r`, is an error and nothing is touched.

### `adbcentral push`
Upload a file or folder to the device, with progress.
```bash
adbcentral -s SERIAL push app.apk /data/local/tmp/
adbcentral -s SERIAL push ./maps /sdcard/maps --timeout 3600
```

### `adbcentral pull`
Download a file or folder from the device, with progress. The result counts
what this pull copied, not what its folder held before. On Windows a name with
a character Windows forbids (a `:`, say) is saved under a valid one, and a
warning says which.
```bash
adbcentral -s SERIAL pull /sdcard/Download/log.txt .
adbcentral -s SERIAL pull /sdcard/DCIM ./photos --json
```

### `adbcentral ls`
List a device folder, folders first: permissions, owner, size, date and name.

| Argument | Meaning |
|---|---|
| `PATH` | Optional, default `/sdcard`. |

```bash
adbcentral -s SERIAL ls /sdcard/Download
adbcentral -s SERIAL ls /data/local/tmp --json
```

### `adbcentral mkdir`
Create one or more device folders, with any missing parents.
```bash
adbcentral -s SERIAL mkdir /sdcard/logs/today
```

### `adbcentral touch`
Create empty device files.
```bash
adbcentral -s SERIAL touch /sdcard/marker.txt
```

### `adbcentral rm`
Delete device files. `/` is always refused.

| Option | Meaning |
|---|---|
| `PATH…` | One or more paths. |
| `-r`, `--recursive` | Also delete folders and everything in them. |

```bash
adbcentral -s SERIAL rm /sdcard/old.log
adbcentral -s SERIAL rm -r /sdcard/logs
```

### `adbcentral mv`
Move or rename a device file or folder. When the destination is an existing
folder, the item moves into it. A folder given its own name in other letters
(`Docs` to `docs` on `/sdcard`, which ignores case) is renamed.

| Option | Meaning |
|---|---|
| `-f`, `--force` | Replace an existing destination. |

```bash
adbcentral -s SERIAL mv /sdcard/a.txt /sdcard/b.txt
adbcentral -s SERIAL mv /sdcard/clip.mp4 /sdcard/Movies
```

### `adbcentral cp`
Copy a device file or folder. When the destination is an existing folder, the
item is copied into it: a folder of the same name there is merged into, and a
file of the same name is replaced. A folder is never copied into itself (not
through a symlinked path either). A symbolic link is copied as a link, not what
it points to, and never over an item that is already there. An item of another
kind is never overwritten: a file is not copied over a folder, nor a folder over
a file.
```bash
adbcentral -s SERIAL cp /sdcard/config.xml /sdcard/config.bak
adbcentral -s SERIAL cp /sdcard/DCIM /sdcard/Backup
```

### `adbcentral stat`
The path, real path (symlinks followed), type, size and octal mode of a device
file.
```bash
adbcentral -s SERIAL stat /system/build.prop
```

### `adbcentral edit`
Edit a device text file in a local editor. ADB Central pulls it, opens the editor,
and pushes it back only if it was changed, keeping its permissions. Needs write
access to the file (for system files: `root` and `remount` first).

| Option | Meaning |
|---|---|
| `--editor COMMAND` | The editor (default `$VISUAL`, then `$EDITOR`, else Notepad on Windows and `vi` elsewhere). The editor must wait until the file is closed (for VS Code: `"code --wait"`). The program is found on PATH (on Windows `code` is `code.cmd`), never in the current folder unless it is named with its folder (`.\myedit.cmd`), and a quoted path may contain spaces (`"\"C:\Program Files\Sublime Text\subl.exe\" -w"`). An editor that can't be found is reported before the file is pulled. |

```bash
adbcentral -s SERIAL edit /data/local/tmp/config.ini
adbcentral -s SERIAL edit /vendor/etc/audio_policy.conf --editor "code --wait"
```

---

## Apps

### `adbcentral packages`
List installed packages.

| Option | Meaning |
|---|---|
| `--third-party` | Only apps the user installed. |
| `--system` | Only system apps. |
| `--enabled` | Only enabled packages. |
| `--disabled` | Only disabled packages. |
| `--path` | Show each package's APK path. |
| `FILTER` | Optional text the package name must contain. |

```bash
adbcentral -s SERIAL packages --third-party
adbcentral -s SERIAL packages --disabled
adbcentral -s SERIAL packages google --path --json
```

### `adbcentral install`
Install one APK, or several APKs as one split install.

| Option | Meaning |
|---|---|
| `APK…` | One or more APK files. |
| `--grant` | Grant all runtime permissions. |
| `--downgrade` | Allow installing an older version. |
| `--no-replace` | Fail instead of replacing an installed app. |
| `--test` | Allow test-only APKs (`-t`). |

```bash
adbcentral -s SERIAL install app.apk --grant
adbcentral -s SERIAL install app-debug.apk --test
adbcentral -s SERIAL install base.apk split_config.en.apk split_config.arm64_v8a.apk
```

### `adbcentral uninstall`
Uninstall a package.

| Option | Meaning |
|---|---|
| `PACKAGE` | The package name. |
| `--keep-data` | Keep the app's data and cache. `adb uninstall` refuses that option, so the device's own package manager is asked (`cmd package uninstall -k`, or `pm uninstall -k`). |

```bash
adbcentral -s SERIAL uninstall com.example.app
```

### `adbcentral clear`
Clear an app's data (`pm clear`). On a device with several users (Android
Automotive, where the driver is not user 0) it clears the foreground user's
copy of the app.
```bash
adbcentral -s SERIAL clear com.example.app
```

### `adbcentral start`
Launch an app by package name. It resolves the launcher activity, so it also
works on head units where `monkey` is blocked.
```bash
adbcentral -s SERIAL start com.android.settings
```

### `adbcentral start-activity`
Start a specific activity (`am start -n`), with an optional intent action, data
and extras.

| Option | Meaning |
|---|---|
| `COMPONENT` | `package/.Activity`. |
| `--action ACTION` | Intent action. |
| `--data URI` | Intent data. |
| `--es KEY VALUE` | A string extra; repeat for several. |
| `--ei KEY VALUE` | An integer extra; repeat for several. |
| `--ez KEY VALUE` | A boolean extra (`true` / `false`); repeat for several. |

```bash
adbcentral -s SERIAL start-activity com.android.settings/.Settings
adbcentral -s SERIAL start-activity com.example/.MainActivity --es mode demo --ez debug true
```

### `adbcentral activity`
The activity in the foreground — handy on head units to see which app is showing.
```bash
adbcentral -s SERIAL activity
```

### `adbcentral stop`
Force-stop an app.
```bash
adbcentral -s SERIAL stop com.example.app
```

### `adbcentral grant`
Grant a runtime permission (`pm grant`), to the foreground user's copy of the
app on a device with several users (see [`clear`](#adbcentral-clear)).
```bash
adbcentral -s SERIAL grant com.example.app android.permission.ACCESS_FINE_LOCATION
```

### `adbcentral revoke`
Revoke a runtime permission (`pm revoke`), for the foreground user's copy of
the app on a device with several users.
```bash
adbcentral -s SERIAL revoke com.example.app android.permission.CAMERA
```

### `adbcentral close-apps`
Close background apps.
```bash
adbcentral -s SERIAL close-apps
```

---

## Screen, capture and mirroring

Commands with `--display N` work on one display of a multi-display device (an IVI
cluster, centre stack or passenger screen). `adbcentral displays` lists the ids.

### `adbcentral displays`
List the device's displays: id, size and name.

| Option | Meaning |
|---|---|
| `--method METHOD` | `adb` (fast), `scrcpy`, or `auto` (default: adb, then scrcpy). |

```bash
adbcentral -s SERIAL displays
adbcentral -s SERIAL displays --json
```

### `adbcentral screenshot`
Save a PNG screenshot of the device screen.

| Option | Meaning |
|---|---|
| `--display N` | Capture this display. |

```bash
adbcentral -s SERIAL screenshot shot.png
adbcentral -s SERIAL screenshot cluster.png --display 2
```

### `adbcentral record`
Record the screen on the device (`screenrecord`) and pull the video. It needs no
video tunnel, so it works over Remote Desktop. Ctrl+C stops early and still
saves the file.

| Option | Meaning |
|---|---|
| `PATH` | Output `.mp4` file, or a folder (one that exists, or a path ending in a separator): the recording is saved there as `recording-YYYYMMDD-HHMMSS.mp4`, and recordings started in the same second each get a file of their own. |
| `--time-limit SECONDS` | Length (default `30`; Android caps one recording at 180). |
| `--size WxH` | Video size, for example `1280x720`. |
| `--bit-rate RATE` | For example `8M`. |
| `--display N` | Record this display. |
| `--continuous` | Keep recording past the 3-minute cap, in 3-minute parts (`clip.mp4`, `clip-part02.mp4` …), until Ctrl+C. |
| `--json` | One `{"ok": …, "paths": [...]}` object listing every part. A part that fails after earlier ones were saved still exits `1`. |

```bash
adbcentral -s SERIAL record clip.mp4 --time-limit 20 --size 1280x720 --bit-rate 8M
adbcentral -s SERIAL record drive.mp4 --continuous --display 0
```

### `adbcentral scrcpy`
Mirror and control the screen with scrcpy. It says it started only once scrcpy
has reached the device and is still running a moment later; when scrcpy fails
it prints scrcpy's own error line and output and exits `1` (`4` when it is the
audio, `124` when scrcpy did not reach the device in time). The scrcpy and adb
that run are named first, with their releases, then the command line.

With no option scrcpy runs exactly as it does when it is started by hand: its
own video, renderer and audio defaults; only `--serial` is added. Each option
below is passed on only when it is given.

| Option | Meaning |
|---|---|
| `--display-id N` | Mirror this display. |
| `--compat` | Still accepted from older scripts; it changes nothing (it named H.264 and turned audio off). |
| `--max-size PX` | Limit the longer side, for example `1280`. |
| `--bit-rate RATE` | Video bitrate, for example `8M`. |
| `--max-fps N` | Frame-rate cap. |
| `--video-codec CODEC` | `h264`, `h265` or `av1`. |
| `--crop W:H:X:Y` | Mirror part of the screen, for example `1920:720:0:0`. |
| `--render-driver NAME` | SDL render driver, for example `software` over Remote Desktop. |
| `--keyboard MODE` | Keyboard injection: `sdk`, `uhid` or `aoa`. |
| `--force-adb-forward` | Use a forward tunnel, for devices that block `adb reverse`. |
| `--no-audio` | Don't forward sound. |
| `--audio-source SOURCE` | `output`, `playback`, `mic`, `voice-call-downlink` or `voice-performance`. |
| `--audio-codec CODEC` | `opus`, `aac`, `flac` or `raw`. |
| `--audio-bit-rate RATE` | For example `128K`. |
| `--audio-buffer MS` | Audio buffer. |
| `--audio-output-buffer MS` | Playback buffer on the PC. |
| `--audio-dup` | Keep playing sound on the device too (with `--audio-source playback`). |
| `--require-audio` | Fail when the device gives no audio, instead of mirroring without it. |
| `--automotive-audio` | The head units' playback audio, exactly `--audio-source=playback --audio-dup --require-audio` (codec, bit rate and buffers stay scrcpy's own). |
| `--record FILE` | Also record to a file. |
| `--record-format FORMAT` | `mp4` or `mkv`. |
| `--no-playback` | Don't show the video (for example to only `--record`). |
| `--turn-screen-off` | Turn the device screen off while mirroring. |
| `--stay-awake` | Keep the device awake while mirroring (scrcpy's own default lets it sleep). `--no-stay-awake`, the old way to ask for that default, is still accepted. |
| `--show-touches` | Show touches on the device. |
| `--no-control` | View only: no keyboard or mouse control. |
| `--fullscreen` | Start full screen. |
| `--always-on-top` | Keep the window above others. |
| `--window-borderless` | No window frame. |
| `--window-title TITLE` | The window title. |
| `--video-source SOURCE` | `display` (default) or `camera`. |
| `--camera-facing FACING` | `front`, `back` or `external` (with `--video-source camera`). |
| `--camera-size WxH` | Camera resolution. |
| `--log FILE` | Write scrcpy's own log to a file (for troubleshooting). scrcpy's output also goes to stderr while it starts. |
| `--start-timeout SECONDS` | How long scrcpy may take to reach the device (default `30`). |
| `--no-auto-update` | Skip the once-a-day adb / scrcpy update before starting. |
| `--wait` | Block until the scrcpy window closes; exit with scrcpy's exit code. |
| `--json` | One line `{"ok": true, "event": "started", "result": {"pid": N}, "pid", "device", "scrcpy": {"path", "version"}, "adb": {…}, "command": […]}`, or `{"ok": false, "event": "failed", "state", "kind", "error", "exit_code", "output", …}`; with `--wait` then `{"event": "ended", "exit_code", "error", "kind"}`. |

```bash
adbcentral -s SERIAL scrcpy
adbcentral -s SERIAL scrcpy --display-id 2 --log scrcpy.log
adbcentral -s SERIAL scrcpy --automotive-audio
adbcentral -s SERIAL scrcpy --audio-source=playback --audio-dup --require-audio
adbcentral -s SERIAL scrcpy --max-size 1280 --bit-rate 8M
adbcentral -s SERIAL scrcpy --no-playback --record drive.mkv --record-format mkv
adbcentral -s SERIAL scrcpy --video-source camera --camera-facing front
adbcentral --adb-host lab-pc-01 -s DEVICE scrcpy --render-driver software --wait
```

### `adbcentral audio`
Record the device's playback audio with scrcpy, with no window and no video:
the head units' configuration `--audio-source=playback --audio-dup
--require-audio` (the car keeps playing), plus scrcpy's
--no-video, --no-window and --no-control, its --no-audio-playback (unless
`--play`), and the file.
It runs until `--duration`, Ctrl+C, a line `stop` on stdin, or the end of stdin
when that is a pipe (the program that started it closed it or ended); the file is
always finished. scrcpy runs in ADB Central's kill-on-close job, so it ends with
this command whatever ends it.

scrcpy records into a pipe ADB Central owns (a named pipe on Windows, a FIFO
elsewhere), so nothing piles up on disk however long it runs, and ADB Central
hands the samples on: to stdout or a file (`--pcm-out`), into `--out` (a WAV it
writes itself), as `level` events and on `--pcm-port`. A scrcpy that cannot
open the pipe makes it start again recording to a file it reads as it grows, and
a `warning` event (`pipe-unavailable`) says so (`ADBCENTRAL_AUDIO_PIPE=0` always
records to such a file). Events are written by a thread of their own: a program
that reads them late never stalls the samples (when it falls far behind,
`level` and `log` events are dropped). A scrcpy that fails reports its own words, never
"started": exit `4` when the device gives no audio of that source (car playback
needs Android 13), `1` for any other failure, `124` when it did not reach the
device within `--start-timeout`.

`--format wav` (the default) adds `--audio-codec raw`: the file is uncompressed
PCM, 48 kHz, signed 16-bit little-endian, stereo, and the samples are also
delivered live (`level` events, `--pcm-port`). `--format opus` keeps scrcpy's
own codec (Opus) and adds nothing to the four options: the file is small, and
there are no live samples.

| Option | Meaning |
|---|---|
| `--out FILE` | Where to save it (default `audio-<serial>-<date>-<time>.<format>` in the current folder; no file with `--pcm-out` unless asked). |
| `--pcm-out TARGET` | Write the raw samples (s16le, no header) as they arrive: `-` for stdout (then every message and `--json` event goes to stderr), or a file. |
| `--rate HZ` | The rate the samples are delivered at (default `48000`, scrcpy's own; another is interpolated). |
| `--channels N` | `2` (default) or `1` (mixed down). |
| `--format FORMAT` | `wav` (default) or `opus`. |
| `--duration SECONDS` | Stop by itself after this long. |
| `--play` | Also play it on this PC. |
| `--levels MS` | With `--json`: a `level` event every MS milliseconds of audio (default `100`; `0`: none). |
| `--pcm-port PORT` | Also serve the raw samples (no header) to every client of `127.0.0.1:PORT`; `0` picks a free port, named in the `started` event (`--format wav` only). |
| `--start-timeout SECONDS` | How long scrcpy may take to start capturing (default `30`). |
| `--no-auto-update` | Skip the once-a-day adb / scrcpy update before starting. |
| `--json` | One event per line on stdout (below); without it, a line when it starts and one when the file is saved, scrcpy's output on stderr. |

The events (each also has `"time"`, epoch seconds):

| Event | Fields |
|---|---|
| `starting` | `serial`, `format`, `out`, `record_to`, `command` (scrcpy's whole command line), `scrcpy` and `adb` (`{"path", "version"}`: what really runs). |
| `started` | `pid`, `device` (as scrcpy's server names it), `format`, `out`, `rate`, `channels`, `sample_format` (`s16le`), `pcm_port`, `audio_source` (`playback`), `record_to` (`pipe` or `file`). |
| `receiving` | The first audio arrived: `after` (seconds after the start). |
| `level` | `t` (seconds of audio), `peak` and `rms` per channel, 0.0 to 1.0. |
| `log` | `line`: a line scrcpy printed. |
| `warning` | `code` (`no-audio-data`: nothing arrived 5 s after the start; `pipe-unavailable`), `message`. |
| `failed` | `state` (`failed` or `timeout`), `kind`, `error` (scrcpy's own line), `exit_code`, `output` (all scrcpy printed). |
| `ended` | `ok`, `reason` (`stopped`, `duration`, `output-closed`: the reader of `--pcm-out` went away, or `scrcpy-exit`), `exit_code`, `error`, `kind`, `out`, `format`, `seconds` (of audio), `bytes` (of the samples delivered). |

`kind` is `audio-unsupported`, `audio-capture`, `unauthorized`, `no-device`,
`disconnected`, `adb`, `options`, `record`, `server`, `timeout` or empty.

```bash
adbcentral -s SERIAL audio --out drive.wav --duration 60
adbcentral -s SERIAL audio --out drive.wav --json --pcm-port 0
adbcentral -s SERIAL audio --pcm-out - --json        # raw PCM on stdout, events on stderr
adbcentral -s SERIAL audio --format opus --out drive.opus
```

### `adbcentral screen`
Turn the device screen on or off.
```bash
adbcentral -s SERIAL screen off
adbcentral -s SERIAL screen on
```

---

## Keys and input

### `adbcentral key`
Send keys by name or Android keycode number. Several keys are sent in order.

Names: `home`, `back`, `recents`, `menu`, `search`, `power`, `sleep`, `wake`,
`notifications`, `call`, `enter`, `del` (Backspace), `tab`, `space`, `esc`, `up`,
`down`, `left`, `right`, `center`, `vol_up`, `vol_down`, `vol_mute`, `play_pause`,
`media_play`, `media_pause`, `stop`, `next`, `prev`, `rewind`, `fast_forward`,
`brightness_up`, `brightness_down`.

| Option | Meaning |
|---|---|
| `KEY…` | One or more key names or numbers. |
| `--longpress` | Long-press the key (one key only). |
| `--display N` | Send to this display. |

```bash
adbcentral -s SERIAL key home
adbcentral -s SERIAL key down down enter
adbcentral -s SERIAL key power --longpress
adbcentral -s SERIAL key 26          # KEYCODE_POWER by number
```

### `adbcentral text`
Type text into the focused field. Options go before the text: an option among
the words (`text hello --display 2`) is refused rather than typed, and `--`
before the text types it exactly as written.

| Option | Meaning |
|---|---|
| `--display N` | Type on this display. |

```bash
adbcentral -s SERIAL text "hello world"
adbcentral -s SERIAL text --display 2 hello
adbcentral -s SERIAL text -- --verbose
adbcentral -s SERIAL key enter
```

### `adbcentral tap`
Tap a point, or the centre of the screen when no point is given.

| Option | Meaning |
|---|---|
| `X Y` | Optional point, in screen pixels. |
| `--display N` | Tap on this display. |

```bash
adbcentral -s SERIAL tap 540 1200
adbcentral -s SERIAL tap
```

### `adbcentral tap-burst`
Tap one point over and over — a soak or stress test. The whole burst runs as one
loop **on the device**, so no tap waits for the PC.

| Argument | Meaning |
|---|---|
| `X Y` | Where to tap, in display pixels. |

| Option | Meaning |
|---|---|
| `--count` | How many taps (default 100). |
| `--rate` | Taps per second, at most. Without it the device goes as fast as it can. |
| `--duration` | With `--rate`: keep tapping for this many seconds instead of counting. |
| `--display` | Display id (a burst to another display always uses `--method input`). |
| `--method` | `auto` (default), `input` (any device) or `events` (`sendevent`, several times faster). |

`events` writes touch events straight to the touchscreen, which is what `auto`
picks when the adb shell may write to it (`adbcentral touch-device` says whether
it may; `adb root` usually makes it writable). Otherwise the burst uses the
device's `input` tool, which works everywhere but starts a JVM per tap — about
ten taps a second. A touchscreen keeps reporting in its own orientation, so on
a turned display (a phone in landscape) `auto` uses `input`, and `events` turns
the point the way Android turns the panel's reports.

The burst keeps going as long as the device reports progress, however slow each
tap is; `--timeout` caps the whole burst.

```bash
adbcentral -s SERIAL tap-burst 540 1200 --count 5000
adbcentral -s SERIAL tap-burst 540 1200 --rate 20 --duration 60
adbcentral -s SERIAL tap-burst 960 360 --count 2000 --display 2 --json
```

### `adbcentral touch-device`
The touchscreen `tap-burst` can write to: its input node, size in event units,
protocol, and whether the adb shell may send events to it. It exits `1` when
no touchscreen is found, with `--json` too (which then prints `null`).
```bash
adbcentral -s SERIAL touch-device
adbcentral -s SERIAL touch-device --json
```

### `adbcentral swipe`
Swipe from one point to another.

| Option | Meaning |
|---|---|
| `X1 Y1 X2 Y2` | Start and end points, in screen pixels. |
| `--ms MS` | Duration (default `200`). |
| `--display N` | Swipe on this display. |

```bash
adbcentral -s SERIAL swipe 500 1500 500 400 --ms 300
```

### `adbcentral scroll`
Scroll the screen with a swipe: `up`, `down`, `left` or `right`.

| Option | Meaning |
|---|---|
| `--display N` | Scroll on this display. |

```bash
adbcentral -s SERIAL scroll down
```

### `adbcentral media`
Control media playback through the active media session (falls back to media
keys): `play-pause`, `play`, `pause`, `next`, `previous`, `stop`,
`fast-forward`, `rewind` or `mute`.
```bash
adbcentral -s SERIAL media play-pause
adbcentral -s SERIAL media next
```

### `adbcentral brightness`
Set the screen brightness live from `0.0` to `1.0`, or read and step the
brightness setting (0–255).

| Option | Meaning |
|---|---|
| `FRACTION` | Live brightness, `0.0` to `1.0`. |
| `--get` | Print the brightness setting. |
| `--level N` | Set the brightness setting, `0`–`255` (turns auto-brightness off). |
| `--step N` | Change the setting by N, for example `20` or `-20`. |

```bash
adbcentral -s SERIAL brightness 0.6
adbcentral -s SERIAL brightness --get
adbcentral -s SERIAL brightness --step -20
```

### `adbcentral notifications`
Pull the notification shade down (`expand`) or close it (`collapse`).
```bash
adbcentral -s SERIAL notifications expand
```

---

## Connectivity

### `adbcentral wifi`
Turn Wi-Fi `on` or `off`.
```bash
adbcentral -s SERIAL wifi on
```

### `adbcentral bluetooth`
Turn Bluetooth `on` or `off`.
```bash
adbcentral -s SERIAL bluetooth off
```

### `adbcentral airplane`
Turn airplane mode `on` or `off`.
```bash
adbcentral -s SERIAL airplane on
```

### `adbcentral hotspot`
Turn the mobile hotspot `on` or `off`. Best effort: when adb isn't allowed to
toggle it, ADB Central opens the tethering settings instead.
```bash
adbcentral -s SERIAL hotspot on
```

### `adbcentral mobile-data`
Turn mobile data `on` or `off`.
```bash
adbcentral -s SERIAL mobile-data off
```

---

## Open apps and the web

### `adbcentral settings`
Open the Settings app.
```bash
adbcentral -s SERIAL settings
```

### `adbcentral open`
Open a URL or link with the app that handles it (a VIEW intent). The shortcuts
`browser`, `youtube`, `maps` and `spotify` open those sites; `app-store` (or
`play-store`) opens the device's app store, never a web page, and says so when
the device has none.
```bash
adbcentral -s SERIAL open https://maps.google.com
adbcentral -s SERIAL open youtube
```

### `adbcentral search`
Search the web in the browser. As for [`text`](#adbcentral-text), options go
before the query, and `--` sends it exactly as written.
```bash
adbcentral -s SERIAL search "nearest charger"
```

### `adbcentral camera`
Open the camera app.
```bash
adbcentral -s SERIAL camera
```

### `adbcentral gallery`
Open the gallery / photos app.
```bash
adbcentral -s SERIAL gallery
```

### `adbcentral calculator`
Open the calculator app.
```bash
adbcentral -s SERIAL calculator
```

---

## Device status

### `adbcentral battery`
Battery details (`dumpsys battery`). With `--json`: level, temperature, status and
the other fields as numbers and booleans.
```bash
adbcentral -s SERIAL battery
adbcentral -s SERIAL battery --json
```

### `adbcentral health`
A one-shot health snapshot: battery, temperature, memory, CPU and uptime.

| Option | Meaning |
|---|---|
| `--full` | The detailed report, with the raw system dumps. |
| `-o`, `--output FILE` | Save the `--full` report to a file (only with `--full`). |
| `--json` | The snapshot as data, or with `--full` the report as `{"ok": true, "report": "…"}` (or `{"ok": true, "path": "…"}` with `-o`). |

```bash
adbcentral -s SERIAL health
adbcentral -s SERIAL health --full -o health.txt
adbcentral -s SERIAL health --full --json
```

### `adbcentral build-info`
Build and version properties.

| Option | Meaning |
|---|---|
| `--full` | The detailed report, with every property. |
| `-o`, `--output FILE` | Save the `--full` report to a file (only with `--full`). |
| `--json` | The properties as data, or with `--full` the report as `{"ok": true, "report": "…"}` (or `{"ok": true, "path": "…"}` with `-o`). |

```bash
adbcentral -s SERIAL build-info
adbcentral -s SERIAL build-info --full -o build.txt
```

### `adbcentral getprop`
One Android property, or all of them.
```bash
adbcentral -s SERIAL getprop ro.build.fingerprint
adbcentral -s SERIAL getprop --json
```

---

## Phone and messages

### `adbcentral dial`
Open the dialler with a number filled in (it does not call).
```bash
adbcentral -s SERIAL dial 1800123456
```

### `adbcentral call`
Place a call.
```bash
adbcentral -s SERIAL call 1800123456
```

### `adbcentral answer`
Answer a ringing call.
```bash
adbcentral -s SERIAL answer
```

### `adbcentral end-call`
Hang up or reject the current call.
```bash
adbcentral -s SERIAL end-call
```

### `adbcentral call-state`
The call state: `idle`, `ringing` or `in call` (every SIM counts), or `unknown`
when the device answers without one (it has no telephony). A device that could
not be asked is an error (exit `1`), not `unknown`.
```bash
adbcentral -s SERIAL call-state
```

### `adbcentral call-log`
Recent calls.

| Option | Meaning |
|---|---|
| `--limit N` | How many (default `20`). |

```bash
adbcentral -s SERIAL call-log --limit 50
```

### `adbcentral sms`
Recent SMS messages.

| Option | Meaning |
|---|---|
| `--limit N` | How many (default `20`). |

```bash
adbcentral -s SERIAL sms --limit 10 --json
```

### `adbcentral send-sms`
Open the Messages app with a draft to a number; you press Send on the device.
As for [`text`](#adbcentral-text), options go before the message, and `--` sends
it exactly as written.
```bash
adbcentral -s SERIAL send-sms 1800123456 "on my way"
```

### `adbcentral phone-support`
What the device has for calls and messages, found without calling anyone:
telephony, the app handling the dialler, calls and SMS (`none` when no app
does), and any phone-like apps such as a customised head unit's own Bluetooth
phone app.
```bash
adbcentral -s SERIAL phone-support
adbcentral -s SERIAL phone-support --json
```

---

## Root and system

For rooted and engineering builds.

### `adbcentral root`
Restart adbd as root.
```bash
adbcentral -s SERIAL root
```

### `adbcentral unroot`
Restart adbd without root.
```bash
adbcentral -s SERIAL unroot
```

### `adbcentral remount`
`adb remount` the system partitions read-write.
```bash
adbcentral -s SERIAL remount
```

### `adbcentral access`
Show what decides whether protected files can be changed: whether adbd runs as
root, whether the build allows `adb root` (debuggable, build type), the
dm-verity mode and the bootloader lock state.
```bash
adbcentral -s SERIAL access
adbcentral -s SERIAL access --json
```

### `adbcentral make-writable`
Prepare the device so files under `/system`, `/vendor` and the other system
partitions can be changed: `adb root`, optionally `adb disable-verity`, then
`adb remount`. It reboots when a step needs it (disable-verity always does;
remount does on Android 10 and later when it first sets up overlayfs), waits for
the boot and runs root and remount again.

| Option | Meaning |
|---|---|
| `--no-root` | Skip `adb root`. |
| `--disable-verity` | Also run `adb disable-verity` (reboots the device). |
| `--no-remount` | Skip `adb remount`. |
| `--no-reboot` | Never reboot; say when a reboot is still needed. |
| `--boot-timeout` | Seconds to wait for each reboot (default 180). |

```bash
adbcentral -s SERIAL make-writable
adbcentral -s SERIAL make-writable --disable-verity
```

### `adbcentral mount-rw`
Remount a partition read-write (`mount -o remount,rw`), `/` by default. Pass
`/system` or `/vendor` on devices that need it.
```bash
adbcentral -s SERIAL mount-rw
adbcentral -s SERIAL mount-rw /vendor
```

### `adbcentral disable-verity`
`adb disable-verity`. It takes effect after a reboot.

| Option | Meaning |
|---|---|
| `--reboot` | Sync and reboot straight away to apply it. |

```bash
adbcentral -s SERIAL disable-verity --reboot
```

### `adbcentral enable-verity`
`adb enable-verity`. It takes effect after a reboot.

| Option | Meaning |
|---|---|
| `--reboot` | Sync and reboot straight away to apply it. |

```bash
adbcentral -s SERIAL enable-verity --reboot
```

### `adbcentral reboot`
Reboot the device, optionally into `recovery`, `bootloader`, `fastboot` or
`sideload`. Many head units have no on-screen recovery UI, so use those modes
with care.

| Option | Meaning |
|---|---|
| `--wait` | After a normal reboot, wait until Android has finished booting. |
| `--wait-timeout SECONDS` | How long `--wait` waits (default `180`). |

```bash
adbcentral -s SERIAL reboot --wait
adbcentral -s SERIAL reboot recovery
```

---

## Port forwarding

### `adbcentral forward`
`adb forward LOCAL REMOTE`. It stays active until you press Ctrl+C, which removes
it; `--no-wait` leaves it in place and exits. With `--json` the "active" notice
goes to stderr and the one document is printed once the rule is removed.

| Option | Meaning |
|---|---|
| `LOCAL REMOTE` | The PC-side and device-side specs, for example `tcp:8080 tcp:8080`. |
| `--no-wait` | Add the rule and exit, leaving it active. |
| `--list` | List this device's forward rules. |
| `--remove SPEC` | Remove one rule by its PC-side spec. |
| `--remove-all` | Remove this device's forward rules. |

```bash
adbcentral -s SERIAL forward tcp:8080 tcp:8080
adbcentral -s SERIAL forward tcp:9222 localabstract:chrome_devtools_remote --no-wait
adbcentral -s SERIAL forward --list
adbcentral -s SERIAL forward --remove tcp:9222
```

### `adbcentral reverse`
`adb reverse REMOTE LOCAL`. It stays active until you press Ctrl+C, which removes
it; `--no-wait` leaves it in place and exits. `--json` works as for `forward`.

| Option | Meaning |
|---|---|
| `REMOTE LOCAL` | The device-side and PC-side specs, for example `tcp:3000 tcp:3000`. |
| `--no-wait` | Add the rule and exit, leaving it active. |
| `--list` | List this device's reverse rules. |
| `--remove SPEC` | Remove one rule by its device-side spec. |
| `--remove-all` | Remove this device's reverse rules. |

```bash
adbcentral -s SERIAL reverse tcp:3000 tcp:3000
adbcentral -s SERIAL reverse --remove-all
```

---

## Sharing devices with other PCs

### `adbcentral serve`
Share this PC's adb server on the network so other machines can drive its
devices (`--adb-host` on their side). Opens the firewall ports, which needs
Administrator; what it could not do is reported on stderr and exits `1`. The
adb server has no password, so the firewall rules cover Domain and Private
networks only.

`serve` never downloads adb by itself: the startup task runs it as SYSTEM, where
a download would put a second adb in another profile and bind port 5037 with it.
Run `adbcentral fetch-tools` (or set `ADBCENTRAL_ADB`) if adb is missing there. The
startup task and the login launcher run the same adb the server was started
with (`--adb-path`, or the one ADB Central finds), so they never replace it with
another version. The startup task runs as SYSTEM, so an adb that accounts
without administrator rights could change (the downloaded one in
`~/.adbcentral/tools`) is copied to `%ProgramFiles%\ADB Central\adb`, where only
administrators can change it, and the task runs that copy; `--startup-task`
warns when the Python it runs can be changed without administrator rights.

| Option | Meaning |
|---|---|
| `--port PORT` | adb server port (default: `--adb-port`, which is `5037` unless given). |
| `--startup-task` | Keep sharing across reboots with a headless SYSTEM startup task. |
| `--install-startup` | Start sharing at login instead. |
| `--uninstall-startup` | Remove the auto-start again: the login launcher and the startup task. Removing the task needs Administrator; when it is still installed the command says so and exits `1`. |
| `--status` | Report whether the adb server is shared. |
| `--stop` | Stop sharing and go back to a local-only adb server. |
| `--json` | Print `{"ok": …, "port": …, "messages": [...]}` (and `"errors"` for a step that failed), or with `--status` `{"port": …, "shared": …}`. |

```bash
adbcentral serve
adbcentral serve --startup-task
adbcentral serve --status
adbcentral serve --stop
```

### `adbcentral deploy-serve`
Set up `adbcentral serve` on remote Windows PCs from your machine, over WinRM
(NTLM). Needs `pip install "adbcentral[winrm]"`; each target needs WinRM enabled
(`Enable-PSRemoting -Force`), Python installed for all users and an admin account. A
target that cannot download ADB Central gets the copy of your PC over the same connection.
A target without adb gets it downloaded first, and what `serve` warns about there is
passed on. A target whose WinRM port does not answer is reported after five seconds.

| Option | Meaning |
|---|---|
| `HOST…` | One or more remote machines. |
| `-u`, `--user USER` | Admin account, for example `DOMAIN\user`. |
| `-p`, `--password PASSWORD` | The password (asked for when omitted). |
| `--port PORT` | adb server port on the targets (default `5037`). |
| `--ssl` | WinRM over HTTPS. |
| `--winrm-port PORT` | WinRM port (default `5985`, or `5986` with `--ssl`). |
| `--no-update` | Don't upgrade ADB Central on the targets. |
| `--test` | Only check the WinRM connection. |
| `--json` | Print `{"ok": …, "hosts": [...]}`; the running commentary moves to stderr. |

```bash
adbcentral deploy-serve lab-pc-01 -u "DOMAIN\user" --test
adbcentral deploy-serve lab-pc-01 lab-pc-02 -u "DOMAIN\user" --ssl
```

---

## Other console scripts

| Script | What it does |
|---|---|
| `adbcentral-gui` | Start the desktop app (on Windows it runs the bundled executable when PySide6 isn't installed, from a copy in `~/.adbcentral/gui`). |
| `adbcentral-docs` | Open the documentation website (or the bundled README offline). |
| `adbcentral-shortcut` | Create Desktop and Start-menu shortcuts (Windows). |

## Shell tab completion

Optional: `pip install "adbcentral[completion]"`, then in bash or zsh:

```bash
eval "$(register-python-argcomplete adbcentral)"
```
