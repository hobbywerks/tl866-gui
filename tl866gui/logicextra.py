"""Extra logic IC tests, added to minipro's logicic.xml.

Two sources, in this order of priority (an earlier one replaces a later one with the same name):
  1. the user's own file:  ~/.config/tl866-gui/my-logic-tests.xml
  2. the tests shipped with the app:  tl866gui/logic_extra.xml
  3. minipro's logicic.xml

minipro reads only one logic file, so for a logic test the app writes all three into one file in
the cache folder and passes it with --logicic. minipro itself is not changed.
"""
from __future__ import annotations

import hashlib
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

HERE = os.path.dirname(__file__)
BUILTIN = os.path.join(HERE, "logic_extra.xml")
UNTESTED = os.path.join(HERE, "logic_extra_untested.txt")     # app tests not yet run on a real chip
USER_DIR = os.path.expanduser("~/.config/tl866-gui")
USER_FILE = os.path.join(USER_DIR, "my-logic-tests.xml")
CACHE_DIR = os.path.expanduser("~/.cache/tl866-gui")

VALID = set("01LHCZXGV")

TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<!--
  Your own logic IC tests for TL866 Programmer.

  Add one <ic> per chip, then use Tools > My logic tests > Reload (or restart the app).
  A test here with the same name as a built-in one replaces it.

  <ic name="..."         part number as you want to search for it, e.g. 4094
      tested="no"        optional: shows the test as untested until a good chip has passed it
      description="..."  optional: what the chip does
      type="5"           always 5 (logic)
      voltage="5V"       supply voltage
      pins="16">         pin count (DIP, even number, up to 40)

  Each <vector> is one test step, with one letter per pin, pin 1 first:
      0 / 1   drive the pin low / high
      C       clock: the pin goes high then low during the step (the pins are read after)
      L / H   the chip must output low / high on this pin
      Z       the chip's output must be off (reads high)
      X       ignore this pin
      G       ground pin          V  supply pin

  Write the steps from the chip's datasheet, then try the test on a chip you know is good.
  Example (a 7400, quad 2-input NAND; minipro already has this one):

  <ic name="MY7400" description="Quad 2-input NAND gate (example)" type="5" voltage="5V" pins="14">
    <vector id="00"> 0 0 H 0 0 H G H 0 0 H 0 0 V </vector>
    <vector id="01"> 0 1 H 0 1 H G H 1 0 H 1 0 V </vector>
    <vector id="02"> 1 0 H 1 0 H G H 0 1 H 0 1 V </vector>
    <vector id="03"> 1 1 L 1 1 L G L 1 1 L 1 1 V </vector>
  </ic>
-->
<logicic>
  <database type="LOGIC">
    <manufacturer name="Logic Ic">

    </manufacturer>
  </database>
</logicic>
"""


@dataclass
class ExtraIC:
    name: str
    pins: int
    voltage: str
    vectors: list
    description: str = ""
    source: str = ""             # "app" or "user"
    tested: bool = True          # False: tested="no", not yet run on a real chip
    element: ET.Element | None = None


@dataclass
class LoadResult:
    ics: list = field(default_factory=list)
    problems: list = field(default_factory=list)     # human-readable lines


def _check(ic: ET.Element, where: str) -> tuple[ExtraIC | None, str | None]:
    name = (ic.get("name") or "").strip()
    if not name:
        return None, f"{where}: an <ic> has no name"
    try:
        pins = int(ic.get("pins") or 0)
    except ValueError:
        pins = 0
    if pins < 4 or pins > 40 or pins % 2:
        return None, f"{where}: {name}: pins must be an even number from 4 to 40"
    vecs = []
    for i, v in enumerate(ic.findall("vector")):
        cells = (v.text or "").split()
        if len(cells) != pins:
            return None, f"{where}: {name}: step {i} has {len(cells)} letters, needs {pins}"
        bad = sorted(set(c.upper() for c in cells) - VALID)
        if bad:
            return None, f"{where}: {name}: step {i} uses {', '.join(bad)} (allowed: 0 1 C L H Z X G V)"
        vecs.append([c.upper() for c in cells])
    if not vecs:
        return None, f"{where}: {name}: no <vector> steps"
    if not any("G" in v for v in vecs) or not any("V" in v for v in vecs):
        return None, f"{where}: {name}: needs a G (ground) and a V (supply) pin"
    tested = (ic.get("tested") or "yes").strip().lower() not in ("no", "false", "0")
    return ExtraIC(name, pins, ic.get("voltage") or "5V", vecs, (ic.get("description") or "").strip(),
                   tested=tested, element=ic), None


def _read(path: str, source: str, res: LoadResult):
    if not os.path.isfile(path):
        return
    where = "your logic tests" if source == "user" else "built-in extra tests"
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        res.problems.append(f"{where}: not valid XML ({e})")
        return
    for ic in root.iter("ic"):
        x, err = _check(ic, where)
        if err:
            res.problems.append(err)
        else:
            x.source = source
            res.ics.append(x)


def untested_names() -> set:
    try:
        with open(UNTESTED, encoding="utf-8") as f:
            return {ln.strip().upper() for ln in f if ln.strip() and not ln.lstrip().startswith("#")}
    except OSError:
        return set()


def load() -> LoadResult:
    """User tests first, then the app's; a name appears once (the first wins)."""
    res = LoadResult()
    _read(USER_FILE, "user", res)
    _read(BUILTIN, "app", res)
    untested = untested_names()
    for x in res.ics:
        if x.source == "app":
            x.tested = x.name.upper() not in untested
    seen, out = set(), []
    for x in res.ics:
        if x.name.upper() not in seen:
            seen.add(x.name.upper())
            out.append(x)
    res.ics = out
    return res


