"""Load part of a big image into the buffer, or save the buffer into part of a file.

Made for EPROM adapters such as the 27C160/27C322 -> 27C4096 boards, where the
big chip is programmed one 27C4096-sized chunk at a time and jumpers set the
extra address lines.
"""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QSettings

from . import formats
from .formats import swap16
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QSpinBox,
                               QVBoxLayout, QWidget)


FILE_FILTER = ("Binary, Intel HEX or S-record (*.bin *.rom *.img *.hex *.ihex *.ihx "
               "*.s19 *.s28 *.s37 *.srec *.mot *.mhx *.s *.sx *.s1 *.s2 *.s3 *.exo)")


def _hex(v: int) -> str:
    return f"{v:X}"


def _int(t: str) -> int:
    t = t.strip().lower().replace("0x", "")
    return int(t, 16) if t else 0


class PartDialog(QDialog):
    def __init__(self, dev, buf_size: int, mode: str, parent=None, start_dir: str = ""):
        super().__init__(parent)
        self.mode = mode
        self.dev = dev
        self.buf_size = buf_size
        self.settings = QSettings()
        self.setWindowTitle("Open part of a file" if mode == "open" else "Save into part of a file")
        f = QFormLayout(self)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.path = QLineEdit(self.settings.value("parts/last_file", ""))
        browse = QPushButton("Browse…")
        browse.clicked.connect(lambda: self._browse(start_dir))
        rl.addWidget(self.path, 1)
        rl.addWidget(browse)
        f.addRow("File", row)
        self.size_lbl = QLabel()
        f.addRow("", self.size_lbl)
        self.chunk_size = QLineEdit(_hex(buf_size))
        f.addRow("Chunk size (hex bytes)", self.chunk_size)
        self.chunk = QSpinBox()
        self.chunk.setRange(0, 4095)
        f.addRow("Chunk number", self.chunk)
        self.jumpers = QLabel()
        self.jumpers.setWordWrap(True)
        f.addRow("", self.jumpers)
        self.offset = QLineEdit("0")
        f.addRow("File offset (hex)", self.offset)
        self.length = QLineEdit(_hex(buf_size))
        f.addRow("Length (hex bytes)", self.length)
        self.bufaddr = QLineEdit("0")
        f.addRow("Buffer address (hex)", self.bufaddr)
        self.word_addr = QCheckBox("HEX/S-record addresses are 16-bit word addresses")
        self.word_addr.setToolTip("Some tools address a 16-bit image by word: record address N means bytes 2N and 2N+1.")
        self.word_addr.setChecked(self.settings.value("parts/word_addr", False, type=bool))
        self.word_addr.toggled.connect(self._file_info)
        f.addRow("", self.word_addr)
        self.swap = QCheckBox("Swap the bytes of each 16-bit word (big-endian image)")
        self.swap.setChecked(self.settings.value("parts/swap", False, type=bool))
        f.addRow("", self.swap)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.error = QLabel()
        self.error.setStyleSheet("color: #d0392b;")
        f.addRow(self.error)
        self.chunk.valueChanged.connect(self._from_chunk)
        self.chunk_size.editingFinished.connect(self._from_chunk)
        self.path.editingFinished.connect(self._file_info)
        self._file_info()
        self._from_chunk()
        self.resize(560, self.sizeHint().height())

    # 16-bit parts: 40/42-pin EPROMs such as the 27C4096 (word-wide)
    def _wide(self) -> bool:
        return self.dev is not None and self.dev.pins >= 40

    def _browse(self, start_dir):
        d = os.path.dirname(self.path.text()) or start_dir
        if self.mode == "open":
            p, _ = QFileDialog.getOpenFileName(self, "Image file", d, FILE_FILTER + ";;All files (*)")
        else:
            p, _ = QFileDialog.getSaveFileName(self, "Image file", d, "Binary (*.bin);;All files (*)", options=QFileDialog.DontConfirmOverwrite)
        if p:
            self.path.setText(p)
            self._file_info()

    def _file_info(self):
        p = self.path.text().strip()
        if p and os.path.isfile(p):
            kind = formats.detect(p)
            self.word_addr.setEnabled(self.mode == "open" and kind != "bin")
            try:
                n = len(formats.read_image(p, self.word_addr.isChecked())) if kind != "bin" else os.path.getsize(p)
            except ValueError as e:
                self.size_lbl.setText(f"Can't read this file: {e}")
                return
            cs = max(1, _int(self.chunk_size.text()) or self.buf_size)
            kind = {"ihex": "Intel HEX, decoded to ", "srec": "S-record, decoded to "}.get(kind, "")
            self.size_lbl.setText(f"{kind}{n:,} bytes (0x{n:X}) = {n / cs:g} chunk(s) of 0x{cs:X}")
            self.chunk.setMaximum(max(0, math.ceil(n / cs) - 1) if self.mode == "open" else 4095)
        else:
            self.size_lbl.setText("" if self.mode == "save" else "File not found")

    def _from_chunk(self):
        cs = _int(self.chunk_size.text()) or self.buf_size
        n = self.chunk.value()
        self.offset.setText(_hex(n * cs))
        self.length.setText(_hex(min(cs, self.buf_size)))
        # which extra address lines the adapter jumpers must set for this chunk
        words = self.buf_size // 2 if self._wide() else self.buf_size
        first = int(math.log2(words)) if words and words & (words - 1) == 0 else None
        if first is not None and cs == self.buf_size:
            bits = [f"A{first + i} = {'1 (on)' if (n >> i) & 1 else '0 (off)'}" for i in range(max(3, n.bit_length()))]
            self.jumpers.setText("Adapter address jumpers for this chunk: " + ", ".join(bits))
        else:
            self.jumpers.setText("")
        self._file_info()

    def _ok(self):
        try:
            self.values()
        except ValueError as e:
            self.error.setText(str(e))
            return
        self.settings.setValue("parts/last_file", self.path.text().strip())
        self.settings.setValue("parts/swap", self.swap.isChecked())
        self.settings.setValue("parts/word_addr", self.word_addr.isChecked())
        self.accept()

    def values(self) -> dict:
        p = self.path.text().strip()
        if not p:
            raise ValueError("Choose a file.")
        if self.mode == "open" and not os.path.isfile(p):
            raise ValueError("That file doesn't exist.")
        if self.mode == "save" and (p.lower().endswith(formats.HEX_EXT + formats.SREC_EXT)
                                    or (os.path.isfile(p) and formats.detect(p) != "bin")):
            raise ValueError("Save into part of a file writes binary files only. Pick a .bin file.")
        off, ln, ba = _int(self.offset.text()), _int(self.length.text()), _int(self.bufaddr.text())
        if ba >= self.buf_size:
            raise ValueError(f"Buffer address is past the end of the chip (0x{self.buf_size:X} bytes).")
        if self.swap.isChecked() and (ln % 2 or off % 2 or ba % 2):
            raise ValueError("Byte swapping needs even offsets and lengths.")
        return {"path": p, "offset": off, "length": min(ln, self.buf_size - ba), "bufaddr": ba,
                "swap": self.swap.isChecked(), "chunk": self.chunk.value(),
                "word_addr": self.word_addr.isChecked() and self.word_addr.isEnabled()}


