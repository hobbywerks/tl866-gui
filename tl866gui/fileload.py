"""Load options: asked after a file is chosen with Open. File format, the memory area it goes
into, which bytes of the file to take (all of them, or every 2nd or 4th byte, for images split
across 8-bit chips on a 16- or 32-bit board), file offset, length, buffer address, and what to do
with the rest of the buffer first."""
from __future__ import annotations

import os

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QRadioButton, QVBoxLayout)

from . import formats

# key, label, group size, byte positions taken from each group
MODES = [
    ("all", "The whole file", 1, (0,)),
    ("even", "Even bytes only (0, 2, 4 …): every 2nd byte", 2, (0,)),
    ("odd", "Odd bytes only (1, 3, 5 …): every 2nd byte", 2, (1,)),
    ("w01", "Bytes 0–1 of every 4: one 16-bit half of each 32-bit word", 4, (0, 1)),
    ("w23", "Bytes 2–3 of every 4: the other 16-bit half", 4, (2, 3)),
    ("b0", "Byte 0 of every 4", 4, (0,)),
    ("b1", "Byte 1 of every 4", 4, (1,)),
    ("b2", "Byte 2 of every 4", 4, (2,)),
    ("b3", "Byte 3 of every 4", 4, (3,)),
]
MODE = {m[0]: m for m in MODES}

CLEARS = [("blank", "Fill it with the blank value ({blank})"), ("00", "Fill it with 00"),
          ("ff", "Fill it with FF"), ("keep", "Leave it as it is")]


def extract(data: bytes, mode: str) -> bytes:
    """The bytes a load mode takes from data (a partial group at the end is dropped)."""
    _key, _label, size, take = MODE[mode]
    if size == 1:
        return bytes(data)
    n = len(data) // size
    data = data[:n * size]
    out = bytearray(n * len(take))
    for j, pos in enumerate(take):
        out[j::len(take)] = data[pos::size]
    return bytes(out)


def _hex(t: str) -> int:
    t = t.strip().lower().replace("0x", "")
    return int(t, 16) if t else 0


