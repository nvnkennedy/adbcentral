# Changelog

All notable changes are recorded here. Versions follow
[semantic versioning](https://semver.org/).

## 1.9.0

### Changed

- A size reads as before, counted in 1024s as Windows Explorer and `ls -lh` count it
  (1 MB = 1,048,576 bytes). A phone or a web page counts in 1000s: a file of 501,234,567 bytes
  is "501 MB" there and 478.0 MB here. The Size column's header says how it is counted, and
  from 1 KB up the exact bytes are at hand (under 1 KB, "15 B" already is exact):
  - in the tooltip of every size in the Files page's lists (device and PC), in the Transfers
    panel, on a "saved" card and of a pane's line "2 selected (1.4 MB)";
  - in the lines of a finished copy: "(478.0 MB · 501,234,567 bytes)", "(15 bytes)", also in
    the Transfers panel's report and the tooltip of its line "1.2 GB of 2.9 GB";
  - in `adbcentral push` and `adbcentral pull`: "Pulled a -> b  (478.0 MB · 501,234,567 bytes
    in 58.00s, 8.2 MB/s)".

### Fixed

- A device folder queued for a copy showed the space it takes on the device's disk (`du`,
  whole 4 KB blocks: a folder of small files read much larger than it is) until the copy
  started. Its size is the sum of its files' sizes, as Windows Explorer adds a folder up. Where
  the device cannot list its files' sizes, the size keeps its "~" and its tooltip says why.
  Links count as what they point to, as `adb pull` copies them.

### Not yet tried on a head unit

The measuring has tests against simulated devices and a real shell, and was not yet seen
working on a real head unit: `find -L … -exec stat -L -c %s {} +` on its toybox or busybox,
and the "~" fallback to `du -skL` (or `du -sk`) where that does not answer. BusyBox's
`find -L` has no check for a link loop: such a folder is measured until the time limit
(120 s) and then shows no size until the copy gives it.

## 1.8.0

### Added

- Device controls › Apps & web: shortcuts of your own. **Add** makes one (a name, and an app of
  the device or a web address); right-click one to edit or remove it. They show for every device.
- When a device has no app for an app tile (a head unit whose app store has a name of its own),
  ADB Central asks once which app it is, from the device's apps, and keeps the answer for that
  device model. Right-click a tile to choose again or forget the choice.
- Quick settings › Wi-Fi › **Connect** joins a known network with one click. **Add a network…**
  keeps its name in the settings and its password in Windows Credential Manager. The password
  goes to the device on adb's input: it is never on a command line of this PC or in the log.
  `ADBHandler.connect_wifi(ssid, password)` does the same from Python.
- Quick settings › Bluetooth › **Connect** switches Bluetooth on and opens its page, where a
  paired device connects with one tap (adb has no command that connects one). The result names
  the paired devices.
- **↓ Latest** in the log, Logcat and the terminals. A view follows its newest line while it
  is at the bottom. Scrolled up, it stays put while lines keep coming, and the button shows how
  many came. A click on it (or Ctrl+End) follows again. In the terminals it replaces "Follow
  output".
- A device command can be typed either way: "adb root" or "root", "adb devices" or "devices",
  "adb shell cmd wifi status" or "cmd wifi status". This holds in the Quick commands, in Run on
  all devices and in the Android terminal. A command for the device runs in its shell; one of
  adb's own runs as `adb -s SERIAL …` on this PC (adb root, adb unroot, adb remount and adb
  reboot go the device tab's own ways). Nothing runs as `adb shell devices`, and a serial you
  type (`adb -s OTHER …`) wins. Where a command is entered, "Runs: adb -s SERIAL …" shows the
  exact line. "adb …" typed at the device's prompt still goes to the device, and a toast offers
  to run it on this PC. Kept commands stay as you typed them.
- The shield beside a Files page's device folder is a button: **adb root**, **adb unroot** and
  **Make files writable…**. On a build that does not allow adb root (ro.debuggable is not 1)
  that item is off and says so. After a restart of adbd the shield shows the new state.

### Changed

- The "Play Store" tile is **App store**. It opens the Play Store, else an app that opens
  market:// links, else an app whose package name says it is an app store. It never opens a web
  page.
- Browser, YouTube, Spotify and Maps open their own app, else the web in the device's browser,
  named by its package. Never in whatever app takes links.
- A toast shows all of its text. It grows up to the window's height, and beyond that the text
  scrolls inside it with its buttons in view. A saved file's name wraps instead of losing its
  middle.
- Hotspot On switches the device's own hotspot, as it is set up on the device. Before, it made
  a network "ADBCentral" with a password that was on the adb command line and in the log.
- On an Android Automotive head unit, play / pause, next and previous go as the steering wheel
  sends them (`cmd car_service inject-key`), else as a key event, else to the media session.
- `adbcentral root` and `adbcentral unroot` exit 1 (and `"ok": false` with `--json`) when adbd
  did not come back as asked, with the warning on stderr.

### Fixed

- The app store tile, where the Play Store is missing, started an app whose name contains
  "play" (a display or media player screen). The Maps tile could start another maker's
  navigation app for the same reason.
- Play / pause said the key was taken when another app's player changed by itself (a radio).
  Only the app the key went to counts now; otherwise the result is "not confirmed".
- adb root and adb unroot over Wi-Fi failed. The connection ends with the old adbd, and adb
  waits for a device that does not come back by itself: it says "restarting adbd as root", then
  "timeout expired while waiting for device", and exits 1. That exit was taken as a refusal.
  ADB Central now connects the device again and checks that adbd runs as asked. A remount that
  restarts adbd over Wi-Fi does the same. `adb root` said OK when adbd had not come back as root
  within 20 s: it now says so as a warning.

### Not yet tried on a head unit

