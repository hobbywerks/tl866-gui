"""Main window."""
from __future__ import annotations

import csv
import datetime
import glob
import os
import re
import subprocess
import tempfile

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QRadioButton, QSplitter, QStyle, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget, QComboBox)

from . import __version__
from .buffer import Buffer
from .db import (DATA_DIR, MODELS, NEEDS_ALGORITHMS, NO_CALIBRATION, NO_SELFTEST, TESTED_MODELS, ZIF_PINS, Database, Device, model_from_found, model_name,
                 settings_key)
from .hexview import HexView
from .panels import (LogicResultDialog, SelfTestDialog, SocketView, decode_config, decode_osccal)
from .picker import ChipPicker
from .icons import make_icon
from . import formats
from .fileparts import FILE_FILTER, WordFileOptions, PartDialog, save_part
from .fileload import MODE as LOAD_MODES, FileLoadOptions, extract as extract_bytes
from .usbsetup import FAMILY, USB_NAMES, UsbSetupDialog, usb_programmers, usb_state, vendor_app_running
from . import algorithms
from . import ramtest, dramtest
from . import banked
from .bankui import ask
from . import logicextra
from .configedit import ConfigEditor, lockout_warnings
from .confirm import ConfirmWrite, ProgramOptions
from .runner import (Runner, Step, decode_id, flatpak_args, minipro_exe, osccal_infoic, parse_config, parse_id,
                     parse_logic, parse_selftest)

APP = "tl866-gui"
PROJECT_URL = "https://github.com/hobbywerks/tl866-gui"


