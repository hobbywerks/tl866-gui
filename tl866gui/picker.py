"""Chip picker: search + type on the left,
makers in the middle, that maker's devices on the right. Filtering is instant,
exact matches come first, and logic names are normalised (74LS151 -> 74151)."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QFrame, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QRadioButton, QSplitter,
                               QVBoxLayout, QWidget)

import os
import re

from PySide6.QtGui import QPixmap

from . import db as dbmod

# Where your own maker logos can live: the project folder (run.sh), inside the
# Flatpak (copied from the project at build time), or your data folder.
LOGO_DIRS = [
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logos"),
    "/app/share/tl866gui/logos",
    os.path.join(dbmod.DATA_DIR, "logos"),
]
_logo_index: dict[str, str] | None = None


def logo_for(maker: str) -> str | None:
    """Image named after the maker, e.g. ATMEL.png or MICROCHIP_MPU.svg."""
    global _logo_index
    if _logo_index is None:
        _logo_index = {}
        for d in reversed(LOGO_DIRS):          # earlier folders win
            if os.path.isdir(d):
                for f in os.listdir(d):
                    if f.lower().endswith((".png", ".svg", ".jpg", ".jpeg")):
                        _logo_index[f.rsplit(".", 1)[0].upper()] = os.path.join(d, f)
    key = re.sub(r"[^A-Za-z0-9]+", "_", maker).strip("_").upper()
    return _logo_index.get(key) or _logo_index.get(maker.upper())


_full_names: dict[str, str] | None = None


def full_name(maker: str) -> str:
    """Company name from makers.txt (FILE-NAME = Company name), else the list name."""
    global _full_names
    if _full_names is None:
        _full_names = {}
        for d in reversed(LOGO_DIRS):
            p = os.path.join(d, "makers.txt")
            if os.path.isfile(p):
                for line in open(p, encoding="utf-8"):
                    if "=" in line and not line.lstrip().startswith("#"):
                        k, v = line.split("=", 1)
                        _full_names[k.strip().upper()] = v.strip()
    key = re.sub(r"[^A-Za-z0-9]+", "_", maker).strip("_").upper()
    return _full_names.get(key, maker)

RECENT = "★ Recently used"
TYPES = [("ALL", None), ("ROM/FLASH/NVRAM", 1), ("MCU/MPU", 2), ("PLD/GAL/CPLD", 3), ("RAM/NVRAM", 4), ("Logic IC", 5)]


def _logic_order(d):
    """Catalogue order: 4000-series CMOS by number (4000 … 4599, 40100 …), then 74-series by
    the number after "74" (7400, 7401 … 7497, 74107 …), then anything else by name."""
    first = d.base.split(",")[0].split("@")[0].upper()
    m = re.fullmatch(r"74(\d+)", first)
    if m:
        return (1, int(m.group(1)), first)
    m = re.fullmatch(r"4\d{3,4}", first)
    if m:
        return (0, int(first), first)
    return (2, 0, first)


class LogoBox(QFrame):
    """Shows a maker's logo scaled to fill the box (aspect ratio kept), or its name."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.setMinimumHeight(90)
        self.pm = QPixmap()
        self.text = ""

    def set_logo(self, pm: QPixmap, name: str):
        self.pm, self.text = pm, name
        self.setToolTip(name)
        self.update()

    def set_text(self, text: str):
        self.pm, self.text = QPixmap(), text
        self.setToolTip("")
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        from PySide6.QtGui import QPainter, QColor
        p = QPainter(self)
        r = self.contentsRect().adjusted(2, 2, -2, -2)
        if not self.pm.isNull():
            img = self.pm.toImage()
            p.fillRect(r, QColor(img.pixel(0, 0)))         # blend the spare space with the logo's background
            sp = self.pm.scaled(r.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap(r.x() + (r.width() - sp.width()) // 2, r.y() + (r.height() - sp.height()) // 2, sp)
        elif self.text:
            f = QFont(self.font()); f.setPointSizeF(f.pointSizeF() * 1.5); f.setBold(True); f.setItalic(True)
            p.setFont(f)
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, self.text)
        p.end()


class ChipPicker(QDialog):
    def __init__(self, database: dbmod.Database, parent=None, initial: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Select Device")
        self.db = database
        self.chosen = None
        self.settings = QSettings()
        self.groups: dict[str, list] = {}

        outer = QVBoxLayout(self)
        split = QSplitter(Qt.Horizontal)

        # ---- left: search, type, maker box
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        g = QGroupBox("Search Device")
        gl = QVBoxLayout(g)
        self.edit = QLineEdit(initial)
        self.edit.setPlaceholderText("e.g. 27C256, 74LS151, nand")
        self.edit.setClearButtonEnabled(True)
        gl.addWidget(self.edit)
        ll.addWidget(g)
        tg = QGroupBox("Type")
        tl = QVBoxLayout(tg)
        self.type_group = QButtonGroup(self)
        saved_type = self.settings.value("picker/type", 0, type=int)
        for i, (label, _) in enumerate(TYPES):
            rb = QRadioButton(label)
            rb.setChecked(i == saved_type)
            self.type_group.addButton(rb, i)
            tl.addWidget(rb)
        ll.addWidget(tg)
        self.maker_box = LogoBox()
        ll.addWidget(self.maker_box)
        self.maker_full = QLabel()
        self.maker_full.setWordWrap(True)
        ll.addWidget(self.maker_full)
        ll.addStretch(1)
        split.addWidget(left)

        # ---- middle: makers
        mg = QGroupBox("Manufacturer")
        ml = QVBoxLayout(mg)
        self.makers = QListWidget()
        ml.addWidget(self.makers)
        split.addWidget(mg)

        # ---- right: devices
        dg = QGroupBox("Device")
        dl = QVBoxLayout(dg)
        self.devices = QListWidget()
        dl.addWidget(self.devices, 1)
        self.dev_info = QLabel()
        self.dev_info.setWordWrap(True)
        dl.addWidget(self.dev_info)
        split.addWidget(dg)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 2)
        split.setSizes([190, 230, 330])
        outer.addWidget(split, 1)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)
        bottom = QHBoxLayout()
        self.total = QLabel()
        bottom.addWidget(self.total, 1)
        bb = QDialogButtonBox()
        self.sel_btn = bb.addButton("Select", QDialogButtonBox.AcceptRole)
        bb.addButton(QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        outer.addLayout(bottom)

        self.timer = QTimer(self, singleShot=True, interval=60)
        self.timer.timeout.connect(self.refresh)
        self.edit.textChanged.connect(lambda _: self.timer.start())
        self.edit.returnPressed.connect(self.accept)
        self.type_group.idClicked.connect(lambda _: self.refresh())
        self.makers.currentItemChanged.connect(lambda *_: self._fill_devices())
        self.devices.currentItemChanged.connect(lambda *_: self._show_info())
        self.devices.itemDoubleClicked.connect(lambda *_: self.accept())

        self.resize(820, 440)
        geo = self.settings.value("picker/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self.refresh()
        self.edit.setFocus()
        self.edit.selectAll()

    # ---- data ------------------------------------------------------------
    def _type(self):
        return TYPES[max(0, self.type_group.checkedId())][1]

    def recent(self):
        names = self.settings.value(dbmod.settings_key(self.db.model, "recent_devices"), []) or []
        if isinstance(names, str):
            names = [names]
        return [d for d in (self.db.get(n) for n in names) if d]

    def refresh(self):
        q = self.edit.text().strip()
        tf = self._type()
        main, sim = dbmod.search(self.db.devices, q, tf, limit=100000)
        ranked = main + sim
        groups: dict[str, list] = {}
        if not q:
            rec = [d for d in self.recent() if tf is None or dbmod.shows_as(d, tf)]
            if rec:
                groups[RECENT] = rec
        for d in ranked:
            groups.setdefault(d.maker, []).append(d)
        if not q:
            # the extra logic tests come first in the database (so they replace minipro's);
            # list the logic chips in part-number order so they appear in their place
            for m, devs in groups.items():
                if m != RECENT and devs and all(d.is_logic for d in devs):
                    devs.sort(key=_logic_order)
        self.groups = groups
        # makers alphabetical (Recent first); pick the maker of the best match
        names = sorted((m for m in groups if m != RECENT), key=str.casefold)
        if RECENT in groups:
            names.insert(0, RECENT)
        best = groups[RECENT][0].maker if (RECENT in groups and not q) else (ranked[0].maker if ranked else None)
        if RECENT in groups and not q:
            best = RECENT
        self.makers.blockSignals(True)
        self.makers.clear()
        for m in names:
            it = QListWidgetItem(m)
            if m == RECENT:
                f = it.font(); f.setItalic(True); it.setFont(f)
            self.makers.addItem(it)
        self.makers.blockSignals(False)
        row = names.index(best) if best in names else 0
        if names:
            self.makers.setCurrentRow(row)
        self._fill_devices()
        n = len(ranked)
        self.total.setText(f"IC Total: {n}" + (f"   ·   makers: {len(names) - (1 if RECENT in groups else 0)}" if q else ""))
        hint = dbmod.unsupported_hint(q, main) if q else None
        mil = dbmod.military_hint(q) if q and main else None
        volt = dbmod.voltage_hint(q) if q else None
        if volt:
            self.hint.setText(volt)
        elif hint:
            self.hint.setText(hint + (" Parts that merely contain the number are listed." if n else ""))
        elif mil:
            self.hint.setText(mil)
        elif q and not n:
            self.hint.setText(f"No device matches <b>{q}</b>.")
        elif q and not main and sim:
            self.hint.setText(f"No exact match for <b>{q}</b>; showing similar part numbers.")
        else:
            self.hint.setText("")
        self.hint.setVisible(bool(self.hint.text()))

    def _fill_devices(self):
        it = self.makers.currentItem()
        self.devices.clear()
        if not it:
            self.maker_box.set_text("")
            self.maker_full.setText("")
            self._show_info()
            return
        maker = it.text()
        logo = logo_for(maker) if maker != RECENT else None
        pm = QPixmap(logo) if logo else QPixmap()
        if not pm.isNull():
            self.maker_box.set_logo(pm, maker)
        else:
            self.maker_box.set_text("" if maker == RECENT else maker)
        self.maker_full.setText("" if maker == RECENT else full_name(maker))
        for d in self.groups.get(maker, []):
            base, _, pkg = d.name.partition("@")
            label = f"{base} @{pkg}" if pkg else d.name
            if maker == RECENT:
                label += f"   ({d.maker})"
            li = QListWidgetItem(label)
            li.setData(Qt.UserRole, d)
            li.setToolTip(f"{d.name}\n" + (f"{d.description}\n" if d.description else "")
                          + f"{d.maker} · {d.package} · {d.type_name} · {d.size_text()}")
            self.devices.addItem(li)
        if self.devices.count():
            self.devices.setCurrentRow(0)
        self._show_info()

    def _show_info(self):
        it = self.devices.currentItem()
        d = it.data(Qt.UserRole) if it else None
        self.sel_btn.setEnabled(d is not None)
        self.dev_info.setText(f"<b>{d.name}</b><br>" + (f"{d.description}<br>" if d.description else "")
                              + f"{d.maker} · {d.package or '?'} · {d.type_name} · {d.size_text()}" if d else "")

    # ---- keys / accept -----------------------------------------------------
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and self.edit.hasFocus():
            self.devices.setFocus()
            self.devices.keyPressEvent(e)
            return
        super().keyPressEvent(e)

    def accept(self):
        it = self.devices.currentItem()
        d = it.data(Qt.UserRole) if it else None
        if d is None:
            return
        self.chosen = d
        self.settings.setValue("picker/geometry", self.saveGeometry())
        self.settings.setValue("picker/type", max(0, self.type_group.checkedId()))
        super().accept()