Each change above has tests against simulated devices, and these were not yet seen working on a
real head unit:
- the media keys' way through `cmd car_service inject-key`;
- finding an app store by its package name;
- the hotspot commands (`cmd connectivity start-tethering wifi`, `cmd tethering start wifi`);
- Wi-Fi Connect on Android Automotive;
- the list of paired Bluetooth devices on Android 14 and later (masked addresses);
- adb root and remount over Wi-Fi. These follow what a head unit's adb printed, against a
  simulated device.

## 1.7.0

### Changed

- Closing ADB Central stops the adb server it started, as it closes its scrcpy windows (since
  1.1.0 the server stayed for the next start). Settings › Startup › "Keep the adb server running
  for the next start" keeps it; a file of an earlier release has it on (it stored every default)
  and is moved to off once. A server ADB Central did not start, or one shared with other PCs, is
  never stopped.

### Added

- `ADBCENTRAL_KEEP_ADB_SERVER=1` keeps the adb server for an ADB Central a program holds, which
  goes on using adb after it closes, without changing the user's own Settings (`0` stops it).

### Fixed

- Opening a device could hold the window for seconds after another program on this PC updated
  ADB Central's own adb: the window ran the new copy to read its release, and the first run of a
  copy just swapped in takes seconds on Windows. The window now goes on with the adb it found
  before while the new copy is read on a thread of its own, and uses the new one from then on.

## 1.6.3

### Fixed

- A push's or a pull's progress could stand still for several seconds: one look at the copy's
  sizes that was held up for a moment (Windows keeping a file busy) made the next look wait four
  times as long. The pace now follows the shorter of the last two looks; looks that are always
  slow (a great many files, a slow device) are still spaced out.

## 1.6.2

### Fixed

- On a Mac whose own name never resolves, asking whether the adb server is shared (the window
  does, and `adbcentral serve`) waited for good: macOS has no 127.0.0.2, so ADB Central looked
  up this PC's own name, and that look-up never came back. It now takes the address connections
  leave this PC from (asking no name) and waits for its own name 1 s at most.
- The same look-up told whether an adb server given by address is this PC's own (the device list
  and the mirror ask it): it waits 1 s at most too.

## 1.6.1

### Fixed

- Pause when nothing plays says "it is paused already" (or "nothing plays") and sends no key, as Play
  says "it plays already": it was a red error, "nothing is playing on the device".

## 1.6.0

### Added

- `--host-name` (`launch(host_name=...)`, `ADBCentralWidget(host_name=...)`): the name of the
  program ADB Central lives in, for what ADB Central says of it.
- The event `update_requested`: Check for updates inside another program tells that program to
  update ADB Central (EMBEDDING.md, Events).

### Changed

- The Android terminal's reconnect lines, the same in every terminal: a grey rule "connection
  lost 14:49:02 · reconnects when the device is back" with each new state once under it, a
  green rule "reconnected 14:51:40 · was away 2:38", a red rule "shell closed 14:58:10 · Shift+R
  reconnects". A state is never written twice.
- Zoom stops before the picture is larger than 4096 px: from there the screen stood for seconds
  while scrcpy's window grew (measured: 4x of a wide screen 7 to 9 s, 8x 13 s and more). At the
  largest step the + button is greyed, and its tooltip says why.
- Every card is in one column at the lower right of the window: an error card stood in the
  middle at the bottom. The error card is the lowest, the activity card on top.

### Fixed

- Play / pause, next and previous send one key, to the app whose sound it is: with the home
  screen in front and YouTube paused, the home screen got the media key and YouTube's own key
  before YouTube did, and a player that reacted late got a second key that undid the first. A key
  the device took without a change seen is a warning ("sent to …, not confirmed"), not an error;
  previous that starts the same video again counts. The device is asked less while waiting.
- What is typed into a terminal whose shell is closed, or waits for the device, is said once in the
  log ("what is typed goes nowhere — the shell is closed; Shift+R reconnects"): typing after a
  lost connection seemed dead, and no line said why. After a reconnect the log panel says where
  the keyboard is.
- A divider moved between two sessions side by side kept its place when the window was made
  small and large again at once: the grid built anew read the old place. A setting saved a
  moment later is now read back at once, and one saved at once wins over it.
- A saved screenshot is the device's raw screen, made into a PNG on the PC: a head unit took
  3 to 6 s to make the PNG of its 7680 x 1260 screen itself. "Taking the picture…" shows at
  once with the display and its size, and the saved line says how long each step took. A
  device without a raw screen this reads makes the PNG as before; Live View is unchanged.
- A virus scanner that reads a new adb or scrcpy file for a moment is waited for (two seconds
  at most): the update failed with "a file in it is still in use". A pause note that another
  ADB Central read at the very moment it was taken back stayed, and the others waited until its
  time ran out.
- Check for updates ends with a line that says what it found: "ADB Central 1.6.0 is the newest
  (GitHub, 09:02)", or "GitHub did not answer (no answer in 6 s)" with the reason, which looked the
  same as the newest before; and one line for adb and one for scrcpy. Inside another program it
  said nothing after "Checking for updates…": it now says that program updates ADB Central, tells
  it so, and checks adb and scrcpy.

## 1.5.0

### Added

- **PowerShell and Command Prompt as administrator**: the Admin button of either
  terminal opens it in a window of its own, in the same folder, with the same device and
  ADB Central's adb. Windows asks first. A terminal inside ADB Central keeps the rights
  ADB Central has.
- A program that holds ADB Central can show its messages and the progress of copies itself:
  the events `toast` and `progress`, the part `toasts` to leave ADB Central's own cards out,
  and requests to press a card's button or cancel a copy (EMBEDDING.md, Toasts and progress).
- `push` and `pull` take `on_bytes`: the bytes copied so far, and how many there are in all.

### Changed