class MainWindow(QMainWindow):
    def __init__(self, database: Database):
        super().__init__()
        self.db = database
        self.model = database.model     # db.MODELS key: whose chip list is in use
        self.settings = QSettings()
        self.dev: Device | None = None
        self.buf = Buffer()
        self.runner = Runner(self)
        self.runner.text.connect(self.log)
        self.runner.progress.connect(self._step_progress)
        self.runner.started_step.connect(self._step_started)
        self.runner.all_done.connect(self._all_done)
        self.runner.step_done.connect(self._step_finished)
        self.tmp = tempfile.mkdtemp(prefix="tl866gui-")
        self.on_done = None
        self._job = None              # a 27C400…27C322 job, one adapter bank at a time
        self._prog_scale = None       # (bank index, banks) for the progress bar during a job
        self._img_len = None          # size of the image file opened for such a chip
        self._last_action = lambda **_k: None
        self.programmer = ""
        self.chip_maybe_in_socket = False
        self.osc_xml = self._osc_xml()
        self._update_title()
        self._build_ui()
        self._build_actions()
        geo = self.settings.value("main/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1100, 760)
        scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        if self.width() > scr.width() or self.height() > scr.height():
            self.resize(min(self.width(), scr.width() - 20), min(self.height(), scr.height() - 40))
            self.move(scr.topLeft())
        st = self.settings.value("main/state")
        if st is not None:
            self.restoreState(st)
        last = self.settings.value(self._skey("last_device"), "")
        d = self.db.get(last) if last else None
        self.set_device(d, ask_remove=False, announce=False)
        for p in getattr(self.db, "logic_problems", []):
            self.log("Logic tests: " + p)
        QTimer.singleShot(200, self.check_programmer)

    # =================================================================== UI
    def _build_ui(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(6, 6, 6, 6)

        # device row
        row = QHBoxLayout()
        self.dev_btn = QPushButton("Select device…")
        self.dev_btn.setMinimumWidth(240)
        f = self.dev_btn.font(); f.setPointSizeF(f.pointSizeF() * 1.25); f.setBold(True)
        self.dev_btn.setFont(f)
        self.dev_btn.clicked.connect(self.choose_device)
        row.addWidget(self.dev_btn)
        self.dev_info = QLabel()
        self.dev_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.dev_info.setWordWrap(True)
        self.dev_info.setMinimumWidth(50)
        row.addWidget(self.dev_info, 1)
        outer.addLayout(row)

        # banner: select-then-insert
        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setFrameShape(QFrame.StyledPanel)
        self.banner.setMargin(6)
        outer.addWidget(self.banner)

        # options row
        opt = QHBoxLayout()
        self.opt_checkid = QCheckBox("Check chip ID")
        self.opt_checkid.setChecked(True)
        self.opt_twice = QCheckBox("Read twice and compare")
        self.opt_twice.setChecked(self.settings.value("opt/twice", True, type=bool))
        self.opt_twice.setToolTip("Catches bad socket contact: the two reads must match byte for byte.")
        self.opt_twice.toggled.connect(lambda v: self.settings.setValue("opt/twice", v))
        self.rb_zif = QRadioButton("ZIF socket")
        self.rb_icsp = QRadioButton("ICSP")
        self.rb_zif.setChecked(True)
        self.icsp_vcc = QCheckBox("ICSP supplies VCC")
        self.icsp_vcc.setChecked(True)
        for w in (self.opt_checkid, self.opt_twice):
            opt.addWidget(w)
        # 27C800…27C322 through an adapter: all banks, or one bank to redo it
        self.bank_lbl = QLabel("Banks:")
        self.bank_box = QComboBox()
        self.bank_box.setToolTip("Read, Verify, Blank check and Program work on every bank of the chip, "
                                 "or on one bank only (to redo it).")
        opt.addSpacing(20)
        opt.addWidget(self.bank_lbl)
        opt.addWidget(self.bank_box)
        opt.addSpacing(20)
        for w in (self.rb_zif, self.rb_icsp, self.icsp_vcc):
            opt.addWidget(w)
        opt.addStretch(1)
        outer.addLayout(opt)

        split = QSplitter(Qt.Vertical)
        top = QSplitter(Qt.Horizontal)
        self.tabs = QTabWidget()
        self.hex_code = HexView()
        self.hex_data = HexView()
        for hv in (self.hex_code, self.hex_data):
            hv.setMinimumSize(200, 80)
            hv.cursor_moved.connect(self._cursor)
            hv.edited.connect(self._edited)
        self.cfg_panel = QWidget()
        self.cfg_layout = QVBoxLayout(self.cfg_panel)
        self.tabs.addTab(self.hex_code, "Code memory")
        self.tabs.addTab(self.hex_data, "Data memory")
        from PySide6.QtWidgets import QScrollArea
        cfg_scroll = QScrollArea()
        cfg_scroll.setWidgetResizable(True)
        cfg_scroll.setWidget(self.cfg_panel)
        self.tabs.addTab(cfg_scroll, "Config")
        self.jed_view = QPlainTextEdit()
        self.jed_view.setReadOnly(True)
        from PySide6.QtGui import QFontDatabase
        self.jed_view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.tabs.addTab(self.jed_view, "Fuses (JEDEC)")
        self.tabs.currentChanged.connect(lambda _: self._cursor(self._hex().cursor if self._hex() else 0, 1))
        self.tabs.currentChanged.connect(lambda _: self._hex_actions())
        top.addWidget(self.tabs)

        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        # one line above the socket; the details are on the Config tab
        self.osc_label = QLabel()
        self.osc_label.setWordWrap(True)
        self.osc_label.setAlignment(Qt.AlignHCenter)
        self.osc_box = self.osc_label
        sl.addWidget(self.osc_label)
        self.osc_cfg_label = None
        self.socket = SocketView()
        self.socket.set_zif(ZIF_PINS.get(self.model, 40))
        sl.addWidget(self.socket, 1)
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_scroll.setWidget(side)
        side_scroll.setMinimumWidth(170)
        top.addWidget(side_scroll)
        top.setStretchFactor(0, 4)
        top.setStretchFactor(1, 1)
        split.addWidget(top)

        # operation panel
        op = QWidget()
        opl = QVBoxLayout(op)
        opl.setContentsMargins(0, 0, 0, 0)
        hl = QHBoxLayout()
        self.status_line = QLabel("Ready")
        f = self.status_line.font(); f.setBold(True); self.status_line.setFont(f)
        self.status_line.setWordWrap(True)
        self.status_line.setMinimumWidth(50)
        hl.addWidget(self.status_line, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setTextVisible(True)
        hl.addWidget(self.progress)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        hl.addWidget(self.cancel_btn)
        opl.addLayout(hl)
        self.logbox = QPlainTextEdit()
        self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(5000)
        self.logbox.setMinimumHeight(40)
        from PySide6.QtGui import QFontDatabase
        self.logbox.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        opl.addWidget(self.logbox, 1)
        split.addWidget(op)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        outer.addWidget(split, 1)
        self.setCentralWidget(central)

        # the cursor address sits in the tab row, right of the tabs, next to the grid
        self.sb_cursor = QLabel()
        self.sb_cursor.setContentsMargins(0, 0, 8, 0)
        self.sb_cursor.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.tabs.setCornerWidget(self.sb_cursor, Qt.TopRightCorner)
        self.sb_prog = QLabel()
        self.statusBar().addPermanentWidget(self.sb_prog)
        self.setAcceptDrops(True)

    def _build_actions(self):
        st = self.style()
        mb = self.menuBar()

        self._icon_actions = []

        def act(text, slot, shortcut=None, icon=None, tip=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if icon is not None:
                a.setIcon(make_icon(icon, self.palette()))
                self._icon_actions.append((a, icon))
            if tip:
                a.setToolTip(tip); a.setStatusTip(tip)
            a.triggered.connect(lambda _checked=False, s=slot: s())
            return a

        self.a_open = act("&Open…", self.open_file, "Ctrl+O", "open", "Load a .bin or .hex file into the buffer")
        self.a_save = act("&Save…", self.save_file, "Ctrl+S", "save", "Save the buffer as .bin or .hex")
        self.a_find = act("&Find…", self.find, "Ctrl+F")
        self.a_findnext = act("Find &Next", self.find_next, "F3")
        self.a_goto = act("&Goto address…", self.goto, "Ctrl+G")
        self.a_savepart = act("Save &into part of a file…", self.save_part)
        self.a_copy = act("&Copy", self.copy_hex, "Ctrl+C")
        self.a_paste = act("&Paste", self.paste_hex, "Ctrl+V")
        self.a_define = act("&Define block…", self.define_block, "Ctrl+B")
        self.a_blocksave = act("Block save &as text…", self.block_save_text)
        self.a_fill = act("Fill &block…", self.fill_block)
        self.a_clear = act("&Clear buffer (code, data and config)", self.clear_buffer)
        self.a_swapbuf = act("S&wap the bytes of each word", self.swap_buffer, None, None,
                             "For 16-bit chips: swap high and low bytes all through the buffer")
        self.a_quit = act("E&xit", self.close, "Ctrl+Q")
        m = mb.addMenu("&File")
        for a in (self.a_open, self.a_save, self.a_savepart, None, self.a_copy, self.a_paste, self.a_define, self.a_blocksave,
                  self.a_fill, self.a_swapbuf, self.a_clear, None, self.a_find, self.a_findnext, self.a_goto, None):
            m.addSeparator() if a is None else m.addAction(a)
        self.recent_menu = m.addMenu("Recent files")
        m.addSeparator()
        m.addAction(self.a_quit)
        self._fill_recent()

        self.a_select = act("Search and &select device…", self.choose_device, "Ctrl+D", "select")
        self.a_spi8 = act("Detect 25-series SPI flash (&8-pin)", lambda: self.spi_detect(8))
        self.a_spi16 = act("Detect 25-series SPI flash (1&6-pin)", lambda: self.spi_detect(16))
        m = mb.addMenu("&Select Device")
        m.addAction(self.a_select)
        m.addSeparator()
        m.addAction(self.a_spi8)
        m.addAction(self.a_spi16)
        self.a_projopen = act("&Open project…", self.open_project)
        self.a_projsave = act("&Save project…", self.save_project)
        m = mb.addMenu("&Project")
        m.addAction(self.a_projopen)
        m.addAction(self.a_projsave)

        self.a_read = act("&Read", self.do_read, "F5", "read", "Read the chip into the buffer")
        self.a_readid = act("Read &ID", self.do_read_id, None, "readid", "Read the chip's ID only")
        self.a_verify = act("&Verify", self.do_verify, None, "verify", "Compare the chip with the buffer")
        self.a_blank = act("&Blank check", self.do_blank, None, "blank", "Check the chip is erased")
        self.a_program = act("&Program", self.do_program, None, "program",
                             "Write the buffer to the chip (asks first)")
        self.a_erase = act("&Erase", self.do_erase, None, "erase", "Erase the chip (asks first)")
        self.a_test = act("&Test (logic)", self.do_logic_test, "F7", "test", "Test a 74/40-series logic chip")
        m = mb.addMenu("&Device")
        for a in (self.a_read, self.a_readid, self.a_verify, self.a_program, self.a_erase, self.a_blank, self.a_test):
            m.addAction(a)

        self.a_selftest = act("&Hardware self-test…", self.do_selftest)
        self.a_osclog = act("Open &calibration log", self.open_osc_log)
        self.a_checkprog = act("Check &programmer", lambda: self.check_programmer(report=True))
        self.a_usbsetup = act("&USB access setup…", lambda: self._usb_setup(usb_state()[1]))
        self.a_wide = act("&Wide rows when there's room", self._toggle_wide)
        self.a_wide.setCheckable(True)
        self.a_wide.setChecked(self.settings.value("hex/wide", False, type=bool))
        self.a_wide.setToolTip("Show 32 or 64 bytes per row when the window is wide enough")
        m = mb.addMenu("&View")
        m.addAction(self.a_wide)
        for hv in (self.hex_code, self.hex_data):
            hv.set_wide(self.a_wide.isChecked())
        m = mb.addMenu("&Tools")
        m.addAction(self.a_checkprog)
        mm = m.addMenu("Programmer &model")
        mm.setToolTipsVisible(True)
        grp = QActionGroup(self)
        self.a_models = {}
        for key in MODELS:
            a = QAction(model_name(key), self, checkable=True)
            a.setToolTip("Whose chip list to use while no programmer is plugged in "
                         "(a programmer that's plugged in is detected by itself)")
            a.setChecked(key == self.model)
            a.triggered.connect(lambda _c=False, k=key: self._model_chosen(k))
            grp.addAction(a)
            mm.addAction(a)
            self.a_models[key] = a
        m.addAction(act("&Algorithm file (T56, T76)…", self.choose_algorithm_file))
        m.addAction(self.a_usbsetup)
        m.addAction(self.a_selftest)
        m.addAction(self.a_osclog)
        m.addAction(act("Chip &list…", lambda: self.show_chip_list()))
        m = mb.addMenu("&Help")
        m.addAction(act("&Help", self.show_help, "F1"))
        m.addAction(act("&16-bit EPROM adapters (27C400 to 27C322)",
                        lambda: self.show_help("EPROM-ADAPTERS.md", "16-bit EPROM adapters")))
        m.addAction(act("&Extra chip tests",
                        lambda: self.show_help("EXTRA-LOGIC-TESTS.md", "Extra chip tests")))
        m.addSeparator()
        m.addAction(act("&Project page on GitHub", lambda: self._open_url(PROJECT_URL)))
        m.addAction(act("&Report a problem…", lambda: self._open_url(PROJECT_URL + "/issues")))
        m.addSeparator()
        m.addAction(act("&About", self.about))

        tb = self.addToolBar("Main")
        tb.setObjectName("maintoolbar")
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        for a in (self.a_open, self.a_save, None, self.a_select, self.a_readid, self.a_blank, self.a_verify,
                  self.a_read, None, self.a_program, self.a_erase, self.a_test):
            tb.addSeparator() if a is None else tb.addAction(a)
        self.hw_actions = [self.a_read, self.a_readid, self.a_verify, self.a_blank, self.a_test, self.a_selftest]

    # ============================================================ device
    def _toggle_wide(self, *_):
        on = self.a_wide.isChecked()
        self.settings.setValue("hex/wide", on)
        for hv in (self.hex_code, self.hex_data):
            hv.set_wide(on)

    def show_chip_list(self, typ: int | None = None):
        from .chiplist import ChipListDialog
        busy = self.runner.busy()
        ChipListDialog(self.db, self, select_cb=None if busy else self.set_device, typ=typ).exec()

    def choose_device(self):
        if self.runner.busy():
            return
        dlg = ChipPicker(self.db, self)
        if dlg.exec() and dlg.chosen:
            self.set_device(dlg.chosen)

    def set_device(self, d: Device | None, ask_remove: bool = True, announce: bool = True):
        if ask_remove and self.dev and d and d.name != self.dev.name and self.chip_maybe_in_socket:
            r = QMessageBox.question(
                self, "Remove the chip first",
                f"Take the {self.dev.base} out of the socket before switching to {d.base}.\n\n"
                "Has the socket been emptied?", QMessageBox.Yes | QMessageBox.Cancel)
            if r != QMessageBox.Yes:
                return
        self.chip_maybe_in_socket = False
        self.cfg_dirty = False
        self._img_len = None
        self.jed_text = None
        self.avr_cal = None
        self.dev = d
        cfg = self.db.config_for(d) if d else None
        self.buf = Buffer(d, cfg, osccal=bool(d and self.db.has_osccal(d)))
        if d:
            self.settings.setValue(self._skey("last_device"), d.name)
            rec = self.settings.value(self._skey("recent_devices"), []) or []
            if isinstance(rec, str):
                rec = [rec]
            rec = [d.name] + [n for n in rec if n != d.name]
            self.settings.setValue(self._skey("recent_devices"), rec[:10])
        self._refresh_all()
        self.status("Ready")
        self.progress.setValue(0)
        if announce and d:
            self.log(f"── Selected {d.name}")

    def _refresh_all(self):
        d = self.dev
        if not d:
            self._update_title()
            self.dev_btn.setText("Select device…")
            self.dev_info.setText("No device selected")
            self.banner.setText("Choose a device first, then insert the chip.")
            self.socket.set_chip(0)
            self._fill_banks()
            self.hex_code.set_data(bytearray())
            self.hex_data.set_data(bytearray())
            self.osc_box.hide()
            self._enable()
            return
        self.dev_btn.setText(d.base)
        idtxt = f" · ID 0x{d.chip_id:X}" if d.chip_id and not d.word_mode else ""
        ck = (f" · JEDEC checksum <b>{self._jed_checksum()}</b>" if d.type == 3 else
              "" if (d.is_logic or (d.is_sram and not self._native_ram(d))) else f" · checksum <b>0x{self.buf.checksum():08X}</b>")
        desc = d.description
        if d.is_logic:
            lead = f"{desc} · " if desc else f"{d.type_name} · "
            self.dev_info.setText(f"{lead}{d.package} · {d.voltage}{ck}")
        else:
            lead = f"{desc} · " if desc else ""
            self.dev_info.setText(f"{lead}<b>{d.maker}</b> · {d.package} · {d.type_name} · {d.size_text()}{idtxt}{ck}")
        self._banner_select()
        self._update_title()
        if d.banks:                                  # the adapter fills the socket like a 27C4096
            self.socket.set_chip(40, f"{d.base} adapter")
        else:
            self.socket.set_chip(d.pins if d.package.upper().startswith("DIP") else 0, d.base)
        self._fill_banks()
        marks = {}
        if self.buf.osccal:
            marks[len(self.buf.code) // 2 - 1] = "OSCCAL"
        self.hex_code.set_data(self.buf.code, d.word_mode or d.wide16, marks,
                               word_mask=0xFFFF if d.wide16 else 0x3FFF)
        self.hex_data.set_data(self.buf.data, False)
        pld = d.type == 3
        self.tabs.setTabVisible(1, bool(d.data_size) and not pld)
        self.tabs.setTabVisible(0, not d.is_logic and not pld and (not d.is_sram or self._native_ram(d)))
        self.tabs.setTabVisible(2, (bool(self.buf.config) or self.buf.osccal) and not pld)
        self.tabs.setTabVisible(3, pld)
        self._hex_actions()
        if pld:
            self.tabs.setCurrentIndex(3)
            self.jed_view.setPlainText(self.jed_text or
                                       "Read the GAL, or open a .jed file (File › Open), to see its fuse map here.")
        self._refresh_config()
        self._refresh_osc()
        self._enable()

    def _update_title(self):
        parts = []
        if getattr(self, "dev", None):
            parts.append(self.dev.base)
            src = getattr(self.buf, "loaded_from", "")
            if src and not src.startswith("chip"):
                parts.append(os.path.basename(src))
        # Qt adds the application display name ("TL866 Programmer") itself.
        self.setWindowTitle(" – ".join(parts) if parts else "Ready")

    def _banner_select(self, extra: str = ""):
        d = self.dev
        if not d:
            return
        pkg = (d.package or "").upper()
        if d.banks:
            self.banner.setText(
                f"Selected <b>{d.base}</b> ({d.package}), through a 48-pin 27C4096-style adapter. Fit the chip in "
                "the adapter now (lowest position, pin 1 toward the lever), put the adapter in the socket "
                "at the lever end and close the lever. You'll be asked to set the adapter's bank before each "
                "512 KB bank. UV EPROM: it can't be erased electrically. See Help › 16-bit EPROM adapters."
                + extra)
            return
        if self.rb_icsp.isChecked():
            where = "Connect the ICSP lead now; keep the ZIF socket empty"
        elif pkg and not pkg.startswith(("DIP", "PDIP")):
            # surface-mount parts (PLCC, TSOP, SOP, SOIC...) go in an adapter board first
            where = (f"It's a {d.package} part, so fit it in a {d.package} adapter, then put the adapter "
                     "in the socket at the lever end, pin 1 toward the lever")
        else:
            where = "Insert it now at the lever end of the socket, pin 1 toward the lever"
        warn = ""
        if d.dram:
            warn = ("<br><b>DRAM:</b> use <b>Test</b> for a quick check of its address and data lines at 5 V "
                    "logic levels. It isn't a full memory test: it checks a few cells, not all of them."
                    + (" This check is new and hasn't been confirmed on a real chip yet." if d.untested else ""))
        elif self._native_ram(d):
            warn = (f"<br><b>RAM chip:</b> <b>Test</b> runs the {model_name(self.model)}'s own full RAM test: data "
                    "bus, every address line and every cell."
                    + (" <b>The test overwrites everything stored in the chip:</b> <b>Read</b> and save it first "
                       "if you need it." if self._keeps_data(d) else
                       " <b>Read</b> and <b>Program</b> work too, but a static RAM loses its contents when it's "
                       "taken out.")
                    + " (RAM read and write haven't been tried on a real programmer yet.)")
        elif d.is_sram and ramtest.test_for(d.base):
            warn = ("<br><b>RAM chip:</b> use <b>Test</b>. It checks every address and data line at 5 V logic "
                    "levels. (Reading and writing RAM through minipro isn't safe on the TL866A.)"
                    + (" This test is new and hasn't been confirmed on a real chip yet." if d.untested else ""))
        elif d.is_sram:
            warn = ("<br><b>Battery-backed or unusual RAM:</b> there's no test for this part on the "
                    f"{model_name(self.model)}, so this app can't test it.")
        elif d.is_uv_eprom:
            warn = "<br>UV EPROM: it can't be erased electrically."
        self.banner.setText(f"Selected <b>{d.name}</b> ({d.package or '?'}). {where}, then close the lever.{warn}{extra}")

    def _enable(self):
        d = self.dev
        busy = self.runner.busy()
        has = d is not None and not busy
        ram = has and d.is_sram and self._native_ram(d)      # RAM read and write: newer programmers only
        mem = has and not d.is_logic and (not d.is_sram or ram)
        self.a_read.setEnabled(mem)
        self.a_readid.setEnabled(mem and d.chip_id != 0)
        self.a_verify.setEnabled(mem)
        self.a_blank.setEnabled(mem and not ram)
        self.a_test.setEnabled(has and (d.is_logic or (d.is_sram and (self._ram_test_name(d) is not None
                                                                     or self._native_ram(d)))))
        self.a_program.setEnabled(mem)
        self.a_erase.setEnabled(mem and not d.is_uv_eprom and d.type in (1, 2, 3))
        self.a_selftest.setEnabled(not busy)
        for a in (self.a_spi8, self.a_spi16, self.a_projopen):
            a.setEnabled(not busy)
        self.a_projsave.setEnabled(has)
        self.a_swapbuf.setEnabled(has and d.wide16)
        self.bank_box.setEnabled(not busy)
        self.a_select.setEnabled(not busy)
        self.dev_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.opt_checkid.setEnabled(has and bool(d and d.chip_id))

    # ============================================================ config/osccal
    def _refresh_config(self):
        while self.cfg_layout.count():
            w = self.cfg_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        d, vals = self.dev, self.buf.config
        self.osc_cfg_label = None
        if d and self.buf.osccal:
            self.osc_cfg_label = QLabel()
            self.osc_cfg_label.setWordWrap(True)
            self.osc_cfg_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.cfg_layout.addWidget(self.osc_cfg_label)
        if not d or not vals:
            return
        ed = ConfigEditor(d, self.db.config_for(d), vals)
        ed.changed.connect(self._config_edited)
        if getattr(self, "avr_cal", None):
            cal = QLabel("Factory RC oscillator calibration (read-only): <b>" +
                         " ".join(f"0x{b:02X}" for b in self.avr_cal[:4]) + "</b>")
            cal.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.cfg_layout.addWidget(cal)
        self.cfg_layout.addWidget(ed)

    def _config_edited(self):
        self.cfg_dirty = True
        self.log("   Config changed in the buffer: " + ", ".join(
            f"{k}=0x{v:0{4 if self.dev.word_mode else 2}X}" for k, v in self.buf.config.items()))

    def _refresh_osc(self):
        if not self.buf.osccal:
            self.osc_box.hide()
            return
        self.osc_box.show()
        w = self.buf.osccal_word()
        n = len(self.buf.code) // 2 - 1
        detail = getattr(self, "osc_cfg_label", None)
        if not self.buf.from_chip:
            self.osc_label.setText("OSCCAL: not read yet")
            self.osc_label.setToolTip("Factory oscillator calibration: details on the Config tab.")
            if detail:
                detail.setText(f"<b>PIC factory oscillator calibration</b><br>The last code word "
                               f"(0x{n:03X}) holds it. Read the chip to see it; it's highlighted in the "
                               "code grid.")
            return
        txt, lvl = decode_osccal(w)
        color = "#3a3" if lvl == "ok" else "#c33"
        short = (f"0x{w & 0xFF:02X}" if lvl == "ok" else
                 "erased!" if w in (0x3FFF, 0x0FFF) else "not valid!")
        self.osc_label.setText(f"OSCCAL <b style='color:{color}'>{short}</b> (Config tab)")
        self.osc_label.setToolTip(f"Address 0x{n:03X}: {txt}")
        if detail:                                   # (the band-gap bits are in the settings below)
            detail.setText(f"<b>PIC factory oscillator calibration</b><br>Address 0x{n:03X}: "
                           f"<b style='color:{color}'>{txt}</b>"
                           "<br><small>Saved to the calibration log (Tools menu).</small>")

    def _log_osccal(self):
        w = self.buf.osccal_word()
        if w is None:
            return
        os.makedirs(DATA_DIR, exist_ok=True)
        p = os.path.join(DATA_DIR, "osccal_log.csv")
        new = not os.path.exists(p)
        cw = self.buf.config.get("word1")
        with open(p, "a", newline="") as f:
            wr = csv.writer(f)
            if new:
                wr.writerow(["time", "device", "osccal_word", "calibration", "config_word", "bg_bits", "label"])
            wr.writerow([datetime.datetime.now().isoformat(timespec="seconds"), self.dev.base, f"0x{w:04X}",
                         f"0x{w & 0xFF:02X}" if decode_osccal(w)[1] == "ok" else "LOST",
                         f"0x{cw:04X}" if cw is not None else "",
                         f"{(cw >> 13) & 1}{(cw >> 12) & 1}" if cw is not None else "", ""])

    def open_osc_log(self):
        p = os.path.join(DATA_DIR, "osccal_log.csv")
        if not os.path.exists(p):
            QMessageBox.information(self, "Calibration log", "No PIC has been read yet.")
            return
        txt = open(p).read()
        dlg = QDialog(self)
        dlg.setWindowTitle("Calibration log")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"<tt>{p}</tt>"))
        e = QPlainTextEdit(txt)
        e.setReadOnly(True)
        lay.addWidget(e)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.resize(700, 400)
        dlg.exec()

    # ============================================================ minipro steps
    def _base_args(self, dev_name: str | None = None, osc: bool = False, check_id: bool | None = None):
        args = []
        if osc and self.osc_xml:
            args += ["--infoic", self.osc_xml]
        args += ["-p", (dev_name or self.dev.name) + ("_OSC" if osc and self.osc_xml else "")]
        if check_id is None:
            check_id = self.opt_checkid.isChecked()
        if self.dev.chip_id and not check_id:
            args.append("-y")
        if self.rb_icsp.isChecked():
            args.append("-i" if self.icsp_vcc.isChecked() else "-I")
        return args

    def _skey(self, key: str) -> str:
        return settings_key(self.model, key)

    def _osc_xml(self):
        if self.model != "tl866a":            # the "_OSC" PIC entries exist for the TL866A/CS list only
            return None
        osc_cfgs = {c.name for c in self.db.configs.values() if c.osccal_save}
        return osccal_infoic(self.db.infoic, osc_cfgs)

    def _hardware_not_ready(self) -> bool:
        """Checked just before anything that uses the programmer, since it can be swapped at any time.
        True (and says why) if nothing should be sent: two programmers plugged in, a different model
        from the chip list in use, or a T56/T76 without minipro's algorithm file. If /sys can't be
        read, the runner stops minipro as soon as it reports a model other than the expected one."""
        progs = usb_programmers()
        msg = ""
        if progs and len(progs) > 1:
            names = " and ".join("a " + USB_NAMES.get(p, p) for p in progs)
            msg = (f"Two programmers are plugged in ({names}). Unplug one, so nothing goes to the wrong one. "
                   "Nothing was sent to the chip.")
        elif progs and self.model not in FAMILY.get(progs[0], {self.model}):
            before = self.model
            self.check_programmer()                     # learns the model and loads its chip list
            if self.model != before:
                msg = (f"The programmer is now a {model_name(self.model)}, so its chip list is loaded. "
                       "Nothing was sent to the chip: check the selected device, then try again.")
            else:
                msg = (f"The programmer plugged in is a {USB_NAMES.get(progs[0], progs[0])}, but the "
                       f"{model_name(self.model)} chip list is in use, so nothing was sent to the chip. "
                       "Use Tools › Check programmer, or choose the model under Tools › Programmer model.")
        if msg:
            self.status(msg, "bad")
            self.log("   " + msg)
            return True
        if self.model in NEEDS_ALGORITHMS and not self._algorithm_file():
            self._ask_algorithm_file()
            return True
        return False

    def _algorithm_file(self) -> str:
        return algorithms.find(self.model, self.settings.value("algorithm_file", "") or "", self.db.share_dir)

    def _ask_algorithm_file(self):
        name = model_name(self.model)
        box = QMessageBox(self)
        box.setWindowTitle("Algorithm file needed")
        box.setIcon(QMessageBox.Information)
        box.setTextFormat(Qt.RichText)
        box.setText(f"The {name} loads its programming logic from the computer for every chip, from "
                    "minipro's <i>algorithm.xml</i> file. That file can't be shipped with this app.")
        box.setInformativeText(
            f'<a href="{algorithms.MINIPRO_HOWTO_URL}">minipro\'s instructions</a> explain how to make it '
            f"(<code>make algorithm</code> in minipro's source folder). Then choose the "
            f"<i>algorithm.xml</i> it made. Nothing was sent to the chip.")
        choose = box.addButton("Choose the file…", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        for lab in box.findChildren(QLabel):
            lab.setOpenExternalLinks(True)
        box.setSizeGripEnabled(True)
        box.exec()
        if box.clickedButton() is choose:
            self.choose_algorithm_file()
        else:
            self.status(f"The {name} needs minipro's algorithm file: see Tools › Algorithm file", "bad")

    def choose_algorithm_file(self):
        start = self.settings.value("algorithm_file", "") or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Choose minipro's algorithm file", start,
                                              "minipro algorithm file (algorithm.xml *.xml);;All files (*)")
        if not path:
            return
        found = [m for m in sorted(NEEDS_ALGORITHMS) if algorithms.has_section(path, m)]
        if not found:
            QMessageBox.information(self, "Algorithm file",
                                    f"{os.path.basename(path)} isn't minipro's algorithm file: it has no "
                                    "T56 or T76 section.")
            return
        self.settings.setValue("algorithm_file", path)
        names = " and ".join(model_name(m) for m in found)
        self.status(f"Algorithm file chosen ({names}): {path}", "ok")
        self.log(f"── Algorithm file: {path} ({names})")

    def switch_model(self, model: str):
        """Use another programmer model's chip list (when one is detected, or chosen by hand)."""
        if model == self.model or model not in MODELS:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            db = Database(self.db.share_dir, model)
        finally:
            QApplication.restoreOverrideCursor()
        old = self.dev
        self.db, self.model = db, model
        self.settings.setValue("model", model)
        self.osc_xml = self._osc_xml()
        for k, a in getattr(self, "a_models", {}).items():
            a.setChecked(k == model)
        self.socket.set_zif(ZIF_PINS.get(model, 40))
        self.a_selftest.setToolTip("" if model not in NO_SELFTEST else
                                   f"minipro has no hardware self-test for the {model_name(model)}")
        n = sum(1 for d in db.devices if d.type != 5)
        self.log(f"── Programmer model: {model_name(model)} (its chip list: {n} devices)")
        if not old:
            return
        new = db.get(old.name)
        same = (new is not None and (new.type, new.code_size, new.data_size, new.config) ==
                (old.type, old.code_size, old.data_size, old.config) and db.has_osccal(new) == self.buf.osccal)
        if same:                                       # keep what's in the buffer
            self.dev = self.buf.dev = new
            self.settings.setValue(self._skey("last_device"), new.name)
            self._refresh_all()
        elif new is not None:
            self.set_device(new, ask_remove=False, announce=False)
            self.log(f"   {old.name} is different in the {model_name(model)} list: the buffer was cleared")
        else:
            self.set_device(None, ask_remove=False, announce=False)
            msg = f"The {old.name} isn't in the {model_name(model)}'s chip list: select the device again."
            self.log("   " + msg)
            self.status(msg, "bad")

    def _maybe_notice(self, model: str):
        if model not in TESTED_MODELS and not self.settings.value(f"notice_shown/{model}", False, type=bool):
            self.settings.setValue(f"notice_shown/{model}", True)
            QTimer.singleShot(0, lambda: self._untested_notice(model))

    def _untested_notice(self, model: str):
        """Shown once per model, the first time a programmer of that model is detected."""
        name = model_name(model)
        box = QMessageBox(self)
        box.setWindowTitle(f"First time with a {name}")
        box.setIcon(QMessageBox.Information)
        box.setTextFormat(Qt.RichText)
        box.setText(f"This app hasn't been tried on a {name} yet. It has been checked on the TL866A, "
                    f"and it uses minipro and the {name}'s own chip list, but nobody has reported on "
                    f"reading, writing or testing with a {name}.")
        box.setInformativeText(
            "Check the result of your first jobs (verify after writing), and please report how it went, "
            f'good or bad, on the <a href="{PROJECT_URL}/issues">Issues page</a>. '
            "This notice won't be shown again.")
        box.addButton(QMessageBox.Ok)
        for lab in box.findChildren(QLabel):
            lab.setOpenExternalLinks(True)
        box.exec()

    def _model_chosen(self, model: str):
        """Tools › Programmer model: used when no programmer is plugged in (a detected one wins)."""
        if self.runner.busy():
            self.a_models[self.model].setChecked(True)
            return
        self.switch_model(model)
        if not self.programmer:
            self.sb_prog.setText(f"No programmer found · {model_name(self.model)} chip list · minipro "
                                 f"{getattr(self, 'minipro_version', '?')}")

    def _start(self, title: str, steps: list[Step], on_done, write: bool = False):
        if self._hardware_not_ready():
            self._job = self._prog_scale = None        # a bank job stops here
            return
        self._prepare_runner()
        self.writing = write
        self._last_was_write = write
        self.status(title, "busy")
        if self.socket.bad_pins:
            self.socket.bad_pins = set()
            self.socket.update()
        self.progress.setValue(0)
        self.on_done = on_done
        self.chip_maybe_in_socket = True
        self.log(f"── {title}")
        self.runner.run(steps, cwd=self.tmp)
        self._enable()

    def _prepare_runner(self):
        self.runner.expected_model = self.model
        self.runner.algorithms = self._algorithm_file() if self.model in NEEDS_ALGORITHMS else ""

    def _step_started(self, i, step):
        import time
        self._t0 = time.monotonic()
        self.n_steps = len(self.runner.steps)
        self.status(f"[{i + 1}/{len(self.runner.steps)}] {step.label}…", "busy")
        self.log(f"   [{i + 1}/{self.n_steps}] {step.label}")
        self._step_progress(0)

    def _step_progress(self, pct):
        n = max(1, len(self.runner.steps))
        v = (self.runner.i * 100 + pct) / n
        if self._prog_scale:                          # one bank of a 27C400…27C322 job
            k, total = self._prog_scale
            v = (k * 100 + v) / total
        self.progress.setValue(int(v))

    def _step_finished(self, i, step):
        import time
        dt = time.monotonic() - getattr(self, "_t0", time.monotonic())
        self.log(f"   [{i + 1}/{len(self.runner.steps)}] {step.label}: "
                 f"{'OK' if step.exit_code == 0 else 'FAILED'} in {dt:.1f} s")

    def _hardware_problem(self, steps, was_writing) -> bool:
        """USB trouble or overcurrent: say what to do instead of 'see the log'."""
        out = "".join(st.output for st in steps)
        msg = None
        if re.search(r"No programmer found|LIBUSB_ERROR_ACCESS", out) and usb_state()[0] == "no_access":
            self.status("The programmer is plugged in but this app isn't allowed to open it: "
                        "see Tools › USB access setup.", "bad")
            self._usb_setup(usb_state()[1])
            return True
        if re.search(r"No programmer found|LIBUSB_ERROR_BUSY|Error opening device", out, re.I) and vendor_app_running():
            msg = "Another programming program is using the programmer. Close it and try again."
        elif re.search(r"LIBUSB_ERROR|IO error|No programmer found|Error opening device|usb.*(timeout|error)", out, re.I):
            msg = ("The programmer stopped responding. Unplug it, wait 5 seconds, plug it back in, "
                   "then try again. (Also make sure no other programming software is running.)")
        elif re.search(r"Overcurrent", out, re.I):
            msg = ("Overcurrent: the programmer cut the power. Check the chip is the right way round, at the "
                   "lever end, and that the right device is selected. Dirt in the socket can do this too.")
        if not msg:
            return False
        if was_writing:
            self.status(msg + " The chip may be only partly written.", "bad")
            self._history("write (hardware error)", False, steps)
        else:
            self.status(msg, "bad")
        self.log("   " + msg)
        QTimer.singleShot(300, self.check_programmer)
        return True

    def _cancel(self):
        if getattr(self, "writing", False):
            self.runner.cancel(kill=False)
            self.status("Stopping after this phase (a write is never cut off half-way)…", "busy")
            self.cancel_btn.setEnabled(False)
        else:
            self.runner.cancel(kill=True)

    def _all_done(self, ok, steps):
        if ok and self._prog_scale:
            k, total = self._prog_scale
            self.progress.setValue(int((k + 1) * 100 / total))
        else:
            self.progress.setValue(100 if ok else self.progress.value())
        cb, self.on_done = self.on_done, None
        was_writing, self.writing = getattr(self, "writing", False), False
        self._enable()
        job = self._job
        if self.runner.refused:                       # minipro found another model than the chip list's
            self._job = self._prog_scale = None
            found = self.runner.refused
            new = model_from_found(found)
            if new:
                self.switch_model(new)
                self._maybe_notice(new)
                msg = (f"minipro found a {found}, so nothing was sent to the chip. Its chip list is loaded now: "
                       "check the selected device, then try again.")
            else:
                msg = (f"minipro found a {found}, which this app doesn't support, so nothing was sent to the chip.")
            self.status(msg, "bad")
            self.log("   " + msg)
            QTimer.singleShot(300, self.check_programmer)
            return
        if not ok and not self.runner.cancelled and self._hardware_problem(steps, was_writing):
            if job is not None:                       # a bank job stops here
                self._job = self._prog_scale = None
                self.status(f"Bank {job['bank']}: " + self.status_line.text(), "bad")
            return
        if self.runner.cancelled:
            if job is not None:
                self._job = self._prog_scale = None
                if was_writing:
                    self.status(f"Stopped during bank {job['bank']}: that bank may be only partly written", "bad")
                else:
                    self.status(f"Canceled during bank {job['bank']}", "bad")
                return
            if was_writing:
                done = sum(1 for s in steps if s.exit_code is not None)
                self.status(f"Stopped after {done} of {len(steps)} phases: the chip may be only partly written", "bad")
            else:
                self.status("Canceled", "bad")
            return
        if cb:
            cb(ok, steps)

    def _id_problem(self, steps) -> bool:
        """If a step failed on the chip ID, explain it and offer to continue."""
        failed = next((st for st in steps if st.exit_code not in (0, None)), steps[-1] if steps else None)
        if failed is not None and "-y" in failed.args:
            info = parse_id(failed.output)
            if info and info["kind"] == "mismatch":
                self.log(f"   (chip ID 0x{info['got']:X} differs from 0x{info['expected']:X}; ignored because "
                         "'Check chip ID' is off)")
            return False
        out = "".join(s.output for s in steps)
        info = parse_id(out)
        if not info or info["kind"] != "mismatch":
            return False
        exp, got, nb = info["expected"], info["got"], info["nbytes"]
        diff = exp ^ got
        onebit = diff and (diff & (diff - 1)) == 0
        why = ("Only one bit differs, which almost always means a bad contact: clean the chip's pins and the socket, "
               "reseat it and try again." if onebit else
               "This can be a bad contact, the wrong device selected, or a clone or remarked chip.")
        bad_bits = self._stuck_bits(exp, got, nb)
        if bad_bits:
            names = ", ".join(f"D{b}" for b in bad_bits)
            pins = self._data_pins(bad_bits)
            why = (f"The same bit is wrong in every byte, so data line {names} isn't making contact"
                   f"{pins}. Clean that pin and its socket hole, reseat and try again.")
        if got in (0, (1 << (8 * nb)) - 1):
            why = "Nothing answered: is the chip in the socket, the right way round, at the lever end?"
        self.status("Chip ID doesn't match", "bad")
        mb = QMessageBox(self)
        mb.setIcon(QMessageBox.Warning)
        mb.setWindowTitle("Chip ID doesn't match")
        mb.setText(f"Expected <b>0x{exp:0{2 * nb}X}</b> ({decode_id(exp, nb)})<br>"
                   f"Read <b>0x{got:0{2 * nb}X}</b> ({decode_id(got, nb)})<br><br>{why}")
        retry = mb.addButton("Try again", QMessageBox.AcceptRole)
        anyway = None if getattr(self, "_last_was_write", False) else mb.addButton("Continue anyway", QMessageBox.DestructiveRole)
        mb.addButton(QMessageBox.Cancel)
        mb.exec()
        if mb.clickedButton() is retry:
            self._last_action()
        elif anyway is not None and mb.clickedButton() is anyway:
            self._last_action(check_id=False)
        return True

    @staticmethod
    def _stuck_bits(exp: int, got: int, nb: int) -> list[int]:
        """Bits that are wrong in every byte of the ID (one bad data line)."""
        if nb < 2:
            return []
        masks = {((exp ^ got) >> (8 * i)) & 0xFF for i in range(nb)}
        if len(masks) == 1:
            m = masks.pop()
            return [b for b in range(8) if m >> b & 1] if m else []
        return []

    # chip pin carrying each data bit while the chip is in the socket
    DATA_PINS = {
        "eprom28": [11, 12, 13, 15, 16, 17, 18, 19],     # 27C64…27C512, 28C64/256 (DIP28)
        "eprom32": [13, 14, 15, 17, 18, 19, 20, 21],     # 27C010…27C080, 29/39SF (DIP32)
        "eprom24": [9, 10, 11, 13, 14, 15, 16, 17],      # 2716/2732, 6116 (DIP24)
        "avr28": [14, 15, 16, 17, 18, 19, 23, 24],       # ATmega48/88/168/328 parallel mode: PB0-5, PC0-1
    }

    def _data_pins(self, bits: list[int]) -> str:
        d = self.dev
        if not d or not d.package.upper().startswith("DIP"):
            return ""
        b = d.base.upper()
        key = None
        if re.match(r"ATMEGA(48|88|168|328)", b) and d.pins == 28:
            key = "avr28"
        elif d.type == 1 and d.pins in (24, 28, 32) and not d.config.lower().startswith(("pic", "avr")):
            key = f"eprom{d.pins}"
        if not key:
            return ""
        half = d.pins // 2
        out = []
        for bit in bits:
            cp = self.DATA_PINS[key][bit]
            zif = cp if cp <= half else 40 - (d.pins - cp)
            out.append(f"chip pin {cp} = socket pin {zif}")
        self.socket.bad_pins = {int(x.split()[-1]) for x in out}
        self.socket.update()
        return " (" + "; ".join(out) + ")"

    # ---------------------------------------------------------------- read
    def do_read(self, check_id: bool | None = None):
        if not self.dev:
            return
        if self.dev.banks:
            return self._banked_read()
        self._last_was_write = False
        self._last_action = self.do_read
        osc = self.buf.osccal
        for f in glob.glob(os.path.join(self.tmp, "read*")):
            os.remove(f)
        ext = ".jed" if self.dev.type == 3 else ".bin"
        steps = [Step("Read all areas", self._base_args(osc=osc, check_id=check_id) + ["-r", "read1" + ext])]
        if self.opt_twice.isChecked():
            steps.append(Step("Second read for comparison", self._base_args(osc=osc, check_id=check_id) + ["-r", "read2" + ext]))
        if self.dev.config.lower().startswith("avr") and self.model not in NO_CALIBRATION:
            steps.append(Step("Read factory RC calibration", self._base_args(check_id=check_id) +
                              ["-c", "calibration", "-r", "readcal.bin"], allow_fail=True))
        self._start(f"Reading {self.dev.base}…", steps, self._read_done)

    def _read_pld_done(self, twice):
        p1, p2 = os.path.join(self.tmp, "read1.jed"), os.path.join(self.tmp, "read2.jed")
        if not os.path.exists(p1):
            self.status("Read finished but no JEDEC file came back", "bad")
            return
        t1 = open(p1, errors="replace").read()
        if twice and os.path.exists(p2):
            t2 = open(p2, errors="replace").read()
            strip = lambda t: [l for l in t.splitlines() if not l.startswith(("Device", "NOTE", "*N"))]
            if strip(t1) != strip(t2):
                self.status("The two reads of the GAL disagree: clean the pins and socket, reseat, read again.", "bad")
                return
            self.log("   Both reads match.")
        self.jed_text = t1
        self.buf.loaded_from = f"chip ({self.dev.base})"
        self.buf.from_chip = True
        self._refresh_all()
        self.status(f"Read OK · JEDEC checksum {self._jed_checksum()}", "ok")

    def _jed_checksum(self) -> str:
        t = self.jed_text or ""
        m = re.search(r"\*C([0-9A-Fa-f]{4})", t) or re.search(r"(?m)^C([0-9A-Fa-f]{4})", t)
        return f"0x{m.group(1).upper()}" if m else "—"

    def _write_jed(self) -> str | None:
        if not self.jed_text:
            QMessageBox.information(self, "No fuse map", "Read a GAL or open a .jed file first.")
            return None
        p = os.path.join(self.tmp, "buf.jed")
        open(p, "w").write(self.jed_text)
        return p

    def _read_set(self, stem: str):
        files = glob.glob(os.path.join(self.tmp, stem + "*"))
        code = os.path.join(self.tmp, stem + ".bin")
        data = next((f for f in files if "eeprom" in f.lower() or "data" in os.path.basename(f).lower()), None)
        conf = next((f for f in files if "fuse" in f.lower() or f.endswith(".conf")), None)
        r = {"code": open(code, "rb").read() if os.path.exists(code) else None,
             "data": open(data, "rb").read() if data else None,
             "config": parse_config(open(conf).read()) if conf else {}}
        return r

    def _read_done(self, ok, steps):
        if not ok:
            if not self._id_problem(steps):
                self.status("Read failed: see the log", "bad")
            return
        twice = any(st.label.startswith("Second read") for st in steps)
        if self.dev.type == 3:
            self._read_pld_done(twice)
            return
        calp = os.path.join(self.tmp, "readcal.bin")
        self.avr_cal = open(calp, "rb").read() if os.path.exists(calp) else None
        a = self._read_set("read1")
        if a["code"] is None:
            self.status("Read finished but no data came back", "bad")
            return
        if twice:
            b = self._read_set("read2")
            diffs = []
            for area in ("code", "data"):
                x, y = a[area], b[area]
                if x is not None and y is not None:
                    bad = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]
                    if bad:
                        diffs.append(f"{area}: {len(bad)} byte(s) differ, first at 0x{bad[0]:X} "
                                     f"(0x{x[bad[0]]:02X} vs 0x{y[bad[0]]:02X})")
            if a["config"] != b["config"]:
                diffs.append("config values differ")
            if diffs:
                self.log("   The two reads DISAGREE:\n   " + "\n   ".join(diffs))
                self.status("Reads disagree: bad contact? Clean the pins and socket, reseat, read again.", "bad")
                QMessageBox.warning(self, "Reads disagree",
                                    "The two reads of the chip don't match:\n\n" + "\n".join(diffs) +
                                    "\n\nThis is almost always dirt on the pins or in the socket. Clean both, "
                                    "reseat the chip and read again. The buffer has NOT been changed.")
                return
            self.log("   Both reads match.")
        self.buf.code[:] = a["code"][: len(self.buf.code)].ljust(len(self.buf.code), b"\xff")
        if a["data"] is not None and self.buf.data:
            self.buf.data[:] = a["data"][: len(self.buf.data)].ljust(len(self.buf.data), b"\xff")
        if a["config"]:
            self.buf.config.update(a["config"])
        self.buf.from_chip = True
        self.buf.loaded_from = f"chip ({self.dev.base})"
        self._refresh_all()
        msg = f"Read OK · checksum 0x{self.buf.checksum():08X}"
        code = self.buf.code[: self.dev.code_size]
        if self.dev.word_mode:
            blank = all(code[i] == 0xFF and code[i + 1] in (0x3F, 0x0F) for i in range(0, len(code), 2))
        else:
            blank = all(v == 0xFF for v in code)
        if blank:
            msg += " · code area is blank"
            if not self.opt_checkid.isChecked() or not self.dev.chip_id:
                msg += " (or the chip isn't making contact: no ID check was done)"
        self.status(msg, "ok")
        self.log("   " + msg)
        if self.buf.osccal:
            txt, lvl = decode_osccal(self.buf.osccal_word())
            self.log(f"   OSCCAL: {txt}")
            self._log_osccal()
            if lvl != "ok":
                QMessageBox.warning(self, "Calibration word", f"OSCCAL at the last code address: {txt}")

    # ---------------------------------------------------------------- read id
    def do_read_id(self):
        if not self.dev:
            return
        self._last_action = lambda check_id=None: self.do_read_id()
        self._start(f"Reading ID of {self.dev.base}…", [Step("Read ID", self._base_args(check_id=True) + ["-D"])],
                    self._read_id_done)

    def _read_id_done(self, ok, steps):
        out = steps[0].output
        info = parse_id(out)
        if info and info["kind"] == "ok":
            nb = info["nbytes"]
            rev = f", revision 0x{info['rev']}" if info.get("rev") else ""
            self.status(f"ID 0x{info['got']:0{2 * nb}X}{rev}: matches {self.dev.base}", "ok")
            self.log(f"   {decode_id(info['got'], nb)}")
        elif not self._id_problem(steps):
            self.status("Could not read the ID: see the log", "bad")

    # ---------------------------------------------------------------- verify
    def do_verify(self, check_id: bool | None = None):
        if not self.dev:
            return
        if self.dev.banks:
            return self._banked_verify()
        self._last_action = self.do_verify
        if self.dev.type == 3:
            jp = self._write_jed()
            if jp:
                self._start(f"Verifying {self.dev.base} against the fuse map…",
                            [Step("Verify fuses", self._base_args(check_id=check_id) + ["-m", jp])], self._verify_done)
            return
        steps = [Step("Verify code", self._base_args(check_id=check_id) + ["-c", "code", "-m",
                      self.buf.write_area_file(self.tmp, "code", std_size=self.dev.code_size)])]
        if self.dev.data_size:
            steps.append(Step("Verify data", self._base_args(check_id=check_id) + ["-c", "data", "-m",
                              self.buf.write_area_file(self.tmp, "data")]))
        self._start(f"Verifying {self.dev.base} against the buffer…", steps, self._verify_done)

    @staticmethod
    def _fail_where(addr: int, hv) -> str:
        """minipro's failing address is a byte offset, also for 16-bit chips and PICs, whose hex view
        counts words: give the word address the view shows, with the byte offset."""
        return f"word 0x{addr // 2:X} (byte 0x{addr:X})" if hv.word_mode else f"0x{addr:X}"

    def _verify_done(self, ok, steps):
        if ok:
            self.status("Verify OK: the chip matches the buffer", "ok")
            return
        if self._id_problem(steps):
            return
        out = "".join(s.output for s in steps)
        m = re.search(r"Verification failed at address 0x([0-9A-Fa-f]+): File=0x([0-9A-Fa-f]+), Device=0x([0-9A-Fa-f]+)", out)
        if m:
            addr = int(m.group(1), 16)
            failed = next((s for s in steps if s.exit_code not in (0, None)), steps[-1])
            hv = self.hex_data if failed.label == "Verify data" else self.hex_code
            self.status(f"Verify FAILED at {self._fail_where(addr, hv)}: buffer 0x{m.group(2)}, "
                        f"chip 0x{m.group(3)}", "bad")
            self.tabs.setCurrentWidget(hv)
            hv.goto(addr // 2 if hv.word_mode else addr)
        else:
            self.status("Verify failed: see the log", "bad")

    # ---------------------------------------------------------------- blank
    def do_blank(self, check_id: bool | None = None):
        if not self.dev:
            return
        if self.dev.banks:
            return self._banked_blank()
        self._last_action = self.do_blank
        # 87C51/87C52: the other area is the encryption table, which can't be read back
        area = ["-c", "code"] if self.dev.has_encryption_table else []
        self._start(f"Blank-checking {self.dev.base}…",
                    [Step("Blank check", self._base_args(check_id=check_id) + area + ["-b"])],
                    self._blank_done)

    def _blank_done(self, ok, steps):
        out = steps[-1].output
        lines = [l.strip() for l in re.split(r"[\r\n]", out) if l.strip()]
        items, seen_section = [], False
        for l in lines:
            m = re.match(r"(.+?) section is (not )?blank", l, re.I)
            if m:
                seen_section = True
                items.append(f"{m.group(1).strip()}: {'NOT blank' if m.group(2) else 'blank'}")
                continue
            m = re.search(r"failed at address 0x([0-9A-Fa-f]+): File=0x([0-9A-Fa-f]+), Device=0x([0-9A-Fa-f]+)", l)
            if m:
                area = "Code memory" if not seen_section else "Next area"
                seen_section = True
                items.append(f"{area}: NOT blank (0x{int(m.group(1), 16):04X} reads 0x{m.group(3).upper()})")
                continue
            if re.search(r"fuse.*default", l, re.I):
                items.append("Fuses: changed from factory values (normal for a used AVR)")
            elif re.search(r"lock.*default", l, re.I):
                items.append("Lock bits: changed from factory values")
        if ok and self.dev.has_encryption_table:
            msg = "The chip's code memory is blank · the encryption table can't be read, so it wasn't checked"
            self.status(msg, "ok")
            self.log("   " + msg)
            return
        if ok:
            self.status("The chip is blank" + (" · " + " · ".join(items) if items else ""), "ok")
            return
        if self._id_problem(steps):
            return
        if not items and lines:
            items.append(lines[-1])
        self.status("NOT blank · " + " · ".join(items), "bad")
        self.log("   Blank check: " + "; ".join(items))

    # ================================================================ writing
    def _is_flash_mcu(self) -> bool:
        return self.dev.type == 2 and not self.dev.is_uv_eprom

    def _write_losses(self, areas: set[str]) -> list[str]:
        d = self.dev
        out = []
        if d.is_uv_eprom:
            out.append("An EPROM can only change 1s to 0s. If it isn't blank where the new data goes, the write "
                       "fails verification and only UV erasing will clear it.")
        elif "code" in areas and self._is_flash_mcu():
            what = "program memory"
            if d.data_size:
                what += " and EEPROM"
            if d.is_pic:
                what += ", config word and user IDs"
            elif self.db.config_for(d) and self.db.config_for(d).locks:
                what += " and lock bits"
            out.append(f"The whole chip is erased first: its {what} are wiped.")
        elif "code" in areas:
            out.append("The chip's current contents are replaced (flash parts are erased first).")
        if "data" in areas and "code" not in areas:
            out.append("The EEPROM (data memory) contents are replaced. Program memory is left alone.")
        if "config" in areas and not d.is_pic:
            out.append("The fuses / config bytes are replaced with the values in the Config tab.")
        return out

    def do_program(self):
        d = self.dev
        if not d or self.runner.busy():
            return
        if d.banks:
            return self._banked_program()
        cfg = self.db.config_for(d)
        has_cfg = bool(self.buf.config) and bool(cfg and (cfg.fuses or cfg.locks or cfg.num_uids))
        cfg_default = self.cfg_dirty or d.is_pic or (self.buf.loaded_from.lower().endswith(".hex") and has_cfg)
        self._osc_backup, self._cfg_backup = None, {}
        if d.type == 3 and not self._write_jed():
            return
        areas = [("code", f"Fuse map ({d.size_text()}) from {self.buf.loaded_from or 'the buffer'}" if d.type == 3 else
                  f"Code memory ({d.size_text().split(' + ')[0]})", True, True)]
        if d.data_size:
            areas.append(("data", f"Data memory / EEPROM ({d.data_size} bytes)", True, True))
        if has_cfg:
            label = "Config word and user IDs (the erase wipes them, so normally write them back)" if d.is_pic else \
                "Config / fuses" + (" (changed in the Config tab)" if self.cfg_dirty else " (unchanged; leave off unless you mean to)")
            areas.append(("config", label, cfg_default, True))
        notes = [f"Buffer: {self.buf.loaded_from or 'typed in / blank'} · checksum 0x{self.buf.checksum():08X}",
                 "Each area is verified straight after it's written."]
        if d.chip_id and not self.opt_checkid.isChecked():
            notes.insert(0, "<b>Check chip ID is off:</b> the chip's ID won't stop this write. Make sure the right "
                            "chip is in the socket (chips on adapter boards often report a different ID).")
        if self.buf.osccal:
            notes.append("OSCCAL and the BG bits are read and saved first, kept in the config word, "
                         "and checked again afterwards. If they changed, you'll be offered a restore.")
        warns = lockout_warnings(d, self.buf.config) if has_cfg else []
        saved = self.settings.value(self._skey(f"progopts/{d.name}"), {}) or {}
        saved = saved if isinstance(saved, dict) else {}
        b = lambda k, dflt: str(saved.get(k, dflt)).lower() in ("true", "1")
        optlist = [] if d.is_sram else [("blank", "Blank check before programming", b("blank", d.is_uv_eprom))]
        if not d.is_uv_eprom and not d.is_sram:
            optlist.append(("erase", "Erase before programming", b("erase", True)))
        optlist.append(("verify", "Verify after programming", b("verify", True)))
        if self._has_protect():
            optlist.append(("unprotect", "Turn off write protection first", b("unprotect", True)))
            optlist.append(("protect", "Turn on write protection afterwards", b("protect", False)))
        if d.type == 3:
            optlist.append(("protect", "Set the security fuse (stops the GAL being read back)", b("protect", False)))
        start = {}
        for k in ("vpp", "vdd", "vcc", "pulse"):
            if saved.get("chosen_" + k):
                start[k] = str(saved["chosen_" + k])
        opts_w = ProgramOptions(optlist, self._eprom_defaults() if (d.is_uv_eprom or d.type == 3) else None,
                                start=start)
        dlg = ConfirmWrite("Program", d.name, areas, self._write_losses({k for k, *_ in areas}), warns, notes,
                           "Program", self, options=opts_w)
        if not dlg.exec():
            return
        self._prog_opts = opts_w.get()
        self.settings.setValue(self._skey(f"progopts/{d.name}"), {k: v for k, v in self._prog_opts.items()
                                                      if isinstance(v, bool) or k.startswith("chosen_")})
        sel = dlg.selected()
        self._prog_sel = sel
        self._last_action = lambda check_id=None: self.do_program()
        if self.buf.osccal:
            self._pre_read("Program", lambda: self._program_steps(sel))
        else:
            self._program_steps(sel)

    def _pre_read(self, what: str, then):
        """PIC with OSCCAL: read code+config (one word longer) before changing anything."""
        for f in glob.glob(os.path.join(self.tmp, "pre*")):
            os.remove(f)
        self._after_pre = then
        self._start(f"{what}: saving OSCCAL and BG bits first…",
                    [Step("Read OSCCAL and config", self._base_args(osc=True) + ["-r", "pre.bin"])],
                    self._pre_done)

    def _pre_done(self, ok, steps):
        if not ok:
            if not self._id_problem(steps):
                self.status("Couldn't read the chip first, so nothing was written", "bad")
            return
        r = self._read_set("pre")
        code, conf = r["code"] or b"", r["config"]
        if len(code) < 2:
            self.status("The OSCCAL read came back short, so nothing was written", "bad")
            return
        w = code[-2] | (code[-1] << 8)
        self._osc_backup = w
        self._cfg_backup = dict(conf)
        txt, lvl = decode_osccal(w)
        cw = conf.get("word1")
        bg = f"{(cw >> 13) & 1}{(cw >> 12) & 1}" if cw is not None else "?"
        self.log(f"   Saved OSCCAL {txt}; BG1:BG0 = {bg}")
        self._log_osccal_value(w, cw, "before write")
        if lvl != "ok":
            v, ok2 = QInputDialog.getText(
                self, "OSCCAL is already blank",
                f"This chip's calibration word is {txt}\n\nIf you know its value (from the label or the calibration "
                "log), type it in hex to have it written back, e.g. 4C. Leave empty to carry on without it.")
            if not ok2:
                self.status("Stopped: nothing was written", "")
                return
            v = v.strip().replace("0x", "")
            if v:
                try:
                    self._osc_backup = 0x3400 | (int(v, 16) & 0xFF)
                    self._osc_restore_needed = True
                except ValueError:
                    pass
        self._after_pre()

    def _has_protect(self) -> bool:
        """Parts with write protection to turn off before and back on after programming."""
        b = self.dev.base.upper() if self.dev else ""
        return bool(re.match(r"^(AT28C|X28C|28C|CAT28C|M28C|W25|MX25|SST25|AT25DF|AT26|EN25|GD25|S25FL|M25P|N25Q|SST26)", b))

    def _eprom_defaults(self) -> dict:
        """VPP/VDD/VCC/pulse from minipro's chip list (minipro -d) for the model in use, plus the
        voltages it allows ("vpp_choices" etc.) when minipro lists them."""
        cache = getattr(self, "_volt_cache", {})
        self._volt_cache = cache
        name = self.dev.carrier or self.dev.name       # a 27C322 etc. runs as the 27C4096
        if (self.model, name) in cache:
            return cache[(self.model, name)]
        out = ""
        try:
            # -q: this model's list, without asking which one when no programmer is plugged in
            out = subprocess.run([minipro_exe() or "minipro"] + flatpak_args(["-q", self.model, "-d", name]),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10).stdout
        except Exception:
            pass
        v = {}
        for key, pat in (("vpp", r"VPP programming voltage:\s*([\d.]+)"), ("vdd", r"VDD write voltage:\s*([\d.]+)"),
                         ("vcc", r"VCC verify voltage:\s*([\d.]+)"), ("pulse", r"(?:Pulse delay|Default write pulse):\s*(\d+)")):
            m = re.search(pat, out)
            if m:
                v[key] = m.group(1)
        # newer minipro also lists the voltages this model allows for the chip; the list wraps over
        # several lines and ends at a blank line. Older minipro doesn't, and ProgramOptions keeps its own.
        for key, label in (("vpp", "VPP voltages"), ("vdd", "VDD write voltages"), ("vcc", "VCC verify voltages")):
            m = re.search(r"Available %s \[V\]:(.*?)(?:\n\s*\n|\n-{4}|$)" % label, out, re.S)
            if m:
                vals = [x.strip() for x in m.group(1).replace("\n", " ").split(",")]
                vals = [x for x in vals if re.fullmatch(r"\d+(?:\.\d+)?", x)]
                if vals:
                    v[key + "_choices"] = vals
        if v:                                          # an empty answer is retried next time
            cache[(self.model, name)] = v
        return v

    def _program_steps(self, sel: set[str]):
        d = self.dev
        steps = []
        o = getattr(self, "_prog_opts", {}) or {}
        if o.get("blank") and "code" in sel:
            steps.append(Step("Blank check before programming", self._base_args() + ["-c", "code", "-b"]))
        if "code" in sel:
            if d.type == 3:
                jp = self._write_jed()
                if not jp:
                    return
                a = self._base_args() + ["-w", jp]
            else:
                a = self._base_args() + ["-c", "code", "-w",
                                                        self.buf.write_area_file(self.tmp, "code", std_size=d.code_size)]
            if not o.get("erase", True) and not d.is_uv_eprom:
                a.append("-e")
            if not o.get("verify", True):
                a.append("-v")
            if o.get("unprotect"):
                a.append("-u")
            if o.get("protect"):
                a.append("-P")
            for k in ("vpp", "vdd", "vcc", "pulse"):
                if k in o:
                    a += ["-o", f"{k}={o[k]}"]
            erase_txt = "Erase, write" if (self._is_flash_mcu() and o.get("erase", True)) else "Write"
            steps.append(Step(f"{erase_txt}{' and verify' if o.get('verify', True) else ''} code", a))
        if "data" in sel:
            steps.append(Step("Write and verify data", self._base_args() +
                              ["-c", "data", "-w", self.buf.write_area_file(self.tmp, "data"), "-e"] +
                              ([] if o.get("verify", True) else ["-v"])))
        if "config" in sel:
            vals = dict(self.buf.config)
            bk = getattr(self, "_cfg_backup", {})
            cfg = self.db.config_for(d)
            if d.is_pic and cfg and cfg.bg_mask and "word1" in vals and "word1" in bk:
                vals["word1"] = (vals["word1"] & ~cfg.bg_mask) | (bk["word1"] & cfg.bg_mask)
            p = os.path.join(self.tmp, "buf_config.conf")
            open(p, "w").write("".join(f"{k} = 0x{v:x}\n" for k, v in vals.items()))
            steps.append(Step("Write and verify config", self._base_args() + ["-c", "config", "-w", p]))
        if self.buf.osccal:
            steps.append(Step("Check OSCCAL and BG bits", self._base_args(osc=True) + ["-r", "post.bin"]))
        self._start(f"Programming {d.base}…", steps, self._program_done, write=True)

    def _program_done(self, ok, steps):
        self._history("program", ok, steps)
        if not ok:
            if self._id_problem(steps):
                return
            out = "".join(s.output for s in steps)
            m = re.search(r"Verification failed at address 0x([0-9A-Fa-f]+): File=0x([0-9A-Fa-f]+), Device=0x([0-9A-Fa-f]+)", out)
            failed = next((s.label for s in steps if s.exit_code not in (0, None)), "a phase")
            if failed == "Blank check before programming":
                self.status("The chip is NOT blank, so nothing was written. Erase it first "
                            "(UV for an EPROM) or untick 'Blank check before programming'.", "bad")
                return
            if m:
                hv = self.hex_data if "data" in failed else self.hex_code
                self.status(f"{failed}: verify FAILED at {self._fail_where(int(m.group(1), 16), hv)} "
                            f"(wanted 0x{m.group(2)}, chip has 0x{m.group(3)})", "bad")
            else:
                self.status(f"{failed} failed: see the log", "bad")
            if self.buf.osccal:
                self._post_osc_check(None)
            return
        self._done_text = ("Programming successful · JEDEC checksum " + self._jed_checksum() if self.dev.type == 3 else
                           f"Programming successful · checksum 0x{self.buf.checksum():08X}")
        self.status(self._done_text, "ok")
        if self.buf.osccal:
            self._post_osc_check("post")

    def _post_osc_check(self, stem: str | None):
        if stem is None:   # write failed: read now to see what state OSCCAL is in
            for f in glob.glob(os.path.join(self.tmp, "post*")):
                os.remove(f)
            self._done_text = "The write failed"
            self._start("Checking OSCCAL after the failed write…",
                        [Step("Check OSCCAL and BG bits", self._base_args(osc=True) + ["-r", "post.bin"])],
                        lambda ok, st: ok and self._post_osc_check("post"))
            return
        r = self._read_set(stem)
        code, conf = r["code"] or b"", r["config"]
        if len(code) < 2:
            return
        w = code[-2] | (code[-1] << 8)
        want = getattr(self, "_osc_backup", None)
        cw, bk = conf.get("word1"), getattr(self, "_cfg_backup", {}).get("word1")
        cfg = self.db.config_for(self.dev)
        bgm = cfg.bg_mask if cfg else 0
        self._log_osccal_value(w, cw, "after write")
        problems = []
        if want is not None and w != want:
            problems.append(f"OSCCAL is now {decode_osccal(w)[0]}; it was {decode_osccal(want)[0]}.")
        if cw is not None and bk is not None and bgm and (cw & bgm) != (bk & bgm):
            problems.append(f"BG bits are now {(cw >> 13) & 1}{(cw >> 12) & 1}; they were {(bk >> 13) & 1}{(bk >> 12) & 1}.")
        if not problems:
            self.log(f"   OSCCAL kept: {decode_osccal(w)[0]}; BG bits kept.")
            self.buf.code[-2:] = code[-2:]
            if cw is not None:
                self.buf.config["word1"] = cw
            self.buf.from_chip = True
            self._refresh_osc()
            bgtxt = f"{(cw >> 13) & 1}{(cw >> 12) & 1}" if cw is not None else "?"
            if getattr(self, "_restoring", False):
                self._restoring = False
                self.status(f"Calibration restored and checked: OSCCAL 0x{w & 0xFF:02X}, BG bits {bgtxt}", "ok")
            else:
                self.status(f"{self._done_text} · OSCCAL 0x{w & 0xFF:02X} and BG bits {bgtxt} kept", "ok")
            return
        self.log("   " + " ".join(problems))
        r = QMessageBox.warning(self, "Calibration changed", " ".join(problems) +
                                "\n\nWrite the saved values back now?", QMessageBox.Yes | QMessageBox.No)
        if r == QMessageBox.Yes:
            self._restore_osc(code, conf)

    def _restore_osc(self, code: bytes, conf: dict):
        """Write the saved OSCCAL (and BG bits) back without erasing."""
        steps = []
        want = getattr(self, "_osc_backup", None)
        if want is not None and (code[-2] | (code[-1] << 8)) != want:
            full = bytearray(code)
            full[-2], full[-1] = want & 0xFF, want >> 8
            p = os.path.join(self.tmp, "restore_code.bin")
            open(p, "wb").write(full)
            steps.append(Step("Write OSCCAL back (no erase)",
                              self._base_args(osc=True) + ["-c", "code", "-w", p, "-e"]))
        bk = getattr(self, "_cfg_backup", {})
        cfg = self.db.config_for(self.dev)
        if cfg and cfg.bg_mask and "word1" in conf and "word1" in bk and (conf["word1"] ^ bk["word1"]) & cfg.bg_mask:
            vals = dict(conf)
            vals["word1"] = (conf["word1"] & ~cfg.bg_mask) | (bk["word1"] & cfg.bg_mask)
            p = os.path.join(self.tmp, "restore_config.conf")
            open(p, "w").write("".join(f"{k} = 0x{v:x}\n" for k, v in vals.items()))
            steps.append(Step("Write BG bits back", self._base_args() + ["-c", "config", "-w", p]))
        for f in glob.glob(os.path.join(self.tmp, "post*")):
            os.remove(f)
        steps.append(Step("Check OSCCAL and BG bits", self._base_args(osc=True) + ["-r", "post.bin"]))
        self._restoring = True
        self._start("Restoring calibration…", steps,
                    lambda ok, st: self._post_osc_check("post") if ok else self.status("Restore failed: see the log", "bad"),
                    write=True)

    # ---------------------------------------------------------------- erase
    def do_erase(self):
        d = self.dev
        if not d or self.runner.busy():
            return
        losses = ["Everything on the chip: " + ("program memory, EEPROM, config word and user IDs" if d.is_pic else
                  "program memory, EEPROM and lock bits (fuses stay as they are)" if d.type == 2 else "all of its contents") + "."]
        notes = []
        if self.buf.osccal:
            notes.append("OSCCAL and the BG bits are read and saved first and checked afterwards, "
                         "with a restore offered if they changed.")
        notes.append("The buffer in this window is not changed.")
        if d.chip_id and not self.opt_checkid.isChecked():
            notes.insert(0, "<b>Check chip ID is off:</b> the chip's ID won't stop the erase. Make sure the right "
                            "chip is in the socket.")
        dlg = ConfirmWrite("Erase", d.name, [], losses, [], notes, "Erase", self)
        if not dlg.exec():
            return
        self._last_action = lambda check_id=None: self.do_erase()
        self._osc_backup, self._cfg_backup = None, {}
        steps_fn = lambda: self._start(f"Erasing {d.base}…",
                                       [Step("Erase", self._base_args() + ["-E"])] +
                                       ([Step("Check OSCCAL and BG bits", self._base_args(osc=True) + ["-r", "post.bin"])]
                                        if self.buf.osccal else []),
                                       self._erase_done, write=True)
        if self.buf.osccal:
            self._pre_read("Erase", steps_fn)
        else:
            steps_fn()

    def _erase_done(self, ok, steps):
        self._history("erase", ok, steps)
        if not ok:
            if not self._id_problem(steps):
                self.status("Erase failed: see the log", "bad")
            return
        self._done_text = "Erased"
        self.status(self._done_text, "ok")
        if self.buf.osccal:
            self._post_osc_check("post")

    # ---------------------------------------------------------------- history
    def _log_osccal_value(self, w, cw, label):
        os.makedirs(DATA_DIR, exist_ok=True)
        p = os.path.join(DATA_DIR, "osccal_log.csv")
        new = not os.path.exists(p)
        with open(p, "a", newline="") as f:
            wr = csv.writer(f)
            if new:
                wr.writerow(["time", "device", "osccal_word", "calibration", "config_word", "bg_bits", "label"])
            wr.writerow([datetime.datetime.now().isoformat(timespec="seconds"), self.dev.base, f"0x{w:04X}",
                         f"0x{w & 0xFF:02X}" if decode_osccal(w)[1] == "ok" else "LOST",
                         f"0x{cw:04X}" if cw is not None else "",
                         f"{(cw >> 13) & 1}{(cw >> 12) & 1}" if cw is not None else "", label])

    def _history(self, action, ok, steps):
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, "history.log"), "a") as f:
            f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {action} {self.dev.name} "
                    f"{'OK' if ok else 'FAILED'} checksum=0x{self.buf.checksum():08X} "
                    f"source={self.buf.loaded_from or '-'} phases=" +
                    ",".join(f"{st.label}:{st.exit_code}" for st in steps) + "\n")

    # ---------------------------------------------------------------- logic test
    def do_logic_test(self):
        d = self.dev
        if not d:
            return
        self._last_action = lambda check_id=None: self.do_logic_test()
        if self._native_ram(d):
            if self._keeps_data(d):
                box = QMessageBox(QMessageBox.Warning, "Test overwrites the chip",
                                  f"The {d.base} keeps its contents without power. The RAM test writes over every "
                                  "byte, so anything stored in it (settings, high scores, a clock's registers) "
                                  "will be lost. To keep it, Read the chip and save the file first.\n\nTest it anyway?", QMessageBox.Yes | QMessageBox.Cancel, self)
                box.setDefaultButton(QMessageBox.Cancel)
                box.setSizeGripEnabled(True)
                if box.exec() != QMessageBox.Yes:
                    return
            self._ram_test = None
            self._start(f"Testing {d.base} (the {model_name(self.model)}'s RAM test)…",
                        [Step("RAM test", ["-p", d.name, "-T"], allow_fail=True)], self._native_ram_done)
            return
        if d.is_sram:
            name = self._ram_test_name(d)
            if not name:
                return
            mod = dramtest if d.dram else ramtest
            os.makedirs(DATA_DIR, exist_ok=True)
            xml = os.path.join(DATA_DIR, "dram_tests.xml" if d.dram else "sram_tests.xml")
            open(xml, "w").write(mod.logicic_xml())
            self._ram_test = name
            if d.untested:
                self.log(f"Note: the {d.base} {'quick check' if d.dram else 'RAM test'} is new and hasn't been checked on a real chip yet.")
            what = "DRAM quick check" if d.dram else "RAM address and data line test"
            self._start(f"Testing {d.base} ({'DRAM' if d.dram else 'RAM'}, 5 V logic levels)…",
                        [Step(what, ["--logicic", xml, "-p", name, "-T"], allow_fail=True)],
                        self._logic_done)
            return
        if not d.is_logic:
            return
        self._ram_test = None
        args = ["-p", d.name, "-T"]
        merged = logicextra.merged_logicic(self.db.logicic)     # minipro's tests plus the extra ones
        if merged:
            args = ["--logicic", merged] + args
        if d.source:
            self.log(f"Using the extra test for {d.base} shipped with this app.")
        if d.untested:
            self.log(f"Note: the {d.base} test is new and hasn't been checked on a real chip yet.")
        self._start(f"Testing {d.base}…", [Step("Logic test", args, allow_fail=True)], self._logic_done)

    def _native_ram(self, d) -> bool:
        """The TL866II+, T48, T56 and T76 firmware has a full RAM test, which minipro runs with -T for the
        RAM chips in its own list. The TL866A/CS has none, and the RAMs this app adds aren't in that list."""
        return (d is not None and self.model != "tl866a" and d.type == 4 and d.is_sram
                and not d.dram and not d.sram)

    @staticmethod
    def _keeps_data(d) -> bool:
        """NVRAM, timekeeper and FRAM parts keep data without power: a RAM test destroys it. Plain static
        RAMs are listed by part number; anything else is treated as keeping data."""
        b = d.base.upper()
        return not (ramtest.test_for(b) or re.match(r"(?:[A-Z]{1,3})?(6116|6164|6264|61256|62256|61512|62512|"
                                                     r"628128|628256|628512|W24\d)", b))

    def _native_ram_done(self, ok, steps):
        out = steps[0].output
        d = self.dev
        m = re.search(r"Testing RAM of [^:\n]*:\s*(.*)", out)
        result = (m.group(1).strip() if m else "").rstrip(".")
        passed = ok and result.startswith("All tests passed")
        bad = set()
        if passed:
            self.status(f"{d.base}: PASS: data bus, address lines and every cell work", "ok")
        elif not result:
            self.status("The RAM test didn't run: see the log", "bad")
        else:
            a = re.search(r"(Open|Short) circuit detected at A(\d+)", result)
            where = ""
            if a:
                k = int(a.group(2))
                pin = self._ram_addr_pin(d, k)
                if pin:
                    bad = {pin}
                    where = f" (chip pin {pin})"
                what = ("looks stuck or not connected" if a.group(1) == "Open"
                        else "looks shorted to another address line")
                msg = f"A{k}{where} {what}"
            elif result.startswith("Data bus error"):
                msg = "a data line doesn't work (stuck, shorted or not connected)"
            elif result.startswith("Cell test failed"):
                msg = result.replace("Cell test failed at", "a memory cell failed at address")
            elif result.startswith("Increment test failed"):
                msg = result.replace("Increment test failed at", "the address-increment test failed at")
            else:
                msg = result
            self.status(f"{d.base}: FAIL: {msg}", "bad")
            self.log("   " + msg)
        self.socket.bad_pins = {self.socket.socket_pin(p) for p in bad}
        self.socket.update()

    @staticmethod
    def _ram_addr_pin(d, k):
        """Chip pin of address line A<k>, for byte-wide RAMs with the standard (JEDEC) pinout."""
        name = ramtest.test_for(d.base)
        c = ramtest.CHIPS.get(name) if name in ramtest.CHIPS and name not in ramtest.NARROW else None
        if c is None and d.code_size:
            n = (d.code_size - 1).bit_length()
            c = next((c for t, c in ramtest.CHIPS.items() if t not in ramtest.NARROW
                      and c["pins"] == d.pins and len(c["addr"]) == n), None)
        return c["addr"][k] if c and k < len(c["addr"]) else None

    @staticmethod
    def _ram_test_name(d):
        """The RAM test for a device: the DRAM quick check for the DRAMs this app adds, else the
        SRAM test that covers its part number (None if there's none)."""
        return d.dram or d.sram or ramtest.test_for(d.base)

    def _logic_done(self, ok, steps):
        out = steps[0].output
        passed, pins, rows = parse_logic(out)
        if not rows:
            self.status("Logic test didn't run: see the log", "bad")
            return
        findings = []
        ram = getattr(self, "_ram_test", None) if self.dev.is_sram else None
        if ram:
            mod = dramtest if self.dev.dram else ramtest
            findings = mod.explain(ram, pins, rows) if not passed else []
            bad = {int(m) for f in findings for m in re.findall(r"(?:chip )?pin (\d+)", f)} or \
                  {int(pins[c]) if c < len(pins) else c + 1 for _, cells in rows for c, cell in enumerate(cells) if cell.endswith("-")}
            self.status(f"{self.dev.base}: " + ("PASS: every address and data line works" if passed else
                        "FAIL: " + ("; ".join(findings) or "see the table")), "ok" if passed else "bad")
            for f in findings:
                self.log("   " + f)
            if self.dev.untested:
                kind = "quick check" if self.dev.dram else "RAM test"
                self.log(f"   The {self.dev.base} {kind} is new. " + (
                    "If this chip is known to be good, this PASS confirms it: please report it on "
                    "the project's Issues page." if passed else
                    "If this chip is known to work, the test itself may be wrong: please report it on "
                    "the project's Issues page."))
        else:
            if self.dev.untested and not passed:
                self.status(f"{self.dev.base}: FAIL. This test hasn't been checked on a real chip yet, "
                            "so the test itself may be wrong", "bad")
                self.log(f"   The {self.dev.base} test is untested. If this chip is known to work, the test "
                         "is probably wrong: please report it on the project's Issues page.")
            else:
                self.status(f"{self.dev.base}: {'PASS' if passed else 'FAIL'}", "ok" if passed else "bad")
                if self.dev.untested:
                    self.log(f"   The {self.dev.base} test is new and untested. If this chip is known to be "
                             "good, this PASS confirms the test: please report it on the project's Issues page.")
            bad = {int(pins[c]) if c < len(pins) else c + 1 for _, cells in rows for c, cell in enumerate(cells) if cell.endswith("-")}
        self.socket.bad_pins = {self.socket.socket_pin(p) for p in bad}
        self.socket.update()
        dlg = LogicResultDialog(self.dev, passed, pins, rows, out, self, findings=findings)
        if dlg.exec() == QDialog.Accepted:
            self.do_logic_test()

    # ---------------------------------------------------------------- self-test
    def do_selftest(self):
        if self.runner.busy() or self._hardware_not_ready():
            return
        if self.model in NO_SELFTEST:
            self.status(f"minipro has no hardware self-test for the {model_name(self.model)}.", "bad")
            return
        r = QMessageBox.question(self, "Hardware self-test",
                                 "The socket must be EMPTY with the lever up.\n\nIs the socket empty?",
                                 QMessageBox.Yes | QMessageBox.Cancel)
        if r != QMessageBox.Yes:
            return
        self.on_done = None
        self.status("Self-test running…", "busy")
        self.log("── Hardware self-test")
        self.on_done = self._selftest_done
        self._prepare_runner()
        self.runner.run([Step("Self-test", ["-t"], allow_fail=True)], cwd=self.tmp)
        self._enable()

    def _selftest_done(self, ok, steps):
        res, shorted, oc, summary = parse_selftest(steps[0].output)
        good = summary.endswith("successfully!") and not shorted
        self.status(summary or "Self-test failed to run", "ok" if good else "bad")
        SelfTestDialog(res, shorted, oc, summary, self).exec()

    # ============================================================ programmer
    def _usb_setup(self, model: str = ""):
        UsbSetupDialog(model, self).exec()
        if usb_state()[0] == "ok" and not self.runner.busy():
            self.check_programmer(report=True)

    def check_programmer(self, report: bool = False):
        if self.runner.busy():
            return
        exe = minipro_exe()
        if not exe:
            self.sb_prog.setText("minipro not found")
            self.status("minipro isn't installed or isn't on the PATH", "bad")
            for a in self.hw_actions:
                a.setEnabled(False)
            return
        try:
            out = subprocess.run([exe, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15).stdout
        except Exception as e:
            out = str(e)
        m = re.search(r"Found (\S+) (\S+)", out)
        v = re.search(r"minipro version (\S+)", out)
        self.minipro_version = v.group(1) if v else "?"
        c = re.search(r"Git commit:\s*([0-9a-f]{7})", out)
        if c and v:                          # master still says the last release, so name the commit too
            self.minipro_version += f" ({c.group(1)})"
        found = model_from_found(m.group(1)) if m else ""
        if m and not found:
            self.programmer = ""
            self.sb_prog.setText(f"{m.group(1)}: not supported · minipro {self.minipro_version}")
            hint = f"minipro found a {m.group(1)}, which this app doesn't support."
            self.log(hint)
            self.status(hint, "bad")
        elif m:
            self.switch_model(found)
            self._maybe_notice(found)
            self.programmer = f"{m.group(1)} firmware {m.group(2)}"
            self.sb_prog.setText(f"{self.programmer} · minipro {self.minipro_version}")
            if report:
                self.status(f"Programmer found: {self.programmer}", "ok")
        else:
            self.programmer = ""
            state, model = usb_state()
            if state == "no_access":
                self.sb_prog.setText(f"{model} found but not allowed · minipro {self.minipro_version}")
                hint = (f"The {model} is plugged in, but this app isn't allowed to open it: the one-time USB rule is "
                        "missing. See Tools › USB access setup.")
                self.log(hint)
                self.status(hint, "bad")
                if not getattr(self, "_usb_help_shown", False):
                    self._usb_help_shown = True
                    QTimer.singleShot(0, lambda: self._usb_setup(model))
                return
            if vendor_app_running():
                self.sb_prog.setText(f"Programmer in use by another program · minipro {self.minipro_version}")
                hint = ("Another programming program is using the programmer. Close it, "
                        "then use Tools › Check programmer.")
                self.log(hint)
                self.status(hint, "bad")
                return
            self.sb_prog.setText(f"No programmer found · {model_name(self.model)} chip list · "
                                 f"minipro {self.minipro_version}")
            hint = ("No programmer answered. Plug in the programmer, or unplug it, wait 5 seconds and plug it back in "
                    "(and close any other programming software). Then use Tools › Check programmer.")
            self.log(hint)
            if report:
                self.status(hint, "bad")

    # ============================================================ files & buffer
    def open_file(self, path: str | None = None):
        if not self.dev:
            QMessageBox.information(self, "Open", "Select a device first, so the file can be placed in the right memory areas.")
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open file", self.settings.value("last_dir", os.path.expanduser("~")),
                                                  ("JEDEC fuse map (*.jed)" if self.dev.type == 3 else FILE_FILTER)
                                                  + ";;All files (*)")
        if not path:
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        if self.dev.type == 3 or path.lower().endswith(".jed"):
            if self.dev.type != 3:
                QMessageBox.information(self, "Open", "A .jed file is a GAL fuse map: select the GAL first.")
                return
            text = open(path, errors="replace").read()
            if not re.search(r"(?m)(?:^|\*)\s*(?:QF\d|L\d)", text):
                QMessageBox.information(self, "Open", f"{os.path.basename(path)} isn't a JEDEC fuse map. "
                                        "A GAL needs a .jed file.")
                return
            self.jed_text = text
            self.buf.loaded_from = path
            self.buf.from_chip = False
            self._add_recent(path)
            self._refresh_all()
            n = len(re.findall(r"(?m)(?:^|\*)\s*L\d+", self.jed_text))
            self.status(f"Loaded {os.path.basename(path)}: fuse map with {n} fuse block(s), checksum {self._jed_checksum()}", "ok")
            return
        region = "data" if self.tabs.currentWidget() is self.hex_data else "code"
        dlg = FileLoadOptions(path, self.dev, region, self, banked_bin_check=bool(self.dev.banks))
        if not dlg.exec():
            return
        v = dlg.values()
        try:
            notes = self._load_file(path, v, dlg.plain(v))
        except Exception as e:
            QMessageBox.critical(self, "Open failed", str(e))
            return
        if notes is None:                    # canceled in a file check
            return
        self._add_recent(path)
        self._refresh_all()
        self.status(f"Loaded {os.path.basename(path)}: " +
                    "; ".join(n for n in notes if not n.startswith(("WARNING", "byte order"))), "ok")
        self.log(f"── Loaded {path}\n   " + "\n   ".join(notes))
        warns = [n for n in notes if n.startswith("WARNING")]
        if warns:
            QMessageBox.warning(self, "File doesn't fit", "\n".join(warns))

    def _load_file(self, path: str, v: dict, plain: bool) -> list[str] | None:
        """Loads a file with the Load options v. Returns notes for the user, or None if canceled."""
        self._img_len = None
        if plain:          # a whole HEX/S-record file: every record goes where its address says
            self.buf.clear(("code", "data"), v["clear"])
            notes = self.buf.load(path, v["word_addr"], v["swap"], v["kind"])
            return notes + self._clear_note(v["clear"])
        img = formats.read_image(path, v["word_addr"], v["kind"])
        notes = []
        swap = v["swap"]
        if self.dev.banks and v["kind"] == "bin" and v["region"] == "code":
            r = self._banked_checks(img, os.path.basename(path))
            if r is None:
                return None
            img, swap, notes = r
        if swap:
            img = formats.swap16(img[: len(img) // 2 * 2])
        end = None if v["length"] is None else v["offset"] + v["length"]
        part = extract_bytes(img[v["offset"]:end], v["mode"])
        code = v["region"] == "code"
        self.buf.clear((v["region"],), v["clear"])
        blob = self.buf.code if code else self.buf.data
        ba = v["bufaddr"]
        n = max(0, min(len(part), len(blob) - ba))
        blob[ba:ba + n] = part[:n]
        self.buf.loaded_from = path
        self.buf.from_chip = False
        if self.dev.banks and code and ba == 0:
            self._img_len = n
        lead = {"ihex": "Intel HEX: ", "srec": "S-record: "}.get(v["kind"], "")
        notes.insert(0, f"{lead}{n} bytes loaded into {'code' if code else 'data'} memory"
                        + (f" at 0x{ba:X}" if ba else ""))
        if v["offset"] or v["length"] is not None:
            notes.append(f"from file offset 0x{v['offset']:X}" +
                         (f", 0x{len(img[v['offset']:end]):X} bytes read" if v["length"] is not None else ""))
        if v["mode"] != "all":
            notes.append(LOAD_MODES[v["mode"]][1][0].lower() + LOAD_MODES[v["mode"]][1][1:])
        if v["word_addr"]:
            notes.append("record addresses read as word addresses")
        if swap:
            notes.append("bytes swapped in each word")
        if len(part) > n:
            notes.append(f"WARNING: {len(part) - n} bytes past the end of the "
                         f"{'code' if code else 'data'} memory were ignored")
        return notes + (self._clear_note(v["clear"]) if n < len(blob) else [])

    @staticmethod
    def _clear_note(how: str) -> list[str]:
        return {"blank": ["the rest of the buffer is blank"], "00": ["the rest of the buffer is 00"],
                "ff": ["the rest of the buffer is FF"]}.get(how, ["the rest of the buffer is unchanged"])

    def save_file(self):
        if not self.dev:
            return
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", self.dev.base)
        if self.dev.type == 3:
            if not self.jed_text:
                return
            path, _ = QFileDialog.getSaveFileName(self, "Save fuse map", os.path.join(
                self.settings.value("last_dir", os.path.expanduser("~")), name + ".jed"), "JEDEC (*.jed)")
            if path:
                open(path, "w").write(self.jed_text)
                self.buf.loaded_from = path
                self._add_recent(path)
                self._update_title()
                self.status(f"Saved {path}", "ok")
            return
        start = os.path.join(self.settings.value("last_dir", os.path.expanduser("~")), name + ".bin")
        path, flt = QFileDialog.getSaveFileName(self, "Save buffer", start,
                                                "Binary, code memory (*.bin);;Binary, data memory (*.bin);;"
                                                "Intel HEX, all areas (*.hex);;Motorola S-record, all areas (*.s19 *.s28 *.s37 *.srec *.mot)")
        if not path:
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        low = path.lower()
        rec = "srec" if ("S-record" in flt or low.endswith(formats.SREC_EXT)) else \
              "ihex" if ("HEX" in flt or low.endswith(formats.HEX_EXT)) else None
        if rec and "." not in os.path.basename(path):
            path += ".s19" if rec == "srec" else ".hex"
        if rec:
            word_addr = swap = False
            if self.dev.wide16:
                dlg = WordFileOptions(path, self.dev.code_size, "save", self)
                if not dlg.exec():
                    return
                word_addr, swap = dlg.values()
            try:
                (self.buf.save_srec if rec == "srec" else self.buf.save_ihex)(path, word_addr, swap)
            except OSError as e:
                QMessageBox.critical(self, "Save failed", str(e))
                return
        elif "data" in flt:
            self.buf.save_bin(path, "data")
        elif self.dev.banks:
            swap = self._banked_save_swap()
            if swap is None:
                return
            try:
                with open(path, "wb") as f:
                    f.write(formats.swap16(bytes(self.buf.code)) if swap else bytes(self.buf.code))
            except OSError as e:
                QMessageBox.critical(self, "Save failed", str(e))
                return
        else:
            self.buf.save_bin(path, "code")
        self._add_recent(path)
        self.buf.loaded_from = path
        self._update_title()
        self.status(f"Saved {path}", "ok")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.open_file(urls[0].toLocalFile())

    def _add_recent(self, path):
        rec = self.settings.value("recent_files", []) or []
        if isinstance(rec, str):
            rec = [rec]
        rec = [path] + [p for p in rec if p != path]
        self.settings.setValue("recent_files", rec[:10])
        self._fill_recent()

    def _fill_recent(self):
        self.recent_menu.clear()
        rec = self.settings.value("recent_files", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            a = self.recent_menu.addAction(p)
            a.triggered.connect(lambda _=False, p=p: self.open_project(p) if p.endswith(".tl866") else self.open_file(p))
        self.recent_menu.setEnabled(bool(rec))

    def _hex_actions(self):
        """The actions that work on the hex view are only usable on the Code and Data memory tabs:
        on Config or Fuses (JEDEC) they'd do nothing, so they're greyed out there."""
        if not hasattr(self, "a_goto"):          # tabs change while the window is being built
            return
        on = self._hex() is not None
        for a in (self.a_fill, self.a_define, self.a_blocksave, self.a_copy, self.a_paste,
                  self.a_find, self.a_findnext, self.a_goto):
            a.setEnabled(on)

    def _hex(self) -> HexView | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, HexView) else None

    def _cursor(self, u, sel):
        hv = self._hex()
        if not hv or not hv.units():
            self.sb_cursor.setText("")
            return
        unit = "word" if hv.word_mode else "byte"
        a, n = hv.selection()
        s = f"Address 0x{hv.cursor:08X} = 0x{hv.value(hv.cursor):0{4 if hv.word_mode else 2}X}"
        if n > 1:
            s += f" · selection 0x{a:X}–0x{a + n - 1:X} ({n} {unit}s)"
        if hv.cursor in hv.marks:
            s += f" · {hv.marks[hv.cursor]}"
        self.sb_cursor.setText(s)

    def _edited(self):
        self.buf.from_chip = False
        self._refresh_osc()
        if self.dev:
            self.dev_info.setText(re.sub(r"checksum <b>0x[0-9A-F]+</b>", f"checksum <b>0x{self.buf.checksum():08X}</b>",
                                         self.dev_info.text()))

    def goto(self):
        hv = self._hex()
        if not hv:
            return
        t, ok = QInputDialog.getText(self, "Goto", "Address (hex):", text=f"{hv.cursor:X}")
        if ok and t.strip():
            try:
                hv.goto(int(t.strip().replace("0x", ""), 16))
            except ValueError:
                pass

    def find(self):
        hv = self._hex()
        if not hv:
            return
        t, ok = QInputDialog.getText(self, "Find", "Text, or hex bytes like  DE AD BE EF:",
                                     text=getattr(self, "_find_text", ""))
        if ok and t:
            self._find_text = t
            self.find_next(start_here=True)

    def find_next(self, start_here=False):
        hv = self._hex()
        t = getattr(self, "_find_text", "")
        if not hv or not t:
            return
        compact = t.replace(" ", "")
        if re.fullmatch(r"([0-9A-Fa-f]{2})+", compact) and " " in t or t.lower().startswith("0x"):
            needle = bytes.fromhex(compact.replace("0x", ""))
        else:
            needle = t.encode("latin-1", "replace")
        start = hv.cursor if start_here else hv.cursor + 1
        u = hv.find(needle, start)
        if u < 0:
            self.status(f"Not found: {t}", "bad")
        else:
            hv.goto(u, len(needle) // (2 if hv.word_mode else 1) or 1)
            self.status(f"Found at 0x{u:X}", "ok")

    def fill_block(self):
        hv = self._hex()
        if not hv or not hv.units():
            return
        a, n = hv.selection()
        dlg = QDialog(self)
        dlg.setWindowTitle("Fill block")
        f = QFormLayout(dlg)
        s, e, v = QLineEdit(f"{a:X}"), QLineEdit(f"{(a + n - 1) if n > 1 else hv.units() - 1:X}"), QLineEdit("FF")
        mode = QComboBox()
        mode.addItems(["Value", "Random"])
        f.addRow("Start (hex)", s)
        f.addRow("End (hex)", e)
        f.addRow("Fill with", mode)
        f.addRow("Value (hex)", v)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if not dlg.exec():
            return
        try:
            s0, e0 = int(s.text(), 16), int(e.text(), 16)
            val = int(v.text(), 16)
        except ValueError:
            return
        import random
        for u in range(max(0, s0), min(hv.units() - 1, e0) + 1):
            hv.set_value(u, random.getrandbits(16) if mode.currentText() == "Random" else val)
        hv.viewport().update()
        self._edited()

    # ---------------------------------------------------------------- block tools
    def _sel_values(self):
        hv = self._hex()
        if not hv or not hv.units():
            return None, 0, []
        a, n = hv.selection()
        return hv, a, [hv.value(u) for u in range(a, a + n)]

    def _text_focus(self):
        fw = QApplication.focusWidget()
        return fw if isinstance(fw, (QLineEdit, QPlainTextEdit)) else None

    def copy_hex(self):
        if self._text_focus():           # Ctrl+C in the log or a text box copies text as usual
            self._text_focus().copy()
            return
        hv, a, vals = self._sel_values()
        if not hv:
            return
        w = 4 if hv.word_mode else 2
        QApplication.clipboard().setText(" ".join(f"{v:0{w}X}" for v in vals))
        self.status(f"Copied {len(vals)} {'word' if hv.word_mode else 'byte'}(s) from 0x{a:X} as hex text", "ok")

    def paste_hex(self):
        tf = self._text_focus()
        if tf is not None and not (isinstance(tf, QPlainTextEdit) and tf.isReadOnly()):
            tf.paste()
            return
        hv = self._hex()
        if not hv or not hv.units():
            return
        text = QApplication.clipboard().text().strip()
        if not text:
            return
        w = 4 if hv.word_mode else 2
        tokens = text.replace(",", " ").split()
        if tokens and all(re.fullmatch(r"(0x)?[0-9A-Fa-f]{1,%d}" % w, t) for t in tokens):
            vals = [int(t, 16) for t in tokens]
        else:   # not hex: paste the text itself, byte by byte
            vals = list(text.encode("latin-1", "replace"))
        u0 = hv.cursor
        n = min(len(vals), hv.units() - u0)
        for i in range(n):
            hv.set_value(u0 + i, vals[i])
        hv.anchor, hv.cursor = u0, u0 + max(0, n - 1)
        hv.viewport().update()
        self._edited()
        self.status(f"Pasted {n} value(s) at 0x{u0:X}" + (f" ({len(vals) - n} past the end were dropped)" if n < len(vals) else ""), "ok")

    def define_block(self):
        hv = self._hex()
        if not hv or not hv.units():
            return
        a, n = hv.selection()
        dlg = QDialog(self)
        dlg.setWindowTitle("Define block")
        f = QFormLayout(dlg)
        se, ee = QLineEdit(f"{a:X}"), QLineEdit(f"{a + n - 1:X}")
        f.addRow("Start (hex)", se)
        f.addRow("End (hex)", ee)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if not dlg.exec():
            return
        try:
            s0, e0 = int(se.text(), 16), int(ee.text(), 16)
        except ValueError:
            return
        s0, e0 = max(0, min(s0, e0)), min(hv.units() - 1, max(s0, e0))
        hv.goto(s0, e0 - s0 + 1)

    def block_save_text(self):
        hv, a, vals = self._sel_values()
        if not hv:
            return
        if len(vals) <= 1:
            a, vals = 0, [hv.value(u) for u in range(hv.units())]
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", self.dev.base) + f"_{a:X}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Save block as text",
                                              os.path.join(self.settings.value("last_dir", os.path.expanduser("~")), name),
                                              "Text (*.txt)")
        if not path:
            return
        w = 4 if hv.word_mode else 2
        per = 8 if hv.word_mode else 16
        lines = []
        for i in range(0, len(vals), per):
            row = vals[i:i + per]
            hexs = " ".join(f"{v:0{w}X}" for v in row)
            if not hv.show_ascii:
                asc = ""
            elif hv.word_mode:
                asc = "  " + "".join(chr(b) if 32 <= b < 127 else "." for v in row for b in (v & 0xFF, v >> 8))
            else:
                asc = "  " + "".join(chr(v) if 32 <= v < 127 else "." for v in row)
            lines.append(f"{a + i:08X}: {hexs:<{per * (w + 1)}}{asc}")
        open(path, "w").write(f"{self.dev.name}  0x{a:X}-0x{a + len(vals) - 1:X}\n" + "\n".join(lines) + "\n")
        self.status(f"Saved {len(vals)} {'words' if hv.word_mode else 'bytes'} as text: {path}", "ok")

    # ---------------------------------------------------------------- 27C400…27C322 via an adapter
    # minipro runs each 512 KB bank as a 27C4096; the user sets the adapter's bank in between.
    def _fill_banks(self):
        d = self.dev
        n = d.banks if d else 0
        self.bank_box.blockSignals(True)
        self.bank_box.clear()
        if n > 1:
            # word addresses, as in the hex view
            self.bank_box.addItem(f"All banks (words 000000–{n * banked.BANK // 2 - 1:06X})", 0)
            for i in range(1, n + 1):
                a, b = banked.bank_range(i)
                self.bank_box.addItem(f"Bank {i} only (words {a // 2:06X}–{b // 2:06X})", i)
        self.bank_box.blockSignals(False)
        self.bank_lbl.setVisible(n > 1)
        self.bank_box.setVisible(n > 1)

    def _one_bank(self) -> int:
        """The bank chosen for one-bank mode, or 0 for all banks."""
        return (self.bank_box.currentData() or 0) if self.dev and self.dev.banks > 1 else 0

    def _bank_args(self, write: bool = False) -> list[str]:
        # -x skips the ID check, but minipro refuses it for a write: -y only lets a mismatch through
        return ["-p", self.dev.carrier, "-y" if write else "-x"]

    def _bank_file(self, n: int) -> str:
        a, _ = banked.bank_range(n)
        p = os.path.join(self.tmp, f"bank{n}.bin")
        with open(p, "wb") as f:
            f.write(bytes(self.buf.code[a:a + banked.BANK]))
        return p

    def _mode_switch_ok(self) -> bool:
        """The 27C322 and the other three use different positions of the adapter's mode switch.
        Remind the user when the kind of chip changes from last time (and on the first use)."""
        d = self.dev
        kind = banked.kind_of(d.base)
        last = self.settings.value("adapter/kind", "")
        if last == kind:
            return True
        if kind == "322":
            txt = ("The <b>27C322</b> needs the adapter's mode switch in its <b>27C322</b> position. "
                   "(The 27C400, 27C800 and 27C160 use the other position.)")
        else:
            txt = (f"The <b>{d.base}</b> needs the adapter's mode switch in the position for the 27C400, "
                   "27C800 and 27C160, <b>not</b> the 27C322 position.")
        lead = ("This chip uses a different adapter mode than the last one. " if last else "")
        r = ask(self, "Adapter mode switch", lead + txt + "<br><br>Check the switch, then press Continue.",
                [("go", "Continue"), ("cancel", "Cancel")], default="go",
                small="This reminder appears only when you change between the 27C322 and the other chips. "
                      "A wrong setting shows up at once anyway: the first bank's blank check or verify fails.")
        if r != "go":
            self.status("Canceled", "")
            return False
        self.settings.setValue("adapter/kind", kind)
        return True

    def _bank_prompt(self, n: int, job: dict) -> bool:
        d = self.dev
        first = job["i"] == 0
        lead = f"<b>{job['verb']} {d.base}</b>"
        if len(job["banks"]) > 1:
            lead += f" · step {job['i'] + 1} of {len(job['banks'])}"
        r = ask(self, f"{d.base}: set the adapter's bank",
                f"{lead}<br><br>Set the adapter to <b>{banked.bank_words(n, d.banks)}</b>, then press Continue.",
                [("go", "Continue"), ("cancel", "Cancel")], default="go",
                small=("Adapters label their banks differently. Bank 1 is usually R=0 on a rotary selector, or "
                       "\"part 001\" on DIP switches." if first or n == 1 else ""))
        return r == "go"

    def _bank_job(self, verb: str, banks: list[int], steps_fn, done_fn, finish_fn, write: bool = False,
                  diag=None):
        """Runs steps_fn(n) for each bank n, after a prompt to set the adapter. done_fn(n, ok, steps)
        returns "next", "again" (prompt for the same bank again), "stop", or "diag": re-read the bank
        and call diag(n, Diagnosis or None), which returns one of the others."""
        if not self._mode_switch_ok():
            return
        self._job = {"verb": verb, "banks": banks, "i": 0, "bank": banks[0], "steps": steps_fn,
                     "done": done_fn, "finish": finish_fn, "write": write, "diag": diag}
        self.chip_maybe_in_socket = True
        self.log(f"── {verb} {self.dev.base}: " + (f"bank {banks[0]}" if len(banks) == 1 else
                                                     f"banks {banks[0]}–{banks[-1]}") + f" of {self.dev.banks}")
        self._job_next()

    def _job_next(self):
        j = self._job
        if j is None:
            return
        if j["i"] >= len(j["banks"]):
            self._job = self._prog_scale = None
            j["finish"]()
            return
        n = j["bank"] = j["banks"][j["i"]]
        if not self._bank_prompt(n, j):
            self._job = self._prog_scale = None
            done = j["banks"][:j["i"]]
            if j["write"] and done:
                self.status(f"Stopped before bank {n}. Bank(s) {', '.join(map(str, done))} were written; "
                            "the rest weren't.", "bad")
            else:
                self.status(f"Stopped before bank {n}", "")
            self.log(f"   Stopped before bank {n}.")
            return
        self._prog_scale = (j["i"], len(j["banks"]))
        self._start(f"{j['verb']} {self.dev.base}, bank {n} of {self.dev.banks}…", j["steps"](n),
                    self._job_bank_done, write=j["write"])

    def _job_bank_done(self, ok, steps):
        j = self._job
        if j is None:
            return
        r = j["done"](j["bank"], ok, steps)
        self._job_result(r)

    def _job_result(self, r: str):
        j = self._job
        n = j["bank"]
        if r == "diag":                     # re-read the bank as it is now, to find out why it failed
            p = os.path.join(self.tmp, f"diag{n}.bin")
            if os.path.exists(p):
                os.remove(p)
            self._start(f"Bank {n} didn't verify: reading it again to find out why…",
                        [Step(f"Re-read bank {n}", self._bank_args() + ["-r", f"diag{n}.bin"])],
                        self._job_diag_done)
            return
        if r == "next":
            j["i"] += 1
        if r in ("next", "again"):
            QTimer.singleShot(0, self._job_next)
        else:
            self._job = self._prog_scale = None

    def _job_diag_done(self, ok, steps):
        j = self._job
        if j is None:
            return
        n = j["bank"]
        data = None
        if ok:
            try:
                data = open(os.path.join(self.tmp, f"diag{n}.bin"), "rb").read()
            except OSError:
                pass
        diag = banked.diagnose(data, self.buf.code, n, self.dev.banks, j.get("fail")) if data else None
        if diag:
            self.log(f"   Bank {n}: {diag.short}.")
        self._job_result(j["diag"](n, diag))

    def _verify_fail_info(self, n: int, steps) -> str:
        """Remembers where a bank's verify failed (for the diagnosis) and describes it."""
        f = self._fail_addr("".join(s.output for s in steps))
        self._job["fail"] = (f[0], int(f[2], 16) & 0xFF) if f else None
        if f:
            self._show_bank_addr(n, f[0])
            return f" at {self._addr_text(n, f[0])}: the buffer has 0x{f[1]}, the chip 0x{f[2]}"
        return ""

    def _job_banks(self, upto: int | None = None) -> list[int]:
        one = self._one_bank()
        return [one] if one else list(range(1, (upto or self.dev.banks) + 1))

    @staticmethod
    def _fail_addr(out: str):
        """(byte address, file value, chip value) from minipro's verify/blank message, or None.
        minipro gives a byte offset into the bank, also for 16-bit chips."""
        m = re.search(r"(?:Verification )?failed at address 0x([0-9A-Fa-f]+): File=0x([0-9A-Fa-f]+), "
                      r"Device=0x([0-9A-Fa-f]+)", out)
        return (int(m.group(1), 16), m.group(2).upper(), m.group(3).upper()) if m else None

    def _show_bank_addr(self, n: int, byte_addr: int):
        a = banked.bank_range(n)[0] + byte_addr
        self.tabs.setCurrentWidget(self.hex_code)
        self.hex_code.goto(a // 2 if self.hex_code.word_mode else a)

    def _addr_text(self, n: int, byte_addr: int) -> str:
        a = banked.bank_range(n)[0] + byte_addr
        return f"word 0x{a // 2:06X} (byte 0x{a:06X})"

    # ---- read
    def _banked_read(self):
        banks = self._job_banks()
        twice = self.opt_twice.isChecked()
        got: dict[int, bytes] = {}

        def steps(n):
            for f in glob.glob(os.path.join(self.tmp, f"rbank{n}_*")):
                os.remove(f)
            st = [Step(f"Read bank {n}", self._bank_args() + ["-r", f"rbank{n}_1.bin"])]
            if twice:
                st.append(Step(f"Second read of bank {n} for comparison",
                               self._bank_args() + ["-r", f"rbank{n}_2.bin"]))
            return st

        def done(n, ok, st):
            if not ok:
                self.status(f"Read of bank {n} failed: see the log. The buffer has NOT been changed.", "bad")
                return "stop"
            try:
                a = open(os.path.join(self.tmp, f"rbank{n}_1.bin"), "rb").read()
                b = open(os.path.join(self.tmp, f"rbank{n}_2.bin"), "rb").read() if twice else a
            except OSError:
                self.status(f"Bank {n}: the read finished but no data came back", "bad")
                return "stop"
            if len(a) != banked.BANK:
                self.status(f"Bank {n}: the read came back {len(a)} bytes long, not 512 KB", "bad")
                return "stop"
            if a != b:
                bad = next(i for i in range(len(a)) if a[i] != b[i])
                diff = sum(1 for x, y in zip(a, b) if x != y)
                self.log(f"   Bank {n}: the two reads DISAGREE: {diff} byte(s), first at {self._addr_text(n, bad)}")
                r = ask(self, "Reads disagree",
                        f"The two reads of <b>bank {n}</b> don't match ({diff} byte(s) differ, the first at "
                        f"{self._addr_text(n, bad)}).<br><br>This is almost always a bad contact: check the chip "
                        "is pressed fully into the adapter and the adapter into the socket, clean the pins, "
                        "then read the bank again.",
                        [("again", f"Read bank {n} again"), ("cancel", "Stop")], default="again",
                        small="The buffer has not been changed.")
                return "again" if r == "again" else "stop"
            if twice:
                self.log(f"   Bank {n}: both reads match.")
            prev = got.get(n - 1)
            if prev is not None and a == prev and not banked.is_blank(a):
                self.log(f"   Bank {n} reads the same as bank {n - 1}.")
                r = ask(self, "Same as the previous bank",
                        f"<b>Bank {n}</b> reads exactly the same as bank {n - 1}.<br><br>If the adapter's bank "
                        "setting wasn't changed, set it to bank "
                        f"{n} and read the bank again. If the chip was programmed with repeated copies of a "
                        "smaller image, this is normal: keep it and carry on.",
                        [("again", f"Read bank {n} again"), ("next", "Keep it and carry on"), ("cancel", "Stop")],
                        default="again")
                if r is None:
                    self.status(f"Stopped at bank {n}. The buffer has NOT been changed.", "")
                    return "stop"
                if r == "again":
                    return "again"
            got[n] = a
            if banked.is_blank(a):
                self.log(f"   Bank {n} is blank (all FF).")
            return "next"

        def finish():
            for n, data in got.items():
                off = banked.bank_range(n)[0]
                self.buf.code[off:off + banked.BANK] = data
            self.buf.from_chip = True
            self.buf.loaded_from = f"chip ({self.dev.base})"
            self._img_len = None
            self._refresh_all()
            which = f"bank {banks[0]}" if len(banks) == 1 else f"all {len(banks)} banks"
            msg = f"Read OK: {which} · checksum 0x{self.buf.checksum():08X}"
            blank = [n for n in banks if banked.is_blank(got[n])]
            if len(blank) == len(banks):
                msg += " · blank (or the chip isn't making contact: no ID check is possible through the adapter)"
            elif blank:
                msg += f" · blank bank(s): {', '.join(map(str, blank))}"
            if len(banks) == 1 and self.dev.banks > 1:
                msg += " (the other banks in the buffer are unchanged)"
            self.status(msg, "ok")
            self.log("   " + msg)

        self._last_was_write = False
        self._bank_job("Reading", banks, steps, done, finish)

    # ---- verify
    def _banked_verify(self):
        banks = self._job_banks()

        def steps(n):
            return [Step(f"Verify bank {n}", self._bank_args() + ["-m", self._bank_file(n)])]

        def done(n, ok, st):
            if ok:
                return "next"
            where[n] = self._verify_fail_info(n, st)
            if not where[n] and not re.search(r"Verification failed", "".join(s.output for s in st)):
                self.status(f"Verify of bank {n} failed: see the log", "bad")
                return "stop"
            return "diag"

        def diag(n, d):
            head = f"Verify FAILED in bank {n}{where[n]}"
            if d is None:
                self.status(head + ". Reading it again failed too: see the log.", "bad")
                return "stop"
            r = ask(self, f"Bank {n} didn't verify", f"<b>{head}.</b><br><br>{d.text}",
                    [("again", f"Verify bank {n} again"), ("cancel", "Stop")], default="again")
            if r == "again":
                return "again"
            self.status(f"{head}. Cause: {d.short}", "bad")
            return "stop"

        where: dict[int, str] = {}

        def finish():
            which = f"Bank {banks[0]} matches" if len(banks) == 1 else "The chip matches"
            self.status(f"Verify OK: {which} the buffer", "ok")

        self._bank_job("Verifying", banks, steps, done, finish, diag=diag)

    # ---- blank check
    def _banked_blank(self):
        banks = self._job_banks()

        def steps(n):
            return [Step(f"Blank check bank {n}", self._bank_args() + ["-b"])]

        def done(n, ok, st):
            if ok:
                return "next"
            f = self._fail_addr("".join(s.output for s in st))
            where = f": {self._addr_text(n, f[0])} reads 0x{f[2]}" if f else ""
            self.status(f"NOT blank: bank {n}{where}", "bad")
            self.log(f"   Bank {n} is NOT blank{where}.")
            return "stop"

        def finish():
            self.status("The chip is blank" if len(banks) > 1 or self.dev.banks == 1 else
                        f"Bank {banks[0]} is blank", "ok")

        self._bank_job("Blank-checking", banks, steps, done, finish)

    # ---- program
    def _banked_program(self):
        d = self.dev
        size = d.code_size
        one = self._one_bank()
        used = banked.used_banks(self.buf.code)
        img = self._img_len if self._img_len and self._img_len < size else 0
        saved = self.settings.value(self._skey(f"progopts/{d.name}"), {}) or {}
        saved = saved if isinstance(saved, dict) else {}
        b = lambda k, dflt: str(saved.get(k, dflt)).lower() in ("true", "1")
        optlist = [("blank", "Blank check each bank before writing it", b("blank", True)),
                   ("verify", "Verify after programming", b("verify", True))]
        # minipro's values are the 27C4096's (13.5 V, 100 µs); the datasheets of these chips give
        # VPP 12.5 V and 50 µs pulses, so start there unless other values were used last time
        start = dict(banked.START_VOLTS)
        start.update({k: str(saved["chosen_" + k]) for k in ("vpp", "vdd", "vcc", "pulse") if saved.get("chosen_" + k)})
        opts_w = ProgramOptions(optlist, self._eprom_defaults(), start=start)
        extra, rb_once, rb_copies = None, None, None
        if not one and (used < d.banks or img):
            extra = QGroupBox("The file is smaller than the chip")
            gl = QVBoxLayout(extra)
            rb_once = QRadioButton(f"Program once, leave the rest blank (bank{'s 1–' if used > 1 else ' '}{used} "
                                   f"of {d.banks})")
            gl.addWidget(rb_once)
            if img:
                n_copies = (size + img - 1) // img
                rb_copies = QRadioButton(f"Fill the chip with copies ({n_copies} copies of the "
                                         f"{img // 1024:,} KB image; all {d.banks} banks)")
                gl.addWidget(rb_copies)
                (rb_copies if b("copies", False) else rb_once).setChecked(True)
            else:
                rb_once.setChecked(True)
        if one:
            what = f"Code memory, {banked.bank_words(one, d.banks)}"
        else:
            what = f"Code memory ({d.size_text()})"
        notes = [f"Buffer: {self.buf.loaded_from or 'typed in / blank'} · checksum 0x{self.buf.checksum():08X}",
                 "Before each bank you're asked to set the adapter's bank. With the blank check on, a bank "
                 "setting that wasn't changed stops the job before anything is overwritten, because the bank "
                 "just written isn't blank.",
                 "VPP 12.5 V and a 50 µs pulse are preset, from these chips' datasheets (minipro's own "
                 "values are the 27C4096's). Some older chips specify a 100 µs pulse. The settings above "
                 "are used for every bank and remembered for this chip."]
        dlg = ConfirmWrite("Program", f"{d.base} (through the adapter)", [("code", what, True, True)],
                           self._write_losses({"code"}), [], notes, "Program", self, options=opts_w, extra=extra)
        if not dlg.exec():
            return
        o = self._prog_opts = opts_w.get()
        copies = rb_copies is not None and rb_copies.isChecked()
        keep = {k: v for k, v in o.items() if isinstance(v, bool) or k.startswith("chosen_")}
        if rb_once is not None:
            keep["copies"] = copies
        self.settings.setValue(self._skey(f"progopts/{d.name}"), keep)
        if copies:
            n_copies = banked.fill_copies(self.buf.code, img)
            self._refresh_all()
            self.log(f"   Buffer filled with {n_copies} copies of the {img:,}-byte image.")
            banks = list(range(1, d.banks + 1))
        else:
            banks = self._job_banks(used)
        self._last_action = lambda check_id=None: self.do_program()
        self._last_was_write = True
        volts = [x for k in ("vpp", "vdd", "vcc", "pulse") if k in o for x in ("-o", f"{k}={o[k]}")]
        written: list[int] = []

        def steps(n):
            st = []
            if o.get("blank", True):
                st.append(Step(f"Blank check bank {n}", self._bank_args() + ["-b"]))
            st.append(Step(f"Write{' and verify' if o.get('verify', True) else ''} bank {n}",
                           self._bank_args(write=True) + ["-w", self._bank_file(n)] + volts +
                           ([] if o.get("verify", True) else ["-v"])))
            return st

        def done(n, ok, st):
            if ok:
                written.append(n)
                return "next"
            self._history(f"program banks {banks[0]}-{banks[-1]} (failed in bank {n})", False, st)
            failed = next((s.label for s in st if s.exit_code not in (0, None)), "")
            if failed.startswith("Blank check"):
                f = self._fail_addr("".join(s.output for s in st))
                at = f": {self._addr_text(n, f[0])} reads 0x{f[2]}" if f else ""
                prev = (f"If the adapter is still set to bank {written[-1]}, that's the bank you just wrote. "
                        if written else "")
                r = ask(self, f"Bank {n} isn't blank",
                        f"<b>Bank {n} isn't blank</b>{at}, so nothing was written to it.<br><br>{prev}"
                        f"Check the adapter is set to bank {n} and try again. If it is, the chip needs "
                        "erasing (UV) first.",
                        [("again", f"Try bank {n} again"), ("cancel", "Stop")], default="again")
                if r == "again":
                    return "again"
                self.status(f"Stopped at bank {n}: it isn't blank, so it wasn't written" +
                            (f". Bank(s) {', '.join(map(str, written))} were written." if written else "."), "bad")
                return "stop"
            where[n] = self._verify_fail_info(n, st)
            if where[n] or re.search(r"Verification failed", "".join(s.output for s in st)):
                return "diag"
            self.status(f"Writing bank {n} failed: see the log", "bad")
            return "stop"

        def diag(n, d):
            head = f"Bank {n} was written but didn't verify{where[n]}"
            if d is None:
                self.status(head + ". Reading it again failed too: see the log.", "bad")
                return "stop"
            if d.kind == "match":            # written correctly after all
                r = ask(self, f"Bank {n} is correct after all",
                        f"<b>{head}.</b><br><br>A second read matches the buffer, so the bank is written "
                        "correctly; the failed verify was a one-off, most likely a moment of bad contact.",
                        [("next", "Carry on" if n != banks[-1] else "Finish"), ("cancel", "Stop")],
                        default="next")
                if r == "next":
                    written.append(n)
                    return "next"
                self.status(f"Stopped after bank {n} (written correctly)", "")
                return "stop"
            text = d.text
            if d.kind == "differs":
                text = (f"A second read gives the same result: {d.short.split(';')[0]}. Some cells didn't "
                        "take the data. You can write the bank again over itself: choose it under "
                        "<b>Banks</b> and untick <b>Blank check each bank before writing it</b>. If it "
                        "still fails, the chip needs erasing, or a longer pulse (100 µs).")
            elif d.kind == "bank":
                text += (f" <b>Careful:</b> the data was then written to bank {d.other_bank}'s place on the "
                         "chip, which may need erasing.")
            ask(self, f"Bank {n} didn't verify", f"<b>{head}.</b><br><br>{text}", [("cancel", "Close")])
            self.status(f"{head}. Cause: {d.short}", "bad")
            return "stop"

        where: dict[int, str] = {}

        def finish():
            self._history(f"program banks {banks[0]}-{banks[-1]}", True, [])
            which = (f"bank {banks[0]}" if len(banks) == 1 else f"banks {banks[0]}–{banks[-1]}") + f" of {d.banks}"
            rest = " (the rest left blank)" if banks[-1] < d.banks and not one else ""
            self.status(f"Programming successful: {which}{rest} · checksum 0x{self.buf.checksum():08X}", "ok")

        self._bank_job("Programming", banks, steps, done, finish, write=True, diag=diag)

    # ---- files
    def _banked_checks(self, raw: bytes, name: str):
        """Checks a binary image for a 27C400…27C322: interleaving, copier header, byte order.
        Returns (image, swap, notes) or None if the user canceled."""
        notes_pre = []
        adv = banked.check_file(raw)
        known = adv.swap is not None or adv.interleaved   # recognized before any header was removed
        if adv.interleaved:
            r = ask(self, "Interleaved file", f"<b>{name}</b>: {adv.text}",
                    [("convert", "Convert it"), ("cancel", "Cancel")], default="convert")
            if r != "convert":
                return None
            raw = banked.deinterleave(raw)
            notes_pre.append("interleaved file converted to a plain image")
            adv = banked.check_file(raw)
        if adv.strip:
            r = ask(self, "Copier header", f"<b>{name}</b>: {adv.text}<br><br>Remove the first 512 bytes?",
                    [("strip", "Remove it"), ("keep", "Keep it"), ("cancel", "Cancel")],
                    default="strip" if adv.swap is not None else "keep")
            if r is None:
                return None
            if r == "strip":
                raw = raw[adv.strip:]
                notes_pre.append("512-byte copier header removed")
                adv = banked.check_file(raw)
        swap = False
        if adv.swap is not None and not adv.strip:
            size_note = ""
            if adv.real_size and adv.real_size != len(raw):
                size_note = (f"<br><br>Its header gives the ROM range as 000000–{adv.real_size - 1:06X} "
                             f"({adv.real_size // 1024:,} KB); the file is {len(raw) // 1024:,} KB.")
            if adv.swap:
                r = ask(self, "Byte order", f"<b>{name}</b>: {adv.text}{size_note}",
                        [("swap", "Swap the bytes"), ("asis", "Use it as is"), ("cancel", "Cancel")],
                        default="swap",
                        small="minipro's 16-bit buffers are low byte first. Swapping is done only on loading; "
                              "the file itself isn't changed.")
                if r is None:
                    return None
                swap = r == "swap"
            else:
                self.log(f"   {name}: {adv.text}")
        notes = list(notes_pre)
        if adv.real_size:
            notes.append(f"header: ROM 000000–{adv.real_size - 1:06X}")
        if adv.swap is None and not known:
            notes.append("byte order not recognized: if text reads normally in the hex view, the image is "
                         "probably in CPU order and may need swapping (File › Swap the bytes of each word)")
        return raw, swap, notes

    def _banked_save_swap(self) -> bool | None:
        """Asks which byte order a saved image should have. None = canceled."""
        adv = banked.check_file(bytes(self.buf.code[:0x40000]))
        cpu = adv.swap is False                      # a known high-byte-first image, now in EPROM order
        r = ask(self, "Byte order of the saved file",
                "Save the image in <b>EPROM order</b> (as it is on the chip, low byte first) or in "
                "<b>CPU order</b> (bytes swapped in each word, high byte first)?<br><br>"
                + ("Its header shows it's a kind of ROM image that's normally kept in CPU order, as "
                   "emulators and most ROM tools expect." if cpu else
                   "Images for high-byte-first CPUs are usually kept in CPU order; others as they are."),
                [("swap", "CPU order (swapped)"), ("asis", "EPROM order"), ("cancel", "Cancel")],
                default="swap" if cpu else "asis")
        return None if r is None else r == "swap"

    def swap_buffer(self):
        if not self.dev or not self.dev.wide16:
            return
        self.buf.code[:] = formats.swap16(bytes(self.buf.code))
        self.buf.from_chip = False
        self._refresh_all()
        self.status("Swapped the bytes of each word in the buffer", "ok")
        self.log("── Swapped the bytes of each word in the buffer")

    # ---------------------------------------------------------------- save into part of a file
    def _part_target(self):
        hv = self.hex_data if self.tabs.currentWidget() is self.hex_data else self.hex_code
        blob = self.buf.data if hv is self.hex_data else self.buf.code
        size = self.dev.code_size if hv is self.hex_code else len(blob)
        return hv, blob, size

    def save_part(self):
        if not self.dev or self.dev.type == 3 or self.dev.is_logic:
            return
        hv, blob, size = self._part_target()
        dlg = PartDialog(self.dev, size, "save", self, self.settings.value("last_dir", os.path.expanduser("~")))
        if not dlg.exec():
            return
        v = dlg.values()
        try:
            n = save_part(blob, v)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "Save into part of a file", str(e))
            return
        msg = (f"Wrote 0x{n:X} bytes from buffer 0x{v['bufaddr']:X} into {os.path.basename(v['path'])} "
               f"at offset 0x{v['offset']:X}" + (" (bytes swapped)" if v["swap"] else ""))
        self.status(msg, "ok")
        self.log("── " + msg)

    # ---------------------------------------------------------------- SPI auto-detect
    def spi_detect(self, pins: int):
        if self.runner.busy():
            return
        r = QMessageBox.question(self, "Detect SPI flash",
                                 f"Put the {pins}-pin 25-series SPI flash in the socket at the lever end, pin 1 toward "
                                 "the lever, and close the lever.\n\nReady?", QMessageBox.Yes | QMessageBox.Cancel)
        if r != QMessageBox.Yes:
            return
        self._start(f"Detecting {pins}-pin SPI flash…", [Step("Auto-detect", ["-a", str(pins)], allow_fail=True)],
                    self._spi_done)

    def _spi_done(self, ok, steps):
        out = steps[0].output
        m = re.search(r"Autodetecting device \(ID:0x([0-9A-Fa-f]+)\)", out)
        found = [ln.strip() for ln in out.splitlines() if self.db.get(ln.strip())]
        if not found:
            self.status(("ID 0x" + m.group(1) + ": no matching device in the chip list" if m else
                         "No SPI flash answered: check it's seated and the right way round"), "bad")
            return
        choice = found[0]
        if len(found) > 1:
            choice, ok2 = QInputDialog.getItem(self, "SPI flash detected",
                                               f"ID 0x{m.group(1) if m else '?'} matches these devices:", found, 0, False)
            if not ok2:
                return
        self.chip_maybe_in_socket = False          # it's the chip that's in there now
        self.set_device(self.db.get(choice), ask_remove=False)
        self.status(f"Detected {choice} (ID 0x{m.group(1) if m else '?'})", "ok")

    # ---------------------------------------------------------------- projects
    def save_project(self):
        if not self.dev:
            return
        import base64, json
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", self.dev.base)
        path, _ = QFileDialog.getSaveFileName(self, "Save project", os.path.join(
            self.settings.value("last_dir", os.path.expanduser("~")), name + ".tl866"), "TL866 project (*.tl866)")
        if not path:
            return
        proj = {"app": "tl866-gui", "version": 1, "device": self.dev.name,
                "code": base64.b64encode(bytes(self.buf.code)).decode(),
                "data": base64.b64encode(bytes(self.buf.data)).decode(),
                "config": self.buf.config, "jedec": self.jed_text, "source": self.buf.loaded_from,
                "options": {"check_id": self.opt_checkid.isChecked(), "read_twice": self.opt_twice.isChecked(),
                            "icsp": self.rb_icsp.isChecked(), "icsp_vcc": self.icsp_vcc.isChecked()}}
        open(path, "w").write(json.dumps(proj, indent=1))
        self._add_recent(path)
        self.status(f"Project saved: {path}", "ok")

    def open_project(self, path: str | None = None):
        import base64, json
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open project", self.settings.value("last_dir", os.path.expanduser("~")),
                                                  "TL866 project (*.tl866)")
        if not path:
            return
        try:
            proj = json.load(open(path))
            d = self.db.get(proj["device"])
        except Exception as e:
            QMessageBox.critical(self, "Open project", f"Couldn't read the project: {e}")
            return
        if not d:
            QMessageBox.critical(self, "Open project", f"Device {proj.get('device')} isn't in minipro's chip list.")
            return
        self.set_device(d)
        if self.dev is not d:
            return
        code, data = base64.b64decode(proj.get("code", "")), base64.b64decode(proj.get("data", ""))
        self.buf.code[: len(code)] = code[: len(self.buf.code)]
        self.buf.data[: len(data)] = data[: len(self.buf.data)]
        self.buf.config.update({k: int(v) for k, v in (proj.get("config") or {}).items()})
        self.jed_text = proj.get("jedec")
        self.buf.loaded_from = path
        o = proj.get("options", {})
        self.opt_checkid.setChecked(o.get("check_id", True))
        self.opt_twice.setChecked(o.get("read_twice", True))
        (self.rb_icsp if o.get("icsp") else self.rb_zif).setChecked(True)
        self.icsp_vcc.setChecked(o.get("icsp_vcc", True))
        self.cfg_dirty = bool(proj.get("config"))
        self._add_recent(path)
        self._refresh_all()
        self.status(f"Project opened: {os.path.basename(path)} · {d.base}", "ok")

    # ---------------------------------------------------------------- help
    def show_help(self, doc: str = "README.md", title: str = "Help"):
        from PySide6.QtWidgets import QTextBrowser
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        places = ((os.path.join(here, "README.md"), "/app/share/doc/tl866gui/README.md") if doc == "README.md" else
                  (os.path.join(here, "docs", doc), "/app/share/doc/tl866gui/" + doc))
        p = next((x for x in places if os.path.exists(x)), None)
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        lay = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        text = open(p).read() if p else f"{doc} not found."
        # the README's screenshots are for the GitHub page; they aren't shipped with the app
        text = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("!["))
        # parts marked github-only (links to pages that aren't shipped with the app)
        text = re.sub(r"<!-- github-only -->.*?<!-- /github-only -->", "", text, flags=re.S)
        # links to the pages in the Help menu: plain text here
        text = re.sub(r"\[([^\]]+)\]\(docs/(EPROM-ADAPTERS|EXTRA-LOGIC-TESTS)\.md[^)]*\)", r"\1", text)
        # links within a page: Qt's Markdown gives headings no anchors, so plain text here
        text = re.sub(r"\[([^\]]+)\]\(#[^)]*\)", r"\1", text)
        # other docs pages aren't shipped with the app: their links open the page on GitHub
        text = re.sub(r"\]\(docs/", "](https://github.com/hobbywerks/tl866-gui/blob/main/docs/", text)
        tb.setMarkdown(text)
        lay.addWidget(tb)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.resize(760, 640)
        dlg.exec()

    def clear_buffer(self):
        if not self.dev:
            return
        fresh = Buffer(self.dev, self.db.config_for(self.dev), osccal=self.buf.osccal)
        if (self.buf.code, self.buf.data, self.buf.config) != (fresh.code, fresh.data, fresh.config):
            # it clears everything, not just the tab you're on: ask before throwing work away
            r = ask(self, "Clear the buffer",
                    "Clear the whole buffer? The code and data are set to blank and the config to the "
                    "chip's defaults.",
                    [("clear", "Clear buffer"), ("cancel", "Cancel")], default="cancel")
            if r != "clear":
                return
        self.buf = fresh
        self._refresh_all()
        self.status("Buffer cleared to blank", "ok")

    def not_yet(self):
        QMessageBox.information(self, "Not yet", "Program and Erase come in the next version, together with "
                                "confirmations that name what will be lost and automatic OSCCAL backup/restore.")

    # ============================================================ misc
    def log(self, text: str):
        self.logbox.appendPlainText(text)

    def status(self, text: str, level: str = ""):
        self.status_line.setText(text)
        col = {"ok": "#2e9a46", "bad": "#d0392b", "busy": "#3d7fe0"}.get(level)
        # no colour = follow the theme (so it stays readable after a light/dark switch)
        self.status_line.setStyleSheet(f"color: {col};" if col else "")

    def _open_url(self, url: str):
        """Opens the page in the user's web browser (the app itself never goes online)."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(self, APP, f"Couldn't open a web browser. The address is:\n\n{url}")

    def _chip_counts(self):
        """Devices (not logic ICs) in each model's chip list, as the picker offers them. Loads each list
        once (from its cache after the first time) and keeps the counts for this session."""
        if getattr(self, "_counts", None) is None or self._counts[0] != self.db.infoic:
            counts = {}
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                for m in MODELS:
                    db = self.db if m == self.model else Database(self.db.share_dir, m)
                    counts[m] = sum(1 for d in db.devices if not d.is_logic)
            except Exception as e:                      # a list that won't load: show the others
                self.log(f"Couldn't count a chip list: {e}")
            finally:
                QApplication.restoreOverrideCursor()
            self._counts = (self.db.infoic, counts)
        return self._counts[1]

    def about(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        n_logic = sum(1 for d in self.db.devices if d.is_logic)
        counts = self._chip_counts()
        per_model = "".join(
            f"<tr><td>{'<b>' if m == self.model else ''}{model_name(m)}{'</b>' if m == self.model else ''}"
            f"&nbsp;&nbsp;</td><td align='right'>{'<b>' if m == self.model else ''}"
            f"{counts[m]:,}{'</b>' if m == self.model else ''}</td></tr>" for m in MODELS if m in counts)
        logic = os.path.join(os.path.dirname(self.db.infoic), "logicic.xml")

        def link(path):
            return f'<a href="chiplist:{os.path.basename(path)}">{os.path.basename(path)}</a>'
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP}")
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<h3>{APP} {__version__}</h3>"
            "A Linux front end for the TL866A/CS, TL866II+, T48, T56 and T76 programmers, built on the open-source "
            f'<a href="https://gitlab.com/DavidGriffith/minipro">minipro</a> '
            f"{getattr(self, 'minipro_version', '?')}.<br>"
            f"Programmer: {self.programmer or 'not connected'}<br><br>"
            f'Project page: <a href="{PROJECT_URL}">{PROJECT_URL.split("//")[1]}</a><br>'
            f'Questions, problems and chip suggestions: <a href="{PROJECT_URL}/issues">Issues page</a><br><br>'
            f"Chip list: {link(self.db.infoic)}, with a section for each programmer. Devices for each "
            f"(the one in use in bold):<table style='margin-left:12px'>{per_model}</table>"
            + (f"Logic ICs: {link(logic)} ({n_logic:,} logic ICs)<br>" if os.path.exists(logic) else "")
            + f'<br>GPL-3.0-or-later. Updates are released as Flatpak bundles on the '
              f'<a href="{PROJECT_URL}/releases">Releases page</a>.'
            + "<p><small>All manufacturer names and logos shown in this application are trademarks of "
              "their respective owners. They are used only to identify the manufacturers of supported "
              "devices, and their use does not imply any affiliation with or endorsement by those "
              "companies. If you own one of these marks and would like it removed, please "
              f'<a href="{PROJECT_URL}/issues">open an issue on this '
              "repository</a> and it will be removed promptly.</small></p>")
        for lab in box.findChildren(QLabel):
            lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
            lab.setOpenExternalLinks(False)
            lab.linkActivated.connect(lambda url: self.show_chip_list(5 if "logicic" in url else None)
                                      if url.startswith("chiplist:") else QDesktopServices.openUrl(QUrl(url)))
        if not self.windowIcon().isNull():
            box.setIconPixmap(self.windowIcon().pixmap(64, 64))
        box.exec()

    def changeEvent(self, e):
        from PySide6.QtCore import QEvent
        if e.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange) and hasattr(self, "_icon_actions"):
            for a, name in self._icon_actions:       # light/dark switch: redraw in the new colours
                a.setIcon(make_icon(name, self.palette()))
        super().changeEvent(e)

    def closeEvent(self, e):
        if self.runner.busy():
            QMessageBox.warning(self, "Busy", "Wait for the current operation to finish (or Cancel it) first.")
            e.ignore()
            return
        self.settings.setValue("main/geometry", self.saveGeometry())
        self.settings.setValue("main/state", self.saveState())
        super().closeEvent(e)
