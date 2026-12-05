# Changelog

All notable changes are recorded here. Versions follow
[semantic versioning](https://semver.org/).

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