def load_part(buf: bytearray, v: dict) -> tuple[int, str]:
    if formats.detect(v["path"]) != "bin":
        img = formats.read_image(v["path"], v.get("word_addr", False))
        blob = img[v["offset"]: v["offset"] + v["length"]]
    else:
        with open(v["path"], "rb") as f:
            f.seek(v["offset"])
            blob = f.read(v["length"])
    if v["swap"]:
        blob = swap16(blob[: len(blob) // 2 * 2])
    buf[v["bufaddr"]: v["bufaddr"] + len(blob)] = blob
    note = ""
    if len(blob) < v["length"]:
        note = f" (the file ended early: only {len(blob)} bytes)"
    return len(blob), note


def save_part(buf: bytearray, v: dict) -> int:
    blob = bytes(buf[v["bufaddr"]: v["bufaddr"] + v["length"]])
    if v["swap"]:
        blob = swap16(blob)
    data = bytearray(open(v["path"], "rb").read()) if os.path.exists(v["path"]) else bytearray()
    end = v["offset"] + len(blob)
    if len(data) < end:
        data += b"\xff" * (end - len(data))
    data[v["offset"]: end] = blob
    with open(v["path"], "wb") as f:
        f.write(data)
    return len(blob)


class WordFileOptions(QDialog):
    """Asked when a HEX/S-record file is opened or saved for a 16-bit (word-wide) chip."""

    def __init__(self, path: str, chip_bytes: int, mode: str, parent=None):
        super().__init__(parent)
        self.settings = QSettings()
        self.setWindowTitle("16-bit file layout")
        v = QVBoxLayout(self)
        name = os.path.basename(path)
        kind = "S-record" if formats.detect(path) == "srec" or path.lower().endswith(formats.SREC_EXT) else "Intel HEX"
        lead = (f"This chip is 16 bits wide. How are the addresses in {name} ({kind}) counted?"
                if mode == "open" else f"This chip is 16 bits wide. How should {name} ({kind}) count addresses?")
        t = QLabel(lead)
        t.setWordWrap(True)
        v.addWidget(t)
        self.byte = QRadioButton("Byte addresses (most tools; one address per byte)")
        self.word = QRadioButton("Word addresses (one address per 16-bit word)")
        g = QButtonGroup(self)
        g.addButton(self.byte)
        g.addButton(self.word)
        (self.word if self.settings.value("wordfile/word_addr", False, type=bool) else self.byte).setChecked(True)
        v.addWidget(self.byte)
        v.addWidget(self.word)
        if mode == "open":
            try:
                span = formats.record_span(path)
            except ValueError:
                span = None
            if span:
                as_b, as_w = span
                txt = (f"Read as byte addresses the data ends at 0x{as_b:X}; read as word addresses it ends at "
                       f"0x{as_w:X}. The chip holds 0x{chip_bytes:X} bytes.")
                if as_b < chip_bytes <= as_w:
                    txt += " Only byte addresses fit."
                    self.byte.setChecked(True)
                elif as_b < chip_bytes * 3 // 4 <= as_w < chip_bytes:
                    txt += " Byte addresses would fill only the first half of the chip, so word addresses look likely."
                    self.word.setChecked(True)
                elif as_b >= chip_bytes:
                    txt += " The file is bigger than the chip either way (use Open part of a file for big images)."
                hint = QLabel(txt)
                hint.setWordWrap(True)
                v.addWidget(hint)
        self.swap = QCheckBox("Swap the bytes of each word (image stored high byte first)")
        self.swap.setChecked(self.settings.value("wordfile/swap", False, type=bool))
        v.addWidget(self.swap)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _ok(self):
        self.settings.setValue("wordfile/word_addr", self.word.isChecked())
        self.settings.setValue("wordfile/swap", self.swap.isChecked())
        self.accept()

    def values(self) -> tuple[bool, bool]:
        return self.word.isChecked(), self.swap.isChecked()