class FileLoadOptions(QDialog):
    def __init__(self, path: str, dev, region: str, parent=None, banked_bin_check: bool = False):
        """region: 'code' or 'data', preselected. banked_bin_check: the byte order of a binary file
        is checked after this dialog (27C400…27C322), so no swap box for binaries."""
        super().__init__(parent)
        self.path, self.dev = path, dev
        self.settings = QSettings()
        self.banked_bin_check = banked_bin_check
        self.setWindowTitle("Load options")
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{os.path.basename(path)}</b>")
        head.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(head)

        row = QHBoxLayout()
        g = QGroupBox("File format")
        gl = QVBoxLayout(g)
        self.fmt = QButtonGroup(self)
        detected = formats.detect(path)
        for i, (key, label) in enumerate((("bin", "Binary"), ("ihex", "Intel HEX"), ("srec", "Motorola S-record"))):
            rb = QRadioButton(label + (" (detected)" if key == detected else ""))
            rb.setProperty("key", key)
            rb.setChecked(key == detected)
            self.fmt.addButton(rb, i)
            gl.addWidget(rb)
        self.fmt.idClicked.connect(lambda _: self._update())
        row.addWidget(g)
        g = QGroupBox("Load into")
        gl = QVBoxLayout(g)
        self.rb_code = QRadioButton("Code memory")
        self.rb_data = QRadioButton("Data memory (EEPROM)")
        gl.addWidget(self.rb_code)
        gl.addWidget(self.rb_data)
        has_data = bool(dev.data_size) and dev.type != 3
        self.rb_data.setVisible(has_data)
        (self.rb_data if region == "data" and has_data else self.rb_code).setChecked(True)
        self.rb_code.toggled.connect(lambda _: self._update())
        gl.addStretch(1)
        row.addWidget(g)
        lay.addLayout(row)

        g = QGroupBox("What to load")
        f = QFormLayout(g)
        self.mode = QComboBox()
        for key, label, _s, _t in MODES:
            self.mode.addItem(label, key)
        self.mode.currentIndexChanged.connect(lambda _: self._update())
        box = QVBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.mode)
        note = QLabel("<small>For a program split across 8-bit chips on a 16- or 32-bit board. On "
                      "little-endian CPUs the even bytes are the low bytes; on 68000 boards they're the "
                      "high bytes (D8–D15).</small>")
        note.setWordWrap(True)
        box.addWidget(note)
        f.addRow("Bytes", box)
        self.form = f
        self.offset = QLineEdit("0")
        self.offset.textChanged.connect(lambda _: self._update())
        f.addRow("Start at file offset (hex)", self.offset)
        self.length = QLineEdit()
        self.length.setPlaceholderText("to the end of the file")
        self.length.textChanged.connect(lambda _: self._update())
        f.addRow("Bytes to read from the file (hex)", self.length)
        self.bufaddr = QLineEdit("0")
        self.bufaddr.textChanged.connect(lambda _: self._update())
        f.addRow("Put it at buffer address (hex)", self.bufaddr)
        self.word_addr = QCheckBox("Record addresses count 16-bit words, not bytes")
        self.word_addr.setToolTip("Some tools address a 16-bit image by word: record address N means bytes 2N and 2N+1.")
        self.word_addr.setChecked(self._guess_word_addr())
        self.word_addr.toggled.connect(lambda _: self._update())
        f.addRow("", self.word_addr)
        self.swap = QCheckBox("Swap the bytes of each 16-bit word (image stored high byte first)")
        self.swap.setChecked(self.settings.value("wordfile/swap", False, type=bool))
        f.addRow("", self.swap)
        self.info = QLabel()
        self.info.setWordWrap(True)
        f.addRow("", self.info)
        lay.addWidget(g)

        g = QGroupBox("The rest of the buffer, before loading")
        gl = QVBoxLayout(g)
        self.clear = QComboBox()
        blank = "FF 3F per word" if dev.word_mode else "FF"
        for key, label in CLEARS:
            if key == "ff" and not dev.word_mode:   # the blank value is FF anyway; only PICs differ (FF 3F)
                continue
            self.clear.addItem(label.format(blank=blank), key)
        saved = self.settings.value("load/clear", "blank")
        i = self.clear.findData("blank" if saved == "ff" and not dev.word_mode else saved)
        self.clear.setCurrentIndex(max(0, i))
        gl.addWidget(self.clear)
        lay.addWidget(g)

        self.error = QLabel()
        self.error.setStyleSheet("color: #d0392b;")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._image_len = {}
        self._update()
        self.resize(max(560, self.sizeHint().width()), self.sizeHint().height())

    # ---- helpers
    def _kind(self) -> str:
        return self.fmt.checkedButton().property("key")

    def _guess_word_addr(self) -> bool:
        """For 16-bit chips: word addresses if byte addresses would fill only the first half."""
        saved = self.settings.value("wordfile/word_addr", False, type=bool)
        if not self.dev.wide16 or formats.detect(self.path) == "bin":
            return saved
        try:
            span = formats.record_span(self.path)
        except (ValueError, OSError):
            return saved
        if not span:
            return saved
        as_b, as_w = span
        size = self.dev.code_size
        if as_b < size <= as_w:
            return False
        if as_b < size * 3 // 4 <= as_w < size:
            return True
        return saved

    def _file_len(self) -> int | None:
        key = (self._kind(), self.word_addr.isChecked())
        if key not in self._image_len:
            try:
                self._image_len[key] = (os.path.getsize(self.path) if key[0] == "bin" else
                                        len(formats.read_image(self.path, key[1], key[0])))
            except (ValueError, OSError):
                self._image_len[key] = None
        return self._image_len[key]

    def _region_size(self) -> int:
        return self.dev.data_size if self.rb_data.isChecked() else self.dev.code_size

    def _update(self):
        rec = self._kind() != "bin"
        wide = self.dev.wide16 and self.rb_code.isChecked()
        self.form.setRowVisible(self.word_addr, wide and rec)
        self.form.setRowVisible(self.swap, wide and not (self.banked_bin_check and not rec))
        self.error.setText("")
        n = self._file_len()
        if n is None:
            self.info.setText("This file can't be read as " +
                              {"ihex": "Intel HEX", "srec": "an S-record file", "bin": "binary"}[self._kind()] + ".")
            return
        try:
            off, ba = _hex(self.offset.text()), _hex(self.bufaddr.text())
            ln = _hex(self.length.text()) if self.length.text().strip() else None
        except ValueError:
            self.info.setText("")
            return
        _k, _l, size, take = MODE[self.mode.currentData()]
        span = max(0, n - off) if ln is None else min(ln, max(0, n - off))
        avail = span // size * len(take)
        room = max(0, self._region_size() - ba)
        k = min(avail, room)
        txt = f"The file holds 0x{n:X} bytes. This reads 0x{span:X} of them"
        if avail != span:
            txt += f", which give 0x{avail:X} bytes to load"
        if k:
            txt += f", into buffer 0x{ba:X}–0x{ba + k - 1:X} (of 0x{self._region_size():X})"
        if avail > room:
            txt += f"; 0x{avail - room:X} bytes don't fit and are left out"
        self.info.setText(txt + ".")

    def _ok(self):
        try:
            v = self.values()
        except ValueError as e:
            self.error.setText(str(e))
            return
        if self._file_len() is None:
            self.error.setText("Choose the file's real format.")
            return
        self.settings.setValue("load/clear", v["clear"])
        if self.swap.isVisibleTo(self):
            self.settings.setValue("wordfile/swap", v["swap"])
        if self.word_addr.isVisibleTo(self):
            self.settings.setValue("wordfile/word_addr", v["word_addr"])
        self.accept()

    def values(self) -> dict:
        try:
            off, ba = _hex(self.offset.text()), _hex(self.bufaddr.text())
            ln = _hex(self.length.text()) if self.length.text().strip() else None
        except ValueError:
            raise ValueError("The offset, length and buffer address are hex numbers, e.g. 8000.")
        if ln == 0:
            raise ValueError("The length is 0: leave it empty to read to the end of the file.")
        if ba >= self._region_size():
            raise ValueError(f"The buffer address is past the end of this memory (0x{self._region_size():X} bytes).")
        n = self._file_len()
        if n is not None and off >= n:
            raise ValueError(f"The file offset is past the end of the file (0x{n:X} bytes).")
        return {"kind": self._kind(), "region": "data" if self.rb_data.isChecked() else "code",
                "mode": self.mode.currentData(), "offset": off, "length": ln, "bufaddr": ba,
                "word_addr": self.word_addr.isVisibleTo(self) and self.word_addr.isChecked(),
                "swap": self.swap.isVisibleTo(self) and self.swap.isChecked(), "clear": self.clear.currentData()}

    def plain(self, v: dict) -> bool:
        """A whole record file into code memory from the start: loaded by Buffer.load, which also
        places config words and EEPROM data found in the file."""
        return (v["kind"] != "bin" and v["mode"] == "all" and v["offset"] == 0 and v["bufaddr"] == 0
                and v["length"] is None and v["region"] == "code")
