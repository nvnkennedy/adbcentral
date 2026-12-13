# ADB Central — Architecture

This is a tour of how the codebase fits together: the layers, who calls whom, and
the few design decisions worth knowing before you change anything.

## The one rule

There is **one engine** (`adbcentral.core.ADBHandler`) and **three thin
front-ends** on top of it — the Python API *is* the engine, the CLI parses
arguments and calls it, and the GUI calls it from background threads. No device
logic lives in the CLI or the GUI. If you add a capability, you add it to the
engine; the CLI and GUI just expose it.

```
            ┌───────────────┐   ┌───────────────┐   ┌───────────────┐
            │   Python API  │   │      CLI      │   │      GUI      │
            │  (import it)  │   │ (argparse)   │   │  (PySide6)    │
            └───────┬───────┘   └───────┬───────┘   └───────┬───────┘
                    └───────────────────┼───────────────────┘
                                        ▼
                          ┌─────────────────────────────┐
                          │   adbcentral.core.ADBHandler   │   the engine
                          └─────────────┬───────────────┘
                                        ▼
                    adb / scrcpy  (installed on first run)
                                        ▼
                        device  (USB · TCP/IP · remote adb server)
```

## Package layout

```
adbcentral/
├── __init__.py        public API surface (__all__) + __version__
├── __main__.py        enables `python -m adbcentral`
├── core.py            ADBHandler — the engine. Every device operation.
├── adbproc.py         how an adb client is started (a kill-on-close job on Windows), waited for
│                      (cancel, time limit) and read (UTF-8, else the OEM code page)
├── config.py          ADBConfig, ScrcpyOptions (dataclasses)
├── results.py         CommandResult/TransferResult/StreamResult/OperationResult, strip_ansi
├── exceptions.py      ADBError hierarchy
├── devices.py         enumerate devices; share/serve helpers (shared server, firewall, startup task)
├── scrcpy.py          launch scrcpy; remote-tunnel + host resolution; software-render env;
│                      did it really start (wait_started) and scrcpy's own words when not (scrcpy_failure)
├── audio.py           a device's playback audio through scrcpy, no window: WAV/Opus, live levels + PCM
├── tools.py           locate adb/scrcpy by absolute path (the newest of winget's and ~/.adbcentral/tools,
│                      PATH's folders, an SDK); releases read from the executables (tool_version);
│                      Windows' own programs by full path; the adb server's one starter and stopper; diagnose()
├── toolsdl.py         download/upgrade adb + scrcpy into ~/.adbcentral/tools, where a build exists and runs;
│                      the once-a-day automatic update (auto_update) that never stops the adb server
├── update.py          self-update: is a newer release out, can pip install it here, pip-upgrade, relaunch
├── proctree.py        end a process tree without taking down an adb server; the one way a child is stopped
├── touch.py           the pure parts of rapid tap bursts (see below)
├── remote_deploy.py   deploy 'serve' to remote Windows hosts over WinRM (pywinrm/NTLM)
├── remotefs.py        device-file shell helpers (ls parsing, mv/cp/rm/probe) shared by the engine and the Files tab
├── cli.py             argparse front-end; console-script entry points
├── embed.py           start ADB Central inside another program's window and drive its control API (stdlib only)
├── embed_qt.py        ADBCentralWidget: that, as a widget for PyQt5, PySide6, PyQt6 or PySide2
├── launcher.py        Windows: the GUI as ADBCentral.exe, a branded copy of this Python (see below)
├── winshell.py        Windows: taskbar mode, window app ID + pin command, .lnk shortcuts (ctypes COM)
├── assets/            icon.ico / icon.png (dark), icon-light.ico / icon-light.png
└── gui/               the PySide6 (Qt 6) application (see below)
```

## The engine — `core.ADBHandler`

A handler is bound to one target via `ADBConfig` (a USB serial, a `host:port`
network device, or a device on a **remote adb server**). Construction is cheap;
`connect()` does the handshake.

Two things shape every method:

- **`_run` / `_run_global`** build the right `adb` command line. `_base()` injects
  `-s <serial>` and, for a remote server, `-H <host> -P <port>` — so the *same*
  code drives a local or remote device with no special-casing upstream.
- **safe mode.** Methods take `safe=None|True|False`. In raw mode they return a
  result dataclass and raise on failure (good for scripts). In **safe mode**
  (`ADBHandler(cfg, safe=True)`, what the GUI uses) they wrap everything in
  `_guard()` and return an `OperationResult` instead of throwing, so a misbehaving
  device can't crash the UI. A `log_callback` receives the real `adb` command line,
  its duration/exit code, and full error text.

Logging levels matter: the raw `$ adb …` command trace is emitted at **DEBUG**,
and meaningful events at INFO/WARNING/ERROR, so the GUI log can hide the noise by
default and reveal it on demand.

Helpers worth knowing: `ShellSession` (a persistent interactive shell with
`send`/`read`; `read()` returns what has arrived and never waits, on any
platform, so a script may poll an idle shell), `iter_lines`/`stream` (live
logcat), `capture_png` and `screen_record` (multi-strategy capture that survives
RDP), and `mirror` (scrcpy).

A few rules hold across the methods:

- **Starting adb.** A one-shot command runs through `_exec`; a child that is
  read while it runs (a push or pull, `iter_lines` and what is built on it,
  `open_shell`, `popen`, the screencap stream, the recorder) starts through
  `_spawn`. Both turn an adb that cannot be started (locked, quarantined, being
  replaced) into an `ADBError`, so no caller ever sees a bare `OSError`. A
  `cancel` event (`_exec`, `shell(cancel=…)`) lets another thread call a
  command off: adb is killed at once and the call fails with
  `ADBConnectionError`.
- **Time limits.** `command_timeout` (60 s) is meant for quick commands. A
  command that runs as long as its data takes keeps a limit of its own, which
  `_work_timeout` only ever raises: an install (five minutes, ten for split
  APKs, plus the time the files take at 128 KB/s), a device copy (ten minutes)
  and a delete (five) get the longer of that and `command_timeout`, and no
  limit at all when `command_timeout` is None (the CLI's `--timeout 0`). For
  a push or pull see `transfer_timeout` below.
- **The device's own answer decides.** An install or uninstall worked when adb
  ended well *and* the package manager said `Success` on a line of its own
  (`_pm_answer`; a staged install says `Success.` and more on that line): the
  word anywhere else is not its answer (adb names the APK in its error, and
  an APK can be called `SuccessFactors.apk`). `uninstall(keep_data=True)` asks
  the device's package manager itself (`cmd package uninstall -k`, and
  `pm uninstall -k` where that gives no verdict), because `adb uninstall`
  refuses `-k`. A command that changes device files (`make_dir`, `touch`,
  `copy`, `move`, `remove`, `chmod`, all through `_file_command`) goes out as
  `{ command; } && echo ADBCENTRAL_DONE` (`remotefs._marked`) and worked only
  when adb ended well and that mark is the last line of its output
  (`_marked_done`): a device before Android 7 gives adb no exit status, so
  there a refused change ends 0 like one that was made.
  `remotefs._list_remote_dir` asks once more, with a mark, about a folder that
  listed nothing while the device said something: a folder it would not list
  is an error, never an empty folder. `call_state()` reads every SIM's
  `mCallState` (a call on any of them counts, then a ring); `"unknown"` means
  the device answered without a call state, and a device that could not be
  asked is an `ADBCommandError`, since nothing was learnt about it.
- **Whose app.** `pm` and `content` mean user 0 unless told otherwise, and on
  Android Automotive that is the headless system user while the driver is a
  secondary one. `_content_user()` asks for the foreground user
  (`am get-current-user`, cached), and `_package_user()` names it for
  `pm clear`, `pm grant` and `pm revoke` when that user has the package; a
  phone, whose foreground user is 0, keeps the plain command.
- **Whose connection.** `owns_connection` is true when this handler's own
  `adb connect` made the network connection (adb answered "connected to", not
  "already connected to"), and stays true when the same target is connected
  again (a tab's reconnect loop after a reboot), until `disconnect()`. Only
  such a connection is this app's to drop (see The device tab).
- `parse_display_info` leaves out the virtual display scrcpy mirrors through
  (named `scrcpy`, not physical), which Android lists while a screen runs.

## adb / scrcpy management

ADB Central never assumes the tools are installed. `tools.py` finds them, first hit
wins: an explicit path, `ADBCENTRAL_ADB` / `ADBCENTRAL_SCRCPY`, the GUI's path
setting, ADB Central's own copy (what winget installed or `~/.adbcentral/tools`,
whichever is the newer release: `managed_copy` reads it from the executables
with `tool_version`, cached per file), a copy placed in the package, `PATH`, and
the common SDK and install folders. The last three are used only while
ADB Central has no copy of its own, and their first use is logged as a warning
(`_log_fallback`): a copy it does not keep up to date is never used silently.
`locate` says which copy runs and why, `all_copies` lists every copy found. An explicit path or an environment variable
that names no executable is an error, never a reason to fall through (a
different adb would restart the server the chosen one started); a stale path in
Settings is a preference, and is skipped with a warning.

