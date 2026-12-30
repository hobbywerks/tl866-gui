"""Side panels and result dialogs: socket drawing, chip decoding, logic and self-test tables."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPalette, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHeaderView, QLabel, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

GOOD = QColor(60, 160, 80)
BAD = QColor(210, 60, 50)


# ---- socket drawing ---------------------------------------------------------
class SocketView(QWidget):
    """ZIF socket (40 pins, or 48 on the T56/T76), lever at the top, chip placed at the lever end."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.chip_pins = 0
        self.zif = 40                       # socket size
        self.bad_pins: set[int] = set()     # socket pin numbers to highlight
        self.label = ""
        self.setMinimumSize(110, 150)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)

    def set_zif(self, pins: int):
        if pins != self.zif:
            self.zif = pins
            self.chip_pins = self.chip_pins if self.chip_pins <= pins else 0
            self.update()

    def set_chip(self, pins: int, label: str = ""):
        self.chip_pins = pins if pins and pins <= self.zif and pins % 2 == 0 else 0
        self.label = label
        self.bad_pins = set()
        self.update()

    def socket_pin(self, chip_pin: int) -> int:
        """Chip pin -> ZIF pin, chip at the lever end with pin 1 at ZIF pin 1."""
        half = self.chip_pins // 2
        return chip_pin if chip_pin <= half else self.zif - (self.chip_pins - chip_pin)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        text = pal.color(QPalette.WindowText)
        w, h = self.width(), self.height()
        top = 28
        rows = self.zif // 2
        # as big as the panel allows: limited by height (20 or 24 rows, room below for a 2-line
        # caption) and by width (9 pitches across), up to 20 px per row
        pitch = max(4.0, min(20.0, (h - top - 44) / rows, (w - 20) / 9))
        sw = pitch * 9
        x0 = (w - sw) / 2
        body = QRectF(x0, top, sw, pitch * rows + 8)
        p.setPen(QPen(text, 1.2))
        p.setBrush(QBrush(pal.color(QPalette.Base)))
        p.drawRoundedRect(body, 4, 4)
        # lever: on the pin-1 (left) side, pointing up, with a knob on the end
        p.setPen(QPen(text, 2.2))
        p.drawLine(int(x0 + 3), int(top + 6), int(x0 - 4), int(top - 16))
        p.setBrush(QBrush(text))
        p.drawEllipse(QRectF(x0 - 9, top - 24, 10, 10))
        p.setPen(QPen(text, 1.2))
        p.setBrush(QBrush(pal.color(QPalette.Base)))
        p.setFont(QFont(p.font().family(), 8))
        p.drawText(QRectF(0, 0, w, 16), Qt.AlignHCenter, "lever end")
        hole = pitch * 0.55
        colx = (x0 + pitch * 1.2, x0 + sw - pitch * 1.2)
        half = self.chip_pins // 2
        # chip body
        name_below = False
        if self.chip_pins:
            cy0 = top + 4
            chip = QRectF(colx[0] + hole, cy0, colx[1] - colx[0] - 2 * hole, pitch * half)
            p.setBrush(QBrush(QColor(60, 60, 70)))
            p.setPen(Qt.NoPen)
            p.drawRect(chip)
            p.setBrush(QBrush(QColor(200, 200, 200)))
            p.drawEllipse(QRectF(chip.center().x() - 4, cy0 - 4, 8, 8))  # notch
            p.setPen(QColor(230, 230, 230))
            # the name goes below the notch, along the chip or across it, whichever allows the
            # larger font (a short 8-pin chip is wider than it is long)
            name = self.label[:18]
            along = (chip.height() - 14, chip.width() - 2)      # (text length room, line room)
            across = (chip.width() - 6, chip.height() - 14)

            top_size = max(8.0, min(12.0, pitch * 0.7))     # grows with the drawing

            def best(room):
                size = top_size
                while size > 5:
                    f = QFont(p.font())
                    f.setPointSizeF(size)
                    fm = QFontMetricsF(f)
                    if fm.horizontalAdvance(name) <= room[0] and fm.height() <= room[1]:
                        break
                    size -= 0.5
                return size
            s_along, s_across = best(along), best(across)
            name_below = max(s_along, s_across) < 7       # too small to read: caption instead
        if self.chip_pins and not name_below:
            f = QFont(p.font())
            f.setPointSizeF(max(s_along, s_across))
            p.save()
            p.setFont(f)
            p.translate(chip.center().x(), chip.center().y() + 7)
            if s_along > s_across:
                p.rotate(90)
                room = along
            else:
                room = across
            p.drawText(QRectF(-room[0] / 2, -room[1] / 2, room[0], room[1]), Qt.AlignCenter, name)
            p.restore()
        for i in range(rows):
            for side in (0, 1):
                zif = i + 1 if side == 0 else self.zif - i
                cx, cy = colx[side], top + 4 + pitch * i + pitch / 2
                used = self.chip_pins and (i < half)
                col = BAD if zif in self.bad_pins else (QColor(200, 170, 60) if used else text)
                p.setPen(QPen(col, 1))
                p.setBrush(QBrush(col) if used or zif in self.bad_pins else Qt.NoBrush)
                p.drawRect(QRectF(cx - hole / 2, cy - hole / 2, hole, hole))
        if self.chip_pins:
            p.setPen(text)
            cap = f"{self.chip_pins}-pin: pin 1 at top left"
            if name_below and self.label:
                cap = f"{self.label[:18]}\n{cap}"
            p.drawText(QRectF(0, body.bottom() + 4, w, 32), Qt.AlignHCenter, cap)
        p.end()