- The device tabs start where the open device's page does, right of its Pages and Actions. The
  place above these holds **+ New session** (it was New ▾ after the last tab), always at the same
  spot. In a narrow window it becomes a + alone before a tab is hidden for it.
- Tested with scrcpy 5.1 and adb 37.0.4. `list_displays(method="scrcpy")` reads the new form of
  scrcpy's display list and gives the names in it; the terminal offers scrcpy's current options.

### Fixed

- **The embedded picture could stand still for good, without a word.** After Alt+Tab, scrcpy's
  window went on taking Alt for held, as it does not notice inside another window that it lost
  the keyboard; a plain z then was its key for "pause". Keys let go elsewhere are up for it too.
  The same fault sent letters with Ctrl after a zoom.
- **A picture that stands still is noticed**, whatever the reason: the same picture for a while,
  and a device whose own screen changes meanwhile. The log says since when and what is known, and
  the screen starts again by itself, twice at most in ten minutes, never during a recording.
- **Reconnect goes on for as long as the tab is open**, in short tries, and is back when the
  device answers; it gave up after three minutes, and each try took 20 seconds. Shift+R asks at
  once in every state, with the terminal, the screen or the session tree in front; a closed
  terminal took it for a letter.
- **Play, pause, next and previous reach a web page too**, and are an error when nothing took
  them. Android says OK to a media key that nobody hears.
- **YouTube opens in its app, else in its web app, and in the browser only without either.** The
  same holds for Maps, Spotify and the Play Store.
- `| findstr word` works in the device's terminal, with /i /v /n /x /r and /c:"text".
- **A folder copied to an SD card or USB stick of the device arrives whole**: on a card without
  file owners (FAT, exFAT) the device's adb service makes one missing folder, may not set its
  owner and gives up, so each try got one folder further and the log blamed missing rights.
  The missing folders are made by the device's shell, and the copy goes on.
- **One file that could not be copied cost the rest of its folder.** adb ends a folder at the first
  file the device refuses, or whose name Windows cannot store (`log_16:51:24.txt`), and leaves that
  file with 0 bytes; a push passed over long Windows paths without a word. ADB Central compares
  both sides after a folder, copies what is missing by name, and names only the files that were
  refused, each with the reason. Names Windows cannot store are saved as ones it can, "Readme" and
  "README" both arrive, and paths longer than 260 characters work.
- **A pull the device refused emptied the file that was there.** adb makes the file on the PC
  before it asks the device, so a refused pull left 0 bytes, also in place of a good file of that
  name. A pull over something that exists goes beside it first and replaces it once it is whole;
  a refused one leaves nothing new.
- A file whose size the device gives as 0 although it holds something (`/proc`) shows the bytes
  copied, and a copy says "starting" until its first bytes instead of 0 %.
- **A pulled file is written to the drive before the copy counts as done.** Windows keeps a
  folder's entries, the file sizes among them, in memory for a while: a USB stick unplugged soon
  after a pull showed the files with 0 bytes. Every pull ends with writing the files and folders
  out and checking their sizes. A drive that did not keep a file is named, and for a drive that
  can be unplugged the finished copy says to eject it first.
- **A copy stood at 0 % until it was over** when the device's shell did not tell the sizes of
  files. On Windows the progress is what adb itself has read or written, so it moves for files
  and folders on any device, and a small file does not wait for it. The size of a pull also
  comes from adb's own file listing. When it can't be told at all, the page shows the bytes
  copied and "size not known".
- **A file this PC refused was said to be missing on the device.** adb calls a file that another
  program holds open "No such file or directory". ADB Central looks at the file on the PC and says
  what it is: in use by Windows or another program, no right to read or write it, or not there.
  One such file does not keep the rest of a folder out, in either direction.
- A copy that failed says why in one plain line, such as "/vendor is read-only on the device";
  what adb said stays in the log. The same reason is said once for a batch. When the device has
  not allowed this PC yet, the rest of the batch is not tried.
- A copy that failed shows no percentage, and a batch that failed does not end at 100 %.
- A finished copy shows its files and bytes, also when a folder was copied into an existing one.
- **Clicks and keys stopped reaching the device after Ctrl + wheel**, now and then, until the
  screen was started again. While Ctrl is held, scrcpy's window lets the mouse through, and it
  could stay that way when it was busy just then, or when the end of a Ctrl + drag went to
  another window. What the window really does is looked at, and it gets the keyboard back.
- **A session opened from the session tree takes the typing**: its terminal has the keyboard
  without a click, also when the session is open already or its tab is clicked.
- The log has a title row with a Close button that can be seen; Qt drew it dark on dark. The
  menus' boxes are large and clear in both themes, also while they are not ticked, and View
  shows one for the log, the work area and the sessions.
- scrcpy or adb from winget was taken for the newest when GitHub or Google could not be read.
  The log says that a newer one may exist, and ADB Central asks again an hour later.
- A host that deletes `ADBCentralWidget` while ADB Central starts or tells it something is
  safe: the widget's threads say nothing to one that is being deleted, and end with it.

## 1.4.0

### Added

- **A red line above the picture for the whole recording**: the running time, the file and Stop
  and save. It stays until the file is written. In a narrow window the file name goes first.
- **The session tree is a drawer**: a click on the handle beside it, or Ctrl+B, hides or shows
  it, and it stays as you left it, also after a restart. View › Sessions does the same. In a
  window too narrow for both, the tree opens over the page.
- A program that holds ADB Central learns when a recording starts and stops
  (`recording_started`, `recording_stopped` with the files and whether they were saved) and
  whether the session tree shows (`sidebar`).

### Changed

- **One device is one entry in the session tree.** A saved file with a device in it twice comes
  out with one entry: it keeps the name, the pin and the folder, and a copy of the old file stays
  beside it (`sessions.json.before-merge-…`). Saving a device again, importing targets and
  `adbcentral targets add` change its entry. A device saved under its serial gets its name
  once it tells it.