Auto-detection looks at absolute locations only, never in the current folder,
and `find_adb` / `find_scrcpy` always answer with an absolute path.
`shutil.which` starts with the working folder on Windows (and takes an empty or
relative `PATH` entry for it anywhere), so with it an `adb.bat` lying in a
downloaded project would be started as adb. `tools._on_path` asks each
absolute folder of `PATH` for the file by its full path instead; a location
built on an unset variable is skipped (`_first_file`), and the Unix folders
are left out on Windows, where `/usr/bin` names a folder of whichever drive
is current.
`_on_path` is the lookup for everything ADB Central itself starts by name: adb,
scrcpy and the editor of `adbcentral edit`. Windows' own
programs (netsh, schtasks, PowerShell, rundll32) are started with
`executable=tools.windows_program(name)`, their full path in System32, for the
same reason: named bare, a program of that name in the current folder runs in
their place.

ADB Central ships neither tool. On Windows `toolsdl.py` installs them through winget
on the first run (`Google.PlatformTools`, `Genymobile.scrcpy`). winget's change
to `PATH` reaches only programs started after it, so
`tools._winget_candidates` looks in winget's package folders instead.
Where there is no winget, where it fails, and on the other systems, `toolsdl.py`
downloads the publishers' archives into `~/.adbcentral/tools`, which is why a
fresh install just works.

