"""Is the TL866 on USB, and may we open it? If not, explain the one-time USB rules setup."""
from __future__ import annotations

import glob
import os

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy,
                               QPushButton, QVBoxLayout, QWidget)

IDS = {("04d8", "e11c"): "TL866A/CS", ("a466", "0a53"): "TL866II+/T48/T56", ("a466", "1a86"): "T76"}
# which minipro models (db.MODELS keys) can be behind each USB ID
FAMILY = {"TL866A/CS": {"tl866a"}, "TL866II+/T48/T56": {"tl866ii", "t48", "t56"}, "T76": {"t76"}}
USB_NAMES = {"TL866A/CS": "TL866A/CS", "TL866II+/T48/T56": "TL866II+, T48 or T56", "T76": "T76"}   # in messages

RULES_COMMANDS = """sudo tee /etc/udev/rules.d/61-minipro-uaccess.rules > /dev/null <<'EOF'
SUBSYSTEM=="usb", ATTRS{idVendor}=="04d8", ATTRS{idProduct}=="e11c", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="a466", ATTRS{idProduct}=="0a53", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="a466", ATTRS{idProduct}=="1a86", TAG+="uaccess"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=usb"""


def _usb_programmers() -> list[tuple[str, str]] | None:
    """(sysfs path, model) for every programmer minipro knows on USB, or None if /sys can't be read."""
    devs = glob.glob("/sys/bus/usb/devices/*")
    if not devs:
        return None
    found = []
    for d in devs:
        try:
            vid = open(os.path.join(d, "idVendor")).read().strip()
            pid = open(os.path.join(d, "idProduct")).read().strip()
        except OSError:
            continue
        model = IDS.get((vid, pid))
        if model:
            found.append((d, model))
    return found


def usb_programmers() -> list[str] | None:
    """The USB-ID names (IDS values) of every programmer plugged in, or None if /sys can't be read."""
    progs = _usb_programmers()
    return None if progs is None else [m for _, m in progs]


def usb_state() -> tuple[str, str]:
    """('ok'|'no_access'|'absent'|'unknown', model) for the first programmer plugged in.
    Reads /sys, which works inside the Flatpak too."""
    progs = _usb_programmers()
    if progs is None:
        return "unknown", ""
    for d, model in progs:
        try:
            bus = int(open(os.path.join(d, "busnum")).read())
            dev = int(open(os.path.join(d, "devnum")).read())
        except (OSError, ValueError):
            return "unknown", model
        node = f"/dev/bus/usb/{bus:03d}/{dev:03d}"
        if not os.path.exists(node):
            return "unknown", model
        return ("ok" if os.access(node, os.R_OK | os.W_OK) else "no_access"), model
    return "absent", ""


RULE_TEXT = """\
SUBSYSTEM=="usb", ATTRS{idVendor}=="04d8", ATTRS{idProduct}=="e11c", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="a466", ATTRS{idProduct}=="0a53", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="a466", ATTRS{idProduct}=="1a86", TAG+="uaccess"
"""
RULE_FILE = "/etc/udev/rules.d/61-minipro-uaccess.rules"
# run as root through pkexec; the rule text goes in on stdin so nothing needs quoting
INSTALL_SCRIPT = (f"mkdir -p /etc/udev/rules.d && cat > {RULE_FILE} && chmod 644 {RULE_FILE} && "
                  "udevadm control --reload-rules && udevadm trigger --subsystem-match=usb --action=change")


def in_flatpak() -> bool:
    return os.path.exists("/.flatpak-info")


def install_command() -> list[str]:
    cmd = ["pkexec", "sh", "-c", INSTALL_SCRIPT]
    return (["flatpak-spawn", "--host"] + cmd) if in_flatpak() else cmd


def vendor_app_running() -> bool:
    """Is the Windows vendor programming software running under Wine? It holds the programmer while open.
    (Not visible from inside the Flatpak, which can't see host processes.)"""
    for d in glob.glob("/proc/[0-9]*"):
        try:
            args = open(os.path.join(d, "cmdline"), "rb").read().split(b"\0")
        except OSError:
            continue
        for a in args[:2]:  # the Wine loader, then the Windows program
            name = a.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower()
            if name in (b"minipro.exe", b"xgpro.exe"):
                return True
    return False