- Every row shows the serial under the name, and Recent calls a device by its name.
- Duplicate opens the copy for editing first, as it is meant for another device.
- The status bar shortens its texts instead of cutting them: the message first, with the whole
  text as its hint. At 125 and 150 % no text is cut in a place that has room for it any more.
- The window can be narrower: the controls of Remote Control fold instead of holding it wide.
- Downloads that go out through Windows' own network settings (a company proxy) no longer use
  an encoded PowerShell command line, which virus scanners stop. ADB Central for a remote PC
  without internet access is fetched the same way.

### Fixed

- **1.3.0 did not open its window on smaller screens**: 1366 x 768, or Full HD at 150 %, where
  less than about 800 pixels of height are left. An error box was all that showed.
- **In a narrow window the session tree opened behind a running screen.** The picture leaves the
  tree its place.
- A recording whose recorder was ended while it saved was called saved. It is reported as cut
  short, and that a player may not open it.

### Removed

- The pin that kept the tree beside the pages, its « button and the Sessions button in the tab
  row: the handle does all three. The setting `tree_pinned` is ignored.

## 1.3.0

### Added

- **Sessions side by side on a big screen**: right-click a device tab, Show side by side. Up to
  four sessions share the Pinned tab, each with its own pages; one can fill the tab, and Ctrl+1
  to Ctrl+4 go from one to the next. Below about 1500 x 820 the same sessions are tabs and go back
  when there is room. Nothing in them starts again. View › Layout or Settings › Appearance:
  Automatic, Never or Always. The split of one device's pages is called Split pages.
- **Pinned sessions beside the start page**: a click opens one, or goes to it when it is open.
  Every row says where the device is and whether it is connected. With nothing saved, the panel
  asks for the first session. The start page shows the shortcuts as keys, and it sits in the
  middle at every window size.
- **Quick commands above the Android terminal**: one click runs getprop, df -h, ps -A and others
  when the shell waits for a command. Edit the list or hide the row.
- **A limit for screens running at once**: Settings › Screen › Screens at once (4; 1 to 12),
  counted over all tabs. One more start pauses a screen that is out of sight, and that one
  starts again when its page shows. When every running screen is in sight, the start says so
  and changes nothing. Start all starts as many as fit and the rest as places become free.
- **Lighter video from the third screen on** (Settings › Screen, on by default): 30 frames a
  second and less resolution, never below 720 lines. The first two screens run as scrcpy
  starts them.
- **File Transfer says what the device pane is waiting for**, at the foot of its list: a slow
  listing with Cancel, a failed one with Retry and Reconnect. A shield beside the path shows
  whether adbd runs as root and whether verity is on.
- **A program that holds ADB Central can pause it** while it replaces adb or scrcpy
  (`pause()` and `resume()`, `POST /v1/pause`, `/v1/resume`): ADB Central ends its polls,
  shells, captures and screens, stops the adb server it may stop, and answers with the adb
  and scrcpy processes that still run. Resuming brings the tabs back. A pause ends by itself
  after ten minutes, or the time the program gives. Every ADB Central of the same Windows
  account pauses along, and so do `adbcentral` commands that would start adb or scrcpy.
- The same program learns which screens run (`screens` in `GET /v1/info`, the events
  `screen_started` and `screen_ended` with process id and window) and why ADB Central closes
  (`reason` in the `closing` event).
- It also learns what would be lost if ADB Central ended at that moment: `busy` in `GET /v1/info`
  and as an event lists recordings, transfers, installs and saves.
- **`--hosting owned`**: ADB Central's window lies over the program's area as a window of its
  own instead of inside it. `child` stays the default. EMBEDDING.md has the differences and
  limits.
- **Ctrl+0** in a terminal or the Logcat page goes back to the default text size.
- Help › About names the developer, with links to PyPI and LinkedIn.

### Changed

- **A device tab has its Pages and, apart from them, its Actions**: Screen, Split, Reboot and
  More are round buttons below the pages. Screenshot, Record and Maximize are above the screen
  on Remote Control, and Screenshot is in More too, so the other pages have their whole top row.
- **Ctrl+T connects a device and Ctrl+N saves a target** (both opened Save a target). Ctrl+N,
  Ctrl+S, Ctrl+Q and F1 work with the menu bar hidden as well, except that Ctrl+Q does nothing in
  a program that holds ADB Central and hides the menu bar.
- Settings has Appearance, Terminal, Screen, Tools, Logs and saving, and Startup.
- **Terminals and Logcat open at 11 pt** (12 pt before). A size you chose stays. Every open
  terminal and Logcat page has the same size, however it is changed: the Settings dialog
  reached only terminals opened afterwards, and a zoom in a terminal left Logcat as it was.
- A device folder has 15 seconds to list (30 for each of its commands before). A copy that
  moves nothing while its device is gone ends after about half a minute; a slow one that
  still moves is never cut off.
- The log shows the exit code, the duration and adb's own words for more commands, also for
  those that ran out of time.

### Fixed

- Ctrl+N did nothing: two menus had the key.
- **A hang froze the windows around it**: minimising, restoring or raising a program that holds
  ADB Central waited for a hung ADB Central or scrcpy, and ADB Central's own window waited for a
  hung scrcpy. With a 4 s hang it was 3 s and is 0.03 s. EMBEDDING.md names the cases
  that still wait and the switches.
- **Deploy serve to remote machines works on more PCs**: it takes the first Python that
  answers, where the Microsoft Store's stand-in for `python` was taken for one. A PC
  without internet access gets ADB Central from yours, over the same WinRM connection. The
  script no longer travels on a command line, which has a length limit and which virus
  scanners stop when it is long and encoded. WinRM that is off is reported within five
  seconds, with what to do, and a target on a network Windows calls Public gets a warning of
  its own in the log.
