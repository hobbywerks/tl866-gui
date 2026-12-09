"""Toolbar icons drawn in code, coloured from the current palette (light or dark)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF

S = 48  # drawn at 48 px, Qt scales down


def _pen(col, w, style=Qt.SolidLine, cap=Qt.SquareCap, join=Qt.MiterJoin) -> QPen:
    pen = QPen(QBrush(col), w, style, cap, join)
    return pen

ACCENT = {
    "open": QColor(70, 150, 230), "save": QColor(70, 150, 230), "select": QColor(70, 150, 230),
    "readid": QColor(150, 100, 220), "blank": QColor(140, 150, 160), "verify": QColor(60, 170, 90),
    "read": QColor(60, 130, 230), "program": QColor(235, 140, 40), "erase": QColor(220, 70, 60),
    "test": QColor(60, 170, 90),
}


def _chip(p: QPainter, fg: QColor, r: QRectF, fill: QColor | None = None):
    p.setPen(QPen(fg, 2.4))
    p.setBrush(QBrush(fill) if fill else Qt.NoBrush)
    p.drawRoundedRect(r, 3, 3)
    p.setPen(_pen(fg, 2.4, cap=Qt.FlatCap))
    n = 4
    for i in range(n):
        y = r.top() + (i + 0.5) * r.height() / n
        p.drawLine(QPointF(r.left() - 5, y), QPointF(r.left(), y))
        p.drawLine(QPointF(r.right(), y), QPointF(r.right() + 5, y))


def _arrow(p: QPainter, col: QColor, x: float, y0: float, y1: float):
    p.setPen(_pen(col, 4, cap=Qt.RoundCap))
    p.drawLine(QPointF(x, y0), QPointF(x, y1))
    d = 7 if y1 > y0 else -7
    p.setBrush(QBrush(col))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(x - 8, y1 - d), QPointF(x + 8, y1 - d), QPointF(x, y1 + d * 0.4)]))


def make_icon(name: str, pal: QPalette) -> QIcon:
    fg = pal.color(QPalette.WindowText)
    base = pal.color(QPalette.Base)
    acc = ACCENT.get(name, fg)
    pm = QPixmap(S, S)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if name == "open":
        path = QPainterPath()
        path.moveTo(6, 14); path.lineTo(18, 14); path.lineTo(22, 18); path.lineTo(42, 18)
        path.lineTo(42, 38); path.lineTo(6, 38); path.closeSubpath()
        p.setPen(QPen(fg, 2.4)); p.setBrush(QBrush(acc)); p.drawPath(path)
    elif name == "save":
        p.setPen(QPen(fg, 2.4)); p.setBrush(QBrush(acc))
        p.drawRoundedRect(QRectF(8, 8, 32, 32), 3, 3)
        p.setBrush(QBrush(base)); p.drawRect(QRectF(15, 10, 18, 10))
        p.drawRect(QRectF(14, 27, 20, 11))
    elif name == "select":
        _chip(p, fg, QRectF(9, 8, 18, 26), base)
        p.setPen(QPen(acc, 4)); p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(22, 20, 16, 16))
        p.setPen(_pen(acc, 5, cap=Qt.RoundCap)); p.drawLine(QPointF(36, 34), QPointF(43, 41))
    elif name == "readid":
        _chip(p, fg, QRectF(11, 6, 26, 36), acc)
        f = QFont(); f.setBold(True); f.setPixelSize(13); p.setFont(f)
        p.setPen(QColor("white")); p.drawText(QRectF(11, 6, 26, 36), Qt.AlignCenter, "ID")
    elif name == "blank":
        _chip(p, fg, QRectF(11, 6, 26, 36), base)
        p.setPen(_pen(acc, 2, Qt.DashLine)); p.drawRect(QRectF(16, 12, 16, 24))
    elif name == "verify":
        _chip(p, fg, QRectF(8, 6, 22, 30), base)
        p.setPen(_pen(acc, 5.5, cap=Qt.RoundCap, join=Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
        path = QPainterPath(); path.moveTo(20, 30); path.lineTo(28, 39); path.lineTo(43, 18)
        p.drawPath(path)
    elif name == "read":        # data comes out of the chip
        _chip(p, fg, QRectF(11, 22, 26, 20), base)
        _arrow(p, acc, 24, 20, 5)
    elif name == "program":     # data goes into the chip
        _chip(p, fg, QRectF(11, 22, 26, 20), base)
        _arrow(p, acc, 24, 3, 22)
    elif name == "erase":
        p.setPen(QPen(fg, 2.4)); p.setBrush(QBrush(acc))
        p.drawRoundedRect(QRectF(12, 14, 24, 28), 3, 3)
        p.drawLine(QPointF(8, 12), QPointF(40, 12))
        p.drawRect(QRectF(19, 6, 10, 6))
        p.setPen(QPen(QColor("white"), 2))
        for x in (19, 24, 29):
            p.drawLine(QPointF(x, 19), QPointF(x, 37))
    elif name == "test":
        p.setPen(QPen(fg, 2.4)); p.setBrush(QBrush(acc))
        p.drawPolygon(QPolygonF([QPointF(13, 8), QPointF(40, 24), QPointF(13, 40)]))
    p.end()
    icon = QIcon(pm)
    # a clearly faded version for disabled buttons
    dis = QPixmap(S, S); dis.fill(Qt.transparent)
    q = QPainter(dis); q.setOpacity(0.3); q.drawPixmap(0, 0, pm); q.end()
    icon.addPixmap(dis, QIcon.Disabled)
    return icon