# ---- decoding --------------------------------------------------------------
def decode_osccal(word: int | None) -> tuple[str, str]:
    """Returns (summary, level) where level is ok / bad / none."""
    if word is None:
        return "", "none"
    if word & 0x3F00 == 0x3400:
        return f"0x{word:04X} = RETLW 0x{word & 0xFF:02X}  →  calibration value 0x{word & 0xFF:02X}", "ok"
    if word & 0x0F00 == 0x0C00 and word <= 0x0FFF:
        return f"0x{word:04X} = MOVLW 0x{word & 0xFF:02X}  →  calibration value 0x{word & 0xFF:02X}", "ok"
    if word in (0x3FFF, 0x0FFF):
        return f"0x{word:04X}: blank. The factory calibration has been erased.", "bad"
    return f"0x{word:04X}: not a calibration instruction (overwritten?)", "bad"


PIC12F6_FOSC = {
    0: "LP crystal", 1: "XT crystal", 2: "HS crystal", 3: "EC external clock (GP4 I/O)",
    4: "INTOSC, GP4 & GP5 I/O", 5: "INTOSC, CLKOUT on GP4", 6: "RC, GP4 I/O", 7: "RC, CLKOUT on GP4",
}


def decode_config(dev, vals: dict[str, int]) -> list[tuple[str, str, str]]:
    """Plain-language meaning of known config words. [(setting, meaning, level)]"""
    base = dev.base.upper()
    out = []
    if base in ("PIC12F629", "PIC12F675") and "word1" in vals:
        w = vals["word1"]
        out.append(("Oscillator", PIC12F6_FOSC[w & 7], ""))
        out.append(("Watchdog timer", "on" if w & 0x08 else "off", ""))
        out.append(("Power-up timer", "off" if w & 0x10 else "on", ""))
        out.append(("GP3/MCLR pin", "MCLR reset" if w & 0x20 else "GP3 input", ""))
        out.append(("Brown-out detect", "on" if w & 0x40 else "off", ""))
        out.append(("Code protection", "off" if w & 0x80 else "ON: code reads back as 0", "" if w & 0x80 else "warn"))
        out.append(("EEPROM protection", "off" if w & 0x100 else "ON", "" if w & 0x100 else "warn"))
        out.append(("Band-gap bits BG1:BG0", f"{(w >> 13) & 1}{(w >> 12) & 1} (factory calibration, keep)", ""))
    elif base in ("ATMEGA328P", "ATMEGA328", "ATMEGA168", "ATMEGA168P", "ATMEGA88", "ATMEGA88P", "ATMEGA48", "ATMEGA48P") and "lfuse" in vals:
        lf, hf, ef = vals.get("lfuse", 0xFF), vals.get("hfuse", 0xFF), vals.get("efuse", 0xFF)
        cksel = lf & 0x0F
        clk = {0: "external clock", 2: "internal 8 MHz RC", 3: "internal 128 kHz RC", 4: "low-freq crystal",
               5: "low-freq crystal"}.get(cksel, "crystal / resonator" if cksel >= 8 else f"CKSEL={cksel:X}")
        out.append(("Clock source", clk, ""))
        out.append(("Divide clock by 8", "yes" if not lf & 0x80 else "no", ""))
        out.append(("Clock output on PB0", "yes" if not lf & 0x40 else "no", ""))
        out.append(("External reset (RSTDISBL)", "DISABLED: ISP no longer possible" if not hf & 0x80 else "enabled",
                    "warn" if not hf & 0x80 else ""))
        out.append(("debugWIRE (DWEN)", "ON: disables ISP" if not hf & 0x40 else "off", "warn" if not hf & 0x40 else ""))
        out.append(("Serial programming (SPIEN)", "enabled" if not hf & 0x20 else "DISABLED", "" if not hf & 0x20 else "warn"))
        out.append(("Watchdog always on", "yes" if not hf & 0x10 else "no", ""))
        out.append(("Keep EEPROM on erase", "yes" if not hf & 0x08 else "no", ""))
        bod = {7: "off", 6: "1.8 V", 5: "2.7 V", 4: "4.3 V"}.get(ef & 7, f"code {ef & 7}")
        out.append(("Brown-out level", bod, ""))
        if "lock" in vals:
            lk = vals["lock"] & 3
            out.append(("Lock bits", {3: "no lock", 2: "write locked", 0: "read & write locked"}.get(lk, f"{lk}"),
                        "" if lk == 3 else "warn"))
    return out


