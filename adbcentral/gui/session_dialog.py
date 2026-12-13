"""Dialog to create / edit a saved device target.

Three connection modes — only the fields for the chosen mode show:
  * USB device          — pick a serial (or leave blank for the only device)
  * Network device      — a device reachable by IP (Wi-Fi / Ethernet head unit)
  * Remote ADB server   — a device plugged into ANOTHER machine; we talk to that
                          machine's adb server (adb -H host -P 5037), so you see
                          and drive the devices attached over there.
"""

from __future__ import annotations

from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QFrame, QLineEdit,
                               QScrollArea, QComboBox, QHBoxLayout, QPushButton, QMessageBox,
                               QWidget)

from PySide6.QtCore import Qt

from . import dialog_parts as parts
from .connect_dialog import TRANSPORT_ICONS, _ScanThread, _dialog_footer, _muted
from .icons import icon
from .qtutil import disconnect_signals, park_thread, thread_running
from .adb_path import gui_adb_path
from .sessions import SessionStore, normalize_session

_MODES = ["USB: plugged into this PC", "Network: reachable by its IP address (Wi-Fi, Ethernet)",
          "Remote: plugged into another PC (its adb server)"]
_TYPE = {0: "usb", 1: "network", 2: "remote"}
_INDEX = {"usb": 0, "network": 1, "remote": 2}


