"""Browsable chip list: every device minipro supports on the TL866A, as a searchable table,
with the selected chip's own entry from infoic.xml / logicic.xml underneath."""
from __future__ import annotations

import os
import re

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
                               QComboBox, QLineEdit, QPlainTextEdit, QPushButton, QSplitter, QTableView, QVBoxLayout,
                               QWidget)

from .db import TYPE_NAMES, Database, Device, shows_as, unsupported_hint, voltage_hint

COLUMNS = ("Device", "Description", "Package", "Manufacturer", "Type", "Size", "Chip ID", "Pins")
LOGIC_COLUMNS = ("Device", "Description", "Package", "Pins", "Test steps", "Test")


def _test_from(d: Device) -> str:
    """Where a logic test comes from, and whether it has been checked on a real chip."""
    if d.source != "app" and not d.dram:
        return "minipro"
    return "Extra, untested" if d.untested else "Extra, tested"


def _steps(d: Device) -> int:
    """Number of test steps; a DRAM quick check builds its steps from dramtest."""
    if d.dram:
        from . import dramtest
        return len(dramtest.vectors(dramtest.CHIPS[d.dram]))
    return len(d.vectors)


def _plain_desc(d: Device) -> str:
    """The description without the '(untested)' note, for the Logic view's Test column."""
    s = d.description
    return s[:-len(" (untested)")] if s.endswith(" (untested)") else s


def _key(d: Device, col: int, logic: bool = False):
    if logic:
        return (d.base.upper(), _plain_desc(d).upper(), d.package, d.pins, _steps(d),
                _test_from(d))[col]
    return (d.base.upper(), d.description.upper(), d.package, d.maker.upper(), d.type_name,
            d.code_size + d.data_size, d.chip_id, d.pins)[col]