# ---- result dialogs ----------------------------------------------------------
LOGIC_LEGEND = ("0/1 = level the programmer drives · L/H = level expected from the chip · "
                "C = clock pulse · X = not used · G = ground · V = +5 V · red = the chip gave the wrong level")


# Added to a FAIL for the static RAMs that draw a lot of current (ramtest "thirsty")
THIRSTY_NOTE = ("The faster and older versions of this chip draw a lot of current, which can pull the "
                "programmer's 5 V supply down, so a good one may fail.")


def _thirsty(dev) -> bool:
    from . import ramtest
    return bool(ramtest.CHIPS.get(getattr(dev, "sram", ""), {}).get("thirsty"))


class LogicResultDialog(QDialog):
    def __init__(self, dev, ok: bool, pins, rows, raw: str, parent=None, findings=None):
        super().__init__(parent)
        ram = dev.is_sram
        dram = getattr(dev, "dram", "")
        self.setWindowTitle(f"{'DRAM quick check' if dram else 'RAM test' if ram else 'Logic test'}: {dev.base}")
        lay = QVBoxLayout(self)
        errs = sum(1 for _, cells in rows for c in cells if c.endswith("-"))
        if ram:
            summary = ("Every address line and data line wrote and read back correctly." if ok else
                       "<br>".join(findings or [f"{errs} wrong bit(s): see the table."]))
            if dram and ok:
                summary += " It used a few cells, so it isn't a full memory test."
        else:
            summary = "" if ok else f"{errs} wrong output level(s). Bad pins: " + ", ".join(self._bad_pins(pins, rows))
        if not ok and _thirsty(dev):
            summary += "<br>" + THIRSTY_NOTE
        if getattr(dev, "untested", False):
            summary += (("<br>" if summary else "") +
                        "<i>This test is new and hasn't been checked on a real chip yet. "
                        + ("If the chip is known to work, the test itself may be wrong." if not ok else
                           "If the chip is known to be good, this PASS confirms the test.")
                        + " Please report it on the project's Issues page.</i>")
        head = QLabel(f"<h3 style='color:{'#3a3' if ok else '#c33'}'>{dev.base}: {'PASS' if ok else 'FAIL'}</h3>" + summary)
        head.setWordWrap(True)
        lay.addWidget(head)
        t = QTableWidget(len(rows), len(pins) or (len(rows[0][1]) if rows else 0))
        t.setHorizontalHeaderLabels([f"{p}" for p in pins] if pins else [str(i + 1) for i in range(t.columnCount())])
        t.setVerticalHeaderLabels([r[0] for r in rows])
        for r, (_, cells) in enumerate(rows):
            for c, cell in enumerate(cells):
                it = QTableWidgetItem(cell.rstrip("-"))
                it.setTextAlignment(Qt.AlignCenter)
                if cell.endswith("-"):
                    it.setBackground(BAD)
                    it.setForeground(QColor("white"))
                    it.setToolTip(f"pin {pins[c] if c < len(pins) else c + 1}: expected {cell[0]}, chip gave the opposite")
                elif cell in ("L", "H"):
                    it.setForeground(GOOD)
                t.setItem(r, c, it)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(QLabel("Pins across, test steps down."))
        lay.addWidget(t, 1)
        leg = QLabel(LOGIC_LEGEND)
        leg.setWordWrap(True)
        lay.addWidget(leg)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.again = bb.addButton("Test again", QDialogButtonBox.AcceptRole)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
        self.resize(min(1100, 110 + 40 * t.columnCount()), min(700, 200 + 30 * len(rows)))

    @staticmethod
    def _bad_pins(pins, rows):
        bad = sorted({int(pins[c]) if c < len(pins) else c + 1
                      for _, cells in rows for c, cell in enumerate(cells) if cell.endswith("-")})
        return [str(b) for b in bad]