- **Stop in the PC terminal could run the rest of a PowerShell line**: on a busy PC the Ctrl+C
  took longer than the 1.5 seconds Stop waited, so Stop ended only the running program and
  `ping x; del y` went on to `del y`. Nothing is ended before the Ctrl+C has been sent. If it
  cannot be sent within ten seconds, a fresh shell replaces the old one.
- **ADB Central's window could vanish without a message**: Python's garbage collector ran on
  worker threads and destroyed Qt timers there, which Windows ends as an access violation. It
  runs on the window's thread only.
- **Closing ADB Central could end in a crash report of Windows**: Qt's clean-up deleted waiting
  widgets after PySide6 had gone. Everything is saved first, then the process ends at once.
- **A scrcpy that stopped answering froze mouse and keyboard**, also in the program that holds
  ADB Central, for as long as it hung. After four seconds without an answer ADB Central ends
  it, keeps its log and says so. A screen that is being recorded gets 15 seconds.
- **File Transfer stayed on "Loading…" after `adb root`, `adb disable-verity` and a reboot**
  until the tab was closed and opened again. It notices the restart (also one typed in another
  window), waits until Android has booted and lists the same folder again. A copy the restart
  cut off ends as failed, with Retry; copies still waiting go on.
- **The Android terminal could start with lines nobody typed**: ADB Central's own setup line on
  a slow device or with a simple shell, adb's "daemon not running", linker and job control
  messages. They go to the log. Errors and the device's login banner show.
- `ls` in the terminal works on devices whose shell has no `pipefail`.
- **A dead adb server is noticed at once** and started again one time for all tabs, and network
  devices with an open tab are connected again. A server that keeps dying is not started for
  ever: ADB Central says what to do. One that was shared on the network comes back for this
  PC only, and the log says how to share it again.
- The screen of a device that reboots or is unplugged closes at once.
- Opening File Transfer no longer loads other programs' icon extensions (a sync client's, and
  the .NET runtime with another) into ADB Central. Shortcuts keep their arrow.
- Saving a log over an older one failed when a virus scanner had that file open at that moment.
  The save tries again for up to 0.75 s; a pulled file does the same.
- Screens use less of the processor: six of them cost ADB Central 5.5 ms a second in sight
  (18 before) and 0.8 ms out of sight (12.5 before), measured with stand-ins for scrcpy.
- The documentation named the folder of the unpacked app without its backslash.

## 1.2.1

### Changed

- The README names the developer. The program is the same as 1.2.0.

## 1.2.0

### Changed

- **Two themes, bright and vivid: Black and White.** Text was grey on grey and the
  colours muted: Black (the default) is a black page with white text (21:1; it was
  9-13:1 on dark grey), second lines nearly as bright, bars, cards, menus and toasts a
  step lighter than the page, and saturated blues, greens, reds and icon colours;
  White is a white page with near-black text and the same vivid colours. The terminals'
  text and colours are brighter too. The sixteen other themes (Ocean, Slate, Night,
  High contrast and the rest) are gone: a settings file that names one opens Black
  or White, whichever is of its kind.
- **Larger text, the same sizes as the host program it lives in**: body, lists, fields
  and buttons 10.5 pt (they were 9 pt), second lines and hints 9.5 pt, nothing under
  9 pt anywhere (8 pt before), section captions 10 pt semibold in the heading colour,
  card titles 12 pt and page and dialog titles 14 pt semibold, logs 10 pt monospace.
  Every page and dialog is checked whole at 1049 × 562, 930 × 522 and 704 × 379. Where
  the page list is too low for the pages' names and the device's name at its head, the
  head shows the device's icon alone (the tab shows its name) and the pages keep their
  names; it shows a page's name only where the name fits its button (in a wider font
  the names were cut), and dialogs grow to their wrapped text (Pair a device's lead was
  cut at its bottom line).
