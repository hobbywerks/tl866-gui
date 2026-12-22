"""Editable config panels: plain-language controls for known chips, raw hex for all."""
from __future__ import annotations

import re

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit,
                               QVBoxLayout, QWidget)

from .panels import PIC12F6_FOSC

AVR_MEGA = re.compile(r"ATMEGA(48|88|168|328)P?(A|PA|PB)?$")


def avr_layout(base: str) -> dict:
    """Where the ATmega48/88/168/328 keep their settings (they differ, datasheet section 28.2):
    "bod": the fuse with BODLEVEL in bits 2:0; "boot": the fuse with BOOTSZ in bits 2:1 and
    BOOTRST in bit 0 (None on the 48, which has no boot section); "selfprg": the fuse with
    SELFPRGEN in bit 0 (48 only); "bootsz": the boot section sizes for BOOTSZ 00, 01, 10, 11."""
    fam = AVR_MEGA.match(base.upper()).group(1)
    if fam == "328":
        return {"bod": "efuse", "boot": "hfuse", "selfprg": None,
                "bootsz": ["2048 words (4 KB)", "1024 words (2 KB)", "512 words (1 KB)", "256 words (512 B)"]}
    if fam == "48":
        return {"bod": "hfuse", "boot": None, "selfprg": "efuse", "bootsz": []}
    return {"bod": "hfuse", "boot": "efuse", "selfprg": None,          # 88 and 168
            "bootsz": ["1024 words (2 KB)", "512 words (1 KB)", "256 words (512 B)", "128 words (256 B)"]}


def lockout_warnings(dev, vals: dict[str, int]) -> list[str]:
    """Settings that make the chip hard or impossible to read or reprogram."""
    w = []
    b = dev.base.upper()
    if b in ("PIC12F629", "PIC12F675") and "word1" in vals:
        v = vals["word1"]
        if not v & 0x80:
            w.append("Code protection ON: the program will read back as zeros. Only a full erase removes it.")
        if not v & 0x100:
            w.append("EEPROM protection ON: the data memory will read back as zeros.")
        if not v & 0x20:
            w.append("MCLR off (GP3 is an input): fine in the TL866 socket, but some in-circuit programmers can't get in.")
    if b.startswith("PIC16F628") and "word1" in vals and vals["word1"] & 0x80:
        w.append("Low-voltage programming (LVP) is ON: RB4 becomes PGM and can't be used as I/O.")
    if AVR_MEGA.match(b):
        hf = vals.get("hfuse", 0xFF)
        if not hf & 0x80:
            w.append("RSTDISBL: the reset pin becomes an I/O pin. ISP and Arduino uploads stop working; "
                     "only high-voltage programming (like this socket) can undo it.")
        if not hf & 0x40:
            w.append("DWEN (debugWIRE) ON: ISP stops working until debugWIRE is switched off.")
        if hf & 0x20:
            w.append("SPIEN off: serial (ISP) programming disabled.")
        lf = vals.get("lfuse", 0xFF)
        if (lf & 0x0F) == 0x00:
            w.append("External clock selected: without a clock signal on XTAL1 the chip won't respond to ISP.")
        bod = vals.get(avr_layout(b)["bod"], 0xFF) & 7
        if bod < 4:
            w.append(f"Brown-out level is a reserved value (BODLEVEL = {bod:03b}). Choose a brown-out level "
                     "before programming the config.")
        if "lock" in vals and (vals["lock"] & 3) == 1:
            w.append("Lock bits are a reserved value (LB = 01). Choose a lock setting before programming the config.")
        elif "lock" in vals and (vals["lock"] & 3) != 3:
            w.append("Lock bits set: the flash can't be read or rewritten until the whole chip is erased.")
    return w