class SelfTestDialog(QDialog):
    def __init__(self, res, shorted, oc, summary, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Hardware self-test")
        lay = QVBoxLayout(self)
        ok = summary.endswith("successfully!") and not shorted
        lay.addWidget(QLabel(f"<h3 style='color:{'#3a3' if ok else '#c33'}'>{summary or 'Self-test did not finish'}</h3>"))
        kinds = ["VPP", "VCC", "GND", "Logic"]
        t = QTableWidget(40, len(kinds) + 1)
        t.setHorizontalHeaderLabels(kinds + ["Shorted to"])
        t.setVerticalHeaderLabels([f"Pin {i}" for i in range(1, 41)])
        sh: dict[int, set] = {}
        for a, b in shorted:
            sh.setdefault(a, set()).add(b)
        for pin in range(1, 41):
            for c, k in enumerate(kinds):
                v = res.get((k, pin))
                it = QTableWidgetItem("" if v is None else ("OK" if v else "FAIL"))
                it.setTextAlignment(Qt.AlignCenter)
                if v is True:
                    it.setForeground(GOOD)
                elif v is False:
                    it.setBackground(BAD); it.setForeground(QColor("white"))
                t.setItem(pin - 1, c, it)
            if pin in sh:
                it = QTableWidgetItem(f"stuck/shorted (seen while testing {len(sh[pin])} other pins)")
                it.setForeground(BAD)
                t.setItem(pin - 1, len(kinds), it)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(t, 1)
        oc_txt = ", ".join(f"{k} overcurrent protection {'OK' if v else 'FAILED'}" for k, v in oc.items())
        note = QLabel(oc_txt + ("" if ok else "<br>Failures with an empty socket usually mean dirt or debris in "
                                "the socket: blow it out, work the lever a few times and test again."))
        note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(560, 720)
