"""One clear Connect dialog for all three ways to reach a device:

  • USB device         — pick from the devices plugged into THIS PC
  • Network device     — a device reachable by IP (Wi-Fi / Ethernet head unit)
  • Remote PC's ADB    — a device plugged into ANOTHER machine; we list and drive
                         the devices on that machine's adb server

Host fields remember recent machines, scanning runs off the UI thread, and the
target is saved by default (auto-named) so you can close and reopen it from the
sidebar with a double-click."""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QComboBox,
                               QLineEdit, QMessageBox, QPushButton, QListWidget,
                               QListWidgetItem, QSizePolicy,
                               QWidget, QCheckBox, QFrame)

from ..config import format_host_port

# The one shared endpoint parser: a host typed WITH a port ("10.0.0.5:5037") is
# split here so it is never doubled downstream, and a bare IPv6 literal
# ("fe80::1") is never mistaken for a host:port pair.
from ..config import parse_host_port as _split_host_port
from ..scrcpy import TUNNEL_PORT_FIREWALL_RANGE
from . import settings as settings_mod
from .adb_path import gui_adb_path
from . import dialog_parts as parts
from .icons import icon
from .qtutil import disconnect_signals, park_thread, thread_running

_log = logging.getLogger(__name__)

# The three ways to reach a device, colour-coded the same everywhere
# (Connect and the saved-target dialog): (icon, tone).
TRANSPORT_ICONS = (("usb", "green"), ("wifi", "blue"), ("server", "purple"))

# Device-list rows: a phone tinted by its adb state.
_STATE_TONES = {"device": "green", "unauthorized": "amber", "offline": "red"}
# a device picked on the USB page that has gone (it reboots): its row stays
_GONE = "not connected"


class _Gone:
    """The row of a picked device that is not connected right now."""

    state = _GONE
    label = ""

    def __init__(self, serial):
        self.serial = serial


def _dialog_footer(parent_layout):
    """A full-width #dialogFooter row; returns its layout (buttons go right)."""
    footer = QWidget()
    footer.setObjectName("dialogFooter")
    footer.setAttribute(Qt.WA_StyledBackground, True)
    row = QHBoxLayout(footer)
    row.setContentsMargins(16, 10, 16, 10)
    row.setSpacing(8)
    parent_layout.addWidget(footer)
    return row


def _form_layout(parent=None):
    form = QFormLayout(parent) if parent is not None else QFormLayout()
    form.setContentsMargins(0, 0, 0, 0)
    form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    form.setHorizontalSpacing(12)
    form.setVerticalSpacing(8)
    return form


def _list_card(list_widget):
    """Frame a device list in a #card so it reads as a box, not floating text."""
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(6, 6, 6, 6)
    lay.addWidget(list_widget)
    return card


def _muted(text):
    label = QLabel(text)
    label.setObjectName("mutedHint")
    label.setWordWrap(True)
    return label


class _StatusLine(QLabel):
    """A page's status line.  It wraps, and never asks for width: on one line
    a failed scan's error text made the dialog twice as wide as the screen,
    with its Connect button out of reach.  A long text is its tooltip too,
    for a dialog too short to show all of its lines."""

    def __init__(self):
        super().__init__("")
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text if len(text) > 60 else "")


def firewall_warning(status: str) -> str:
    """The warning a share ends on when ``devices.open_firewall``'s *status*
    says other machines may be kept out ("" when its rules are in place): no
    rule could be added (that needs Administrator), a port was left out, or
    this PC is on a network Windows calls Public, where the rules do not
    apply.  Elsewhere than on Windows there is no rule to add."""
    text = str(status or "").lower()
    if "not windows" in text:
        return ""
    if (text.startswith("firewall: opened") and "could not open" not in text
            and "a public network" not in text):
        return ""
    return f"This PC's devices are shared, but other machines may be kept out — {status}"


def _endpoint_name(text, port, default_port=None):
    """The endpoint a session built from *text* and the *port* box uses (a port
    typed after the host wins, as in ``_build_session``), written as saved
    targets name it; without the port when it is *default_port*.  "" when no
    host is entered."""
    host, port = _split_host_port(text, port)
    if not host:
        return ""
    if port == default_port:
        return host
    try:
        return format_host_port(host, port)
    except ValueError:  # a typed port out of range: the connect says so
        return (text or "").strip()


