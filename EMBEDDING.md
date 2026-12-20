# Embedding ADB Central in your own program

The whole ADB Central app (device tabs, terminals, logcat, files, the device screen,
dialogs) can live inside a window of your own program and be driven from it. It
works with any program that has a window: PyQt5, PySide6, PyQt6, Qt C++, Python Tk,
wxPython, C# WinForms and WPF, Win32 and C++, Delphi and Electron.

ADB Central runs as a **process of its own** inside the area of your window you give
it. Its Qt never meets your program's toolkit, and if one of the two programs
crashed, the other would keep running. It fills that area, follows its size and
its DPI setting, keeps its dialogs in front of your window, and closes when the
area is destroyed. Your program drives it through a small **control API**: JSON over
HTTP on `127.0.0.1`, protected by a token.

- [How it works](#how-it-works)
- [Two ways to hold it](#two-ways-to-hold-it): a child window, or a window of its own over the area
- [Pick your framework](#pick-your-framework)
- [Python: PyQt5, PySide6, PyQt6](#python-pyqt5-pyside6-pyqt6)
- [Python: Tk and wxPython](#python-tk-and-wxpython)
- [C#: WinForms and WPF](#c-winforms-and-wpf)
- [Qt C++](#qt-c)
- [Win32, C++ and Delphi](#win32-c-and-delphi)
- [Electron](#electron)
- [The control API](#the-control-api)
- [Pause, resume and screens](#pause-resume-and-screens): while your program replaces adb or scrcpy
- [Settings](#settings): ADB Central's settings on your own Settings page
- [Device audio and the tools](#device-audio-and-the-tools-for-a-program-that-holds-adbcentral)
- [Rules for a smooth embed](#rules-for-a-smooth-embed)
- [What has been tested](#what-has-been-tested)

## How it works

1. **Give ADB Central an area of your window that has its own window handle** (HWND).
   Every toolkit has a container for this: a panel, a frame, a native widget.
2. **Start ADB Central with that handle**, with a random token in the environment
   variable `ADBCENTRAL_API_TOKEN` (so the token never appears on a command line):

   ```text
   ADBCentral.exe --embed-into <HWND> --api-port 0 --handshake-file <file>
   ```

   (`ADBCentral.exe` is the app in `ADBCentral-x.y.z-win64.zip` of a GitHub release.)

   With ADB Central installed in a Python (`pip install "adbcentral[gui]"`), start
   `pythonw -m adbcentral.gui.app` with the same options instead.

   | Option | Meaning |
   |---|---|
   | `--embed-into HWND` | The area to live in: its handle, in decimal or `0x` hex. |
   | `--hosting HOW` | `child` (the default) or `owned`: see [Two ways to hold it](#two-ways-to-hold-it) (since 1.3.0). |
   | `--api-port PORT` | Start the control API on this port. `0` picks a free one. |
   | `--handshake-file FILE` | Where ADB Central writes how to reach the API, once its window is up. |
   | `--hide PARTS` | Leave out parts of ADB Central's window, comma separated: `menubar`, `ribbon` (the tab row's commands: New, Quick connect and ⛶; also `toolbar`), `sidebar` (the session tree; also `tree`), `statusbar`, `log`, `settings` (ADB Central's own ways to its settings, for a program that shows them on its own page: see [Settings](#settings)). |
   | `--layout LAYOUT` | View › Layout for this run, `standard` or `compact`, from the first paint (since 1.2.0; not saved). Give your own, so ADB Central never comes up in another one first. |
   | `--theme NAME` | The theme for this run, its key or its name (`dark` or `Black`, `light` or `White`), from the first paint (since 1.2.0; not saved). |
   | `--host-name NAME` | Your program's name, for what ADB Central says of it: "NAME updates ADB Central" (since 1.6.0; `launch(host_name=...)`, `ADBCentralWidget(host_name=...)`). Without it: "The host program". |

3. **Wait for the handshake file.** ADB Central writes it in one go when it is ready,
   usually within a few seconds:

   ```json
   {"api": "http://127.0.0.1:52817/v1", "port": 52817, "token": "…", "pid": 18320,
    "version": "1.4.0", "api_version": 1, "window": 3540230, "embedded": true}
   ```

   If it cannot start, the file says why instead: `{"error": "there is no window 5 to go into", "pid": 18320}`.

4. **Call the API** with the header `Authorization: Bearer <token>`.

ADB Central follows the size of its area by itself, so your program needs no resize
code. It closes when the area's window is destroyed, or on `POST /v1/quit`.

Python programs do steps 2 to 4 with one call, `adbcentral.embed.launch(parent=hwnd)`,
or with the ready-made Qt widget.

## Two ways to hold it

Since 1.3.0, on Windows. `--hosting` (`launch(hosting=...)`, `ADBCentralWidget(hosting=...)`)
says how ADB Central lives in your area. The handshake and `GET /v1/info` report it as
`hosting`.

- **`child`** (the default, and the only way before 1.3.0): ADB Central's window is a child
  window inside the area. Windows clips and moves it with your window, and your title bar
  stays active while the keyboard is in ADB Central. Windows makes a window wait for the
  windows of other programs tied to it: their hidden `IME` windows (once the keyboard was
  inside), their dialogs, and, while the keyboard is inside, the input queue they share.
  ADB Central undoes the first two, its own and those of the scrcpy windows inside it (see
  [When something hangs](#when-something-hangs)).
- **`owned`**: ADB Central's window is a frameless window of its own that belongs to your
  top-level window and is laid exactly over the area. It stays in front of your window, has
  no taskbar button, and keeps its keyboard input apart from yours. While it does not
  answer, it lets go of your window, so that yours does not wait for it, and belongs to it
  again once it answers.

### When something hangs

Measured on Windows 11 with real windows and stand-in programs, one of them not answering
for 4 s: the longest of minimise, restore, maximise, move and raise of the host's window,
1 s into that (`python tests/real_windows.py` repeats it):

| | What does not answer | Before 1.3.0 | Now | With `ADBCENTRAL_PART_INPUT=1` |
|---|---|---|---|---|
| `child` | ADB Central or a scrcpy in it, the keyboard in your program | 3.0 s | 0.02 s | 0.02 s |
| `child` | ... the keyboard inside (your program has joined its input with ADB Central's) | 3.0 s | **3.0 s** | 0.02 s |
| `child` | ADB Central, with a dialog of it open | 3.0 s | **3.0 s** | 0.02 s |
| `owned` | ADB Central | 0.02 s | 0.03 s | 0.02 s |
| `owned` | A scrcpy in it | 3.0 s | **3.0 s** | 0.03 s |

Each row covers minimise, restore and maximise, the keyboard having been inside before. With
`owned` and ADB Central hanging for 12 s after keys were typed into it, each of them took
under 0.1 s.

What still waits, waits until the program answers again (an embedded scrcpy that hangs is
ended after about 4 s). In the first moments of a hang (0.05 s into it) all but the first
row wait, also with the input parted.

Two switches, read as ADB Central starts:

- **`ADBCENTRAL_WINDOW_TIES=0`** in its environment, or `--window-ties off`
  (`launch(extra_args=("--window-ties", "off"))`), turns all of this off: for a program
  that takes care of it itself. Without a host it runs only while a scrcpy is shown inside
  ADB Central's window.
- **`ADBCENTRAL_PART_INPUT=1`** also parts the input of a thread that has not answered for
  0.4 s from the others', and joins it again as it was once it answers. Off by default: keys
  typed in that time go to the other program.

ADB Central changes only windows of its own and of the scrcpy it has started. If your
program's area is gone while ADB Central hangs, it ends itself after about 8 s (30 s while
it records).

| With `owned` | |
|---|---|
| Move and resize | Followed as Windows reports them (usually 1 to 3 ms behind in the test), with a look every 120 ms as well. |
| The area hidden (another tab page), your window minimised | ADB Central's window hides, and shows again. |
| The area partly scrolled out or cut off by a parent window | Cut at the same edge. Only window handles count: in Qt, a parent widget without a window of its own (a scroll area's viewport) does not cut it. |
| Your dialogs | Stay in front. Under a modal one, which disables your window, ADB Central takes no clicks either. |
| Something of yours drawn over the area | Is covered, unless it is a top-level window. |
| A click in ADB Central | Activates its window, so your title bar looks inactive: the active window is the one that has the keyboard. Your program can keep its title bar drawn as active by answering `WM_NCACTIVATE` itself. |
| `POST /v1/focus` | Windows lets another program's window come forward only with the active program's leave. `launch(...).focus()` gives it. From another language call `AllowSetForegroundWindow(pid)` first. The answer says `{"focused": false, "reason"}` when it was refused. |
| Your window closed | ADB Central ends, as with `child`. |

While ADB Central hangs in `owned`, its last picture stays over the area for as long as the
area is where it was. Once your window is minimised, moved or shows another page, the
picture goes within a tenth of a second and comes back when ADB Central answers. If your
program ends while ADB Central hangs, ADB Central is ended after about 5 s. A host that is
always on top (`WS_EX_TOPMOST`) keeps ADB Central over it.

## Pick your framework

| Your program | The area ADB Central goes into | Its handle |
|---|---|---|
| PyQt5, PySide6, PyQt6 | `ADBCentralWidget` | (the widget does it) |
| Python Tk | `tk.Frame` | `frame.winfo_id()` |
| wxPython | `wx.Panel` | `panel.GetHandle()` |
| C# WinForms | `Panel` | `panel.Handle` |
| C# WPF | a WinForms `Panel` in a `WindowsFormsHost` | `panel.Handle` |
| Qt C++ | a `QWidget` with `Qt::WA_NativeWindow` | `widget->winId()` |
| Win32, C++, Delphi | a child window (`CreateWindowEx`, a `TPanel`) | the HWND, `Panel.Handle` |
| Electron | a frameless child `BrowserWindow` over the area | `getNativeWindowHandle()` |

## Python: PyQt5, PySide6, PyQt6

`adbcentral.embed_qt.ADBCentralWidget` is a widget you put in any layout. It uses the Qt
binding your program has already imported (PyQt5, PySide6, PyQt6 or PySide2), and
starts ADB Central the first time it is shown.

```python
from adbcentral.embed_qt import ADBCentralWidget

view = ADBCentralWidget(hide=("menubar",))
view.started.connect(lambda: view.client.open("R58M12345", page="files"))
view.event_received.connect(lambda event: print(event["type"], event))
layout.addWidget(view)
```

`view.client` is a `adbcentral.embed.Embedded` client: `devices()`, `tabs()`,
`open(serial, page=...)`, `show(...)`, `screen(serial)`, `shell(serial, command)`,
`call(serial, method, *args)`, `set_ui(...)`, `dialog(name)`, `quit()`, and for
ADB Central's settings `settings_schema()`, `settings()`, `apply_settings(changes)` and
`run_settings_action(key)` (see [Settings](#settings)). The widget's signals are
`started`, `failed(str)`, `event_received(dict)`, `finished`,
`minimum_changed(width, height)` and `settings_changed(list)` (the keys of the
settings that changed; also an `event_received` of type `settings_changed`).

Some of ADB Central's pages need more room than others (in a program scaled to 125 %,
with a phone's tab open and the menu bar hidden, from about 420 × 180 for Phone to
420 × 330 for Remote Control: see "The minimum size" under
[Coming from TurboADB](#coming-from-turboadb)). `minimum_changed` says how big the
widget must be, in your program's own pixels, so that ADB Central is not cut off (also
`view.adbcentral_minimum`). With
`ADBCentralWidget(follow_minimum=True)` the widget makes that its minimum size (never
below 320 × 240), so your layout makes room by itself. Without it, the widget's
minimum stays yours to set. A new minimum counts once it has held for 0.3 s, because
ADB Central's minimum jumps for a moment as it starts.

ADB Central itself runs on PySide6, in a process of its own. In a program whose
Python has no PySide6 (a PyQt5 program, say), the widget starts the app that
ADB Central's Windows wheel carries (unpacked once per version to
`%LOCALAPPDATA%\ADB Central\app-<version>\`), so nothing needs to be installed for it.
Elsewhere, point the widget at the app unzipped from a GitHub release:
`ADBCentralWidget(exe=r"C:\Tools\ADBCentral\ADBCentral.exe")`.

`ADBCentralWidget(layout="standard", theme="light")` (and `launch(layout=, theme=)`)
starts ADB Central in your program's layout and theme from its first paint (since 1.2.0).

[`examples/embed_in_qt.py`](examples/embed_in_qt.py) is a complete program with its
own toolbar above an embedded ADB Central: `python examples/embed_in_qt.py`, or add
`PySide6` to run it with PySide6.

## Python: Tk and wxPython

`adbcentral.embed` needs only the standard library, so it works with any toolkit:

```python
import tkinter as tk
from adbcentral.embed import launch

root = tk.Tk()
root.geometry("1300x850")
area = tk.Frame(root)
area.pack(fill="both", expand=True)
root.update_idletasks()                    # the frame needs its window before it has a handle
tadb = launch(parent=area.winfo_id(), hide=("menubar",))
tk.Button(root, text="Open phone", command=lambda: tadb.open("R58M12345", page="files")).pack()
root.protocol("WM_DELETE_WINDOW", lambda: (tadb.quit(), root.destroy()))
root.mainloop()
```

```python
import wx
from adbcentral.embed import launch

app = wx.App(False)
frame = wx.Frame(None, title="My program", size=(1300, 850))
area = wx.Panel(frame)
frame.Show()
tadb = launch(parent=area.GetHandle(), hide=("menubar",))
app.MainLoop()
```

`launch()` waits until ADB Central is up (a few seconds). To keep your window
responsive meanwhile, call it on a thread (see [which calls wait](#rules-for-a-smooth-embed)). `launch(exe=...)` starts the standalone
`ADBCentral.exe` (unzipped from a GitHub release) instead of the ADB Central of this Python.

## C#: WinForms and WPF

**WinForms.** A `Panel` is the area. Start ADB Central once the form is shown, and read
the handshake without blocking the form:

```csharp
using System.Diagnostics;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text.Json;

var area = new Panel { Dock = DockStyle.Fill };
Controls.Add(area);
var http = new HttpClient();
string api = "";

Shown += async (_, _) =>
{
    var token = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
    var handshake = Path.Combine(Path.GetTempPath(), $"tadb-{Guid.NewGuid()}.json");
    var start = new ProcessStartInfo(@"C:\Tools\ADBCentral\ADBCentral.exe",
        $"--embed-into {area.Handle} --api-port 0 --handshake-file \"{handshake}\" --hide menubar")
        { UseShellExecute = false };
    start.Environment["ADBCENTRAL_API_TOKEN"] = token;
    Process.Start(start);
    while (!File.Exists(handshake)) await Task.Delay(100);
    api = JsonDocument.Parse(File.ReadAllText(handshake)).RootElement.GetProperty("api").GetString()!;
    File.Delete(handshake);
    http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
};

// from a button: always await, so the form keeps running while ADB Central answers
// await http.PostAsJsonAsync(api + "/open", new { serial = "R58M12345", page = "files" });
```

**WPF.** WPF controls have no window handle of their own, so host a WinForms panel
in a `WindowsFormsHost` (set `<UseWindowsForms>true</UseWindowsForms>` in the
`.csproj`), and do the same as in WinForms with that panel's handle:

```xml
<WindowsFormsHost><wf:Panel x:Name="CentralArea"/></WindowsFormsHost>
```

Start ADB Central in `ContentRendered`, when the panel has its handle. WPF elements
cannot be drawn on top of the ADB Central area (popups and dialogs can).

## Qt C++

```cpp
auto *area = new QWidget(this);
area->setAttribute(Qt::WA_NativeWindow);
area->setAttribute(Qt::WA_DontCreateNativeAncestors);
layout->addWidget(area);

auto env = QProcessEnvironment::systemEnvironment();
env.insert("ADBCENTRAL_API_TOKEN", token);
auto *process = new QProcess(this);
process->setProcessEnvironment(env);
process->start(exePath, {"--embed-into", QString::number(area->winId()),
                         "--api-port", "0", "--handshake-file", handshakePath});
// poll for the handshake with a QTimer, read it with QFile + QJsonDocument, and call
// the API with QNetworkAccessManager (asynchronous) and "Authorization: Bearer <token>"
```

## Win32, C++ and Delphi

Create a child window as the area, and start ADB Central with its handle:

```cpp
HWND area = CreateWindowExW(0, L"STATIC", nullptr, WS_CHILD | WS_VISIBLE,
                            0, 40, width, height - 40, hMainWnd, nullptr, hInst, nullptr);
SetEnvironmentVariableW(L"ADBCENTRAL_API_TOKEN", token.c_str());
std::wstring cmd = L"\"C:\\Tools\\ADBCentral\\ADBCentral.exe\" --embed-into "
    + std::to_wstring((UINT_PTR)area) + L" --api-port 0 --handshake-file \"" + handshake + L"\"";
CreateProcessW(nullptr, cmd.data(), nullptr, nullptr, FALSE, 0, nullptr, nullptr, &si, &pi);
SetEnvironmentVariableW(L"ADBCENTRAL_API_TOKEN", nullptr);
// main window: WS_CLIPCHILDREN, and on WM_SIZE MoveWindow(area, ...): ADB Central follows
// API: WinHTTP or libcurl, from a worker thread
```

In **Delphi**, the area is a `TPanel`:

```pascal
uses Winapi.Windows, System.SysUtils, System.IOUtils, System.JSON;

procedure TMainForm.StartADBCentral;
var
  CommandLine: string;
  Startup: TStartupInfo;
  Process: TProcessInformation;
begin
  FToken := TGUID.NewGuid.ToString + TGUID.NewGuid.ToString;
  FHandshake := TPath.Combine(TPath.GetTempPath, TGUID.NewGuid.ToString + '.json');
  SetEnvironmentVariable('ADBCENTRAL_API_TOKEN', PChar(FToken));   // inherited, never on the command line
  CommandLine := Format('"%s" --embed-into %d --api-port 0 --handshake-file "%s" --hide menubar',
    [ADBCentralExe, PanelADBCentral.Handle, FHandshake]);
  FillChar(Startup, SizeOf(Startup), 0);
  Startup.cb := SizeOf(Startup);
  if not CreateProcess(nil, PChar(CommandLine), nil, nil, False, 0, nil, nil, Startup, Process) then
    RaiseLastOSError;
  SetEnvironmentVariable('ADBCENTRAL_API_TOKEN', nil);
  CloseHandle(Process.hThread);
  CloseHandle(Process.hProcess);
  HandshakeTimer.Enabled := True;   // a TTimer: no waiting loop on the form's thread
end;

procedure TMainForm.HandshakeTimerTimer(Sender: TObject);
var
  Info: TJSONValue;
begin
  if not TFile.Exists(FHandshake) then Exit;
  HandshakeTimer.Enabled := False;
  Info := TJSONObject.ParseJSONValue(TFile.ReadAllText(FHandshake, TEncoding.UTF8));
  try
    FApi := Info.GetValue<string>('api');
  finally
    Info.Free;
  end;
  TFile.Delete(FHandshake);
end;

// Requests: THTTPClient with CustomHeaders['Authorization'] := 'Bearer ' + FToken, run in
// TTask.Run (or with THTTPClient's asynchronous methods), never on the form's thread.
```

## Electron

A web page is one window, so HTML cannot hold ADB Central. Give it a frameless child
window placed over the area, and move it with the main window. Keep the token and
the API calls in the main process, and reach them from the page over IPC.

```js
const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const crypto = require('crypto');

const area = new BrowserWindow({ parent: mainWindow, frame: false, show: false, skipTaskbar: true });
const place = () => {
  const b = mainWindow.getContentBounds();
  area.setBounds({ x: b.x, y: b.y + 40, width: b.width, height: b.height - 40 });
};
place(); area.show();
mainWindow.on('move', place);
mainWindow.on('resize', place);

const hwnd = area.getNativeWindowHandle().readBigUInt64LE().toString();
const token = crypto.randomBytes(32).toString('hex');
spawn(exePath, ['--embed-into', hwnd, '--api-port', '0', '--handshake-file', handshakePath],
      { env: { ...process.env, ADBCENTRAL_API_TOKEN: token }, stdio: 'ignore' });
// read the handshake, then: fetch(api + '/devices', { headers: { Authorization: `Bearer ${token}` } })
```

## The control API

Every request needs `Authorization: Bearer <token>`. Bodies and answers are JSON. An
answer is `{"ok": true, "result": …}`, or `{"ok": false, "error": "…"}` with an HTTP
status of 400 (bad request), 401 (no or wrong token), 403 (a web page), 404 (no such
device, tab or request), 405, 409 (not possible now) or 504 (ADB Central's window was
busy, for example with a dialog open).

| Request | Body | Result |
|---|---|---|
| `GET /v1/info` | | Version, process, window handle, pages, parts, dialogs and the device commands offered, and `settings_schema` (the schema version of [Settings](#settings); missing before 1.1.0). Since 1.3.0 also `hosting` (`child`, `owned`, or `""` when it is in no other program's window), `busy` (see [What would be lost](#what-would-be-lost)), `paused`, `pause_reason`, `screens` (see [Pause, resume and screens](#pause-resume-and-screens)). Since 1.4.0 also `sidebar`: the session tree shows. |
| `GET /v1/devices` | | Every device adb reports: `serial`, `state`, `online`, `network`, `model`, `open`. |
| `GET /v1/tabs` | | The open tabs: `tab` (a number), `index`, `title`, `kind`, `serial`, `page`, `connected`, `current`. Since 1.3.0 also `grid`: true for a session shown side by side with others in the Pinned tab. Each of them is listed, and `show`, `open`, `close` and `screen` work on it, like any other; `index` counts them too. |
| `POST /v1/open` | `{"serial"}` or `{"host", "port"}`, optional `"page"` | Opens the device's tab, or brings the open one up, on that page. A page asked for before the device has connected is shown once it has. |
| `POST /v1/show` | `{"serial"}` or `{"tab"}`, optional `"page"` | Brings a device tab up. |
| `POST /v1/close` | `{"serial"}` or `{"tab"}` | Closes a tab. |
| `POST /v1/screen` | `{"serial", "action": "start" or "stop", "display_id"}` | Starts or stops the device's screen in Remote Control. |
| `POST /v1/device` | `{"serial", "method", "args": [], "kwargs": {}}` | Runs one device command and returns its result: `{"success", "value", "error", …}`. |
| `GET /v1/ui` | | Which parts show, the theme, and the window's minimum size (see [Size and DPI](#rules-for-a-smooth-embed)). |
| `POST /v1/ui` | any of `menubar`, `ribbon` (or `toolbar`), `sidebar` (or `tree`), `statusbar`, `log`, `settings`, `toasts` (since 1.5.0, see [Toasts and progress](#toasts-and-progress)) and `theme` | Shows or hides those parts, or changes the theme. `GET /v1/ui` reports both names of each part. |
| `POST /v1/dialog` | `{"name": "settings", "new_target", "connect" or "about"}` | Opens one of ADB Central's dialogs (for a program that hides ADB Central's menu bar). |
| `POST /v1/toast` | `{"toast", "action"}` | Since 1.5.0. Presses a button of a toast your program shows. 404 when it is too old. |
| `POST /v1/progress` | `{"progress", "action": "cancel"}` | Since 1.5.0. Cancels a piece of work. |
| `GET /v1/settings/schema` | | How to draw ADB Central's settings on your own page (see [Settings](#settings)). |
| `GET /v1/settings` | | Their values: `{key: value}`, a password only as `{"set": true or false}`. |
| `PUT /v1/settings` | `{"changes": {key: value}, "persist": true}` | Checks every value, then saves all of them or none: `{"ok", "applied", "errors", "next_start"}`. A wrong value: 400, with that result in `result`. |
| `POST /v1/settings/action` | `{"key": "detect_adb" or "detect_scrcpy"}` | Runs one of the schema's actions: `{"ok", "message", "values"}`. |
| `GET /v1/events?after=N&wait=S` | | What happened since event `N`, waiting up to `S` seconds (60 at most) for something. |
| `POST /v1/pause` | `{"reason", "timeout_s"}`, both optional | Since 1.3.0. Lets go of adb and scrcpy, and answers once that is so (see [Pause, resume and screens](#pause-resume-and-screens)). |
| `POST /v1/resume` | | Since 1.3.0. Goes on after a pause. |
| `POST /v1/focus` | | Gives ADB Central the keyboard (when your window is the active one): `{"focused": true}`. Since 1.3.0 `{"focused": false, "reason"}` when your window does not answer Windows at that moment. |
| `POST /v1/quit` | | Closes ADB Central as File > Exit does. |

**Pages:** `terminal`, `logcat`, `files`, `controls` (also `screen`), `apps`, `phone`
and `displays` (cars and multi-display devices).

**Device commands** are ADB Central's own engine methods. Among them are `shell`,
`getprop`, `install`, `uninstall`, `push`, `pull`, `screenshot`, `keyevent`,
`input_text`, `tap`, `swipe`, `reboot`, `list_packages`, `start_app`, `stop_app`,
`list_displays` and `battery`. `GET /v1/info` lists them all. A command that streams,
such as logcat or an interactive shell, belongs on its page in the window and is not
offered. Example:

```json
POST /v1/device
{"serial": "R58M12345", "method": "shell", "args": ["getprop ro.build.version.release"]}

{"ok": true, "result": {"success": true, "action": "shell",
  "value": {"command": "…", "exit_code": 0, "stdout": "14\n", "stderr": "", …}, "error": null}}
```

**Events** each have an `id`, a `time` and a `type`:

| Type | Fields |
|---|---|
| `ready` | `version` |
| `device` | `serial`, `state` (`device`, `offline`, `unauthorized`, … or `gone`) |
| `tab_opened`, `tab_selected` | the tab, as in `/v1/tabs` |
| `tab_closed` | `tab` |
| `page` | `tab`, `serial`, `page` |
| `screen` | `tab`, `serial`, `active` |
| `min_size` | `min_width`, `min_height`, `min_width_px`, `min_height_px`, `pixel_ratio`: the window's minimum size changed (another page, a device connected) |
| `log` | `text`: a line of ADB Central's log |
| `settings_changed` | `keys`: settings whose values changed, wherever they were changed (see [Settings](#settings)) |
| `paused` | Since 1.3.0. `reason`, `timeout_s`, `server`, `running`: what `POST /v1/pause` answered |
| `resumed` | Since 1.3.0. `why`: `request`, `timeout` (nobody ended the pause), `other` (another ADB Central of this account had paused, and goes on) or `failed` (the pause could not be completed; `error` says why) |
| `screen_started`, `screen_ended` | Since 1.3.0. `serial`, `display`, `pid`, `window`, `embedded`, `page`; `screen_ended` also `exit_code` and `reason` |
| `busy` | Since 1.3.0. `busy`: the whole list of what would be lost if ADB Central ended now, on every change (see [What would be lost](#what-would-be-lost)) |
| `sidebar` | Since 1.4.0. `shown`: the session tree shows, or does not |
| `recording_started` | Since 1.4.0. `serial`, `display`, `file`: a screen is being recorded |
| `recording_stopped` | Since 1.4.0. The same, and `files` (every part), `saved` (true when they were finished, so a player opens them), `reason` (`stopped`, `closed`, `device-gone`, `hung`, `ended` or `failed`) and `error`. One for every `recording_started` |
| `update_requested` | Since 1.6.0. Check for updates was asked for inside your program: ADB Central does not update itself there (your program installed it), so update it your way. adb and scrcpy are checked by ADB Central as usual |
| `toast`, `progress` | Since 1.5.0. A message for the user; a transfer under way and its end (see [Toasts and progress](#toasts-and-progress)) |
| `closing` | `reason` (since 1.3.0): `quit` (`POST /v1/quit`, its own File > Exit), `host_closed` (the area has gone) or `update` (it starts again as the new version). Said before anything is torn down: a recording may still be saved after it |

## Toasts and progress

Since 1.5.0. ADB Central says what happened on small cards at the lower right of its
own area: a file saved, a copy that failed, how far a copy is. A host with toasts of its
own gets all of it as events, whether the cards show or not, and can leave the cards out
with `--hide toasts` (`launch(hide=("toasts",))`) or, at any time,
`POST /v1/ui {"toasts": false}`. Questions that need an answer stay ADB Central's own
windows.

`toast` is one message: `{"toast": "t12", "kind": "ok", "text": "Screenshot saved",
"detail": "screen.png in Pictures · 214.0 KB", "path": "C:\\…\\screen.png", "actions":
[{"id": "show_in_folder", "text": "Show in folder"}], "shown": false}`.

- `kind` is `info`, `ok`, `warn` or `error`. `path` is the file it is about, or `null`.
- `actions` are its buttons: `POST /v1/toast {"toast": "t12", "action": "show_in_folder"}`
  presses one.
- `shown`: ADB Central shows it itself, so your program need not.

`progress` is a batch of copies under way: `{"progress": "p13", "text": "Pushing a.bin",
"detail": "1.2 GB of 2.9 GB · 2 more queued", "percent": 40, "state": "running",
"can_cancel": true, "error": ""}`, and also `serial`, `bytes`, `total`, `items`,
`items_total` and `shown`.

- `progress` stays the same from the first event to the last. There are about four a
  second at most; the last one always comes, its `state` is `done`, `failed` or
  `cancelled`. What it came to is said by a `toast` as well.
- `percent` and `total` are `null` while the size is not known: show a bar without a
  number, and `detail` ("12.0 MB copied, size not known").
- `error` says in one plain line why a copy failed ("/vendor is read-only on the device").
- `POST /v1/progress {"progress": "p13", "action": "cancel"}` cancels it while
  `can_cancel` is true.

With Silent ticked in ADB Central's log there are no `toast` events; `progress` goes on.

## Pause, resume and screens

Since 1.3.0. Windows does not let a running program's file be replaced. A program
that brings a new adb or scrcpy asks ADB Central to let go of both first:

```python
from adbcentral.embed import launch, ADBCentralError

central = launch(parent=hwnd)
try:
    state = central.pause("updating adb", timeout_s=300)
except ADBCentralError as exc:
    print(exc)                         # it could not pause: everything goes on as before
else:
    try:
        if state["running"]:           # [{"pid": 4711, "name": "adb.exe", "path": "…"}]
            print("still in use by", state["running"], state["server"])
        else:
            replace_the_files()
    finally:
        central.resume()               # always, also when replacing them failed
```

**`POST /v1/pause {"reason": "updating adb", "timeout_s": 600}`** finishes recordings,
closes the screens, cancels transfers, holds the shells, logcats and device lists,
ends the adb commands that still run, and stops the adb server. From then on ADB
Central starts neither adb nor scrcpy. It answers once that is so:

```json
{"paused": true, "reason": "updating adb", "timeout_s": 600, "server": "stopped", "running": []}
```

- `running` is every adb and scrcpy that runs from the folders ADB Central uses, whoever
  started it: another program's, a server left alone, an `adb` typed into a PowerShell or
  CMD terminal. `path` is `""` where Windows does not tell it (another account's process).
  **Replace the files only when the list is empty.**
- `server` says what became of this PC's adb server: `stopped`, `none` (none ran),
  `shared` (it serves other PCs, so it was left running), `other` (another program's, left
  running, or one that another program started again at once) or `running` (it did not
  stop). ADB Central stops a server it started, on another port too, and any server that
  runs from its own tools folder (`%USERPROFILE%\.adbcentral\tools`), also when an earlier
  ADB Central or another window of it started that one: it would keep adb.exe in use.
- **Every ADB Central of the same Windows account pauses along** (since 1.3.0): the user's
  own window, one in another program, and `adbcentral` commands in a terminal, which are
  refused with the reason. Windows finish their recordings first, say the pause, and go on
  with it. Only `adbcentral update` works meanwhile, so it can be the way your program
  brings the new files. An ADB Central before 1.3.0, or of another account, knows nothing of
  it: the server is watched for 3 s after it stopped, and one that comes back is in
  `server` (`other`) and `running`. To be sure, ask again (`POST /v1/pause`) just before you
  replace the files.
- It takes about five seconds, and up to about a minute while a recording is saved or a
  restart of the adb server is under way. Give the request 120 s. When something does
  not stop in time the answer is 409 with the reason, and everything goes on as before:
  ADB Central is never left half paused.
- Asked again while paused, the new reason and time count and `running` is read again.
- A pause nobody ends ends by itself after `timeout_s` seconds (1 to 86400, 600 when left
  out), in case your program crashed meanwhile.

While paused, the window says so with your reason, `GET /v1/info` has `"paused": true` and
`"pause_reason"`, and `POST /v1/device`, `/v1/screen` (start) and `/v1/open` (a device that
is not open) answer 409. `GET /v1/devices` still lists the devices from before the pause.
`/v1/quit` works as ever.

**`POST /v1/resume`** starts the adb server, reads the devices again, opens the shells,
goes on with the logcats and starts the screens that ran inside ADB Central (a separate
scrcpy window and cancelled transfers do not come back). It answers when the server has
started: `{"paused": false, "server": true, "error": ""}`, or `"server": false` with the
reason once its retries have failed too (504 when that takes over 40 s; it goes on
trying). The devices and screens follow a moment later, as USB is read again. Without a
pause it changes nothing. While another ADB Central of this account is paused it answers
409, and goes on with that one.

**The screens scrcpy shows.** `GET /v1/info` has them in `screens`, and the events
`screen_started` and `screen_ended` say when that changes:

```json
{"serial": "R58M12345", "display": 0, "pid": 18844, "window": 2689142, "embedded": true,
 "page": "controls"}
```

`pid` is scrcpy's process (0 with the screencap renderer, which has none) and `window`
its window handle (0 until it is known, and outside Windows). `page` is `controls`,
`displays`, or `screens` for ADB Central's own Screens tab. `screen_ended` comes once the
process has ended, with its `exit_code` (`null` when not known) and a `reason`: `stopped`
(in ADB Central), `closed` (its window), or what scrcpy said went wrong. A camera's picture
is not in the list: it belongs to no display.

**When the adb server dies** (adb.exe crashed, or another program stopped it) ADB Central
starts it again, connects the network devices with an open tab again, and its shells and
logcats go on. A server that was shared with the network comes back for this PC only; the
log says so, and how to share it again. A server that dies within a minute of each restart is started four times
in a row, then no more: the log (event `log`) says so and what to do.

### What would be lost

Since 1.3.0. `busy` in `GET /v1/info`, and the event `busy` with the whole list on every
change, say what would be lost if ADB Central's process ended now. Empty: nothing.

```json
{"busy": [
  {"kind": "recording", "serial": "R58M12345", "since": 1797080400.512, "detail": "recording drive.mp4"},
  {"kind": "transfer", "serial": "R58M12345", "since": 1797080431.07, "detail": "pull film.mp4"}]}
```

| `kind` | What it is |
|---|---|
| `recording` | A screen recording, until its file is on this PC: also while it is being saved, and after its tab was closed |
| `transfer` | A push or pull that runs, and one entry for those that wait |
| `install` | An app being installed; adb, scrcpy or ADB Central being installed (`serial` `""`) |
| `save` | A device file being written back (the editor's, or another app's), a log or another file being written to this PC, a bugreport |

`since` is in seconds since the epoch. `detail` is for a person to read. Commands sent with
`POST /v1/device` (`push`, `pull`, `install`) are on the list as well. Text typed into an
editor and not saved is not, nor what only runs on the device (a copy from one of its
folders into another).

**For a program that ends an ADB Central that hangs:** ask *before* it hangs. Follow the
event (`view.event_received` of the Qt widget, `for event in central.events()`), and keep
the last list. `GET /v1/info` answers from the last look while the window is busy, but a
process that hangs as a whole may answer nothing. End it at once only when the last list
was empty; with work on it, give it longer (a minute, say: a recording's file is written in
15 s, and a copy goes on by itself while the window hangs), and tell the user what is lost
if you end it all the same. An event may be up to half a second behind, so something that
began right before the hang can be missing.

## Settings

Since 1.1.0. A program with **one Settings page for all its tools** shows ADB Central's
settings there, drawn from ADB Central's own description of them. ADB Central stays
the owner of its settings file (`%USERPROFILE%\.adbcentral\settings.json`) and of the
password it keeps in this PC's credential vault: your program reads them, shows them,
checks them through ADB Central and saves them through ADB Central, and never writes
either itself. A setting a later ADB Central adds reaches your page with it, with no
change to your program.

1. **Start ADB Central with `--hide settings`** (`launch(hide=("settings",))`,
   `ADBCentralWidget(hide=("settings",))`, or later `POST /v1/ui {"settings": false}`).
   That hides ADB Central's own ways to its settings: Tools › Settings…, the Themes menu
   and View › Toggle dark / light theme. Its Settings dialog still opens with
   `POST /v1/dialog {"name": "settings"}`, as a fallback.
2. **Draw the page** from `GET /v1/settings/schema`, with the values of `GET /v1/settings`.
   Show the fields whose `scope` is `user`; set those whose `scope` is `host` yourself
   (the theme to match yours, for example), or leave them.
3. **Save** with `PUT /v1/settings`. **Redraw** on the `settings_changed` event.

```python
from adbcentral.embed import launch

central = launch(parent=hwnd, hide=("settings",))
schema = central.settings_schema()          # sections, fields, actions
values = central.settings()                 # {"term_font_size": 11, …}
result = central.apply_settings({"term_font_size": 14, "theme": "light"})
# {"ok": True, "applied": ["term_font_size", "theme"], "errors": {}, "next_start": []}
```

**The schema** (`GET /v1/settings/schema`):

```json
{"schema_version": 1, "tool": "ADB Central", "tool_version": "1.3.0",
 "sections": [
  {"key": "appearance", "title": "Terminal", "help": "Terminals and the Android shell.",
   "fields": [
    {"key": "term_font", "label": "Terminal font", "type": "font", "default": "Consolas",
     "help": "The font of terminal tabs opened afterwards (a fixed-width font reads best).",
     "applies": "now", "scope": "user"},
    {"key": "term_font_size", "label": "Terminal font size", "type": "int", "default": 12,
     "help": "Every terminal at once, as A+ / A- and Ctrl+wheel change it.",
     "applies": "now", "scope": "user", "min": 6, "max": 40, "step": 1, "unit": "pt"},
    {"key": "android_shell_pty", "label": "Run the Android shell on a device terminal (PTY)",
     "type": "bool", "default": true, "help": "…", "applies": "now", "scope": "user"}]},
  {"key": "tools", "title": "adb and scrcpy", "help": "…", "fields": [
    {"key": "adb_path", "label": "adb path", "type": "file", "default": "", "help": "…",
     "applies": "now", "scope": "user"}, …]},
  …],
 "actions": [
  {"key": "detect_adb", "label": "Detect adb", "section": "tools", "help": "…"},
  {"key": "detect_scrcpy", "label": "Detect scrcpy", "section": "tools", "help": "…"}]}
```

A **section** has `key`, `title`, `help` and `fields`, in the order to show them. A
**field** always has:

| Key | Meaning |
|---|---|
| `key` | The setting's name: the key in `GET` / `PUT /v1/settings`. |
| `label`, `help` | What to call it, and a sentence or two to show under it or as its tooltip. |
| `type` | `bool` (a check box), `int` and `float` (a number box), `text`, `choice` (a list to pick from), `file` (a path with a Browse button; blank is allowed), `folder`, `font` (a font family of this PC), `secret` (a password: write-only), `list` (rows of the fields in `list_fields`). |
| `default` | The value ADB Central takes when none is set (`null` for a secret): for a Reset button. |
| `applies` | `now`: no restart needed (the help says when it reaches what is already open, such as "terminal tabs opened afterwards"); `next_start`: from ADB Central's next start. |
| `scope` | `user`: show it on your page. `host`: your program sets it (it matches ADB Central to itself), and your page does not show it. |

and, where they apply: `choices` (`choice`: `[{"value", "label"}]`; send the `value`),
`min`, `max`, `step` and `unit` (`int`, `float`; `min` / `max` may be `null` for no
bound), `list_fields` (`list`: the fields of one row, described as above). An
**action** (`key`, `label`, `help`, `section`) is a button to show in its section.

Today's schema has 9 sections (`appearance`, `window`, `tools`, `screen`, `logcat`,
`pages`, `logs`, `startup`, `deploy`), 32 fields (26 `user`, 6 `host`: `theme`,
`theme_last_dark`, `theme_last_light`, `make_shortcut_first_run`, `auto_update`,
`auto_update_tools`) and 2 actions. Draw what the schema says rather than these
names: they may grow.

**The values** (`GET /v1/settings`) are `{key: value}` for every field, as ADB Central
uses them now (a value it would not use, such as a hand-edited one that is no
choice, is reported as the default). A `secret` is never read back: its value is
`{"set": true}` or `{"set": false}`. Send a new one to replace it, `""` to forget it.

**Saving** (`PUT /v1/settings`, `apply_settings(changes, persist=True)`): the body is
`{"changes": {key: value, …}, "persist": true}`. Send only what changed, or the whole
page. ADB Central checks every value first (an unknown key, the wrong type, a number
out of range, a value that is no choice, a path that names no adb or scrcpy, a font
this PC does not have); if one is wrong nothing is saved. `null` sets a setting back
to its default. The result:

```json
{"ok": true, "applied": ["term_font_size", "auto_update"], "errors": {},
 "next_start": ["auto_update"]}
```

`next_start` lists the changed settings that take effect from ADB Central's next
start. What the window can show at once it shows at once (the theme, the terminals'
font size, the layout, an open screen's renderer and audio, …). A wrong value is
answered with HTTP 400, the reasons in `error`, and the same result in `result`, one
readable reason per key, to show beside each field:

```json
{"ok": false, "error": "term_font_size: must be from 6 to 40 pt",
 "result": {"ok": false, "applied": [], "errors": {"term_font_size": "must be from 6 to 40 pt"},
            "next_start": []}}
```

The Python client's `apply_settings()` returns that result (`ok` false) rather than
raising.

**Checking and previewing.** `"persist": false` saves nothing: it checks the values
(`ok`, `errors`) and shows those the window can show at once (the theme, the
terminals' font size, the layout, the session tree's pin, Silent, the Apps page's
view), a preview; `applied` lists them. To undo a preview, send the saved values the
same way; to keep it, save them.

**Actions** (`POST /v1/settings/action {"key": "detect_adb"}`,
`run_settings_action("detect_adb")`) answer `{"ok", "message", "values"}`. `values`
are settings to fill in on your page (`{"adb_path": "C:\\…\\adb.exe"}`); an action
saves nothing. `message` is a sentence to show (`Found adb 36.0.0 at … (ADB
Central's tools folder).`). An unknown action is a 400.

**The event.** `{"type": "settings_changed", "keys": ["term_font_size"]}` comes
whenever a setting's value changes, wherever it changed: ADB Central's own Settings
dialog, a zoom with Ctrl+wheel, the Apps page's view buttons, a pin, the deploy
dialog's remembered login, or your own `PUT`. Read the values again then. A
preview (`"persist": false`) saves nothing, so it says nothing. `ADBCentralWidget`
has it as its `settings_changed(list)` signal too.

**One adb for everything.** A program that also runs adb itself should run the same
one ADB Central runs: two adb releases on one PC keep restarting each other's server,
and the devices disconnect. `adbcentral tools --json` (in Python
`adbcentral.tools.resolved()`) says which adb and scrcpy that is, read at that
moment, also while no ADB Central window runs:

```json
{"adb": {"path": "C:\\Users\\me\\.adbcentral\\tools\\platform-tools\\adb.exe",
         "version": "36.0.0", "source": "adbcentral", "error": null},
 "scrcpy": {"path": "C:\\Users\\me\\.adbcentral\\tools\\scrcpy\\scrcpy.exe",
            "version": "3.3.1", "source": "adbcentral", "error": null}}
```

It follows ADB Central's own order: `ADBCENTRAL_ADB` / `ADBCENTRAL_SCRCPY`, then the
newest release of the Settings path's copy and ADB Central's own (the Settings one
alone when "Use exactly this copy" is on), then one on `PATH` or in the Android SDK.
`path` and `version` are `null` where none is found; `error` says why a path set on
purpose is not used. The releases are read with `adb version` and `scrcpy
--version`, which start no adb server.

## Device audio and the tools, for a program that holds ADB Central

A program that holds ADB Central (embedded, or its package bundled in the program)
uses the same adb and scrcpy as ADB Central's window, and the same updates:

- **adb and scrcpy keep to their newest releases** once a day, from the
  embedded window too, into `%USERPROFILE%\.adbcentral\tools` (ADB Central's own
  folder inside a frozen program may be read-only), without stopping the adb
  server. `adbcentral tools status --json` (or `adbcentral.tools_report()`) says
  which copies run and their releases (`tools`: `name`, `path`, `source`,
  `version`, `latest`, `state`, `error`, `copies`); `adbcentral update [adb|scrcpy]
  --json` updates them now, with progress and result events. The embedded
  window has the same "adb & scrcpy" window (Tools → adb & scrcpy).
- **The device's playback audio** (the head units' `--audio-source=playback
  --audio-dup --require-audio`), with no window and no video:
  `adbcentral audio -s SERIAL --pcm-out - --json` writes the raw samples (s16le,
  48 kHz stereo) to stdout and one event a line to stderr (`starting`,
  `started`, `receiving`, `level`, `log`, `warning`, `failed`, `ended`), and
  ends cleanly when its stdin is closed; `--out FILE.wav` saves a WAV as well,
  `--pcm-port 0` serves the samples on a local port. Read stderr too (on a
  thread): its events never stall the samples, but an unread pipe drops them.
  In Python:

  ```python
  from adbcentral.audio import AudioCapture, AudioCaptureError

  capture = AudioCapture("R58M12345", out="drive.wav", on_event=print, on_pcm=feed_waveform)
  try:
      capture.start()          # returns once scrcpy really captures
  except AudioCaptureError as exc:
      report(exc.kind, str(exc), exc.output)   # scrcpy's own words
  ...
  ended = capture.stop()       # the WAV is finished; ended["seconds"], ended["bytes"]
  ```

  See [`adbcentral audio`](CLI.md#adbcentral-audio) for every option, event and exit code.

## Coming from TurboADB

ADB Central is TurboADB's successor and is held the same way. A program that held
TurboADB changes:

- **The names**: `import turboadb` → `import adbcentral` (`adbcentral.embed`,
  `adbcentral.embed_qt`), `TurboADBWidget` → `ADBCentralWidget`, `TurboADBError` →
  `ADBCentralError`, `TurboADB-x.y.z-win64.exe` → `ADBCentral-x.y.z-win64.exe`, and the
  environment variables `TURBOADB_*` → `ADBCENTRAL_*`.
- **The webcam is gone**: the page `webcam` and the part `webcam_page` are answered with
  400 ("no page called", "no part called"). Leave them out.

Everything else is as it was: the control API, its events, the other pages and the
parts. ADB Central runs in a process of its own, so its Qt (PySide6, Qt 6) never meets
yours: a PyQt5, PySide6, PyQt6 or PySide2 program holds it, and in a Python without
PySide6 the executable of the Windows wheel is started (see
[Python: PyQt5, PySide6, PyQt6](#python-pyqt5-pyside6-pyqt6)).

- **The parts.** `ribbon` (also `toolbar`) names the tab row's commands: New session, Quick
  connect and ⛶. `sidebar` (also `tree`) is the session tree with the handle beside it, 22
  px wide, that hides and shows it (Ctrl+B, and Ctrl+Shift+B for a host that keeps Ctrl+B).
  It stays as the user left it (the setting `sessions_shown`). In an area too narrow for
  both it opens over the page. `set_ui(sidebar=False)` takes the handle away too;
  `set_ui(sidebar=True)` brings both back, open. `GET /v1/ui` and `GET /v1/info` report
  `sidebar` true while the tree shows, and the `sidebar` event says when that changes
  (since 1.4.0).
- **The pages.** Inside your area each device tab lists its pages down its left edge
  (124 px with their names, 40 px with icons only in Compact or in a small area), and
  below them its actions: Screen, Split, Reboot and More. A head unit's tab opens
  without its Phone page; `open(serial, page="phone")` still opens it.
- **Sessions side by side** (since 1.3.0). In an area of at least 1500 x 820 logical
  pixels the sessions the user pinned share one tab, up to four; in less they are tabs.
  Nothing is asked of the host: the minimum size stays a tab's. The setting
  `sessions_layout` (`auto`, `compact` for never, `pinned` for always) is in the
  settings' `window` section.
- **The minimum size** is the page's on screen. With a phone's tab open and the menu bar
  hidden, in ADB Central's pixels: 420 wide for every page, and Terminal 210 high, Logcat
  241, Files 284, Remote Control 326, Apps 295, Phone 178 (the menu bar adds 29; before
  1.4.0 the width was 597 to 680, TurboADB 7.1.1 asked 676 × 340 for every page). The height is the one at the width
  ADB Central has: in a narrower area a page's toolbar wraps onto more rows and needs
  more, and the `min_size` event says so. Where the pages need the width, or the area
  is too low for the names, the list shows icons only (and scrolls where even they do
  not fit), so the names never make the minimum larger. Below 700 px Remote
  Control folds its controls. F11 (ADB Central's work area) hides its own parts only; any
  `set_ui(...)` leaves the work area first.

## Rules for a smooth embed

- **Don't make your window's thread wait for ADB Central.** On Windows, a window inside
  another program's window shares its keyboard and focus with it, so either
  program can wait for the other for a moment. Call the API with `await` (C#,
  JavaScript), from a worker thread or timer (Delphi, C++, Tk), or through
  `adbcentral.embed` and `ADBCentralWidget`, which handle this for you. Requests that
  only read (`devices`, `tabs`, `ui`, `info`) never wait for more than half a second:
  when ADB Central's window is busy, they answer with what it showed at its last look.
- **The adb server when ADB Central closes.** Since 1.7.0 ADB Central stops the adb server it
  started when it closes (a server it did not start, or one shared with other PCs, it never
  stops). A program that goes on using adb after that sets `ADBCENTRAL_KEEP_ADB_SERVER=1`
  in the environment ADB Central starts with: it keeps the server for your ADB Central only.
  Don't set `keep_adb_server` through [Settings](#settings) for this: that is the user's own
  setting, which their own ADB Central reads too.
- **Keyboard.** A click in ADB Central gives it the keyboard, as in any window.
  `/v1/focus` does the same from code while your window is the active one.
- **Dialogs and menus** of ADB Central open in front of your window, and belong to it.
- **When one of the two hangs.** ADB Central does not wait for your window where it can ask
  first: following the area's size and giving dialogs their owner work while your window
  hangs, and `/v1/focus` says so instead of waiting. The other way round see
  [Two ways to hold it](#two-ways-to-hold-it). What still waits for an ADB Central that hangs
  is your own call on its window: destroying the area, `SetWindowPos` or `SendMessage` to it.
  Destroy the area once ADB Central has ended (the `finished` signal, the process).
- **Which Python calls wait.** On a worker thread only: `launch()` (until ADB Central is up,
  90 s at most), `close()` (until it has ended, 15 s), and every request of a client
  (`open`, `shell`, `pause`, `quit`, …: until it is answered, 30 s unless you give another
  time; `pause` 120 s, `call` and `shell` as long as the command). `events()` waits by its
  nature. `ADBCentralWidget` never waits: `start()` and `stop()` return at once, and
  `started`, `failed` and `finished` say what came of it. Only as your program quits
  (`aboutToQuit`) it gives ADB Central up to 1 s to take the request to close; one that
  hangs then ends by itself about 8 s after its area has gone. A widget deleted while ADB
  Central starts leaves none behind.
- **Closing.** A hidden area keeps ADB Central running, so it can sit on a tab page that
  is not showing. Destroying the area closes ADB Central within about a second.
  `/v1/quit` closes it at any time, and `ADBCentralWidget` closes it when your program
  quits.
- **Size and DPI.** ADB Central fills the area and follows it, and takes the DPI
  awareness of your window, so it is sized right whether or not your program is
  per-monitor aware. A per-monitor V2 program (Qt 6's default) gets V2, which Qt 6
  calls `windows:dpiawareness=3` (before 1.1.1 it got `2`, V1 in Qt 6, and the screen
  mirror looked soft only inside your program). To choose yourself, start ADB Central
  with `QT_QPA_PLATFORM` set, for example `windows:dpiawareness=3`; it is kept.
- **Give it room.** ADB Central's window has a minimum size, which depends on the page
  it shows. In an area smaller than that, its window stays at its minimum and the
  part outside the area is cut off. `GET /v1/ui` has the minimum, and the `min_size`
  event says when it changes (another page, another width). Remote Control on a display
  scaled to 125 %, the menu bar hidden:

  ```json
  {"min_width": 597, "min_height": 368, "min_width_px": 747, "min_height_px": 460,
   "pixel_ratio": 1.25}
  ```

  `min_width` and `min_height` are ADB Central's logical pixels; `min_width_px` and
  `min_height_px` are device pixels, the size your area must have as `GetClientRect`
  measures it. Use the device pixels: your program and ADB Central may scale
  differently. A Qt program that works at 1.25 too needs 747 / 1.25 × 460 / 1.25 =
  597 × 368 of its own pixels; one that works at 1.0 needs 747 × 460.
  `ADBCentralWidget(follow_minimum=True)` does this for a Qt program. On a 1366 × 768
  screen at 125 %, an area of 718 × 386 holds every page with the menu bar hidden; with
  it, Remote Control needs 397 px of height. Areas of 1049 × 562, 930 × 522 and
  704 × 379 (1920 × 1080 at 125 %, 1366 × 768 at 100 % and 125 %) show every page whole.
  The start page (no device open) shows less as the room shrinks: the
  shortcuts go first, then the tiles' second lines, with no scroll bar; its
  most compact form is part of the minimum.
- **Several at once.** Each area can hold its own ADB Central, and the normal ADB Central
  window can run beside them. They share the adb server and `~/.adbcentral`.
- **Updates.** Inside your program, ADB Central does not restart itself after an update.
  Start it again to use the new version.
- **Security.** The API listens on `127.0.0.1` only and needs the token. Requests from
  web pages are refused. The token never appears on a command line, and ADB Central
  removes it from its environment, so nothing it starts inherits it. Device commands
  come from a fixed list. `push` and `pull` read and write files with the rights of
  the account ADB Central runs as.
- **Windows.** Embedding uses Windows window handles. The control API works on every
  system, with `--api-port` and no `--embed-into`.
- **Programs that are not DPI aware.** On a display scaled above 100%, Windows
  enlarges such a program as a picture, and ADB Central inside it with it. Windows does
  not let a sharp, DPI-aware window live inside one that is not, so ADB Central takes
  your program's mode. Make your program DPI aware for sharp text in both.

## What has been tested

**ADB Central 1.0.0** (PySide6 6.12.1) on Windows 11 with the display scaled to 125%,
inside a PyQt5 5.15.11 program whose Python has no PySide6 and inside a PySide6 6.12.1
program: all six things below passed. ADB Central filled the area and followed it when
the host was resized (in the PySide6 program 878 × 556 of its pixels, 1098 × 695 on
screen), and ended 0.8 s and 1.1 s after the host.

**TurboADB 6.1.0**, ADB Central's predecessor (the standalone `TurboADB-6.1.0-win64.exe`),
on Windows 11 with the display scaled to 125%, inside a host program of each kind below.
ADB Central is held the same way. Each was checked for these six things:

- ADB Central starts inside the area it was given.
- It fills that area, and follows it when the host's window is resized.
- Its API answers, and reports that it is embedded in that area.
- The host can change it through the API (its sidebar hidden and shown again).
- It closes about a second after the host's window is closed.
- The host itself ends cleanly.

| Host program | Version | Result |
|---|---|---|
| PyQt5 | 5.15.11 | All passed. The device screen (scrcpy) showed inside ADB Central and stayed inside when the host was resized, and an ADB Central dialog opened in front of the host. |
| PySide6 | 6.12.0 | All passed (no PyQt5 in that Python: the widget started the standalone app) |
| PyQt6 | 6.12.0 | All passed |
| Python Tk | Tk 8.6 | All passed |
| wxPython | 4.3.2 | All passed |
| C# WinForms | the .NET Framework 4.8 classes, run from PowerShell 5.1 | All passed |
| C# WPF | `WindowsFormsHost`, .NET Framework 4.8, run from PowerShell 5.1 | All passed |
| Win32 | the Windows API called directly, as C++ and Delphi call it | All passed |
| Electron | 45.2.3 | All passed |

Qt C++, Delphi and compiled C# were not built here. They give ADB Central a window
handle and call the same API as the hosts above, so they work the same way.
