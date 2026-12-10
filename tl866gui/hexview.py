"""A painted hex/word view that grows with the window."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPalette
from PySide6.QtWidgets import QAbstractScrollArea


class HexView(QAbstractScrollArea):
    cursor_moved = Signal(int, int)   # address (in units), selection length (units)
    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.blob = bytearray()
        self.word_mode = False
        self.word_mask = 0x3FFF
        self.show_ascii = True
        self.marks: dict[int, str] = {}       # unit address -> tooltip label (highlighted)
        self.wide = False                     # rows of 32/64 bytes when the window is wide enough
        self._pr = 16
        self.cursor = 0
        self.anchor = 0
        self.nibble = 0
        self.read_only = False
        f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        f.setPointSizeF(max(10.0, f.pointSizeF()))
        self.setFont(f)
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setMouseTracking(False)
        self._layout()

    # ---- data --------------------------------------------------------------
    def set_data(self, blob: bytearray, word_mode: bool = False, marks: dict | None = None,
                 word_mask: int = 0x3FFF):
        self.blob = blob
        self.word_mode = word_mode
        self.word_mask = word_mask
        # ASCII column: bytes always; 16-bit words too (2 characters per word), not PIC words
        self.show_ascii = (not word_mode) or word_mask == 0xFFFF
        self.marks = marks or {}
        self.cursor = self.anchor = 0
        self.nibble = 0
        self._layout()
        self.viewport().update()
        self.cursor_moved.emit(0, 1)

    def units(self) -> int:
        return len(self.blob) // 2 if self.word_mode else len(self.blob)

    def per_row(self) -> int:
        return self._pr

    def set_wide(self, on: bool):
        self.wide = on
        self._layout()
        self.ensure_visible(self.cursor)
        self.viewport().update()

    def _block(self) -> int:
        """Columns per block: 16 bytes, or 8 words (also 16 bytes)."""
        return 8 if self.word_mode else 16

    def _gap(self, pr: int) -> int:
        """Extra space between blocks on wide rows."""
        return self.cw if pr > self._block() else 0

    def _colx(self, c: int) -> int:
        """x offset of hex column c from the start of the hex area."""
        return c * self.cell_w + (c // self._block()) * self._gap(self._pr)

    def _hex_w(self, pr: int) -> int:
        return pr * self.cell_w + ((pr - 1) // self._block()) * self._gap(pr)

    def _choose_pr(self) -> int:
        b = self._block()
        if not self.wide:
            return b
        avail = self.viewport().width()
        n = b
        while n < 4 * b:
            m = n * 2
            need = self.addr_w + self._hex_w(m) + self.cw * 2 + \
                (self.cw * m * self._cpu() + self.cw if getattr(self, "show_ascii", True) else 0)
            if need > avail:
                break
            n = m
        return n

    def value(self, u: int) -> int:
        if self.word_mode:
            return self.blob[2 * u] | (self.blob[2 * u + 1] << 8)
        return self.blob[u]

    def set_value(self, u: int, v: int):
        if self.word_mode:
            v &= self.word_mask
            self.blob[2 * u] = v & 0xFF
            self.blob[2 * u + 1] = v >> 8
        else:
            self.blob[u] = v & 0xFF

    def selection(self) -> tuple[int, int]:
        a, b = sorted((self.anchor, self.cursor))
        return a, b - a + 1

    # ---- geometry ------------------------------------------------------------
    def _layout(self):
        fm = QFontMetrics(self.font())
        self.cw = fm.horizontalAdvance("0")
        self.lh = fm.height() + 2
        self.asc = fm.ascent() + 1
        self.addr_w = self.cw * 10
        cell_chars = 5 if self.word_mode else 3
        self.cell_w = self.cw * cell_chars
        self.hdr_h = self.lh + 4
        old_pr, top = self._pr, self.verticalScrollBar().value() * self._pr
        self._pr = self._choose_pr()
        rows = (self.units() + self.per_row() - 1) // self.per_row()
        vis = max(1, (self.viewport().height() - self.hdr_h) // self.lh)
        self.verticalScrollBar().setRange(0, max(0, rows - vis))
        self.verticalScrollBar().setPageStep(vis)
        if self._pr != old_pr:                   # keep the same addresses at the top
            self.verticalScrollBar().setValue(top // self._pr)
        total_w = self.addr_w + self._hex_w(self._pr) + self.cw * 2 + self.ascii_w()
        self.horizontalScrollBar().setRange(0, max(0, total_w - self.viewport().width()))
        self.horizontalScrollBar().setPageStep(self.viewport().width())

    def _cpu(self) -> int:
        """ASCII characters per unit."""
        return 2 if self.word_mode else 1

    def ascii_w(self) -> int:
        return self.cw * self.per_row() * self._cpu() + self.cw if getattr(self, "show_ascii", True) else 0

    def resizeEvent(self, e):
        self._layout()
        super().resizeEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = self.font()
            f.setPointSizeF(min(28, max(7, f.pointSizeF() + (1 if e.angleDelta().y() > 0 else -1))))
            self.setFont(f)
            self._layout()
            self.viewport().update()
            return
        super().wheelEvent(e)

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _e):
        p = QPainter(self.viewport())
        pal = self.palette()
        base, text = pal.color(QPalette.Base), pal.color(QPalette.Text)
        dim = QColor(text); dim.setAlpha(120)
        hl = pal.color(QPalette.Highlight)
        sel_bg = QColor(hl); sel_bg.setAlpha(90)
        mark_bg = QColor(230, 160, 40, 110)
        p.fillRect(self.viewport().rect(), base)
        x0 = -self.horizontalScrollBar().value()
        pr = self.per_row()
        # header
        p.setPen(dim)
        p.drawText(x0 + 2, self.asc + 2, "Address")
        for c in range(pr):
            if self.word_mode:
                label = f"{c:X}/{c + 8:X}" if pr == 8 else (f"{c:X}" if pr <= 16 else f"{c:02X}")
            else:
                label = f"{c:02X}"
            p.drawText(x0 + self.addr_w + self._colx(c), self.asc + 2, label)
        if self.show_ascii:
            p.drawText(x0 + self.addr_w + self._hex_w(pr) + self.cw * 2, self.asc + 2, "ASCII")
        p.drawLine(0, self.hdr_h - 2, self.viewport().width(), self.hdr_h - 2)
        first = self.verticalScrollBar().value()
        rows_vis = (self.viewport().height() - self.hdr_h) // self.lh + 1
        n = self.units()
        s0, slen = self.selection()
        s1 = s0 + slen - 1
        for r in range(rows_vis):
            row = first + r
            u0 = row * pr
            if u0 >= n:
                break
            y = self.hdr_h + r * self.lh
            p.setPen(dim)
            p.drawText(x0 + 2, y + self.asc, f"{u0:08X}")
            ascii_x = x0 + self.addr_w + self._hex_w(pr) + self.cw * 2
            for c in range(pr):
                u = u0 + c
                if u >= n:
                    break
                cx = x0 + self.addr_w + self._colx(c)
                rect = QRect(cx - 2, y, self.cell_w - self.cw + 4, self.lh)
                if u in self.marks:
                    p.fillRect(rect, mark_bg)
                if s0 <= u <= s1 and slen > 1:
                    p.fillRect(rect, sel_bg)
                if u == self.cursor:
                    p.fillRect(rect, hl if self.hasFocus() else sel_bg)
                    p.setPen(pal.color(QPalette.HighlightedText) if self.hasFocus() else text)
                else:
                    p.setPen(text)
                v = self.value(u)
                p.drawText(cx, y + self.asc, f"{v:04X}" if self.word_mode else f"{v:02X}")
                if self.show_ascii:
                    for j in range(self._cpu()):
                        bi = u * self._cpu() + j
                        bv = self.blob[bi]
                        ch = chr(bv) if 32 <= bv < 127 else "·"
                        ax = ascii_x + (c * self._cpu() + j) * self.cw
                        if s0 <= u <= s1:
                            p.fillRect(QRect(ax, y, self.cw, self.lh), sel_bg)
                        printable = 32 <= bv < 127 and self._in_run(bi)
                        p.setPen(text if printable else dim)
                        if printable:
                            f = p.font(); f.setBold(True); p.setFont(f)
                        p.drawText(ax, y + self.asc, ch)
                        if printable:
                            f = p.font(); f.setBold(False); p.setFont(f)
        p.end()

    def _in_run(self, u: int, need: int = 4) -> bool:
        """True if u is part of a run of >= need printable characters."""
        def pr(i):
            return 0 <= i < len(self.blob) and 32 <= self.blob[i] < 127
        left, i = 0, u - 1
        while left < need and pr(i):
            left += 1; i -= 1
        right, i = 0, u + 1
        while right < need and pr(i):
            right += 1; i += 1
        return left + right + 1 >= need

    # ---- interaction -----------------------------------------------------------
    def _unit_at(self, pos):
        x = pos.x() + self.horizontalScrollBar().value() - self.addr_w
        y = pos.y() - self.hdr_h
        if y < 0:
            return None
        row = self.verticalScrollBar().value() + y // self.lh
        pr = self.per_row()
        if 0 <= x < self._hex_w(pr):
            b = self._block()
            block = b * self.cell_w + self._gap(pr)
            g, within = divmod(x, block) if pr > b else (0, x)
            if within >= b * self.cell_w and pr > b:
                return None                      # in the gap between blocks
            col = g * b + within // self.cell_w
        else:
            ax = x - self._hex_w(pr) - self.cw * 2
            if not self.show_ascii or not (0 <= ax < pr * self._cpu() * self.cw):
                return None
            col = ax // (self._cpu() * self.cw)
        u = row * pr + col
        return u if u < self.units() else None

    def mousePressEvent(self, e):
        u = self._unit_at(e.position().toPoint())
        if u is not None:
            self.cursor = u
            if not (e.modifiers() & Qt.ShiftModifier):
                self.anchor = u
            self.nibble = 0
            self._moved()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            u = self._unit_at(e.position().toPoint())
            if u is not None and u != self.cursor:
                self.cursor = u
                self._moved()

    def keyPressEvent(self, e):
        k, pr, n = e.key(), self.per_row(), self.units()
        moves = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -pr, Qt.Key_Down: pr,
                 Qt.Key_PageUp: -pr * self.verticalScrollBar().pageStep(),
                 Qt.Key_PageDown: pr * self.verticalScrollBar().pageStep()}
        if k in moves and n:
            self.cursor = max(0, min(n - 1, self.cursor + moves[k]))
        elif k == Qt.Key_Home and n:
            self.cursor = 0 if e.modifiers() & Qt.ControlModifier else self.cursor - self.cursor % pr
        elif k == Qt.Key_End and n:
            self.cursor = n - 1 if e.modifiers() & Qt.ControlModifier else min(n - 1, self.cursor - self.cursor % pr + pr - 1)
        elif e.text() and e.text().upper() in "0123456789ABCDEF" and not self.read_only and n and not (e.modifiers() & Qt.ControlModifier):
            digits = 4 if self.word_mode else 2
            v = self.value(self.cursor)
            shift = 4 * (digits - 1 - self.nibble)
            v = (v & ~(0xF << shift)) | (int(e.text(), 16) << shift)
            self.set_value(self.cursor, v)
            self.nibble += 1
            if self.nibble >= digits:
                self.nibble = 0
                self.cursor = min(n - 1, self.cursor + 1)
            self.anchor = self.cursor
            self.edited.emit()
            self._moved(keep_nibble=True)
            return
        else:
            super().keyPressEvent(e)
            return
        if not (e.modifiers() & Qt.ShiftModifier):
            self.anchor = self.cursor
        self.nibble = 0
        self._moved()

    def _moved(self, keep_nibble=False):
        self.ensure_visible(self.cursor)
        self.viewport().update()
        a, l = self.selection()
        self.cursor_moved.emit(self.cursor, l)

    def ensure_visible(self, u: int):
        row = u // self.per_row()
        sb = self.verticalScrollBar()
        if row < sb.value():
            sb.setValue(row)
        elif row >= sb.value() + sb.pageStep():
            sb.setValue(row - sb.pageStep() + 1)

    def goto(self, u: int, length: int = 1):
        if not self.units():
            return
        u = max(0, min(self.units() - 1, u))
        self.anchor = u
        self.cursor = min(self.units() - 1, u + length - 1)
        sb = self.verticalScrollBar()
        sb.setValue(max(0, u // self.per_row() - 2))
        self._moved()
        self.setFocus()

    def find(self, needle: bytes, start: int) -> int:
        """Byte search from unit `start`; returns unit address or -1."""
        bstart = 2 * start if self.word_mode else start
        i = self.blob.find(needle, bstart)
        if i < 0 and bstart:
            i = self.blob.find(needle, 0)
        if i < 0:
            return -1
        return i // 2 if self.word_mode else i