class _ScanThread(QThread):
    done = Signal(list)
    fail = Signal(str)

    def __init__(self, server_host=None, server_port=5037, adb_path=None):
        super().__init__()
        self.server_host, self.server_port = server_host, server_port
        self.adb_path = adb_path

    def run(self):
        try:
            from ..devices import list_devices

            devs = list_devices(
                adb_path=self.adb_path,
                server_host=self.server_host,
                server_port=self.server_port,
            )
            self.done.emit(devs)
        except Exception as exc:
            self.fail.emit(str(exc))


class _ServeThread(QThread):
    done = Signal(str)
    fail = Signal(str)
    # What it did, as log lines for the window that runs it (run_share_task):
    # they arrive there even when this dialog has closed meanwhile.
    msg = Signal(str)

    def __init__(self, port=5037, install_login=False, adb_path=None):
        super().__init__()
        self.port, self.install_login = port, install_login
        self.adb_path = adb_path
        # whether the local adb server (the device tabs') answers afterwards
        self.server_up = False
        # whether the share ended on a warning: the firewall may keep other
        # machines out (see firewall_warning), or the login auto-start is missing
        self.warned = False

    def run(self):
        try:
            from ..devices import start_shared_server, install_startup, open_firewall
            from ..tools import local_adb_port

            msg = "Restarting the local ADB server; active sessions may reconnect briefly.  ·  "
            started = start_shared_server(port=self.port, adb_path=self.adb_path)
            self.msg.emit("[OK] " + started)
            # The engine's own firewall spelling of the scrcpy tunnel ports, so
            # the rule can never drift from the ports scrcpy actually uses; the
            # adb port is the one the server listens on (ANDROID_ADB_SERVER_PORT
            # moves the default, and start_shared_server follows it).
            firewall = open_firewall((local_adb_port(self.port), TUNNEL_PORT_FIREWALL_RANGE))
            msg += started + "  ·  " + firewall
            warning = firewall_warning(firewall)
            # said last, so that the status bar and the toast end on a warning
            last = ["[WARNING] " + warning if warning else "[INFO] " + firewall]
            if self.install_login:
                try:
                    # the launcher runs the adb this server was started with
                    path = install_startup(port=self.port, adb_path=self.adb_path)
                except Exception as exc:
                    # The server is shared by now; only the auto-start is
                    # missing: a warning, as for the window's own Share.
                    msg += f"  ·  the login auto-start could not be set up: {exc}"
                    last.insert(0 if warning else 1,
                                f"[WARNING] Could not set up the login auto-start: {exc}")
                else:
                    msg += f"  ·  auto-starts at login ({path})"
                    self.msg.emit(f"[OK] Auto-start installed (runs at every login): {path}")
            self.warned = any(line.startswith("[WARNING]") for line in last)
            for line in last:
                self.msg.emit(line)
            self.done.emit(msg)
        except Exception as exc:
            self.msg.emit(f"[ERROR] share devices: {exc}")
            self.fail.emit(str(exc))
        finally:
            try:
                from ..tools import is_adb_server_alive

                self.server_up = is_adb_server_alive()
            except Exception:
                self.server_up = False