- **No program file of ADB Central's own making, and nothing that unpacks itself on every
  start**: antivirus programs reported ADB Central as a threat. Up to 1.1.2 the GUI ran as
  ADBCentral.exe, a copy of the Python interpreter in `~/.adbcentral/launcher` whose icon
  and version information ADB Central rewrote (which breaks the interpreter's signature),
  and the wheel carried a one-file exe that unpacked Python and Qt to the temporary folder
  on every start (run from a copy in `~/.adbcentral/gui`). Now the GUI runs in the
  installed Python's own `pythonw.exe`, and the shortcuts start `pythonw -m adbcentral gui`.
  In a Python without PySide6 it runs the app the wheel carries, built as one folder and
  unpacked once per version to `%LOCALAPPDATA%\ADB Central\app-<version>\`. Nothing is
  packed (UPX). The first start after the upgrade points the shortcuts and taskbar pins
  that started an old copy at the new start, and removes the copies.
- Task Manager now names the GUI of a pip install after Python's `pythonw.exe` (the
  renamed copy is what named it ADB Central); the taskbar, the pins and the shortcuts keep
  ADB Central's name and icon.
- **The GitHub release has the app as a zip**, `ADBCentral-1.2.0-win64.zip`: unzip it and
  run `ADBCentral.exe` (it was a one-file exe).
- **A faster first start**: no interpreter copy to build and check, and no second start of
  the GUI (about 1.2 s on a test PC, more where an antivirus scans a new program). On a new
  install the adb server starts, and the devices show, as soon as adb is in, while scrcpy
  is still downloading.

### Added

- **Remote Control: Ctrl + mouse wheel zooms** in and out where the pointer is (Fit and
  Fill were in the zoom menu only). A zoomed picture moves with **Ctrl + drag**, or a
  middle-button drag around it, with the wheel around it, or with the scroll bars. While
  Ctrl is held over the screen the mouse is ADB Central's: scrcpy's own Ctrl + drag (a
  pinch on the device) works in a separate window.
- **A program that holds ADB Central gives its layout and theme at start**:
  `--layout standard|compact` and `--theme NAME`, also `embed.launch(layout=, theme=)` and
  `ADBCentralWidget(layout=, theme=)`. They hold from the first paint and are not saved.

### Fixed

- **Tab in a terminal lists the choices on one press** when the word begun has several
  (bash's show-all-if-ambiguous): in a folder with `firmware` and `fs`, `f` + Tab lists
  both, after completing as far as they agree (it took a second Tab). After a finished
  word the first Tab still lists nothing, so a stray Tab never fills the screen.
- **No toast when the theme changes**, from the menus or from a program that holds ADB
  Central: it covered the page. The log has the line.
- **The first start inside a program's area**: the page list judges its room again once
  it shows and after a font or style change (judged before the window had its size and
  font, it showed icons only and looked like Compact until a layout switch), and Remote
  Control's Screen, Screenshot and Reboot are placed again whenever the controls fold,
  unfold, move or change size (they stayed over the screen until a layout switch).
- **Remote Control's controls stay beside the screen** where there is room for both:
  the fold was judged at a resize only, and one before the controls could measure
  themselves left them folded in a view wide enough (930 × 522).
- **The start page's card sits in the middle** of its area (it sat in the upper quarter).
  In a host program's area narrower than the window, the session tree floats over the
  page instead of docking beside it (Sessions opens it), so the window fits the area and
  the card shows whole; it docks again once there is room. Where no arrangement of the
  page fits, the one that leaves the least out of sight is shown.

## 1.1.2

### Changed

- **Connect a device, Save a target, Pair a device and Discover Wi-Fi devices look like
  desktop dialogs**: a title and one line on what each is for, the fields in one aligned
  form, and at the bottom right the action (Connect, Save, Pair) as the default button
  with Cancel beside it at one size: Enter is the action wherever the focus is, Esc is
  Cancel. Cancel was bare text beside a filled Connect, and with the focus in a field
  Enter could press Refresh or Scan instead.
- **Connect a device** is as tall as the page shown (the Network page's two fields sat
  over an empty area as tall as the device lists), its Remote page lists that PC's devices
  with Scan under them as the USB page does, and Share this PC's devices comes last with
  what it is for.
- **Save a target** shows only the fields of the chosen connection (all three showed, two
  greyed, their placeholders reading like values).
- **Pair a device** is one dialog with the pairing address and the 6-digit code, which
  says what is wrong (it was two text prompts in a row). **Discover Wi-Fi devices** lists
  every device it found, ready or waiting to be paired, with Connect or Pair for the one
  picked (it was a Yes / No box naming only the first); Pair from there fills in the
  address.
- **Spin boxes** have real up / down buttons with arrows (the theme drew two empty boxes);
  port fields are typed, without them. **Checkboxes** have an edge you can see in both
  themes (7:1 on the dark field, 6:1 on the light one; it was 3.5:1 and 4.2:1), and a
  dialog's buttons an edge on its footer.
- The README links PyPI at the top.

## 1.1.1

### Fixed

- **The start page fits the room it has**, in a program that holds ADB Central in a small
  area too: below its full height GETTING STARTED goes first, then the tagline and the
  footer, then the QUICK START tiles show their icon and name only (2 × 2, one row where it
  is wide, one column where it is narrow). It no longer runs past the bottom with a scroll
  bar of its own, and the window's minimum counts its most compact form (it reported
  375 × 98 with no device open).
- **Sharp inside a per-monitor V2 program**: Windows reports per-monitor V1 and V2 alike,
  and Qt 6 reads `dpiawareness=2` as V1, so inside a V2 program ADB Central ran V1 (on its
  own V2) and its screen mirror looked soft. A V2 program's window now gives
  `dpiawareness=3`; a `QT_QPA_PLATFORM` the program sets is kept.
- Every page checked whole at 1049 × 562, 930 × 522 and 704 × 379 (1920 × 1080 at 125 %,
  1366 × 768 at 100 % and 125 %), in Windows' fonts at 100 % and 125 % and in both themes.
- With no device open, the tab row is as tall as the commands beside it (Quick connect's
  field lost 2 px).
- The Phone page's dialler is as wide as its keys need in a wider font (it was capped at
  380 px).
- `adbcentral-shortcut --help` and `adbcentral-docs --help` print their help: they read no
  arguments, so the first remade the shortcuts and the second opened the browser. A wrong
  argument is refused with the usage.
- The tests give the application's look back after each one, so none depends on the
  tests run before it.

## 1.1.0

### New

- **Another session of an open device**: opening a device that is open already opens
  another session at once, with every page except Remote Control (a second screen would
  make the device encode its video twice, and some devices refuse it). Settings › Startup
  can make it a terminal only, or go to the open tab instead.
- **Screens** (Tools › Screens, or New ▾ › Screens): the screens of every connected device
  side by side, each with Start / Stop, Back, Home, Recents, Power and volume under it, and a
  head unit once per display. Tick the devices to show; Start all starts them one after
  another, and Tiles per row sets the grid. A screen shows in one place at a time: one that
  runs in its device's tab says so in its tile, with Go there.
- **Split view across devices**: Split view lists the pages of every open device. Pages of
  one device split inside its tab as before; pages of several open in a Split tab of their
  own, each pane titled with its device and page, and each device's Screen, Screenshot and
  Reboot in the header of its first pane. A page in the Split tab says so in its own device's
  tab, with a way there; Remote Control is in one split at a time.
- **Copy all** next to Copy in every terminal (Android shell, PowerShell, Command Prompt):
  the whole history, the part kept on disk too.
- **Saving logs in colour**: the terminal's, Logcat's and the log's Save offer plain text
  (.txt, .log), coloured HTML (.html, opens in any browser looking like the terminal, about
  the size of the plain text), text with ANSI colours (.ansi), RTF (.rtf) and zipped HTML
  (.zip). Settings › "Save logs as" picks the first one; coloured HTML unless changed.
- **What runs stands out in `ls`** on the Android shell: programs, and scripts and programs
  by their name (`.sh`, `.exe`, `.py`, `.bat`…), in green; everything else in the text's
  colour, where toybox painted folders bold blue, links cyan and devices yellow (a listing
  under a coloured prompt was all colour). Android 16's ls too.
- **The prompt as Linux draws it**: the device's name in bold green, the folder in blue.
- **Tab completion as the shell has it**, for any name, in every terminal:
  - The Android shell (and `adb shell` inside CMD) completes as bash does: the first Tab
    as far as the names agree, the second in a row lists them, once. A first word finds
    the device's own `$PATH`, the programs here as `./name` and the folders here
    (`pdf` → `pdf_Handler/`); a link to a folder goes on as a folder (`/sdcard/`); after
    `cd` only folders; `~/`, `../`, hidden names and quoted ones complete; the files here
    are offered too (`requi` → `requirements.txt`); a file ends with a space. Tab waits up
    to 5 seconds for the device (1.5: on a busy PC it did nothing). Ctrl+U and Ctrl+K clear
    the line before and after the caret.
  - PowerShell and CMD also offer the folders and files of the current folder on a first
    word and after `;`, `|`, `&&`; PowerShell's own commands come from PowerShell.
  - The Tab list marks every entry by its type (folders, programs, scripts, Python, APKs,
    images, video, archives…).
- **Apps: List or Columns**, a switch on its toolbar (remembered): Columns fills the page
  across, about 100 packages on screen where it showed 13.
- **Shift+R reconnects** what has dropped: the device's connection (its Reconnect button
  shows) or the Terminal's shell ("[shell disconnected: Shift+R reconnects]"). A text box
  and a terminal whose shell is open take Shift+R as a capital R; with everything
  connected it does nothing.
- **Enter copies what is selected** in a terminal, as in a Windows console, and runs
  nothing (it ran the empty line: PowerShell and CMD drew a second prompt).
- **For a program that holds ADB Central**: one settings API (`GET /v1/settings/schema`,
  `GET` / `PUT /v1/settings`, `POST /v1/settings/action`, the `settings_changed` event, and
  `settings_schema()`, `settings()`, `apply_settings()`, `run_settings_action()` in
  `adbcentral.embed`), the part `settings` to hide ADB Central's own settings entries, and
  the adb and scrcpy ADB Central uses, without its window: `adbcentral tools --json` and
  `adbcentral.tools.resolved()`. See EMBEDDING.md.

### Changed

- **Pages named for what they do**: Files is **File Transfer** (Transfer in the page
  list) and Device Control is **Remote Control** (Remote): it shows the device's screen and
  controls it. A program that holds ADB Central still names them `files` and `controls`.
- **A new icon**: a white hub of devices around a phone in a green ring, one device in
  amber, on a charcoal tile (a light tile on light taskbars); each size is drawn for it.
- **Faster start**: the adb server stays running when ADB Central closes, so the next
  start shows the devices with the window (starting adb takes about 5 seconds). Settings ›
  Startup › "Keep the adb server running for the next start" turns it off.
- **Toasts**: a saved file shows its name, folder and size with Open, Show in folder and
  Copy path; a running action can show its progress and Cancel; errors have Show log.
- **Toolbars that fit**: where a toolbar has no room, its buttons show their icons alone
  first, and only then do whole groups wrap into even rows, never one icon on a row of its
  own (Logcat's Save, Remote Control's settings).
- **Split view**: one slim header per pane, the device's actions in it, so the panes get
  the height; Apps, Phone and a head unit's IVI Displays can take a pane too.
- **File Transfer gives the lists the room**: no toolbar above the panes and no row under
  them. Each pane's header holds its folders (a bookmark's menu), its name and count, the path with Up
  and Refresh, and its file buttons as icons; where a pane is narrow, whole groups wrap.
  With 22 px rows a 1366 × 768 screen shows about 28 rows of each list where it showed 20.
  A transfer shows its progress in a toast, with Cancel.
- **Starts sooner**: the device pages (Terminal, File Transfer, Remote Control…) load just after
  the window shows instead of before it, and the adb in use is looked for alongside.
- **Remote Control › Screen settings**: as wide as its settings, in plain words, with the
  tools as buttons; taller than a short screen, they scroll.
- **PowerShell's output reads as PowerShell 7's**: no table rows padded with spaces to the
  window's width, and one blank line where Windows PowerShell puts two (CMD's too).
- **Apps rows** are compact again (Qt 6's Windows 11 style made them tall).

### Fixed

- A pull to the root of a drive (`E:\name`) failed with "cannot create file/directory"
  (an adb limit on Windows): it goes through a folder of its own on that drive now.
- Files: one click on the `..` row goes up (it took a double-click); Delete in the lists
  stopped working once the transfer details had opened, and Ctrl+Shift+T did nothing with
  two Files tabs side by side.
- Apps: a listing that never answered kept the page on Loading (Refresh waited behind it),
  a failed one is tried again, and an app installed another way, or just now, is listed.
- Quitting while a save, a transfer or a screenshot still runs gives it up to 3 seconds to
  finish; quitting with a worker still running ended with exit code 0xC0000409 instead of 0.
- A program closing ADB Central (`close()`) waited about 2 seconds longer than needed.
- The start page could sit off to one side: after the window opened maximized, or the
  session tree came or went, it stayed centred in the old width for as long as anything
  else kept the window busy.
- In a small area (a host program's, 718 × 386 at 125 % on a 1366 × 768 screen) the
  device's page list cut its last pages off, with no way to them: it shows its icons alone
  where the names do not fit, and scrolls (a slim scroll bar) where the icons do not
  either. Remote Control's Start buttons went below the page once its toolbar had wrapped,
  and the window's minimum counted a hidden tab row (35 px) and pages not on screen: a
  toolbar's wrapped rows count now, and the minimum height is the page's on screen, so the
  minimum a host is told (`min_size`, `minimum_changed`) is the real one and follows the
  page. The target dialog, the report dialogs and the file editor fit a short screen (their
  fields scroll, OK and Cancel stay on it), and "adb & scrcpy" in Settings and the menus,
  "Stop sharing & remove auto-start" and the editor's "Save & Close" showed without their
  "&". The session tree scrolls in a low window, and a head unit's IVI Displays keep their
  tiles as wide as they show whole at (fewer columns, the wall scrolls).
- A coloured save (HTML, ANSI, RTF, zip) that failed part way left the file it was to
  replace empty: every format is written beside it first and put in its place once whole.
- Screen, Screenshot and Reboot were gone for good after leaving a split view.
- Another session of a device could still start the screen (Device › Mirror on it, or a
  program's `screen start`): it goes to the device's first tab, and a program naming the
  device by its serial gets that tab.
- Apps shown again after a while went back to Loading…: the rows, the package selected
  and the scroll stay while it lists.
- A transfer's toast, closed, came back with each next file; two batches at once moved one
  bar between them; with Silent on it showed all the same, and stayed up to 30 s with a
  Cancel that did nothing after the last file.
- Copy all on hours of logcat froze the window and took gigabytes: past 64 MB it offers
  Save instead.
- A pull into `C:\` as a standard user (folders allowed, files not) copied it all and then
  failed naming a folder of its own: it fails at once, naming the place.
- Closing "(2)" of three sessions of a device and opening it again gave a second "(3)": it
  takes the lowest free number.
- Settings › Startup said closing stops the adb server; it is kept for the next start unless
  that option is off (and that option greys out where it means nothing).

## 1.0.0

### A new name

The first release of ADB Central, the successor of TurboADB 7.1.1: a new name, a new
package (`pip install adbcentral`, `import adbcentral`, `adbcentral` on the command line)
and its own settings folder (`~/.adbcentral`), which starts empty. Compared with
TurboADB 7.1.1:

### Changed

- **The window gives the pages more room.** One tab row replaces the toolbar and the row of
  page tabs: **Sessions** (the session tree), the device tabs, **New ▾** (connect a device,
  save a target, discover Wi-Fi devices, pair, restart the ADB server), **Quick connect** and
  the work area (F11). Everything the toolbar had is also in the menus; **Device › Split view**
  and **Device › Stop sharing** are new there.
- **Each device's pages are listed down the left edge of its tab**, under the device's name:
  Terminal, Logcat, Files, Device Control, Apps, Phone, a head unit's IVI Displays and
  extra Files tabs, with **Split** and **More** at the bottom. Screen, Screenshot and Reboot sit
  at the top right of the page.
- **View › Layout: Standard or Compact.** Standard shows each page's name under its icon;
  Compact shows icons only and slims every row. At 1366 × 768 a terminal shows 33 rows × 144
  columns (Compact 34 × 147). Where the window or a host's area is narrow (below 700 px) the
  page list shows icons only, so the minimum size did not grow.
- **The session tree** stands beside the start page; with a device open it folds away, and
  Sessions (or Ctrl+B) brings it back over the page. Pinned, it stays beside the pages. One line
  per device or target.
- **A head unit opens without its Phone page**; More › Phone page shows it. A program that asks
  for the page `phone` still gets it.
- **The terminal opens with a framed intro**: ADB Central, then the session (USB, Wi-Fi or
  remote), the device, its Android and its serial or address, in colour. PowerShell and Command
  Prompt tabs have the same intro.
- **The start page** offers Connect a device, Save a target, Discover Wi-Fi devices and Pair a
  device, with adb & scrcpy updates as a link under them.
- **A new icon**: one centre that every device connects to, in cyan, amber and red.
- **The GUI runs on PySide6** (Qt 6, LGPL v3) instead of PyQt5. `pip install "adbcentral[gui]"`
  installs PySide6-Essentials (the Qt modules ADB Central uses), and the Windows app ships it.
- **A smaller download**: the Windows app is about 37 MB (TurboADB 7.1.1: about 60 MB). It no
  longer carries parts it never used (Qt's software OpenGL, network module and translations,
  and test tools that came along by accident).

### Removed

- **The webcam**: the Webcam page and View › Webcam page in device tabs, Open the PC's webcam,
  a remote PC's webcam over WinRM, and the ffmpeg it downloaded. TurboADB kept that ffmpeg in
  `~/.turboadb/ffmpeg` (137 MB), which can be deleted. The phone's own camera through scrcpy
  (Device Control › Options › Device camera) stays.

### For a program that held TurboADB

ADB Central runs as its own process too, and its control API, events and the other page and part
names are TurboADB's. What a program changes:

- **The names**: `import turboadb` becomes `import adbcentral` (`adbcentral.embed`,
  `adbcentral.embed_qt`); `TurboADBWidget` becomes `ADBCentralWidget` and `TurboADBError`
  `ADBCentralError`; the standalone app is `ADBCentral-x.y.z-win64.exe`; environment variables
  start with `ADBCENTRAL_` instead of `TURBOADB_`.
- **The webcam's names are gone**: the page `webcam` and the part `webcam_page` (in
  `POST /v1/ui`, `set_ui()`) are answered with 400, and `GET /v1/ui` does not report
  `webcam_page`.
- **The part names** stay: `ribbon` (also `toolbar`) names the tab row's commands (New, Quick
  connect, the work area), and `sidebar` (also `tree`) the session tree.
- **A Python without PySide6** (a PyQt5 program's, say) starts the executable that ADB Central's
  Windows wheel carries when it holds ADB Central without naming an `exe`: nothing needs to be
  installed beside your binding.