class UsbSetupDialog(QDialog):
    """Explains the one-time USB rule and installs it with one click (asks for the password)."""

    def __init__(self, model: str = "", parent=None):
        super().__init__(parent)
        self.model = model
        self.proc: QProcess | None = None
        self.polls = 0
        self.setWindowTitle("Allow access to the programmer")
        lay = QVBoxLayout(self)
        self.text = QLabel()
        self.text.setWordWrap(True)
        lay.addWidget(self.text)
        self.installed = False
        self.shown_state = None
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.install_btn = QPushButton("Install the USB rule")
        self.install_btn.setDefault(True)
        self.install_btn.clicked.connect(self._install)
        row.addWidget(self.install_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.state.hide()                        # shown once there is something to say
        lay.addWidget(self.state)

        self.manual_btn = QPushButton("Show how to do it by hand")
        self.manual_btn.setFlat(True)
        self.manual_btn.setStyleSheet("text-align: left; text-decoration: underline;")
        self.manual_btn.clicked.connect(lambda: self._toggle_manual())
        lay.addWidget(self.manual_btn)
        self.manual = QWidget()
        ml = QVBoxLayout(self.manual)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(QLabel("Paste these into a terminal, then unplug the programmer and plug it back in:"))
        box = QPlainTextEdit(RULES_COMMANDS)
        box.setReadOnly(True)
        box.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        box.setMinimumHeight(130)
        box.setLineWrapMode(QPlainTextEdit.NoWrap)
        ml.addWidget(box)
        copy = QPushButton("Copy commands")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(RULES_COMMANDS), copy.setText("Copied")))
        cr = QHBoxLayout()
        cr.addWidget(copy)
        cr.addStretch(1)
        ml.addLayout(cr)
        self.manual.hide()
        lay.addWidget(self.manual, 1)
        lay.addStretch(0)

        note = QLabel("<small>The rule lets whoever is logged in at this computer use TL866-family programmers. "
                      f"It is saved as {RULE_FILE}.</small>")
        note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._poll)
        self._show_state(*usb_state())
        self.timer.start()                       # follows plugging in and out while it's open
        # resizable; starts 600 px wide and grows or shrinks to fit when the manual steps
        # are shown or hidden
        self.setMinimumWidth(420)
        self.resize(600, 100)
        self._fit()

    def _show_state(self, st: str, model: str):
        """The opening text, from what is on USB right now (before any install)."""
        if (st, model) == self.shown_state:
            return
        self.shown_state = (st, model)
        who = f"the {USB_NAMES.get(model, model)}" if model else "the programmer"
        rule = "A small USB rule fixes that. It is added once per computer and needs your password."
        if st == "ok":
            self.text.setText(f"<p><b>{who[0].upper() + who[1:]} is connected and this app can open it.</b> "
                              "Nothing needs setting up.</p>")
            self.install_btn.hide()
        elif st == "no_access":
            self.text.setText(f"<p>Linux can see {who} on USB, but this app isn't allowed to open it yet. "
                              f"{rule}</p>")
            self.install_btn.show()
        elif st == "absent":
            self.text.setText("<p>No programmer is plugged in. If this app couldn't open it before, the "
                              "usual cause is a missing USB rule. The rule is added once per computer and "
                              "needs your password.</p>")
            self.install_btn.show()
        else:
            self.text.setText("<p>If this app can't open the programmer, a USB rule is probably missing. "
                              "The rule is added once per computer and needs your password.</p>")
            self.install_btn.show()
        if self.isVisible() and not self.manual.isVisible():
            self._fit()

    def _toggle_manual(self, show: bool | None = None):
        vis = not self.manual.isVisible() if show is None else show
        self.manual.setVisible(vis)
        self.manual_btn.setText("Hide the manual steps" if vis else "Show how to do it by hand")
        self._fit(grow_only=vis)

    def _fit(self, grow_only: bool = False):
        """Height to suit the current width (the wrapped text) and what is shown."""
        lay = self.layout()
        lay.activate()
        h = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else self.sizeHint().height()
        self.resize(self.width(), max(self.height(), h) if grow_only else h)

    def _say(self, html: str):
        self.state.setText(html)
        self.state.setVisible(bool(html))

    def _install(self):
        self.install_btn.setEnabled(False)
        self._say("Waiting for your password…")
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.finished.connect(self._installed)
        self.proc.errorOccurred.connect(self._failed_to_start)
        cmd = install_command()
        self.proc.start(cmd[0], cmd[1:])
        if self.proc.waitForStarted(3000):
            self.proc.write(RULE_TEXT.encode())
            self.proc.closeWriteChannel()

    def _failed_to_start(self, err):
        if err == QProcess.FailedToStart:
            self._fallback("This system has no password prompt (pkexec) the app can use.")

    def _installed(self, code: int, _status):
        out = bytes(self.proc.readAll()).decode(errors="replace").strip()
        if code == 0:
            self.installed = True
            self._say("<b>Rule installed.</b> Checking the programmer…")
            self.polls = 0
            self.timer.start()
            return
        if code == 126:
            self.install_btn.setEnabled(True)
            self._say("The password prompt was canceled. Nothing was changed.")
        elif "org.freedesktop.Flatpak" in out or "Portal" in out or "flatpak-spawn" in out:
            self._fallback("This copy of the app isn't allowed to run commands outside its sandbox.")
        elif code == 127:
            self.install_btn.setEnabled(True)
            self._say("Your password wasn't accepted, or your account isn't allowed to make system changes. "
                      "Try again, or use the manual steps.")
            self._toggle_manual(True)
        else:
            self._fallback(f"Installing the rule failed (code {code}). {out[-300:]}")

    def _fallback(self, why: str):
        self.install_btn.setEnabled(False)
        self._say(f"{why} Use the manual steps instead:")
        self._toggle_manual(True)

    def _poll(self):
        st, model = usb_state()
        if not self.installed:
            self._show_state(st, model)
            return
        self.polls += 1
        if st == "ok":
            self.timer.stop()
            self._say("<b>Done: the programmer is ready to use.</b>")
            self.install_btn.hide()
            return
        if st == "absent":
            self._say("<b>Rule installed.</b> Now plug the programmer in.")
        elif self.polls >= 2:
            self._say("<b>Rule installed.</b> Now <b>unplug the programmer and plug it back in</b>. "
                      "This window will notice when it's ready.")
        if self.polls > 300:
            self.timer.stop()

    def done(self, r):
        self.timer.stop()
        super().done(r)