class SessionDialog(QDialog):
    def __init__(self, parent=None, existing: dict | None = None,
                 copy_of: dict | None = None):
        """*existing*: the target to edit.  *copy_of*: what a target of its
        own starts with (Duplicate)."""
        super().__init__(parent)
        self.setWindowTitle("Edit target" if existing else "Save a target")
        self._adb_path = gui_adb_path()
        self._scan = None
        # The name the target had when the dialog opened (None for a new one),
        # so an edit that changes the name renames instead of copying.
        self._original_name = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # The fields scroll above OK / Cancel where the screen is too short
        # for all three cards (1.1.0: 1366 x 768 at 125 % left the buttons
        # below the screen's edge); see _open_height.
        body = QWidget()
        body.setObjectName("dialogBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(14)
        scroll = QScrollArea()
        scroll.setObjectName("dialogScroll")
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        self._body, self._scroll = body, scroll
        root.addWidget(scroll, 1)

        lay.addWidget(parts.header(
            "Edit target" if existing else "Save a target",
            "A saved target is listed in Sessions: a double-click connects to it, "
            "without typing its address again.", "plus-circle", "blue"))

        # one form: the name, the connection, and only the chosen connection's
        # fields (its rows show and hide), so every label lines up
        form = parts.form()
        self._form = form
        self.name = QLineEdit()
        self.name.setPlaceholderText("Bench phone, Head unit 2…")
        self.mode = QComboBox()
        for (glyph, tone), label in zip(TRANSPORT_ICONS, _MODES):
            self.mode.addItem(icon(glyph, tone), label)
        parts.choice_box(self.mode)
        self.mode.currentIndexChanged.connect(self._sync)
        form.addRow("Name", self.name)
        form.addRow("Connection", self.mode)

        # USB
        row = QHBoxLayout()
        row.setSpacing(8)
        self.serial = QComboBox()
        self.serial.setEditable(True)
        parts.choice_box(self.serial)
        self.serial.setToolTip("The device's serial (blank: the only device)")
        self.btn_detect = pick = QPushButton("Detect")
        pick.setIcon(icon("search", "accent"))
        pick.setToolTip("List the devices plugged into this PC")
        pick.clicked.connect(self._detect)
        row.addWidget(self.serial, 1)
        row.addWidget(pick)
        form.addRow("Serial", row)

        # Network device
        self.host = QLineEdit()
        self.host.setPlaceholderText("IP address or name: 192.168.1.50")
        self.port = parts.port_box(5555)
        form.addRow("Address", self.host)
        form.addRow("Port", self.port)

        # Remote adb server
        self.srv_host = QLineEdit()
        self.srv_host.setPlaceholderText("that PC's IP address or name")
        self.srv_port = parts.port_box(5037)
        rowr = QHBoxLayout()
        rowr.setSpacing(8)
        self.rserial = QComboBox()
        self.rserial.setEditable(True)
        parts.choice_box(self.rserial)
        self.rserial.setToolTip("Device serial on that machine (blank = only device)")
        self.btn_list = rpick = QPushButton("List")
        rpick.setIcon(icon("search", "accent"))
        rpick.setToolTip("List the devices that PC's adb server has")
        rpick.clicked.connect(self._detect_remote)
        rowr.addWidget(self.rserial, 1)
        rowr.addWidget(rpick)
        parts.even_widths(pick, rpick)
        form.addRow("PC address", self.srv_host)
        form.addRow("adb server port", self.srv_port)
        form.addRow("Device serial", rowr)
        self._remote_hint = _muted(
            "On that PC, share its devices once: ADB Central's Share devices, "
            "or adb -a nodaemon server start.")
        form.addRow("", self._remote_hint)
        lay.addLayout(form)
        parts.align_labels(form)
        # each connection's rows: 2 the serial; 3, 4 the network device; 5 to 7
        # the remote server and its device (8, its hint)
        self._rows = {0: (2,), 1: (3, 4), 2: (5, 6, 7, 8)}
        # (kept for callers that ask which fields are in use)
        self.usb_box, self.net_box, self.rem_box = self.serial, self.host, self.srv_host
        lay.addStretch(1)

        footer = _dialog_footer(root)
        self._footer = footer.parentWidget()
        btns, self.ok_btn, self.cancel_btn = parts.buttons(footer, "Save", glyph="check")
        btns.accepted.connect(self.accept)
        parts.enter_presses(self, self.ok_btn)
        parts.keep_text_whole(self)
        btns.rejected.connect(self.reject)

        if existing or copy_of:
            self._load(existing or copy_of)
            if copy_of:
                self._original_name = None
        self._sync()
        self.setMinimumWidth(max(520, body.minimumSizeHint().width()
                                 + scroll.verticalScrollBar().sizeHint().width()))
        self.resize(self.minimumWidth(), self._open_height())

    def _open_height(self) -> int:
        """Tall enough for every field without scrolling, as before 1.1.0,
        but never taller than the screen's work area (minus the title bar):
        there the fields scroll and OK / Cancel stay on the screen."""
        height = self._body.sizeHint().height() + self._footer.sizeHint().height()
        parent = self.parentWidget()
        handle = parent.window().windowHandle() if parent is not None else None
        screen = handle.screen() if handle is not None else QApplication.primaryScreen()
        if screen is not None:
            height = min(height, screen.availableGeometry().height() - 60)
        return max(height, self.minimumSizeHint().height())

    def _detect(self):
        self._scan_into(self.serial, None, 5037, quiet=True, button=self.btn_detect)

    def _detect_remote(self):
        host = self.srv_host.text().strip()
        if not host:
            return
        self._scan_into(self.rserial, host, self.srv_port.value(), quiet=False,
                        button=self.btn_list)

    def _scan_into(self, combo, host, port, *, quiet, button=None):
        """List devices OFF the UI thread — a remote scan blocks for up to the
        adb timeout (15 s), which used to freeze this modal dialog.

        The serial being edited stays in the box while the scan runs: "scanning…"
        written there was saved as the serial when OK came first. Progress shows
        on the scan's button, and as the box's placeholder while it is empty."""
        if thread_running(self._scan):
            return
        prev = combo.currentText().strip()
        combo.clear()
        combo.setEditText(prev)
        edit = combo.lineEdit()
        hint = edit.placeholderText()
        edit.setPlaceholderText("scanning…")
        label = button.text() if button is not None else ""
        if button is not None:
            button.setEnabled(False)
            button.setText("Scanning…")
        self._scan = _ScanThread(host, port, self._adb_path)

        def finished():
            edit.setPlaceholderText(hint)
            if button is not None:
                button.setText(label)
                button.setEnabled(True)

        def done(devs):
            finished()
            combo.clear()
            for d in devs:
                combo.addItem(d.serial)
            if not devs:
                combo.setEditText(prev)

        def fail(msg):
            finished()
            combo.clear()
            combo.setEditText(prev)
            if not quiet:
                QMessageBox.warning(self, "Remote ADB server", msg)

        self._scan.done.connect(done)
        self._scan.fail.connect(fail)
        self._scan.finished.connect(
            lambda t=self._scan: self._clear_scan_thread(t)
        )
        park_thread(self._scan)  # survive the dialog closing mid-scan
        self._scan.start()

    def _clear_scan_thread(self, thread):
        if self._scan is thread:
            self._scan = None

    def _sync(self, *_):
        """Only the chosen connection's fields show (all three cards showed,
        two of them greyed, their placeholders reading like values)."""
        m = self.mode.currentIndex()
        for mode, rows in self._rows.items():
            for row in rows:
                self._form.setRowVisible(row, mode == m)
        for widget, mode in ((self.serial, 0), (self.btn_detect, 0), (self.host, 1),
                             (self.port, 1), (self.srv_host, 2), (self.srv_port, 2),
                             (self.rserial, 2), (self.btn_list, 2)):
            widget.setEnabled(mode == m)
        if self.isVisible():
            self.resize(self.width(), self._open_height())

    def _load(self, s):
        s = normalize_session(s)
        self._original_name = s["name"]
        self.name.setText(s["name"])
        self.mode.setCurrentIndex(_INDEX[s["type"]])
        self.serial.setEditText(s.get("serial", ""))
        self.host.setText(s.get("host", ""))
        self.port.setValue(s.get("port", 5555))
        self.srv_host.setText(s.get("adb_host", ""))
        self.srv_port.setValue(s.get("adb_port", 5037))
        self.rserial.setEditText(s.get("serial", "") if s["type"] == "remote" else "")

    def _release_scan(self):
        """Detach a running scan so it can never call back into this dialog."""
        scan, self._scan = self._scan, None
        if scan is not None:
            disconnect_signals(scan)
            park_thread(scan)

    def closeEvent(self, event):
        self._release_scan()
        super().closeEvent(event)

    def accept(self):
        """Validate before closing: a bad target used to close the dialog and
        then raise ``ValueError`` from ``normalize_session`` in the caller."""
        session = self.result_session()
        try:
            normalized = normalize_session(session)
        except ValueError as exc:
            QMessageBox.warning(self, "Device target", f"Please fix the target: {exc}.")
            return
        name = normalized["name"]
        if name != self._original_name:
            try:
                taken = name in SessionStore().names()
            except Exception:  # an unreadable store must not block saving
                taken = False
            if taken and QMessageBox.question(
                self,
                "Device target",
                f"A saved target named '{name}' already exists. Replace it?",
            ) != QMessageBox.Yes:
                return
        try:
            same = SessionStore().find_device(normalized)
        except Exception:  # an unreadable store must not block saving
            same = None
        if same and same["name"] not in (name, self._original_name) and QMessageBox.question(
            self,
            "Device target",
            f"This device is saved already, as '{same['name']}'. Name it '{name}' instead?",
        ) != QMessageBox.Yes:
            return
        super().accept()

    def done(self, result):
        # accept()/reject() never run closeEvent, so the scan cleanup lives here.
        self._release_scan()
        super().done(result)
        if self.parent() is not None:
            # exec_() callers read result_session() synchronously right after
            # exec_ returns; the deferred delete only runs once control is back
            # in the outer event loop, so the dialog no longer leaks per use.
            self.deleteLater()

    def result_session(self) -> dict:
        t = _TYPE[self.mode.currentIndex()]
        out = {"name": self.name.text().strip(), "type": t}
        if t == "usb":
            out["serial"] = self.serial.currentText().strip()
        elif t == "network":
            out["host"] = self.host.text().strip()
            out["port"] = self.port.value()
        else:
            out["adb_host"] = self.srv_host.text().strip()
            out["adb_port"] = self.srv_port.value()
            out["serial"] = self.rserial.currentText().strip()
        if self._original_name and self._original_name != out["name"]:
            # SessionStore.save() uses this to rename rather than copy.
            out["previous_name"] = self._original_name
        return out