class PageStack(QWidget):
    """Pages, one shown at a time, as tall as the page shown.  A
    QStackedWidget is as tall as its tallest page whatever their size
    policies, and the layout around it kept that height cached: the Network
    page's two fields sat over an empty area as tall as the device lists.
    Here the other pages are hidden, which a layout leaves out."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages = []
        self._current = -1
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

    def addWidget(self, page):  # noqa: N802 (QStackedWidget's name)
        self._pages.append(page)
        self.layout().addWidget(page, 1)
        if self._current < 0:
            self._current = 0
        page.setVisible(len(self._pages) - 1 == self._current)
        return len(self._pages) - 1

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index):
        return self._pages[index] if 0 <= index < len(self._pages) else None

    def currentIndex(self) -> int:  # noqa: N802 (QStackedWidget's name)
        return self._current

    def currentWidget(self):  # noqa: N802 (QStackedWidget's name)
        return self.widget(self._current)

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 (QStackedWidget's name)
        if not 0 <= index < len(self._pages):
            return
        self._current = index
        for i, page in enumerate(self._pages):
            if i != index:
                page.hide()
        self._pages[index].show()
        self.updateGeometry()


class ConnectDialog(QDialog):
    def __init__(self, parent=None, *, devices=None, device_feed=None):
        """*devices*: this PC's devices as known now, listed at once on the
        USB page; *device_feed*: a signal carrying that list whenever it
        changes (the main window's device tracker), which the USB page then
        follows while the dialog is open.  Without them the page shows what
        a scan finds, and Refresh scans again."""
        super().__init__(parent)
        self.setWindowTitle("Connect a device")
        self._feed = device_feed
        self._feed_reports = 0      # lists the feed has delivered
        self._usb_since = 0         # ... when the USB scan running started
        self._usb_choice = None     # the serial picked on the USB page by the user
        self._usb_shown = 0         # devices listed there (a picked one gone is not one)
        self._refilling = False
        self._scan = None
        # Scans asked for while one runs: one per page, keyed by its status
        # line, run in turn (see _start_scan).
        self._pending_scans = {}
        self._serve = None
        self._closing = False
        self._result = None  # the target chosen on Connect (computed once)
        self._adb_path = gui_adb_path()
        self._name_locked = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        lay = QVBoxLayout()
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(14)
        root.addLayout(lay, 1)
        self.head = parts.header(
            "Connect a device",
            "Choose how the device is connected. ADB Central connects to it, and can "
            "keep it as a saved target for the next time.", "plug", "green")
        lay.addWidget(self.head)

        top = parts.form()
        self.mode = QComboBox()
        for (glyph, tone), label in zip(
            TRANSPORT_ICONS,
            (
                "USB: plugged into this PC",
                "Network: reachable by its IP address (Wi-Fi, Ethernet)",
                "Remote: plugged into another PC (its adb server)",
            ),
        ):
            self.mode.addItem(icon(glyph, tone), label)
        parts.choice_box(self.mode)
        self.mode.currentIndexChanged.connect(self._on_mode)
        top.addRow("Connection", self.mode)
        lay.addLayout(top)
        self._top_form = top

        self.stack = PageStack()
        self.stack.addWidget(self._usb_page())
        self.stack.addWidget(self._net_page())
        self.stack.addWidget(self._remote_page())
        lay.addWidget(self.stack, 1)

        save = parts.form()
        self.save_chk = QCheckBox("Save as target")
        self.save_chk.setChecked(True)
        self.save_chk.setToolTip(
            "Saved targets are listed in Sessions: a double-click connects again."
        )
        self.save_name = QLineEdit()
        self.save_name.setPlaceholderText("a name (made from the address)")
        self.save_name.textEdited.connect(lambda *_: setattr(self, "_name_locked", True))
        self.save_chk.toggled.connect(self.save_name.setEnabled)
        # in the fields' column, under them: its box at their left edge
        keep = QHBoxLayout()
        keep.setSpacing(12)
        keep.addWidget(self.save_chk)
        keep.addWidget(self.save_name, 1)
        save.addRow(QLabel(""), keep)
        lay.addLayout(save)
        self._save_form = save

        footer = _dialog_footer(root)
        btns, self.connect_btn, self.cancel_btn = parts.buttons(footer, "Connect", glyph="plug")
        btns.accepted.connect(self._accept)
        btns.rejected.connect(self.reject)
        parts.align_labels(top, self._net_form, self._rem_form, save)
        self.setMinimumWidth(560)

        self._on_mode(0)
        parts.enter_presses(self, self.connect_btn)
        parts.keep_text_whole(self)
        if devices is not None:
            self._show_usb(list(devices))
        if device_feed is not None:
            device_feed.connect(self._on_device_feed)
        self._scan_usb()

    # ---- pages ----
    def _usb_page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        title = QLabel("Devices on this PC")
        title.setObjectName("dialogSection")
        v.addWidget(title)
        self.usb_list = QListWidget()
        self.usb_list.setMinimumHeight(120)
        self.usb_list.currentItemChanged.connect(self._usb_picked)
        self.usb_list.itemDoubleClicked.connect(lambda _: self._accept())
        v.addWidget(_list_card(self.usb_list), 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        r = QPushButton("Refresh")
        r.setIcon(icon("refresh", "green"))
        r.clicked.connect(self._scan_usb)
        parts.even_widths(r)
        self.usb_status = _StatusLine()
        row.addWidget(r)
        row.addWidget(self.usb_status, 1)
        v.addLayout(row)
        v.addWidget(
            _muted("A device not listed: turn on USB debugging on it (Developer options). "
                   "With none picked, the only device is used.")
        )
        return w

    def _net_page(self):
        w = QWidget()
        page = QVBoxLayout(w)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(8)
        f = parts.form()
        page.addLayout(f)
        self._net_form = f
        self.net_host = QComboBox()
        self.net_host.setEditable(True)
        parts.choice_box(self.net_host)
        self.net_host.addItems(settings_mod.get("recent_network_hosts") or [])
        self.net_host.setCurrentText("")
        self.net_host.lineEdit().setPlaceholderText("IP address or name: 192.168.1.50")
        self.net_host.editTextChanged.connect(lambda *_: self._autoname())
        self.net_port = parts.port_box(5555)
        self.net_port.valueChanged.connect(lambda *_: self._autoname())
        f.addRow("Address", self.net_host)
        f.addRow("Port", self.net_port)
        f.addRow(
            "",
            _muted(
                "Wireless adb has to be on: Wireless debugging (Android 11 and later), "
                "or once over USB: adb\u00a0tcpip\u00a05555."
            ),
        )
        page.addStretch(1)
        return w

    def _remote_page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        f = parts.form()
        self._rem_form = f
        self.rem_host = QComboBox()
        self.rem_host.setEditable(True)
        parts.choice_box(self.rem_host)
        self.rem_host.addItems(settings_mod.get("recent_remote_hosts") or [])
        self.rem_host.setCurrentText("")
        self.rem_host.lineEdit().setPlaceholderText("that PC's IP address or name")
        self.rem_host.editTextChanged.connect(lambda *_: self._autoname())
        self.rem_port = parts.port_box(5037)
        self.rem_port.valueChanged.connect(lambda *_: self._autoname())
        f.addRow("PC address", self.rem_host)
        f.addRow("adb server port", self.rem_port)
        v.addLayout(f)

        # the devices that PC has: as on the USB page, the list and under it
        # what scans it again
        title = QLabel("Devices on that PC")
        title.setObjectName("dialogSection")
        v.addWidget(title)
        self.rem_list = QListWidget()
        self.rem_list.setMinimumHeight(96)
        self.rem_list.currentItemChanged.connect(lambda *_: self._autoname())
        self.rem_list.itemDoubleClicked.connect(lambda _: self._accept())
        v.addWidget(_list_card(self.rem_list), 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        scan = QPushButton("Scan")
        scan.setIcon(icon("search", "accent"))
        scan.setToolTip("List the devices that PC's adb server has")
        scan.clicked.connect(self._scan_remote)
        parts.even_widths(scan)
        self.rem_status = _StatusLine()
        row.addWidget(scan)
        row.addWidget(self.rem_status, 1)
        v.addLayout(row)

        # If you're sitting at (or RDP'd into) the PC that has the device, this
        # starts its shared adb server for you — no more typing the nodaemon
        # command. Tick the login box to make it permanent.
        v.addSpacing(4)
        v.addWidget(_muted("Is the device plugged into THIS PC? Share it here, then connect "
                           "from the other PC."))
        srv = QHBoxLayout()
        srv.setSpacing(12)
        self.btn_serve = QPushButton("Share this PC's devices")
        self.btn_serve.setIcon(icon("server", "purple"))
        self.btn_serve.setToolTip(
            "Run this ON the machine that has the device. "
            "It exposes that PC's adb server to the network "
            "so you can reach it from here. Replaces the "
            "manual 'adb -a nodaemon server start'."
        )
        self.btn_serve.clicked.connect(self._start_shared)
        self.chk_login = QCheckBox("Also at sign-in")
        self.chk_login.setToolTip(
            "Also start it automatically every Windows login, so it never has to be done again."
        )
        srv.addWidget(self.btn_serve)
        srv.addWidget(self.chk_login)
        if os.name != "nt":
            # The login auto-start is a launcher in the Windows Startup folder:
            # elsewhere it could only fail, after the server had started.
            self.chk_login.hide()
        srv.addStretch(1)
        v.addLayout(srv)
        # What the share did.  It has a line of its own: the scan that follows
        # a share reports on the list's line, and used to replace it at once.
        self.serve_status = _StatusLine()
        self.serve_status.hide()
        v.addWidget(self.serve_status)
        return w

    # ---- mode ----
    def _on_mode(self, idx):
        self.stack.setCurrentIndex(idx)
        self._fit_page()
        if idx == 2 and self.rem_host.currentText().strip():
            self._scan_remote()  # auto-scan a known remote host
        self._autoname()

    def _fit_page(self) -> None:
        """The dialog as tall as the page shown needs: the Network page's two
        fields sat over an empty area as tall as the device lists' pages."""
        self.stack.updateGeometry()
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
            layout.activate()
        width = max(self.width(), self.minimumWidth())
        tall = self.heightForWidth(width) if self.hasHeightForWidth() else -1
        self.resize(width, max(tall, self.sizeHint().height() if tall < 0 else tall,
                               self.minimumSizeHint().height()))

    # ---- auto name ----
    def _autoname(self):
        if self._name_locked:
            return
        m = self.mode.currentIndex()
        name = ""
        if m == 0:
            it = self.usb_list.currentItem()
            name = it.data(Qt.UserRole) if it else ""
        elif m == 1:
            # the endpoint it connects to: "10.0.0.7:5556" was saved as
            # "10.0.0.7:5556:5555" while the connection went to 5556
            name = _endpoint_name(self.net_host.currentText(), self.net_port.value())
        else:
            it = self.rem_list.currentItem()
            server = _endpoint_name(self.rem_host.currentText(), self.rem_port.value(), 5037)
            if it and server:
                name = f"{it.data(Qt.UserRole)} @ {server}"
        self.save_name.setText(name)

    # ---- shared server ----
    def _confirm_share(self, port) -> bool:
        from ..tools import local_adb_port

        restarts = local_adb_port(port) == local_adb_port()
        text = (
            "Share the devices plugged into THIS PC with other machines?\n\n"
            f"An adb server on port {port} starts listening on the network"
            + (" (the local one restarts, so open device tabs reconnect)" if restarts else "")
            + f", and TCP {port} + {TUNNEL_PORT_FIREWALL_RANGE} open in the Windows firewall "
            "for Domain and Private networks (that needs Administrator)."
            + (" It starts again at every Windows login." if self.chk_login.isChecked() else "")
            + "\n\nThe adb server has no password: anyone who can reach this PC on "
            "that port can control its devices. Share only on networks you trust."
        )
        return QMessageBox.question(
            self, "Share this PC's devices", text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) == QMessageBox.Yes

    def _start_shared(self):
        if thread_running(self._serve):
            return
        window = self.parent()
        busy = getattr(window, "server_busy", None)
        if callable(busy) and busy():
            self.rem_status.setText(
                "The adb server is busy (a restart, a share or a tools download) — "
                "try again once it has finished.")
            return
        port = self.rem_port.value()
        # the main window's Share asks first as well; this one restarts the
        # adb server and exposes the devices just the same
        if not self._confirm_share(port):
            return
        self.btn_serve.setEnabled(False)
        self.serve_status.hide()  # an earlier share's result
        self.rem_status.setText("starting shared adb server here…")
        thread = _ServeThread(port, self.chk_login.isChecked(), self._adb_path)
        self._serve = thread
        thread.done.connect(self._served)
        thread.fail.connect(self._serve_failed)
        thread.finished.connect(lambda t=thread: self._clear_serve_thread(t))
        park_thread(thread)
        # The window runs it as its own Share (MainWindow.run_share_task): its
        # poll pauses, and so do the device tabs' shells and logcats when the
        # port is theirs.  It gives them back on `finished`, which outlives
        # this dialog (closing it disconnects only done/fail), and logs what
        # the share reports.
        run = getattr(window, "run_share_task", None)
        if callable(run):
            run(thread, port, log=True)
        else:
            thread.start()

    def _clear_serve_thread(self, thread) -> None:
        if self._serve is thread:
            self._serve = None

    def _served(self, msg):
        self.btn_serve.setEnabled(True)
        # amber when the share ended on a warning (see _ServeThread.warned)
        warned = bool(getattr(self._serve, "warned", False))
        self.serve_status.setProperty("tone", "amber" if warned else None)
        self.serve_status.style().unpolish(self.serve_status)
        self.serve_status.style().polish(self.serve_status)
        self.serve_status.setText(msg)
        self.serve_status.show()
        self.rem_status.setText("")
        # if we just exposed THIS PC, point the host field at it and scan
        if not self.rem_host.currentText().strip():
            self.rem_host.setCurrentText("127.0.0.1")
        self._scan_remote()

    def _serve_failed(self, msg):
        self.btn_serve.setEnabled(True)
        self.rem_status.setText("couldn't start server: " + msg)

    # ---- scanning ----
    def _scan_usb(self):
        self.usb_status.setText("scanning…")
        if self._feed is None:
            self.usb_list.clear()
        # (with a feed its list stays while the scan runs, and is newer than
        # the scan's when it reported meanwhile: see _fill_usb)
        self._usb_since = self._feed_reports
        self._start_scan(None, 5037, self._fill_usb, self.usb_status)

    def _on_device_feed(self, devices) -> None:
        """This PC's devices changed (plugged in, unplugged, a reboot)."""
        self._feed_reports += 1
        if self._closing:
            return
        # (newer than what a scan running now will find: see _fill_usb)
        self.usb_status.setText(f"{self._show_usb(list(devices))} device(s)")

    def _usb_picked(self, *_):
        if not self._refilling:
            item = self.usb_list.currentItem()
            self._usb_choice = item.data(Qt.UserRole) if item is not None else None
        self._autoname()

    def _show_usb(self, devs) -> int:
        """List *devs* on the USB page; returns how many there are.  The
        device the user picked stays picked, and while it is not connected
        (it reboots) its row stays too, so Connect still means that device."""
        keep = self._usb_choice
        rows = list(devs)
        if keep and not any(d.serial == keep for d in rows):
            rows.append(_Gone(keep))
        self._fill(self.usb_list, rows, keep=keep)
        self._autoname()
        self._usb_shown = len(devs)
        return self._usb_shown

    def _scan_remote(self):
        host, port = _split_host_port(self.rem_host.currentText(), self.rem_port.value())
        if not host:
            self.rem_status.setText("enter the PC's IP first")
            return
        if port != self.rem_port.value():
            self.rem_port.setValue(port)  # reflect a typed-in :port
            self.rem_host.setCurrentText(host)
        self.rem_status.setText("scanning…")
        self.rem_list.clear()
        self._start_scan(host, port, self._fill_remote, self.rem_status)

    def _start_scan(self, host, port, on_done, status_label):
        request = (host, port, on_done, status_label)
        if thread_running(self._scan):
            # One scan runs at a time.  Each page keeps its newest request and
            # they run in turn: with one request for both, a USB Refresh
            # replaced the Remote page's queued scan, and that page stayed at
            # "scanning…" forever.
            self._pending_scans[status_label] = request
            return
        self._launch_scan(*request)

    def _launch_scan(self, host, port, on_done, status_label):
        scan = _ScanThread(host, port, self._adb_path)
        self._scan = scan
        scan.done.connect(
            lambda devs, t=scan: self._finish_scan(t, on_done, status_label, devs, None)
        )
        scan.fail.connect(
            lambda message, t=scan: self._finish_scan(t, on_done, status_label, None, message)
        )
        park_thread(scan)  # survive the dialog closing mid-scan
        scan.start()

    def _finish_scan(self, scan, on_done, status_label, devices, error):
        if scan is not self._scan:
            return
        self._scan = None
        if not self._closing:
            if error is None:
                shown = on_done(devices)
                status_label.setText(f"{len(devices) if shown is None else shown} device(s)")
            else:
                status_label.setText(error)
        if self._pending_scans and not self._closing:
            # The page that asked first goes next.  Its line says "scanning…"
            # again: a scan of that same page may have just shown its result.
            pending = self._pending_scans.pop(next(iter(self._pending_scans)))
            pending[3].setText("scanning…")
            self._launch_scan(*pending)

    def _release_threads(self):
        """Keep background QThreads alive after this short-lived dialog closes,
        but never let them call back into it."""
        self._closing = True
        self._pending_scans.clear()
        feed, self._feed = self._feed, None
        if feed is not None:
            try:
                feed.disconnect(self._on_device_feed)
            except (TypeError, RuntimeError):
                pass
        for thread in (self._scan, self._serve):
            if thread is None:
                continue
            disconnect_signals(thread)
            park_thread(thread)

    def closeEvent(self, event):
        self._release_threads()
        super().closeEvent(event)

    def done(self, result):
        # accept()/reject() (Connect, Cancel, Esc) never run closeEvent, so the
        # thread cleanup lives here.
        self._release_threads()
        super().done(result)
        if self.parent() is not None:
            # exec_() callers read session() synchronously right after exec_
            # returns; the deferred delete only runs back in the outer event
            # loop, so the dialog is no longer leaked on every use.
            self.deleteLater()

    def _fill(self, widget, devs, keep=None):
        """List *devs*; *keep*: the serial to select (else the first)."""
        self._refilling = True
        try:
            widget.clear()
            row = 0
            for index, d in enumerate(devs):
                tone = _STATE_TONES.get(str(d.state), "dim")
                text = (f"{d.serial}    {d.label} · {d.state}" if d.label
                        else f"{d.serial}    {d.state}")
                it = QListWidgetItem(icon("smartphone", tone), text)
                it.setData(Qt.UserRole, d.serial)
                widget.addItem(it)
                if keep is not None and d.serial == keep:
                    row = index
            if devs:
                widget.setCurrentRow(row)
        finally:
            self._refilling = False

    def _fill_usb(self, devs):
        """A USB scan's result: unless the feed reported while it ran (its
        list is newer); returns the number of devices shown."""
        if self._feed is not None and self._usb_since != self._feed_reports:
            return self._usb_shown
        return self._show_usb(devs)

    def _fill_remote(self, devs):
        self._fill(self.rem_list, devs)
        self._autoname()

    # ---- result ----
    def _accept(self):
        result = self._build_session()
        if result is None:
            return
        # Remember the host once, on Connect — session() is also called by the
        # main window afterwards and must not write settings a second time.
        try:
            if result["type"] == "network":
                settings_mod.add_recent("recent_network_hosts", result["host"])
            elif result["type"] == "remote":
                settings_mod.add_recent("recent_remote_hosts", result["adb_host"])
        except (OSError, ValueError) as exc:
            # Only the list of recent hosts is lost (a settings file another
            # program keeps locked, or one that can't be read): the connection
            # goes ahead.
            _log.warning("could not remember the host in the recent list: %s", exc)
        self._result = result
        self.accept()

    def session(self):
        """The chosen target (``None`` if the form is incomplete).  Side-effect
        free: after Connect it returns the result computed at that moment."""
        if self._result is not None:
            return dict(self._result)
        return self._build_session()

    def _build_session(self):
        m = self.mode.currentIndex()
        name = self.save_name.text().strip() if self.save_chk.isChecked() else ""
        if m == 0:
            it = self.usb_list.currentItem()
            return {
                "name": name,
                "type": "usb",
                "serial": (it.data(Qt.UserRole) if it else "") or "",
            }
        if m == 1:
            host, port = _split_host_port(self.net_host.currentText(), self.net_port.value())
            if not host:
                self.net_host.setFocus()
                return None
            return {"name": name, "type": "network", "host": host, "port": port}
        host, port = _split_host_port(self.rem_host.currentText(), self.rem_port.value())
        it = self.rem_list.currentItem()
        if not host or it is None:
            self.rem_status.setText("enter the IP and Scan, then pick a device")
            return None
        return {
            "name": name,
            "type": "remote",
            "adb_host": host,
            "adb_port": port,
            "serial": it.data(Qt.UserRole) or "",
        }


class PairDialog(QDialog):
    """Pair a device over Wi-Fi (Android 11 and later): its pairing address
    and the six-digit code it shows, in one dialog (it was two text prompts
    in a row), with what is wrong said under the fields."""

    def __init__(self, parent=None, address: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Pair a device")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        lay = QVBoxLayout()
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(14)
        root.addLayout(lay, 1)
        lay.addWidget(parts.header(
            "Pair a device",
            "Android 11 and later. On the device: Developer options › Wireless debugging › "
            "Pair device with pairing code, then type what it shows.", "link", "purple"))
        form = parts.form()
        self.address = QLineEdit(address)
        self.address.setPlaceholderText("192.168.1.50:37425")
        self.address.setToolTip("The IP address and port under \"Wi-Fi pairing code\"")
        self.code = QLineEdit()
        self.code.setPlaceholderText("6 digits")
        self.code.setMaxLength(6)
        from PySide6.QtCore import QRegularExpression
        from PySide6.QtGui import QRegularExpressionValidator

        self.code.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,6}"), self))
        form.addRow("IP address and port", self.address)
        form.addRow("Pairing code", self.code)
        self.error = QLabel("")
        self.error.setObjectName("dialogError")
        self.error.setWordWrap(True)
        self.error.hide()
        form.addRow("", self.error)
        lay.addLayout(form)
        parts.align_labels(form)
        footer = _dialog_footer(root)
        box, self.pair_btn, self.cancel_btn = parts.buttons(footer, "Pair", glyph="link")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        for field in (self.address, self.code):
            field.textChanged.connect(self._changed)
        self._changed()
        parts.enter_presses(self, self.pair_btn)
        parts.keep_text_whole(self)
        self.setMinimumWidth(480)
        (self.code if address else self.address).setFocus()

    def _changed(self, *_):
        self.error.hide()
        self.pair_btn.setEnabled(bool(self.address.text().strip()) and len(self.code.text()) == 6)

    def target(self):
        """``(host, port)`` of the pairing address, or ``(None, None)``."""
        host, port = _split_host_port(self.address.text().strip(), None)
        return (host, port) if host and port is not None else (None, None)

    def pairing_code(self) -> str:
        return self.code.text().strip()

    def accept(self):
        host, _port = self.target()
        if host is None:
            self.error.setText("The address is the IP address and port the device shows, "
                               "as 192.168.1.50:37425 (an IPv6 one in brackets: [fe80::1]:37425).")
            self.error.show()
            self.address.setFocus()
            self.address.selectAll()
            return
        if len(self.pairing_code()) != 6:
            self.error.setText("The pairing code is the 6 digits the device shows.")
            self.error.show()
            self.code.setFocus()
            return
        super().accept()


class DiscoverDialog(QDialog):
    """What a search for Wi-Fi devices found: the ones ready to connect and
    the ones that need pairing first, with Connect (or Pair) for the one
    picked.  With none found, what to turn on, and Pair a device.  (It was a
    Yes / No message box naming only the first device.)"""

    def __init__(self, parent=None, found=(), saved: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Discover Wi-Fi devices")
        self._choice = None
        found = list(found or ())
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        lay = QVBoxLayout()
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(14)
        root.addLayout(lay, 1)
        ready = [d for d in found if d.get("service") == "connect"]
        pairing = [d for d in found if d.get("service") == "pairing"]
        if found:
            lead = (f"{len(ready)} ready to connect" if ready else "None ready to connect yet")
            if pairing:
                lead += f", {len(pairing)} waiting to be paired"
            lead += (". Those ready were added to Saved targets." if ready and saved else ".")
            lay.addWidget(parts.header("Wi-Fi devices found", lead, "wifi", "teal"))
            self.list = QListWidget()
            self.list.setMinimumHeight(110)
            for entry in ready + pairing:
                needs_pair = entry.get("service") == "pairing"
                text = f"{entry['address']}    {entry.get('name') or ''}".rstrip()
                if needs_pair:
                    text += "    (needs pairing)"
                item = QListWidgetItem(icon("link" if needs_pair else "wifi",
                                            "purple" if needs_pair else "teal"), text)
                item.setData(Qt.UserRole, entry)
                self.list.addItem(item)
            self.list.setCurrentRow(0)
            self.list.currentItemChanged.connect(self._picked)
            self.list.itemDoubleClicked.connect(lambda _item: self.accept())
            lay.addWidget(_list_card(self.list), 1)
            primary = "Connect" if ready else "Pair…"
        else:
            self.list = None
            lay.addWidget(parts.header(
                "No Wi-Fi devices found",
                "On the device, turn on Developer options › Wireless debugging, on the same "
                "network as this PC. A device new to this PC needs pairing once.",
                "wifi", "amber"))
            primary = "Pair a device…"
        footer = _dialog_footer(root)
        box, self.action_btn, self.close_btn = parts.buttons(
            footer, primary, cancel="Close", glyph="plug" if ready else "link")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        if self.list is not None:
            self._picked()
        parts.enter_presses(self, self.action_btn)
        parts.keep_text_whole(self)
        self.setMinimumWidth(500)

    def _picked(self, *_):
        entry = self._entry()
        if entry is None:
            return
        pair = entry.get("service") == "pairing"
        self.action_btn.setText("Pair…" if pair else "Connect")
        self.action_btn.setIcon(icon("link" if pair else "plug", "on-accent"))
        parts.even_widths(self.action_btn, self.close_btn)

    def _entry(self):
        if self.list is None or self.list.currentItem() is None:
            return None
        return self.list.currentItem().data(Qt.UserRole)

    def accept(self):
        entry = self._entry()
        if entry is None:
            self._choice = ("pair", None)
        elif entry.get("service") == "pairing":
            self._choice = ("pair", entry)
        else:
            self._choice = ("connect", entry)
        super().accept()

    def choice(self):
        """``("connect", entry)``, ``("pair", entry or None)``, or None (Close)."""
        return self._choice if self.result() == QDialog.Accepted else None