def stamp() -> tuple:
    st = []
    for f in (USER_FILE, BUILTIN, UNTESTED):
        try:
            s = os.stat(f)
            st.append((f, s.st_mtime_ns, s.st_size))
        except OSError:
            st.append((f, 0, 0))
    return tuple(st)


def ensure_user_file() -> str:
    if not os.path.isfile(USER_FILE):
        os.makedirs(USER_DIR, exist_ok=True)
        with open(USER_FILE, "w", encoding="utf-8") as f:
            f.write(TEMPLATE)
    return USER_FILE


def merged_logicic(minipro_logicic: str) -> str | None:
    """A logicic.xml with the extra tests first and minipro's after, for --logicic.
    None if there are no extra tests (then minipro's own file is used)."""
    res = load()
    if not res.ics:
        return None
    parts = []
    for x in res.ics:
        e = ET.Element("ic", {"name": x.name, "type": "5", "voltage": x.voltage, "pins": str(x.pins)})
        for i, v in enumerate(x.vectors):
            ve = ET.SubElement(e, "vector", {"id": f"{i:02d}"})
            ve.text = " " + " ".join(v) + " "
        parts.append("      " + ET.tostring(e, encoding="unicode"))
    extra = "\n".join(parts)
    try:
        with open(minipro_logicic, encoding="utf-8") as f:
            base = f.read()
    except OSError:
        return None
    key = "<manufacturer"
    i = base.find(key)
    j = base.find(">", i) if i >= 0 else -1
    if j < 0:
        return None
    text = base[:j + 1] + "\n" + extra + "\n" + base[j + 1:]
    os.makedirs(CACHE_DIR, exist_ok=True)
    h = hashlib.sha1(text.encode()).hexdigest()[:12]
    out = os.path.join(CACHE_DIR, f"logicic-merged-{h}.xml")
    if not os.path.isfile(out):
        for old in os.listdir(CACHE_DIR):
            if old.startswith("logicic-merged-"):
                try:
                    os.remove(os.path.join(CACHE_DIR, old))
                except OSError:
                    pass
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
    return out


# ---- dialog: Tools > My logic tests… ---------------------------------------------------------
def dialog(parent, db, reload_cb):
    from PySide6.QtCore import QUrl, Qt
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPushButton, QVBoxLayout

    dlg = QDialog(parent)
    dlg.setWindowTitle("My logic tests")
    lay = QVBoxLayout(dlg)
    info = QLabel()
    info.setWordWrap(True)
    info.setTextFormat(Qt.RichText)
    info.setMinimumWidth(520)
    lay.addWidget(info)

    def refresh():
        mine = [d.base for d in db.devices if d.is_logic and d.source == "user"]
        extra = [d.base + ("" if not d.untested else "*") for d in db.devices if d.is_logic and d.source == "app"]
        txt = ("You can add your own 74/40-series logic tests. They go in one file, in the same "
               "format as minipro's logic list; the file explains the format and has an example.<br><br>"
               f"<b>File:</b> <code>{USER_FILE}</code><br>"
               f"<b>Your tests:</b> {', '.join(mine) if mine else 'none yet'}<br>"
               f"<b>Extra tests shipped with the app:</b> {', '.join(extra) if extra else 'none'}<br>"
               + ("<i>* not yet checked on a real chip</i><br>" if any(e.endswith("*") for e in extra) else "")
               + "<br>"
               "After editing the file, press <b>Reload</b>. A test with the same name as a built-in "
               "one replaces it. Try a new test on a chip you know is good before trusting it.")
        probs = getattr(db, "logic_problems", [])
        if probs:
            txt += "<br><br><b>Problems found (these tests were skipped):</b><br>" + "<br>".join(probs)
        info.setText(txt)

    bb = QDialogButtonBox()
    b_edit = QPushButton("Open the file")
    b_dir = QPushButton("Open the folder")
    b_reload = QPushButton("Reload")
    for b in (b_edit, b_dir, b_reload):
        bb.addButton(b, QDialogButtonBox.ActionRole)
    bb.addButton(QDialogButtonBox.Close)
    bb.rejected.connect(dlg.reject)
    b_edit.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(ensure_user_file())))
    b_dir.clicked.connect(lambda: (ensure_user_file(), QDesktopServices.openUrl(QUrl.fromLocalFile(USER_DIR))))

    def do_reload():
        nonlocal db
        db = reload_cb()
        refresh()
    b_reload.clicked.connect(do_reload)
    lay.addWidget(bb)
    refresh()
    dlg.exec()