Updates (6.6.0) always go to `~/.adbcentral/tools`, from the publishers:
`update_tool` compares the copy that runs with Google's manifest or scrcpy's
latest GitHub release, downloads and verifies the newer archive, and swaps it in
while the adb server and any scrcpy keep running (`_swap_live_or_stopped`:
Windows lets the folder of a running program be renamed, so the old copy runs
on from `*.old` and every new start uses the new one; the server picks it up at
its next start). The newer copy then wins over winget's by its release, and over
a Settings path's copy unless that one is pinned ("Use exactly this copy",
`adb_path_pinned` / `scrcpy_path_pinned`): `tools._choose` takes the newest
release of the Settings copy and ADB Central's own, `tools._resolve` keeps the
choice for a few seconds and looks again when one of those files changes. The
GUI's device tabs keep no scrcpy path: every screen start asks `find_scrcpy`.
The publishers' pages are read by `netfetch.py`: Python's client, then on
Windows the Windows network settings (PowerShell's .NET client with the system
proxy, PAC and this account's sign-in); scrcpy's newest release from GitHub's
API, else github.com's release page. Why a page could not be read is kept
(`toolsdl.latest_error`) and said in the update's result. `update_tool` asks
the official source and, where the copy that runs is winget's or that source
did not answer, winget (`winget_show`); `_routes` orders the ways to try,
winget first when it has the newest, and a way that fails hands over to the
next. The answer says where the update came from (`via`), each source's newest
(`latest_by_source`) and why one could not say (`source_errors`).
`netdoctor.py` is `adbcentral tools doctor`: every step towards Google and
GitHub, each a function the tests replace. Only an
update allowed to (`stop_if_in_use`), and only when Windows refuses the swap,
stops the server first. `auto_update` runs it once a day (`.update-check.json`
in the tools folder; an hour later after a failed check), from the window at
start and hourly (also embedded) and from the CLI's `scrcpy` / `audio`; the
`.update.lock` file keeps two processes from swapping the same folder. A path
set on purpose (an environment variable, or a pinned Settings path) is never
updated by itself. `tools_report` is what
`adbcentral tools status` and Settings > Tools show. Each
is downloaded only where a build exists for the machine
(`adb_download_supported()`: Windows, macOS and Linux on x86-64, Google's one
Linux build; `scrcpy_download_supported()`: Windows). `ensure_tools` only ever
fetches a tool that is missing: replacing adb means stopping the running
server, so upgrades go through `upgrade_tools`. A downloaded adb must answer
`adb version` from its staging folder (`_require_runnable`) before the server
is stopped or anything is replaced, so a build that cannot run here (musl,
NixOS) never takes the place of a working system adb. After a swap the tools
cache is cleared, so the copy just installed is the one found and reported.

`update.py` handles upgrading ADB Central *itself* from GitHub Releases and relaunching. It
keeps two questions apart: whether a newer release exists (`check`,
`check_cached`, asked from any copy) and whether pip can install it here
(`can_self_update`; `self_update_blocker` says why not: the standalone exe, a
source checkout). The GUI tells a copy pip cannot update about a newer release
too, with the blocker's text as the way to get it.

## scrcpy & remote tunnels

`scrcpy.py` is the fiddly bit. Over a **remote** adb server, scrcpy's video tunnel
has to be pinned: it sets `--tunnel-host` and keeps the port inside a bounded
range (`--port=27184:27199`, the range the firewall rules open, so that
concurrent tabs do not race for one port),
forces adb-forward, can switch to **software rendering** for stubborn IVI GPUs,
and pins scrcpy to ADB Central's own `adb` via the `ADB` env var. `resolve_host()`
strips stray `:port` suffixes; the adb v37 quirk where
`ANDROID_ADB_SERVER_ADDRESS` wants a **bare** host (it wraps it itself; an IPv6
literal keeps its brackets, as with `-H`) is handled here. `launch_scrcpy`
decides once whether a "remote" server is really this PC (the same rule the
device list uses) and the session says so (`ScrcpySession.tunnel_host`).
`list_displays` (scrcpy's own display list) captures scrcpy's output in a temp
file, not in pipes: scrcpy's adb clients inherit its output, and on Windows a
pipe is read until the last of them lets go of it, which can hold the call
long past its timeout. At the timeout scrcpy's whole process tree is ended
(`proctree.stop_process(grace=0, tree=True)`).

## Sharing devices: serve & deploy

- **`devices.start_shared_server()`** runs `adb -a … server start` detached, so a
  machine can share the devices attached to it. A server that has not answered
  within its 10 s is stopped before the failure is reported: left running, it
  would bind every interface a moment later, with the share reported as failed
  and its port not recorded. `open_firewall()` opens 5037 and scrcpy's tunnel
  ports (27184–27199) for Domain and Private networks only (the server has no
  password), and `stop_shared_server()` closes them again.
  `~/.adbcentral/sharing.json` records the ports this account shared (a tools
  update stops and restarts those servers once) and, in SYSTEM's profile, this
  user's adb keys, which the startup task's server (below) passes to adb as
  `ADB_VENDOR_KEYS`.
- **`install_serve_task()`** registers a SYSTEM startup Scheduled Task so the
  share survives logoff/reboot (more robust than a login-folder launcher); it
  stops whatever answers on the port first, so only the task's own server can
  pass its readiness check. What the task runs, it runs as SYSTEM at every
  start, so none of it may be a file that an account without administrator
  rights can change (`_others_can_change` reads the owner and the access list
  of the file and of every folder above it). An adb that is (the one in
  `~/.adbcentral/tools` always) is pinned as a copy under
  `%ProgramFiles%\ADB Central\adb` (`_protected_adb`; installing the task again
  brings the copy up to date), and the install is refused when that folder
  would not be protected either. The interpreter and the package cannot be
  copied: the task is installed with a warning that names them.
  `uninstall_serve_task()` returns False when there is no task and raises when
  the task is there and could not be removed. Deleting it takes administrator
  rights, and schtasks answers for a task this user may not look at as for one
  that does not exist, so `_serve_task_registered` also looks for the
  scheduler's own file of that name. Stop sharing and
  `serve --uninstall-startup` then say that the task shares the devices again
  at the next start, instead of that nothing was installed.
- **`remote_deploy.deploy_serve()`** does the above on *remote* Windows hosts
  **from your machine**, over WinRM. It uses **pywinrm with NTLM transport** —
  explicit `DOMAIN\user` credentials over plain WinRM, no Kerberos/TrustedHosts
  setup needed — then runs `adbcentral serve --startup-task` on each host. The script
  goes to PowerShell's standard input (`_run_on`): a command line takes 8191 characters,
  and virus scanners stop long encoded ones. It takes the first Python that answers (not
  the Microsoft Store's stand-in), and when pip cannot download the wheel there it says
  `NEED:`; the wheel is then packed from the copy installed here (`_own_wheel`), sent over
  the same connection, checked by its SHA-256 and installed. `serve`
  itself never downloads adb (its startup task runs as SYSTEM, where a download
  would be a second adb), so the script first asks the host's ADB Central whether
  it finds one and runs `adbcentral fetch-tools --adb-only` when it finds none,
  except where downloads are turned off or an adb path set on purpose is wrong,
  which `serve` then explains. What `serve` warns about on the host comes back
  as `WARNING:` / `INFO:` lines and reaches the deploy log whole (`_NOTE_MAX`).
  The GUI wraps this in a dialog with a pre-flight Test; the CLI exposes it as
  `adbcentral deploy-serve`.
- **In the GUI** a share ends on a warning, not on "can now connect", when the
  firewall's answer says other machines may be kept out
  (`connect_dialog.firewall_warning`: no rule added, a port left out, a Public
  network). A login auto-start that could not be set up is a warning too,
  never a failed share: the server is shared by then. The Connect dialog's
  share runs through `MainWindow.run_share_task(…, log=True)`, which logs what
  the share reports even after that dialog has closed.

## The GUI (`adbcentral/gui/`)

PySide6 (Qt 6), one engine call per user action, all blocking work on `QThread`s
so the UI never freezes. A Python thread never holds the last reference to a
QObject (Python would destroy it on that thread): workers share plain state, and
the window's thread collects their results (see `shell_icons.py`).

```
app.py            QApplication bootstrap, theme, excepthook, app-user-model-id
  embedding.py      --embed-into / --api-port / --hide: living inside a host window, its size and DPI
  control_api.py    the control API: HTTP + JSON on 127.0.0.1 with a token, events, device commands
  taskbar.py        the taskbar icon for Windows' light/dark mode, live; what a pin starts
main_window.py    menu bar, the tab row (device tabs, New ▾, Quick connect,
                  the work area; `ribbon` is its commands' part name), the session
                  tree (`sidebar`), log dock,
                  View › Layout (Standard / Compact), upgrade/self-update, shortcuts,
                  share/deploy actions
  welcome.py        the start page: Connect, Save a target, Discover, Pair, and the shortcuts
  session_drawer.py the session tree as a drawer: its handle, beside the page or over it
  session_cards.py  the session tree's rows: state dot, name, address and state, pin
  status_bar.py     the coloured status bar: state, messages by kind, ADB/devices/version chips
  session_grid.py   sessions side by side: the Pinned tab, its cells, and when it shows
device_tab.py     per-device tab; connects in the background; hosts the sub-panels;
                  the terminal's framed intro
  page_bar.py       the strip down the left edge: the device's pages (flat rows) and below a
                    line its actions (round buttons: Screen, Split, Reboot, More); Standard:
                    icons with names, Compact or too little room: icons only; in a cell of
                    sessions side by side one row of icons, the actions behind More
  quick_commands.py the Quick row above the Android terminal: one-click commands and their dialog
  console.py        AnsiConsole — the interactive shell terminal
    vtscreen.py       the VT100/xterm screen for full-screen programs (no Qt)
    screen_view.py    paints that screen over the console's scrollback
    shell_colors.py   what the console colours: words that say what happened, prompts, logcat lines (no Qt)
  terminal.py       reader thread that pumps shell bytes into the console
  local_terminal.py PowerShell / CMD sessions over pipes: environment, input, Ctrl+C, output transcoding
  logcat_view.py    live logcat with filtering + complete-save
  file_browser.py   device filesystem tree + push/pull; one per Files tab
  files_recovery.py the Files tabs after a reboot or adb root: one wait for the boot, then they list again
    file_open.py      opening files in their apps; device copies whose saves go back
    transfer_log.py   transfer history model + size measuring (no Qt)
    transfer_panel.py the Transfers panel: summary, table, retry, report
    file_icons.py     native file-type icons, with the glyphs as fallback
      shell_icons.py    Windows' file icons, fetched on a thread of their own
  apps_panel.py     package list / install / uninstall / start / stop
  controls_panel.py the responsive grid of device controls
  phone_panel.py    dialer / calls / SMS
  mirror_panel.py   scrcpy launch (window / embedded, scrcpy's own defaults) + recording
  tools_window.py   the adb & scrcpy window: copies in use, releases, updates (toolsdl)
    screencap_view.py the ADB screencap renderer, for builds where scrcpy does not run
    display_wall.py   every display side by side (IVI Displays); display_controls.py is a tile's key row
  device_commands.py ordered device commands off the UI thread; which display a key names
  device_access.py  the write-access dialog (adb root / disable-verity / remount)
connect_dialog.py / session_dialog.py / settings_dialog.py / deploy_dialog.py
scrollback.py     disk-archived scrollback so saves are complete under a flood
log_panel.py      leveled, filterable log dock
theme.py          dark/light stylesheets, emoji→QIcon, themed accents
sessions.py / settings.py   persisted saved targets + app settings (~/.adbcentral)
```

These patterns recur and are worth preserving:

- **Decoupled ingestion.** The shell and logcat never process incoming bytes on
  the receiving path. They enqueue + archive (both O(1)) and a timer renders a
  *bounded* slice per tick. That's what keeps the UI responsive under a million
  lines of output, and why a Save is always complete even if the on-screen buffer
  was trimmed (see `scrollback.py`). The one bound on that: each history file
  keeps to `Scrollback.HISTORY_LIMIT_MB` (1 GB; `history_limit_mb` in
  settings.json, 0 for none) and to less while the disk is nearly full, in two
  parts, the older one dropped once the newer is full, and a save says what
  went. Logcat archives on its reader thread, before
  any cap, and applies its Filter there too, so the caps only ever drop matching
  lines; a new Filter searches the whole archive. What the reader hands to the
  page stays bounded and cheap while nothing drains it (a hidden page, a
  minimised window): its backlog holds `_LINES_MAX` lines, an emptied batch
  leaves the list, and its count of dropped lines moves to the batch after it
  unless a filter change or Clear has made it stale (`_Capture.live_from`, the
  one mark of that moment, which the reader and the panel both read). The
  terminal's own text (Stop
  and reconnect notices, a submitted line, a screen clear) goes through the same
  queue when output is waiting, so it lands where it happened in the stream.
  A line typed while a command runs is drawn at once (it may be that command's
  answer); if the shell reads it as a command after all, that copy goes when
  the shell echoes it after its prompt. A line typed before a shell's first
  prompt is left to that echo.
- **Every adb client goes through `adbproc`.** `ADBHandler._exec` (one-shot
  commands), `_spawn` (streams, transfers, shells), `pair`, `run_attached`,
  `list_devices`, `adb version`, the `start-server` launcher and `kill-server`
  start their client with `adbproc.popen`: on Windows it is started
  suspended, put into the process's kill-on-close job, and resumed
  (`NtResumeProcess` on the handle Popen holds; a thread snapshot costs a
  tenth of a second), so it ends with the host, a crashed one too. The job
  lets what a client starts leave it silently: the adb server is shared and
  never ended with a client. The server started directly (`adb -a nodaemon
  server`, for sharing) is never a client and never in the job. `adbproc.run`
  is the one wait: *cancel* (an Event or a callable) and the time limit are
  looked at every `adbproc.POLL_S`, and either ends only the client, with exit
  code 124 (`ADBTimeoutError` / `ADBCancelledError`, `timed_out` /
  `cancelled` on the result). Tests fake adb at this seam (`conftest.FakeAdb`
  patches `adbproc.run`), or run a real fake adb process (`tests/fakeadb.py`).
- **Nothing slow on the window's thread.** What could take it for long goes
  elsewhere or is bounded. A logcat repaint spends at most
  `LogcatPanel._PAINT_BUDGET_S`, at the line cost it measures as it paints,
  and the newest lines that fit go on screen; terminals drawing at once share
  `AnsiConsole._SHARED_BUDGET` of each tick (`AnsiConsole._drawing`); both
  draw a batch as one edit of the document. Windows' file icons come from
  `shell_icons.ShellIcons`, whose worker asks the shell and makes a QImage (a
  QPixmap may not be made off the window's thread); a Files row asks when
  its name cell is drawn (`_NameDelegate`, `_ICON_LATER_ROLE`), so a folder
  of thousands asks for a screenful. Moving a widget to another parent
  applies the stylesheet again to all of its children, so a layout that
  changes (Device Control's columns) moves layout items, never widgets, and
  pages are built inside their final parent: `_build_control_view(place=…)`
  puts the empty Device Control among the pages before the screen and the
  controls are built in its cards, and `_LazyPage` hands itself to the
  page's factory. No program starts on the window's thread either: the
  Android terminal's `adb shell` opens on a thread (`_OpeningShell` stands
  in for the ShellSession meanwhile: running, nothing to read, input waits
  for it), and `LocalShellSession` starts PowerShell or CMD on one
  (`wait_started`, `start_error`; its writer and closers wait for it).
- **The edit region.** In `AnsiConsole` the synthetic prompt (Android shell over a
  pipe) and the line being typed are always the last characters of the document,
  and output is inserted above them. Typing while a command streams therefore never
  mixes with its output, and editing the line never touches it. The region's
  lengths (`_prompt_len`, `_line_len`) are document positions, which Qt counts
  in UTF-16 units (an emoji takes two); `_line` and `_cpos` are characters, and
  `_doc_len`, `_char_index` and `_doc_spans` convert (word and prompt colours
  are found in characters and painted in positions). What an input method is
  composing is drawn by the console itself in the edit line at the caret,
  underlined (`_preedit`): Qt's own drawing would put it wherever the caret
  was left in the scrollback. It counts in `_line_len` but is no part of
  `_line`, so Enter never runs it. A plain left press on a selection collapses it,
  so Qt never arms a drag: the view is editable, and a drag would move the
  text out of the document behind the edit region's back.
- **Reliable stop.** The Android shell runs on a device terminal, so Stop sends a
  real Ctrl+C (`\x03`): the command stops (`ping` prints its summary) and the
  shell stays. If within 3 s neither the device prompt nor anything but the
  terminal's own `^C` comes back (the command ignores Ctrl+C), or Stop is
  pressed again before the prompt, the hard path runs: it tears down the shell
  (which ends its own device-side process group, never anything device-wide),
  discards stale in-flight data via a current-reader guard, and reopens in the
  same folder. A program that answers the Ctrl+C with a prompt of its own
  (`sqlite3`, a shell with another prompt) is never reopened under the user.
  Restart shell takes the hard path at once, and over plain pipes (no PTY,
  where `Ctrl+C` can't signal the device) Stop always does.
  The PowerShell / CMD terminals start a typed interactive `adb shell` with
  `-t -t` (a device PTY), so there Stop sends a real Ctrl+C to the device and
  keeps the adb shell; a second Stop before the device prompt returns (or no
  answer within 3 s) reopens the local shell, re-enters the same adb shell and
  `cd`s back. That adb-shell mode ends only when PowerShell's or CMD's own
  prompt shows, never on a typed `exit`, which may leave only a shell inside
  it (`su`, `sh`, `run-as`): until then Stop, Tab and typed text keep going to
  the device. For a local command, Stop raises a real Ctrl+C in the shell's
  hidden console (`LocalShellSession.send_ctrl_c`: ADB Central attaches to that
  console for the call, ignoring the event itself, or a helper process does
  when ADB Central has a console of its own; shells are started with Ctrl+C
  handling on). As in a console window `ping` prints its summary, a REPL its
  KeyboardInterrupt, and the shell abandons the rest of the line, script or
  batch file (cmd's "Terminate batch job" question is answered yes); an adb
  server a typed `adb` forked has no console and is not touched. A command
  that ignores it without a word for 1.5 s, or a second Stop, has its
  processes ended (`LocalShellSession.kill_command`: never the shell, its
  `conhost.exe` or an adb server, see `proctree`); a shell whose prompt is
  still not back 1.5 s later (a loop inside PowerShell itself), or a third
  Stop, is replaced. What counts as the command's answer is any output since
  the moment the Ctrl+C was raised. The report of `send_ctrl_c` names that
  moment (`CtrlC.at`, taken just before the event) because the report follows
  the event a moment later, and a REPL has printed its KeyboardInterrupt and
  prompt by then; a command that answered runs on, and only another Stop ends
  it. Stop never types an answer for the user: a shell that runs no program
  and waits for a line itself (`pause`, `set /p`, `Read-Host`, a `-Confirm`
  question, the rest of a `>>` block) notices Ctrl+C only after reading one,
  and Enter would confirm, run the block or let the script go on, so it is
  replaced instead, when its prompt is still not back 3 s after the Ctrl+C. It
  gets as long as a command that ignores Ctrl+C because the prompt of a shell
  that did stop can take a while (a prompt function that asks git, a .NET call
  that has to return first). Only a shell already at its prompt (a background
  job was stopped) is sent an empty line, for a new prompt. Stop, the button
  and Ctrl+C alike, drops the lines of a paste that have not run yet, in all
  three terminals.
- **Local shells over pipes.** cmd and PowerShell run without a console, so
  `local_terminal` stands in for one: `PYTHONUNBUFFERED`, LF-only input written
  by a thread of its own, a `Read-Host` that shows its prompt, and an invisible
  OSC mark (`PROMPT_MARK_RE`) at the end of every prompt (a `prompt` /
  `set prompt=` typed in cmd, or a one-line `function prompt` in PowerShell,
  gets it again). The widget uses that mark (or a default prompt) to tell a
  command from input for a running program: conveniences (`ls`,
  `adb shell -t -t`, streaming `find`/Select-String for a plain `| findstr`,
  PowerShell's buffer width once the view was resized) apply only to commands.
  cmd's `ls` becomes `dir` only when the session's PATH has no `ls` of its own
  (Git for Windows, MSYS2, busybox). `local_terminal.find_command` looks that
  up, and the grep that `gnu_grep` asks for its version, once per session and
  off the UI thread, in the absolute folders of the session's PATH with its
  PATHEXT, never in the current folder (that is ADB Central's own working folder,
  not the shell's, and a `grep.bat` lying there would be run).
  PowerShell keeps the PC's execution policy (its startup script goes in with
  `-Command`). ConPTY, which would give
  findstr, `timeout` and progress output a real console, is not used.
  Over pipes cmd and most console tools write the console code page, while
  PowerShell, git and Python write UTF-8, so `OutputTranscoder` keeps each
  line that is valid UTF-8 and decodes any other with the code page. A read
  may end anywhere in a line: a character it cuts off is held for its rest
  (the start of a UTF-8 sequence when the line is UTF-8 up to there, else
  what the code page's incremental decoder cannot decode yet: the lead byte
  of a double-byte character), for `HOLD_GRACE_S` at most, and the rest of a
  code-page line that was cut inside a character or by a full read is decoded
  with the code page too, whatever it looks like by itself.
  cmd's `cls` writes nothing but a form feed to a pipe, so cmd's
  terminal alone turns on `AnsiConsole.set_form_feed_clears()`; everywhere
  else, and while a device terminal has the output, a form feed is a line
  feed, as on a terminal.
- **The Android shell's terminal.** `_AndroidShellWidget` opens
  `open_shell(tty=True)` (`adb shell -t -t`) unless the `android_shell_pty`
  setting is off: the device prints its own prompt and echo, and its programs
  write line by line. A hidden first line turns mksh's line editor off (adb
  gives the terminal no size, so it scrolled long lines sideways), sets
  `stty cols/rows` from the view and prints an OSC 7718 mark; output is held
  back until that mark (3 s at most), so neither the line nor the device's first
  prompt shows. The device prompt on the output tail (`[N|]host:/path $`, also
  from a nested `su`/`sh`) is what "ready" means: the console's at-prompt
  state (never "no" while a command runs, since the terminal echoes typed lines
  then too), paste pacing, a settled Ctrl+C and the folder for Tab. Input is
  one LF per line, never a trailing bare CR (adb.exe holds it) and never 0x1A
  (end of input to adb.exe), written by a thread of its own (`_ShellInput`), and
  a line typed before the first prompt waits for it (whatever follows the
  hidden line's mark, also a PS1 that looks like no prompt here). Such lines
  queue (`_early_lines`) and go out one per prompt; a line typed while some
  still wait goes behind them (sent at once it would run ahead of them), the
  console stays in typing-ahead mode until the queue is empty, and Stop clears
  it. Once the
  view is wider or narrower, the next command typed at the prompt carries
  `stty cols/rows` in front (its echo hidden); nothing is typed into a
  running program. The size is
  `AnsiConsole.cell_size`: whole character cells, margins and the scroll bar
  left out whether it shows yet or not. The hidden first line's mark carries
  the terminal's name (`tty`); it makes `ls` show what runs in green where
  the device's `ls` can colour (a function piping toybox's colours through
  `sed`: green and red kept, programs and scripts by name made green, every
  other colour dropped; Android 16's toybox has `--color` turned around),
  and leaves `grep` as it is (see the colour rules below). The reader
  folds adb.exe's CR CR LF into CR LF,
  carrying CRs across reads. A terminal shell that ends or reports an adb error
  before its first prompt (an adb without `-t`, a build without terminals)
  falls back to pipes, where the console draws the prompt; that is undone when
  a plain shell fails at once too (the device was the problem). A device
  without shell_v2 gives a terminal even over pipes: its prompt before any
  command gives that away, and it is set up like one.
- **Colour, Ctrl+C and full-screen programs.** The console draws output as
  lines (horizontal cursor moves included). A line of the view is at most
  `_LINE_MAX` (4,096) characters: Qt lays a line out whole for every insert
  into it and paints it whole, so output that never ends its line (minified
  JSON, base64) continues on the next line of the view (`_out_cut`), as a
  terminal wraps at its width. A cut line's block is marked (`_CUT`), Copy
  joins such lines again (`_selected_text`), and the saved history is
  untouched. Whole lines that need no format of their own are gathered and go
  in with what follows them as ONE insert (an insert per line makes a flood of
  short lines many times as slow), and a slice of the queue is cut at
  `_SLICE_LINES` lines as well as at `_SUB` characters. Moves and overwrites
  along a line work in document positions and never split a character
  (`_char_edge`). A tab moves to the next multiple of 8 columns, counting only
  the text since the tab before it. Colour it adds is kept for what
  matters; output with colours of its own keeps them. An owner that
  recognises its shell's prompt calls `mark_prompt()` after feeding the
  output, and the console colours that prompt (`shell_colors.prompt_spans`)
  unless it has colours of its own, in one quiet colour
  (`theme.TERM_PROMPT_COLORS`, which the prompts the console styles itself
  use too), red only for a failed command's status and root's `#`. A local
  shell's own prompt (PowerShell's, cmd's) is styled as it arrives in the
  stream (`_style_local_prompts_stream`), but only where the read ends with
  it or the terminal's OSC mark (or the first byte of that mark) follows it,
  and never on a device terminal: an output line that merely starts like a
  prompt has text after it. A line
  that was plain text from start to end and is a logcat line
  (`shell_colors.LogcatLines`) takes its priority's colour when it is a
  warning, error or fatal one (`COLOURED_LEVELS`), even when it came in
  several reads; the rest stay plain. In any other plain line, bar a prompt
  and the command after it, only the words `shell_colors.meaning_spans` finds
  are coloured (`theme.TERM_MEANING_COLORS`): errors, denials and blocks red,
  warnings amber, successes green. They are words of their own (not part of
  a path, a file name, an identifier or a `key=`), matched through a letter
  tree (`_trie`); `may_mean` rules most lines out before that, and a line's
  text and its words' formats go in as one edit, laid out once, so floods
  stay fast. The undrawn backlog is capped at about a
  second of drawing (`_backlog_cap`, from the measured rate). That rate
  (`_render_rate`) is taken from every tick that ran out of time with output
  still waiting, however little it drew (short lines are slow to draw, and
  slow drawing must be measured too), or that drew 32 KB; once everything is
  drawn, a rate below the first guess goes back to it. Ctrl+C on a
  device terminal calls `interrupt_output()`: the backlog goes, and so does
  what arrives before the terminal's own `^C` echo (held, released after a
  second or with the prompt if no echo comes); Stop in PowerShell/CMD drops
  the backlog too. A device terminal's owner calls `set_screen_input(fn)`:
  then output that needs a screen (the alternate screen, a scroll region,
  a cursor position on another line, moves up or down, lines inserted or
  deleted; home + ED 2 stays a plain clear) hands the rest of the stream to a
  `vtscreen.Screen` seeded with the view's last lines, painted by
  `ScreenView`, and every key goes to the program through *fn* (LF for Enter
  and Ctrl+M, never 0x1A), also the keys the window has shortcuts for; its
  cursor and status questions are answered there too. The screen's backlog
  is capped the same way, keeping the newest output (the program redraws),
  never past a switch of screens; Ctrl+C there drops it and still goes to
  the program. The screen goes when the program leaves the alternate screen
  (the view comes back as it was), at the next `mark_prompt()` on the main
  screen (its rows down to the cursor, and a few thousand that scrolled off,
  replace the lines it took over; untouched rows keep their formats), or at
  `end_screen()` when its terminal is gone (the adb shell in PowerShell/CMD
  ended). While it shows, our own notices wait until it goes. The Android
  shell resizes the device terminal of a running program with
  `ADBHandler.resize_terminal` (`stty -F` in a one-shot shell); an adb shell
  in PowerShell/CMD has no terminal name, so its programs keep the size they
  started with (`top` asks the screen for it). An escape sequence that a read
  cut off waits for the next read, in the console's saved history as on a
  program's screen. It is looked for only in the last 4,096 characters and
  only after the last string terminator there, and what follows the last ST
  of a read is tokenized without the DCS/SOS/PM/APC string form
  (`vtscreen._TOKEN_AFTER_ST`), since no string can end there: a read full of
  unfinished string starts costs no more than its length.

### Rapid tap bursts

`touch.py` holds the pure parts: parsing ``getevent -pl``, choosing the
touchscreen, scaling a display point into the panel's own units and building the
device-side loop. `ADBHandler.tap_burst` runs that loop in ONE ``adb shell`` so
no tap waits for the PC, prefers ``sendevent`` (the device's own tool, so the
events are packed for its kernel) when the shell may write to the input node,
and falls back to ``input tap`` otherwise — as it always does for a burst aimed
at another display, since an input node belongs to one screen, and on a display
turned against its panel (the panel reports in its own orientation; an explicit
``events`` burst turns the point back by the rotation ``dumpsys input`` reports).
The loop stops at the first refused tap, and prints its progress so the caller
can follow it; a burst is ended only when that progress stops coming.

### Push, pull and screen recording

adb prints its ``[ NN%]`` progress only to a terminal, never into the pipe
ADB Central reads. `ADBHandler._transfer` therefore measures the copy itself
(`_TransferWatch`, from the first second on): what a pull has written on this PC,
what the device holds for a push. A Windows folder lists each file with the
size it had when it was last closed (0 bytes for one adb still writes), so
there the watch asks every file that is listed differently from its snapshot
for its own size. Measuring never takes more than a fifth of the time, and
with a stall limit set the longest pause between two looks is a quarter of
it. `transfer_timeout` is that stall limit, not a deadline, and a pull that is
ended early removes the one file it created. `pulled()`, the files that are
new or changed against the snapshot taken before adb started, is also what a
pull's result counts: what it copied, not what its folder held before. A copy
that failed reports adb's own `error:` lines (the first five), which come
before its "1 file pushed" summary.

Android takes file names that Windows does not: with a `:` in the name NTFS
writes into a hidden stream of another, empty file and reports no error, a
trailing dot or space is dropped, and `nul` is a device. On Windows the engine
therefore picks the name a pulled file is stored under itself (`_pull_target`).
A name taken from the device is made one Windows can store
(`_windows_file_name`). A destination that was typed is read as Windows reads
it (`_typed_target`: its trailing dots and spaces go, so the path as typed
goes on naming the copy), and only the characters Windows forbids are
replaced. adb is given that path, a WARNING says so where a name was
replaced, and whatever looks at the copy afterwards (the transfer's result, a
recording's `_save_clip`, `edit_file`) uses the name it was stored under.

`replace_file` (the save path of `edit_file` and of the Files tab's editor and
Open) pushes the new content under a temporary name and writes it over the
file on the device (`cat` into it), so the file keeps its owner, mode and
SELinux label; the write counts only when the device's last line is its mark
(`remotefs.WRITTEN_MARK`: a device before Android 7 gives no exit status).
Writing over a file empties it first, so the device is asked before whether
its file system has room, and without it the save is refused with the file
as it was. If the write is cut short all the same (the file's
size-and-time stamp changed, or the device no longer answers), the pushed
copy stays beside the file and the error names it; the next save of that file
that works removes it.

A recording aimed at a folder (one that exists, or a path ending in a
separator) is given a file of its own there, named after the time
(`_recording_file`): into a folder adb would pull the clip under its device
name, which is not the path that is checked and returned afterwards. The
name is taken at once, as an empty file that holds it until the clip is
recorded (or the program exits), so two recordings started in the same second
each get a file. On Windows the path is read as Windows reads it before the
folder is looked up, as a pull's target is: the engine decides which folder
`clips ` names, whatever the file system would answer for the name as typed.
`bugreport` likewise returns the file that was saved: its path with `.zip`
added as adb adds it, or in a folder the file adb names.
`screen_record_continuous` records the next part while the last one is pulled,
so the pulls leave no gap. The recorder and transfer children run in a session
of their own on Linux and macOS, so a Ctrl+C in the terminal reaches Python
alone and the CLI can still stop the recording cleanly; children still running
when the interpreter exits are ended then, with their clean-up. Every child the
engine, scrcpy and the GUI's streams start is stopped through
`proctree.stop_process`.

### Shutdown

The window goes first. `MainWindow.closeEvent` detaches and parks its workers
(`_release_workers`), closes every tab's session and then calls
`mirror_panel.finish_recordings(window)`: while the window, the device
connections and the adb server are still there, a modal dialog names the
recordings that are still being stopped and saved and waits for their workers,
each within its own limits (scrcpy's close timeout, the engine's stall limit
for a pull). Stopping the server under the pull of a device recording would
lose the recording, and a scrcpy still writing its MP4 index would get the
exit's few seconds instead of its own. Only the dialog's button, **Close
without saving**, gives
up the wait (Esc and a close request do not); a recording that turned out not
to be saved is reported before the app goes. A "Run a command on ALL devices"
that is still running is called off as the workers are released
(`_BroadcastThread.stop()` sets the cancel event that each per-device
`shell(cancel=…)` carries, and the engine kills that adb at once): each
command may run for a minute, and the process does not exit before the last
of them has ended.

A closed tab, like a display tile taken off its wall, is destroyed through
`mirror_panel.delete_when_released`: it is only hidden until no screen panel
in it reports `still_closing()` (see Screens and recordings).
Destroying a panel destroys the scrcpy window embedded in it, which waits for
as long as a hung scrcpy does not answer, and a panel whose recording is still
being saved is the one that reports the result.

`gui/app.py::_stop_started_tools` runs when the app exits. It first waits
(3 s at most, `local_terminal.join_closers`) for the PowerShell / CMD terminals
the closing tabs ended: their process-tree kills run on daemon threads, which
died with the app before the kill landed and left the shell and its commands
running. A shell that had ended by itself (`exit`) may have left commands
running on its hidden console (`start /b ping -t`); closing its terminal ends
those too (`proctree.kill_tree(pid, include_root=False)`, on Windows, where
the open process handle keeps the PID the shell's own). Then `scrcpy.stop_all()`
closes any mirror this process started (every `ScrcpySession` registers
itself), all at once within one time budget,
and `ADBHandler.stop_server` stops the adb server if this process started it
(`tools.owned_adb_server`) and this PC is not sharing its devices. Turning
`stop_adb_on_exit` off leaves both running: the main window then releases
separate scrcpy windows (`MirrorPanel.keep_window_open`) before its tabs close.
The server steps run inside `tools.server_lock_patience`: another thread can
hold the server lock across a blocking adb call (a restart, a share, a closing
tab's disconnect), and past a few seconds the exit leaves the server running
rather than keep a closed app alive; other threads still wait for the lock.

### The adb server: one starter, one stopper

`tools.ensure_adb_server` is the only way ADB Central starts the local server. It
keeps the `adb start-server` launcher it spawned per port, and every caller that
finds the port dead while that launcher runs waits on it instead of spawning
another, each with its own timeout, outside the lock. The GUI pre-warm
(`gui/adb_path.prewarm_adb_server`, once per process), `MainWindow`'s startup
check, device tabs (`ADBHandler._connect`), restarts and the device list all
share it. A server that answers once a launcher ran is recorded as started here,
until that launcher ends without adb's "daemon started successfully": it found
a server there after all. A launcher keeps what its credit took the place of
(`_Launch.replaced`), and the record then goes back to that: a server this
process had started before, which was only slow to answer when the second
launcher ran, stays ADB Central's to stop (as far as the launcher before it said
so: that one is asked next), and any other is another program's, started in
the same moment, and is left alone.
`tools.kill_adb_server` is the only stopper (restart, "Stop sharing", tools
upgrades, exit): it waits until the port is released and forgets the record.
The default port follows `ANDROID_ADB_SERVER_PORT` (`tools.local_adb_port`), as
adb's own commands do, so the socket probes, the tracker and the start agree.
After startup the GUI compares the server's `host:version` protocol (and
`host:server-status` executable) with its own adb and warns about a server that
another adb would keep restarting.

Whatever stops the server holds the device tabs on it first
(`DeviceTab.prepare_for_adb_restart`, see The device tab): a restart, a share
or its undoing, a tools download or upgrade, a self-update. A plain adb
command that finds no server starts one itself, which ADB Central would not have
recorded (and, during a tools update, from the folder being replaced). **Check
for updates** therefore checks adb and scrcpy first, on a worker
(`_tools_check_worker`), and leaves the tabs alone: an answer of "up to date"
must not cost every tab its shell. The tabs are held only when the upgrade
that follows replaces a tool, and that upgrade reuses the check. The check
counts as a tool task until its answer is in, so a download asked for
meanwhile is turned away like any second tool task.

On a first launch without adb, where adb is downloaded by itself (auto-fetch
on, and a build exists for the machine), the window skips the startup check
that could only fail and waits in the state "waiting for the download of adb"
(`_adb_awaits_download`). The server starts once the download is in; a
download that fails, or never starts, still ends in the startup check, which
says what is wrong.

The device list (`devices.list_devices`) asks a running server over its
socket, which takes no adb. When it has to start the server and there is no
adb to start it with, `ADBNotFoundError` goes out: a missing adb is never an
empty device list. With `strict=True` (the GUI and the CLI) a server that
cannot start is a `ConnectionError` with the launcher's own words
(`last_adb_server_error()`).

### Write access to protected files

`ADBHandler.access_status()` reports root, `ro.debuggable`, the build type, the
dm-verity mode and the bootloader state from one shell call. `make_writable()`
runs `adb root`, optionally `adb disable-verity`, then `adb remount`, and
handles the reboots those need (after a reboot adbd is not root, so root runs
again). The GUI shows `gui/device_access.WriteAccessDialog` when a change is
refused (`is_permission_problem`), runs the choice through `DeviceTab`, and
holds every terminal meanwhile: the Android shell pauses and reconnects, and
PowerShell/CMD reopen the `adb shell` they were in, in the same device folder.
While held, the tab's shell-lost and reconnect paths leave the terminals alone
(`_release_terminals` brings them back, resumes a Logcat capture, lists a built
Files page's folder again and loads a built Phone page again), and a
Terminal opened for the first time meanwhile opens after the release.

### The device tab

`DeviceTab` connects on a worker and asks the device everything a new tab
needs in ONE `adb shell` (`_DeviceProbe`: prompt, build properties, feature
list, `wm size`, displays). The tab opens on the identity sections; the rest
follows from the same process. A probe that brought no profile, or one without
the feature list, runs once more a moment later (`PROBE_RETRY_MS`): a device
that is still starting answers adbd but lists no features, and classifies as a
phone whatever it is. A profile without features is kept meanwhile and applied
when the repeat brings none, since a head unit says "automotive" in its build
characteristics either way.

A network device that a tab's own `adb connect` connected is disconnected
again when the last tab on it closes (`_Connections`, the engine's
`owns_connection`). A connect that failed lets go of its handler through
`_release_connection` too: `adb connect` may have made the connection before
the connect failed (a device that never authorised this PC), a retry is then
answered "already connected" and owns nothing, so the first handler remains
the one to drop it with.

**Sessions side by side** (`session_grid.py`). A tab's menu chooses a session
for the Pinned tab; up to four share it. Three parts: `side_by_side()` is the
rule, from sizes alone; `SessionGrid` is the tab's page (cells, dividers, the
active cell, one maximized); `GridKeeper` (`MainWindow.side_by_side`) knows
which sessions are chosen and moves them.

- *Where a session is.* The `DeviceTab` itself moves, from the tab row into its
  cell and back; it is never made again, hidden from its timers or closed.
  `tabs.widget(i)` therefore does not know every session: use
  `MainWindow.all_pages()`, `_device_tabs()`, `current_page()`, `page_title()`,
  `show_page()` and `close_page()`. The control API's `index` counts
  `all_pages()`, where the sessions in cells stand in the place of their tab.
- *The move* (`GridKeeper.settle`). The grid's tab is open before a session
  leaves its own, so no other tab shows for a moment (a page that shows builds
  itself and starts its shell). The cell gets its place and size before the
  session gets into it: a change of parent costs about 60 ms (Qt works out the
  stylesheet for every widget again), so there is one, and one layout. A
  session that closes gets no other parent: its cell is hidden with it
  (`SessionGrid.bury`). A move waits for an open menu, a dialog and a dragged
  tab, unless it is the user's own doing; a room that changes during one is
  judged after it. scrcpy's window hangs on the top-level window (`_VideoHost`), which
  stays the same; the panel places it again (`ensure_embedded`).
- *When it shows.* Automatic: ADB Central's area is at least 1500 x 820 logical
  px and every cell gets `CELL_LEAST`; once shown it holds 40 x 30 px longer,
  and a size is judged when it has rested for 150 ms. The area is a host's
  slot, or the window less its menu, tab and status rows *as if they showed*
  (F11 and a maximized screen hide them, the log and the tree; while one of
  them is on, no session moves at all). An area folded away to nothing is no
  size to judge by. `CELL_LEAST` is
  a number, not the open pages' minimum: opening another page must not send
  four sessions back to tabs. "Always" drops only the 1500 x 820.
- *The minimum size* of the grid is what its sessions need as tabs, so the
  window (and a host, through `min_size`) is never asked for the grid's room.
- *The keyboard.* The framed cell has it, always: the frame follows the focus
  and any click in a cell (scrcpy's window reports its own: `frame_cell_of`),
  and whatever frames a cell gives its page the keyboard (`give_keyboard`). A
  page that takes the keyboard by itself (a shell that opened or came back)
  does so through `take_keyboard()`, which leaves it alone in another cell.
- *Remembered*: `grid_sessions` in the settings, a device and which of its
  sessions ("2", "terminal"), as soon as it knows its serial; the dividers as shares of the room (`grid_shares`).

It is not the split (`split_workspace.py`), and the menus keep the two apart:
**Sessions side by side** are whole sessions, each with all its pages, for a
screen with room. **Split pages** shows two or four single pages, of one
session in its own tab or of several in a Split tab, at any size, and lends
pages out of their sessions (a placeholder stays). The grid has splitters of
its own (a share of the room that is kept, a double-click that evens out)
rather than the split's `arrange()`, which builds every splitter anew and so
would move every session for each one that comes or goes. A session in a cell
can have its pages split like any other.

**The ADB-restart hold.** `prepare_for_adb_restart()` suspends everything in
the tab that runs adb by itself: the shells, a Logcat capture, a running wait
for the device (`_ReconnectThread.cancel()`: no adb command starts after it,
and nothing is reported) and a built Phone page. A wait asked for during the
hold is deferred. `finish_adb_restart(True)` starts the one recovery, for at
least the time an ended wait still had; `finish_adb_restart(False)` offers
Reconnect and releases the Phone page without loading it.

**The Phone page** has `suspend_for_device_loss()` /
`resume_after_reconnect(reload=True)`, named as on the Logcat page. While
held, its timers, a show, Refresh and the continuations of running jobs ask
nothing; a Refresh or a first show during the hold runs when it ends. A
reconnect and the end of an adbd restart load a built page again (a hidden
one when it is next shown). The call-state poll calls the engine in raw mode,
so a poll that fails is not logged as an error each time, and only a real
answer stops it: a device without a call state, a missing telephony service
or a permission denial show "No telephony", while a query that adb or the
device did not answer shows "Checking…" and is asked again. A support check
that failed, or that the device answered with nothing known, is not kept as
the answer either: Refresh, the next show and a reconnect ask again. End asks
the call state once more while the device is known to be idle, and sends the
End-call key only for a ringing or active call: with no call Android takes
that key for its power button.

**Which display a key names** is decided in one place,
`device_commands.input_display(display_id, displays, sdk)`. Android sends a
key without a display to whichever display has the focus, so on a device with
several displays, display 0 is named like any other where `input` takes a
display (API level 29 or later, and known); a device with one display, an
older Android or an unknown version keeps the plain command. Every key route
asks it: a tile's key row (`DisplayControls`), a screen's own keyboard route
and Device Control's provider (`MirrorPanel.key_display_id()`; `_KeyBatcher`
sends what its owner names) and the screencap view
(`ScreencapView.key_display_id()`). `DeviceTab._note_sdk` forwards the API
level to the screen panel and the display wall, and
`DisplayWall._sync_key_displays` tells each tile how many displays there are.
Taps keep the plain command for display 0: a tap without a display goes
there.

### Files

**Names that are never acted on.** A table's `unsafe_names` are left alone: on
the device side, names the listing could not identify exactly; on the PC side
(Windows), names that end in a dot or a space (`_inexact_local_name`), which
WSL, Git Bash and NTFS-3G make. Windows drops those characters from a path,
so a path to `photos.` reaches `photos`. Every row action refuses such a row
with a message (Delete, Rename, Edit, Open, entering the folder, Push, Copy,
a drag, a drop onto such a folder), and a path of that kind dropped from
outside is neither pushed nor copied.

**Device changes are judged by a mark.** A device before Android 7 gives adb
no exit status: `adb shell` exits 0 whatever the command did. The commands
the tab sends itself (New folder, New file, Paste, Rename) therefore go out
with the same mark as the engine's file commands (see The engine; the tab
keeps its own `_marked` / `_marked_done`) and count as done only when that
mark is the last line of the output. Delete is the engine's
(`ADBHandler.remove`, which refuses `/` and checks every path first); the tab
looks afterwards whether the items are gone (`_check_removed`), and its retry
after a refusal leaves out what the first try did remove, because the engine
deletes nothing while one of its paths is missing.

Storage that ignores case (/sdcard) answers for one item under both spellings
of its name. A rename to the same name in other letters therefore goes
through a temporary name in two steps (`remotefs._rename_cmd`), and the
engine's `move` and `copy` ask the device whether the folder found at the
destination is the source itself (`_in_other_letters`): `move` then renames
it instead of moving it into itself, and `copy` refuses.

**Rows and dialogs.** Events keep running while a dialog is open, and a
write-access retry may open another folder meanwhile. Device Delete and
Rename therefore take the folder together with the names before their
dialog, build their paths from it, and are dropped with a line in the log
when the pane shows another folder afterwards (`_remote_pane_left`).

**Saving.** The built-in editor notes a device file's `(size, modified)`
before the pull and after each save, as files opened in their apps do
(`_device_stamp`), compares it before saving and asks before it replaces a
file that something else changed. A PC file is saved through a temporary
file beside it, which then takes its place: on Windows with `ReplaceFileW`
(`_put_in_place`), which hands the old file's other data streams (the mark of
a downloaded file), its own permissions and its creation time to the new
one. A drive that cannot swap gets the plain rename, and a file that is in
use is written in place.

**Local copies** compare source and destination by where they really are
(`os.path.realpath`: junctions, links, `subst` and mapped drives resolved),
so a folder is never copied into itself through another name for it, and the
`copytree` hook (`_loop_guard`) leaves out, and reports, a link that leads
back into the folder being copied or to the folder the copy goes into.
`transfer_log.measure_remote` writes each path once (in a shell variable)
and cuts its commands at 100 paths or 24,000 characters, counted as a
Windows command line holds them: Windows starts no command line longer than
32,767 characters, and past that no size is measured at all.

### Screens and recordings

`MirrorPanel` shows one display: scrcpy embedded or in its own window, or ADB
screencap frames (`ScreencapView`). Starting is a replace operation: one
requested start waits while a launch is cancelled or the previous session
closes. `_screen_wanted()` says whether a screen shows or is on its way (not
after Stop) and `_screen_display()` for which display. A display picked
meanwhile is therefore the one that starts, the picker stays with the display
that is or will be on screen, and a change of renderer leaves a start that
waits alone (it picks its renderer when it begins) and brings no screen back
after Stop.

The screen's scrcpy gets scrcpy's own defaults: `start()` adds only the
display picked (`--display-id`, never for display 0), a camera, a recording,
what the user ticked (Settings: stay awake, screen off; Options: software
rendering, UHID keyboard), the window flags embedding needs and the audio
(`_apply_audio_options`: a head unit's `AUTOMOTIVE_AUDIO_ARGS`, nothing for any
other device, `--no-audio` when off or for a view with no sound of its own). A
change of the audio, or a device found to be a head unit after its screen
started, starts a running screen again in place (`_restart_for_audio`). A
failed start is tried once more with the same command (`_RETRIES`); a device
that refuses audio gets its screen without it.

A recording runs in one of two modes: `integrated` (scrcpy's own `--record`:
`_start_integrated_record` starts the screen again, the same way, recording,
and Stop recording closes it with WM_CLOSE so that the MP4 is finished and
starts it again without `--record`: one scrcpy, one encoder on the device) and
`device` (`screenrecord` on the device, pulled afterwards: with the ADB
screencap renderer, where no scrcpy runs). While scrcpy itself records or is
about to, `start()` refuses every other start: the start that carries the
recording may still be waiting, and another would take its place.
`_begin_record` notes the size and time of a file already at the chosen path
(`_rec_overwrites`), and `_recording_written()` takes a file for the recording
only once it holds data and is not that old file unchanged; it decides what is
reported as saved.

At most `max_live_screens` screens run at once, in all pages together
(`gui/screen_limit.py`). Nothing is counted there: every panel is asked
(`wants_screen()`), so a launch, a retry and a start that waits hold their
place too, and a start that replaces the panel's own screen keeps it
(`_start_due` bridges the turn of the event loop in between). A start without a
place pauses embedded or screencap screens that are out of sight, the least
recently seen first (`can_pause()`, `pause_screen()`); a paused screen starts
again when its page shows and there is room (`screen_limit.room().changed`,
which also says that a running screen has become one that may be paused).
Start all keeps the rest of its queue until then (`TileWall._held`); a hidden
wall goes on only with a free place and never pauses a screen, or two of them
would take the places from each other. From the third screen on, an embedded
start adds `--max-fps 30` and, where the display is larger, the `--max-size` of
`lighter_max_size()` (never below 720 px on the short edge; `_lighten`, the
setting `lighter_screens`). A retry keeps its screen's place in that order.

An embedded scrcpy window shares its input queue with ADB Central's window and
with a host program's: while its thread hangs, none of them gets input. A
daemon thread (`gui/scrcpy_watch.py`, only while a screen is embedded) asks
each such window once a second with a `WM_NULL`; one that stays silent for
`HUNG_S` (`HUNG_RECORDING_S` while scrcpy records) has its process ended there, as the UI thread may itself be waiting
for it, and the panel reads the outcome on its next poll
(`_on_scrcpy_hung`). When the device goes away (a reboot, or adb's own device
list says so: `ADBHandler.has_left()`; an adb that does not answer says
nothing), `DeviceTab` emits the registry's `device_gone`, and every panel of that
device, on any page, ends its embedded scrcpy on a worker without asking first; a scrcpy that records is closed the normal way, for its file's sake.

`still_closing()` is true while a panel is still needed after
`close_panel()`: a session starting or closing, the scrcpy of an integrated
recording, the workers that stop and save a recording, a recorder still
launching. `delete_when_released(widget, released=None)` (a closed tab; a
tile the display wall removes) hides the widget and deletes it once no panel
in it says so, looking again on every `screen_stopped` and on a 250 ms poll.
`finish_recordings(window)` is the exit's wait (see Shutdown). A separate
scrcpy window that does not answer is restored with `ShowWindowAsync`, never
waited for.


### Logcat, the log panel and the settings files

Python's matcher never releases the GIL, so a Filter or Highlight pattern
that backtracks catastrophically freezes the window whichever thread runs it.
`logcat_view.compile_filter` therefore matches as plain text whatever it
cannot trust, and says why: text that is no valid regular expression, nested
repeats, a repeat whose alternatives can match the same text (`_Overlaps`),
and a pattern that is too slow in a trial (`_too_slow`). The trial searches
three probe lines at growing lengths up to 512 characters, each within 10 ms,
and tries one start inside a run of one character at growing lengths up to
4,096, each within 4 ms: for ten common characters and for every character
the pattern names (64 at most), as the end of a line and with more after the
run. Repeats that can share such a run (`\s*\s*x`, `/+\s*/+x`) search an
ordinary line in no time, and a line with a few thousand of that character
for minutes.

The log panel keeps its record per level (`log_panel._Record`: the newest
20,000 lines of each), and its view holds no more than 20,000 lines, so
whatever "Show" is set to, a line on screen is in the record that Save and a
change of "Show" work from. In one list for all levels the hidden adb trace,
far more frequent than anything else, would push out errors that are still on
screen.

`settings.json` and `sessions.json` (and a targets file to import) are read
as `utf-8-sig`: a file edited by hand may start with a byte order mark
(PowerShell 5.1's `-Encoding UTF8`, an editor's "UTF-8 with BOM"), and read
as plain UTF-8 such a file does not parse, which leaves the defaults in its
place.

## ADB Central on Windows: its name, its taskbar icon, its pins

No program file of ADB Central's own making runs on a user's PC: up to 1.1.2 the
GUI ran as ADBCentral.exe, a copy of the interpreter whose icon and version
resources ADB Central rewrote (breaking its signature), and the wheel carried a
one-file exe that unpacked Python and Qt to the temporary folder on every start.
Antivirus programs report both as a threat. Now:

- **The GUI of a pip install runs in this Python's own `pythonw.exe`**, as it is
  installed (`cli.launch_gui` runs it in-process; the shortcuts start
  `pythonw -m adbcentral gui`). Task Manager names that process after Python's
  program file; the taskbar, the pins and the shortcuts show ADB Central's name and
  icon (the parts below).
- **Without PySide6, the bundled app** (`bundled.py`): the wheel carries the
  one-folder PyInstaller build zipped (`adbcentral/bin/adbcentral-gui.zip`), unpacked
  once per version to `%LOCALAPPDATA%\ADB Central\app-<version>\` into a temporary
  folder renamed into place when whole (a stamp written last, a fingerprint of the
  zip's entries, the count of its files), so a half-unpacked app never runs and a
  broken one is replaced; older versions' folders that are not running are removed.
  `adbcentral-gui` and the shortcuts (`pythonw -m adbcentral.bundled`) start it on
  its own; a run for another program (`--embed-into`) is waited for. The app records
  the Python and package that unpacked it (`adbcentral-source.json`), so its own
  shortcuts start that Python's `-m adbcentral.bundled`, which survives an update.
- **The copies earlier versions left** (`launcher.py`): an old ADBCentral.exe that a
  pin or a shortcut still starts runs its generated script, which calls
  `launcher.run_branded`: it starts `launch_gui` in the real interpreter and ends.
  At every start (and on a change of the taskbar's mode) the pins and the Desktop and
  Start-menu shortcuts that start an old copy are pointed at what starts ADB Central
  now (`winshell.revive_shortcuts`, through `retarget_shortcut`, which keeps their
  app ID and icon), and `launcher.retire` removes the copies (`~/.adbcentral/launcher/*`,
  `~/.adbcentral/gui/adbcentral-gui-*.exe`, and those of 3.1 and earlier in the
  temporary folder) that are not running and that nothing starts any more.
- **The window's identity** (`winshell.set_window_identity`, from
  `gui/taskbar.py`). The main window carries the app ID and what a pin shows
  and runs: `RelaunchCommand` (what the shortcuts start, see below), the name
  and the icon. Windows keeps 255 characters of each, so the command
  is a module name rather than a script path, with an 8.3 fallback.
- **The icon follows the taskbar's mode.** `scripts/make_icon.py` draws the
  dark and a light variant; `winshell.icon_file()` keeps lasting copies in
  `~/.adbcentral/icons` (shortcuts must not point into a pip-upgraded package or
  the folder of an app an update replaces). A native event filter catches
  `WM_SETTINGCHANGE` "ImmersiveColorSet"; after a short pause the window icon
  follows `SystemUsesLightTheme`, and the icons of ADB Central's pins, Start-menu
  and Desktop shortcuts follow in a worker thread (their `.lnk` files, through
  `IShellLinkW`, which keeps their app ID). Shortcuts are written through COM
  with the app ID (so a pin made of one groups with the running window), and an
  out-of-date one is rewritten once, never on every launch. The shell is only
  touched on the real `windows` platform, never from the tests' offscreen
  windows.

What a shortcut or a pin starts is decided in `cli._resolve_gui_target`: with
PySide6, `pythonw -m adbcentral gui` of this interpreter; without it and with the
bundled app, `pythonw -m adbcentral.bundled`; in the bundled app, the same through
the Python that unpacked it (else the app itself, as for an app unzipped from a
GitHub release). Where nothing starts the GUI at all (no PySide6 and no bundled app)
no shortcut is written (`_no_gui`). The PowerShell fallback that writes a shortcut
where COM fails holds no value in its script: name, target, arguments, folder and
icon travel in `ADBCENTRAL_LNK_*` environment variables, because a path with an
apostrophe or a typographic quote would end a quoted string in the script.
`winshell.pinned_shortcuts()` covers `User Pinned\TaskBar` and
`User Pinned\ImplicitAppShortcuts\*`, where Windows keeps the pin of a window whose
app ID no Start-menu shortcut has.

## Packaging

- `pyproject.toml` — package metadata, the console-script/gui-script entry
  points, optional extras (`gui`, `winrm`, `all`), and package assets.
- `adbcentral-gui.spec` + `scripts/build_exe.py` — PyInstaller build of the GUI as
  one folder (`dist/ADBCentral/`: `ADBCentral.exe` and `_internal/`; never one file,
  never packed), zipped to `dist/ADBCentral-<version>-win64.zip` (the GitHub release)
  and `adbcentral/bin/adbcentral-gui.zip` (the wheel). `collect_all` pulls the entire
  pywinrm/NTLM stack so WinRM works in the frozen app. `scripts/gui_entry.py` is the
  frozen entry point (with a startup self-test hook).
- `scripts/release.py` — copy that zip into `adbcentral/bin/` (package data,
  git-ignored), build wheel+sdist, check that every wheel carries the zipped app with
  `ADBCentral.exe` in it and no program file. Pushing a `v*` tag builds and publishes
  the same files on the GitHub Release (`.github/workflows/release.yml`).

## Where things live at runtime

```
~/.adbcentral/
├── tools/            downloaded adb + scrcpy (verified against the publisher's checksum)
├── settings.json     theme, fonts, defaults   (+ .lock, cross-process writes)
├── sessions.json     saved targets            (+ .lock; re-read and merged before each write)
├── session-pins.json the pinned ones again, by name and device: an older version drops the
│                     pins when it writes sessions.json
├── sharing.json      ports shared with `serve`, the startup task's port and adb keys
├── logs/             temp scrollback archives (cleaned on close; 1 GB each at most;
│                     named after their process, which holds a lock there while
│                     it runs, so a start's clean-up spares another's)
├── launcher/         Windows, 1.1.2 and earlier: renamed interpreters, removed once nothing starts them
├── gui/              Windows, 1.1.2 and earlier: copies of the one-file exe, removed likewise
├── icons/            the dark and light icons that shortcuts and pins point at
└── crash.log         uncaught GUI errors
```

All of these resolve through `config.user_dir()` / `user_path()`, which re-read
`HOME`/`USERPROFILE` on every call.

One folder is outside it on purpose, on Windows under `%ProgramFiles%\ADB Central\`,
where only administrators can write: `adb\`, the copy of adb that the SYSTEM
startup task runs (`devices._protected_adb`). It runs as SYSTEM, so it is never
taken from a folder another account could have filled first.