class _Model(QAbstractTableModel):
    """Filtering and sorting are done on the Python list: much faster than a proxy model
    calling back into Python for each of 14,000 rows."""

    def __init__(self, devices: list[Device]):
        super().__init__()
        self.all = devices
        self.devs = list(devices)
        self.words: list[str] = []
        self.type: int | None = None
        self.sort_col, self.sort_order = 3, Qt.AscendingOrder
        self.hay = {id(d): f"{d.name} {d.maker} {d.type_name} 0x{d.chip_id:X} {d.description}"
                           f"{' extra' if d.source == 'app' else ''}".upper()
                    for d in devices}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.devs)

    @property
    def logic(self) -> bool:
        return self.type == 5

    def columnCount(self, parent=QModelIndex()):
        return len(LOGIC_COLUMNS if self.logic else COLUMNS)

    def headerData(self, section, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            cols = LOGIC_COLUMNS if self.logic else COLUMNS
            return cols[section] if section < len(cols) else None
        return None

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        d = self.devs[idx.row()]
        if role == Qt.DisplayRole:
            if self.logic:
                return (d.base.replace(",", ", "), _plain_desc(d), d.package, str(d.pins) if d.pins else "",
                        str(_steps(d)), _test_from(d))[idx.column()]
            return (d.base, d.description, d.package, d.maker, d.type_name, d.size_text() if not d.is_logic else "",
                    f"0x{d.chip_id:X}" if d.chip_id else "", str(d.pins) if d.pins else "")[idx.column()]
        if role == Qt.ToolTipRole:
            if self.logic and idx.column() == 5:
                return {"minipro": "Test from minipro's own logic list",
                        "Extra, tested": "Extra test shipped with this app; it has passed on a real chip",
                        "Extra, untested": "Extra test shipped with this app; not yet checked on a real chip, "
                                           "so a FAIL may be the test's fault"}[_test_from(d)]
            return d.name
        return None

    def set_filter(self, text: str, typ: int | None = None):
        self.words = text.upper().split()
        if (typ == 5) != self.logic and self.sort_col >= len(LOGIC_COLUMNS if typ == 5 else COLUMNS):
            self.sort_col = 0
        self.type = typ
        self._rebuild()

    def sort(self, column, order=Qt.AscendingOrder):
        self.sort_col, self.sort_order = column, order
        self._rebuild()

    def _rebuild(self):
        self.beginResetModel()
        rows = [d for d in self.all if (self.type is None or shows_as(d, self.type))
                and all(w in self.hay[id(d)] for w in self.words)]
        c = self.sort_col
        lg = self.logic
        rows.sort(key=lambda d: (_key(d, c, lg), d.base.upper(), d.package),
                  reverse=self.sort_order == Qt.DescendingOrder)
        self.devs = rows
        self.endResetModel()


class _XmlIndex:
    """Finds one chip's entry in the XML files without parsing all 10 MB."""

    def __init__(self, infoic: str, logicic: str, dbtype: str = "INFOIC"):
        self.dbtype = dbtype           # the section of infoic.xml for the model in use
        from . import logicextra
        self.files = {"infoic": infoic, "logicic": logicic,
                      "app": logicextra.BUILTIN}
        self.text: dict[str, str] = {}
        self.where: dict[str, dict[str, int]] = {}

    def _load(self, key: str):
        if key in self.text:
            return
        path = self.files[key]
        txt = open(path, encoding="utf-8", errors="replace").read() if path and os.path.exists(path) else ""
        if key == "infoic":   # only the section for the model in use (e.g. database type="INFOIC")
            m = re.search(r'<database\s+type="%s"\s*>' % self.dbtype, txt)
            if m:
                end = txt.find("</database", m.end())
                lo, hi = m.start(), (end if end > 0 else len(txt))
            else:
                lo, hi = 0, len(txt)
        else:
            lo, hi = 0, len(txt)
        self.text[key] = txt
        idx = self.where[key] = {}
        for m in re.finditer(r'<ic\s+name="([^"]*)"', txt[lo:hi]):
            for n in m.group(1).split(","):
                idx.setdefault(n.strip(), lo + m.start())

    def entry(self, dev: Device) -> tuple[str, str]:
        key = dev.source if dev.source == "app" else "logicic" if dev.is_logic else "infoic"
        self._load(key)
        start = self.where[key].get(dev.name)
        if start is None:
            start = self.where[key].get(dev.base)
        if start is None:
            return "", self.files[key]
        k = key
        txt = self.text[k]
        close = txt.find("</ic>", start)
        selfclose = txt.find("/>", start)
        nxt = txt.find("<ic", start + 3)
        if selfclose != -1 and (close == -1 or selfclose < close) and (nxt == -1 or selfclose < nxt):
            end = selfclose + 2
        else:
            end = (close + 5) if close != -1 else len(txt)
        block = txt[start:end]
        indent = re.match(r"[ \t]*", txt[txt.rfind("\n", 0, start) + 1:]).group(0)
        block = "\n".join(l[len(indent):] if l.startswith(indent) else l for l in (indent + block).splitlines())
        return block, self.files[k]


class ChipListDialog(QDialog):
    def __init__(self, db: Database, parent=None, select_cb=None, typ: int | None = None):
        super().__init__(parent)
        self.setWindowTitle("Chip list")
        self.select_cb = select_cb
        self.db = db
        logic = os.path.join(os.path.dirname(db.infoic), "logicic.xml")
        from .db import MODELS
        self.xml = _XmlIndex(db.infoic, logic, MODELS[db.model][1])
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by part, description, package, manufacturer, type or chip ID (e.g. 27C256 DIP28, nand)")
        self.search.setClearButtonEnabled(True)
        top.addWidget(self.search, 1)
        self.type_box = QComboBox()
        self.type_box.addItem("All types", None)
        for t, name in TYPE_NAMES.items():
            self.type_box.addItem(name, t)
        if typ is not None:
            self.type_box.setCurrentIndex(max(0, self.type_box.findData(typ)))
        top.addWidget(self.type_box)
        self.count = QLabel()
        top.addWidget(self.count)
        lay.addLayout(top)

        self.model = _Model(db.devices)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.horizontalHeader().setSortIndicator(3, Qt.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 6)
        self.table.setAlternatingRowColors(True)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        self._widths()

        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.raw.setPlaceholderText("Select a chip to see its entry in minipro's chip list.")
        self.raw_label = QLabel()
        self.raw_label.setWordWrap(True)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table)
        w = QWidget()
        rl = QVBoxLayout(w)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.raw_label)
        rl.addWidget(self.raw)
        split.addWidget(w)
        split.setSizes([420, 220])
        lay.addWidget(split, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.hide()
        lay.addWidget(self.hint)

        bb = QDialogButtonBox()
        self.select_btn = QPushButton("Select this chip")
        self.select_btn.setEnabled(False)
        self.select_btn.clicked.connect(self._select)
        if select_cb:
            bb.addButton(self.select_btn, QDialogButtonBox.AcceptRole)
        bb.addButton(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.search.textChanged.connect(self._filter)
        self.type_box.currentIndexChanged.connect(lambda *_: self._filter(self.search.text()))
        self.table.selectionModel().currentRowChanged.connect(self._show)
        self.table.doubleClicked.connect(lambda *_: self._select() if select_cb else None)
        self._filter("")
        self.setWindowTitle("Logic ICs" if typ == 5 else "Chip list")
        self.resize(1100, 680)

    def _filter(self, text: str):
        typ = self.type_box.currentData()
        was_logic = self.model.logic
        if (typ == 5) != was_logic:      # switching between the two column layouts
            col = 0 if typ == 5 else 3
            self.model.sort_col = col
            self.table.horizontalHeader().setSortIndicator(col, Qt.AscendingOrder)
        self.model.set_filter(text, typ)
        if (typ == 5) != was_logic:
            self._widths()
        n = self.model.rowCount()
        total = sum(1 for d in self.model.all if typ is None or d.type == typ)
        self.count.setText(f"{n:,} of {total:,}")
        words = text.split()
        h = (voltage_hint(words[0]) or unsupported_hint(words[0], self.model.devs)) if len(words) == 1 else None
        self.hint.setText(h or "")
        self.hint.setVisible(bool(h))
        if n:
            self.table.setCurrentIndex(self.model.index(0, 0))
        else:
            self._show()

    def _widths(self):
        widths = (220, 330, 70, 50, 80, 120) if self.model.logic else (160, 230, 80, 150, 80, 140, 90, 50)
        for col, w in enumerate(widths):
            self.table.setColumnWidth(col, w)

    def _dev(self) -> Device | None:
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        return self.model.devs[idx.row()]

    def _show(self, *_):
        d = self._dev()
        self.select_btn.setEnabled(d is not None)
        if not d:
            self.raw.clear()
            self.raw_label.clear()
            return
        if d.banks:       # 27C400…27C322: not in minipro's list; runs as the 27C4096, bank by bank
            carrier = self.db.get(d.carrier)
            block, path = self.xml.entry(carrier) if carrier else ("", "")
            self.raw_label.setText(f"<b>{d.name}</b>: added by this app (not in minipro's chip list). It runs "
                                   f"as the {d.carrier} through a 27C4096-style adapter, {d.banks} bank"
                                   f"{'s' if d.banks > 1 else ''} of 512 KB. The {d.carrier} entry from "
                                   f"{os.path.basename(path)}:")
            self.raw.setPlainText(block or "(entry not found)")
            return
        if getattr(d, "dram", ""):    # 4164, 41256, 4464/41464: not in minipro's list
            from . import dramtest
            self.raw_label.setText(f"<b>{d.name}</b>: added by this app (minipro's TL866A/CS list has no "
                                   f"DRAM). Its quick check runs as a logic test, {d.dram}:")
            self.raw.setPlainText(dramtest.ic_xml(d.dram))
            return
        if getattr(d, "sram", ""):    # 2114, 2147, 5101 ...: not in minipro's list
            from . import ramtest
            self.raw_label.setText(f"<b>{d.name}</b>: added by this app (minipro's TL866A/CS list has no "
                                   f"1-bit or 4-bit static RAM). It runs as a logic test, {d.sram}:")
            self.raw.setPlainText(ramtest.ic_xml(d.sram))
            return
        block, path = self.xml.entry(d)
        where = " (extra tests shipped with this app)" if d.source == "app" else ""
        self.raw_label.setText(f"<b>{d.name}</b>: its entry in {os.path.basename(path)}{where}")
        self.raw.setPlainText(block or "(entry not found)")

    def _select(self):
        d = self._dev()
        if d and self.select_cb:
            self.accept()
            self.select_cb(d)