class ConfigEditor(QWidget):
    changed = Signal()

    def __init__(self, dev, cfg, vals: dict[str, int], parent=None):
        super().__init__(parent)
        self.dev, self.cfg, self.vals = dev, cfg, vals
        self._sync = False
        lay = QVBoxLayout(self)
        b = dev.base.upper()
        self.friendly = None
        if b in ("PIC12F629", "PIC12F675") and "word1" in vals:
            self.friendly = self._pic12f6()
        elif AVR_MEGA.match(b) and "lfuse" in vals:
            self.friendly = self._avr_mega()
        if self.friendly:
            lay.addWidget(self.friendly)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)
        raw = QGroupBox("Raw values (hex), as minipro writes them")
        f = QFormLayout(raw)
        self.raw_edits = {}
        wide = 4 if dev.word_mode else 2
        for k in vals:
            e = QLineEdit()
            e.setMaxLength(wide)
            e.setInputMask(">" + "H" * wide)
            e.editingFinished.connect(lambda k=k, e=e: self._raw_changed(k, e))
            f.addRow(k, e)
            self.raw_edits[k] = e
        lay.addWidget(raw)
        lay.addStretch(1)
        self.refresh()

    # ---- builders ----------------------------------------------------------
    def _pic12f6(self):
        box = QGroupBox("Settings")
        f = QFormLayout(box)
        self.p_osc = QComboBox()
        for i in range(8):
            self.p_osc.addItem(PIC12F6_FOSC[i], i)
        self.p_wdt = QCheckBox("Watchdog timer on")
        self.p_pwrt = QCheckBox("Power-up timer on")
        self.p_mclr = QCheckBox("GP3 is the MCLR reset pin (off = GP3 is an input)")
        self.p_bod = QCheckBox("Brown-out detect on")
        self.p_cp = QCheckBox("Code protection")
        self.p_cpd = QCheckBox("EEPROM protection")
        self.p_bg = QLabel()
        f.addRow("Oscillator", self.p_osc)
        for w in (self.p_wdt, self.p_pwrt, self.p_mclr, self.p_bod, self.p_cp, self.p_cpd):
            f.addRow("", w)
        f.addRow("Band-gap BG1:BG0", self.p_bg)
        self.p_osc.currentIndexChanged.connect(self._from_pic)
        for w in (self.p_wdt, self.p_pwrt, self.p_mclr, self.p_bod, self.p_cp, self.p_cpd):
            w.toggled.connect(self._from_pic)
        return box

    def _from_pic(self, *_):
        if self._sync:
            return
        v = self.vals["word1"] & ~0x1FF
        v |= self.p_osc.currentData()
        v |= 0x08 if self.p_wdt.isChecked() else 0
        v |= 0 if self.p_pwrt.isChecked() else 0x10        # /PWRTE: 0 = on
        v |= 0x20 if self.p_mclr.isChecked() else 0
        v |= 0x40 if self.p_bod.isChecked() else 0
        v |= 0 if self.p_cp.isChecked() else 0x80          # /CP: 0 = protected
        v |= 0 if self.p_cpd.isChecked() else 0x100
        self.vals["word1"] = v
        self.refresh()
        self.changed.emit()

    CLOCKS = [
        ("Internal 8 MHz RC", 0x22), ("Internal 128 kHz RC", 0x23), ("External clock on XTAL1", 0x20),
        ("Crystal 8–16 MHz, low power (Arduino)", 0x3F), ("Crystal, full swing", 0x37),
        ("Low-frequency crystal 32 kHz", 0x25),
    ]
    BOD = [("Off", 7), ("1.8 V", 6), ("2.7 V", 5), ("4.3 V", 4)]
    LOCKS = [("No lock", 3), ("Write-protect flash/EEPROM", 2), ("Read and write protect", 0)]

    def _avr_mega(self):
        self.lay = avr_layout(self.dev.base)
        box = QGroupBox("Settings")
        f = QFormLayout(box)
        self.a_clk = QComboBox()
        for name, v in self.CLOCKS:
            self.a_clk.addItem(name, v)
        self.a_clk.addItem("Other (set in raw values)", None)
        self.a_div8 = QCheckBox("Divide clock by 8 (CKDIV8)")
        self.a_ckout = QCheckBox("Clock output on PB0 (CKOUT)")
        self.a_bod = QComboBox()
        for name, v in self.BOD:
            self.a_bod.addItem(name, v)
        self.a_bod.addItem("Other (set in raw values)", None)
        self.a_eesave = QCheckBox("Keep EEPROM when the chip is erased (EESAVE)")
        self.a_wdton = QCheckBox("Watchdog always on (WDTON)")
        self.a_bootsz = QComboBox()
        for v, name in enumerate(self.lay["bootsz"]):
            self.a_bootsz.addItem(name, v)
        self.a_bootrst = QCheckBox("Start in the bootloader (BOOTRST)")
        self.a_selfprg = QCheckBox("Self-programming enabled (SELFPRGEN)")
        self.a_rst = QCheckBox("Disable the reset pin (RSTDISBL) ⚠")
        self.a_dwen = QCheckBox("debugWIRE on (DWEN) ⚠")
        self.a_spien = QCheckBox("Serial programming enabled (SPIEN)")
        self.a_lock = QComboBox()
        for name, v in self.LOCKS:
            self.a_lock.addItem(name, v)
        self.a_lock.addItem("Other (set in raw values)", None)
        f.addRow("Clock source", self.a_clk)
        f.addRow("", self.a_div8)
        f.addRow("", self.a_ckout)
        f.addRow("Brown-out level", self.a_bod)
        if self.lay["boot"]:
            f.addRow("Boot section", self.a_bootsz)
            f.addRow("", self.a_bootrst)
        if self.lay["selfprg"]:
            f.addRow("", self.a_selfprg)
        for w in (self.a_eesave, self.a_wdton, self.a_spien, self.a_rst, self.a_dwen):
            f.addRow("", w)
        if "lock" in self.vals:
            f.addRow("Lock bits", self.a_lock)
        for w in (self.a_clk, self.a_bod, self.a_bootsz, self.a_lock):
            w.currentIndexChanged.connect(self._from_avr)
        for w in (self.a_div8, self.a_ckout, self.a_eesave, self.a_wdton, self.a_bootrst, self.a_selfprg,
                  self.a_rst, self.a_dwen, self.a_spien):
            w.toggled.connect(self._from_avr)
        return box

    def _from_avr(self, *_):
        if self._sync:
            return
        lf, hf, ef = self.vals.get("lfuse", 0xFF), self.vals.get("hfuse", 0xFF), self.vals.get("efuse", 0xFF)
        clk = self.a_clk.currentData()
        if clk is not None:
            lf = (lf & 0xC0) | clk
        lf = (lf & ~0x80) | (0 if self.a_div8.isChecked() else 0x80)
        lf = (lf & ~0x40) | (0 if self.a_ckout.isChecked() else 0x40)
        hf = (hf & ~0x80) | (0 if self.a_rst.isChecked() else 0x80)
        hf = (hf & ~0x40) | (0 if self.a_dwen.isChecked() else 0x40)
        hf = (hf & ~0x20) | (0 if self.a_spien.isChecked() else 0x20)
        hf = (hf & ~0x10) | (0 if self.a_wdton.isChecked() else 0x10)
        hf = (hf & ~0x08) | (0 if self.a_eesave.isChecked() else 0x08)
        self.vals.update({k: v & 0xFF for k, v in (("lfuse", lf), ("hfuse", hf), ("efuse", ef)) if k in self.vals})
        lay = self.lay
        if lay["boot"]:
            v = self.vals.get(lay["boot"], 0xFF)
            v = (v & ~0x06) | (self.a_bootsz.currentData() << 1)
            self.vals[lay["boot"]] = (v & ~0x01) | (0 if self.a_bootrst.isChecked() else 0x01)
        if lay["selfprg"]:
            v = self.vals.get(lay["selfprg"], 0xFF)
            self.vals[lay["selfprg"]] = (v & ~0x01) | (0 if self.a_selfprg.isChecked() else 0x01)
        bod = self.a_bod.currentData()
        if bod is not None:                                 # "Other": leave BODLEVEL as it is
            self.vals[lay["bod"]] = (self.vals.get(lay["bod"], 0xFF) & ~0x07) | bod
        lock = self.a_lock.currentData()
        if "lock" in self.vals and lock is not None:        # "Other": leave the lock bits as they are
            self.vals["lock"] = (self.vals["lock"] & ~3) | lock
        self.refresh()
        self.changed.emit()

    # ---- sync ----------------------------------------------------------------
    def _raw_changed(self, k, e):
        t = e.text().strip()
        if not t:
            return
        v = int(t, 16)
        if v != self.vals.get(k):
            self.vals[k] = v
            self.refresh()
            self.changed.emit()

    def refresh(self):
        self._sync = True
        wide = 4 if self.dev.word_mode else 2
        for k, e in self.raw_edits.items():
            e.setText(f"{self.vals.get(k, 0):0{wide}X}")
        b = self.dev.base.upper()
        if self.friendly is not None and b in ("PIC12F629", "PIC12F675"):
            v = self.vals["word1"]
            self.p_osc.setCurrentIndex(v & 7)
            self.p_wdt.setChecked(bool(v & 0x08))
            self.p_pwrt.setChecked(not v & 0x10)
            self.p_mclr.setChecked(bool(v & 0x20))
            self.p_bod.setChecked(bool(v & 0x40))
            self.p_cp.setChecked(not v & 0x80)
            self.p_cpd.setChecked(not v & 0x100)
            self.p_bg.setText(f"{(v >> 13) & 1}{(v >> 12) & 1}  (factory calibration; the app always keeps the chip's own)")
        elif self.friendly is not None:
            lf, hf, ef = self.vals.get("lfuse", 0xFF), self.vals.get("hfuse", 0xFF), self.vals.get("efuse", 0xFF)
            i = self.a_clk.findData(lf & 0x3F)
            self.a_clk.setCurrentIndex(i if i >= 0 else self.a_clk.count() - 1)
            self.a_div8.setChecked(not lf & 0x80)
            self.a_ckout.setChecked(not lf & 0x40)
            self.a_rst.setChecked(not hf & 0x80)
            self.a_dwen.setChecked(not hf & 0x40)
            self.a_spien.setChecked(not hf & 0x20)
            self.a_wdton.setChecked(not hf & 0x10)
            self.a_eesave.setChecked(not hf & 0x08)
            lay = self.lay
            if lay["boot"]:
                v = self.vals.get(lay["boot"], 0xFF)
                self.a_bootsz.setCurrentIndex(self.a_bootsz.findData((v >> 1) & 3))
                self.a_bootrst.setChecked(not v & 0x01)
            if lay["selfprg"]:
                self.a_selfprg.setChecked(not self.vals.get(lay["selfprg"], 0xFF) & 0x01)
            # a value that isn't in the list (a reserved one) shows as "Other", never as a setting
            i = self.a_bod.findData(self.vals.get(lay["bod"], 0xFF) & 7)
            self.a_bod.setCurrentIndex(i if i >= 0 else self.a_bod.count() - 1)
            if "lock" in self.vals:
                i = self.a_lock.findData(self.vals["lock"] & 3)
                self.a_lock.setCurrentIndex(i if i >= 0 else self.a_lock.count() - 1)
        ws = lockout_warnings(self.dev, self.vals)
        self.warn.setText("".join(f"<p style='color:#c33'><b>⚠</b> {w}</p>" for w in ws))
        self.warn.setVisible(bool(ws))
        self._sync = False
