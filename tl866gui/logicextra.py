"""Extra logic IC tests shipped with the app (logic_extra.xml), added to minipro's logicic.xml.

An entry here with the same name as one of minipro's replaces it. minipro reads only one logic
file, so for a logic test the app writes both into one file in the cache folder and passes it
with --logicic. minipro itself is not changed. Tests not yet run on a real chip are listed in
logic_extra_untested.txt.
"""
from __future__ import annotations

import hashlib
import re
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

HERE = os.path.dirname(__file__)
BUILTIN = os.path.join(HERE, "logic_extra.xml")
UNTESTED = os.path.join(HERE, "logic_extra_untested.txt")     # app tests not yet run on a real chip
CACHE_DIR = os.path.expanduser("~/.cache/tl866-gui")

VALID = set("01LHCZXGV")
VOLTAGES = ("5V", "3V3", "2V5", "1V8")          # the only values minipro accepts for logic tests



@dataclass
class ExtraIC:
    name: str
    pins: int
    voltage: str
    vectors: list
    description: str = ""
    source: str = "app"
    tested: bool = True          # False: tested="no", not yet run on a real chip
    element: ET.Element | None = None


@dataclass
class LoadResult:
    ics: list = field(default_factory=list)
    problems: list = field(default_factory=list)     # human-readable lines


# socket pins minipro can switch to ground or supply in a logic test on the TL866A/CS
# (its tl866a.c tables, less ZIF 17-24, which it refuses for logic tests)
GND_ZIF = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 30, 31, 32, 34, 35, 36, 37, 38, 39, 40}
VCC_ZIF = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 30, 32, 33, 34, 35, 36, 37, 38, 39, 40}


def _check(ic: ET.Element, where: str) -> tuple[ExtraIC | None, str | None]:
    name = (ic.get("name") or "").strip()
    if not name:
        return None, f"{where}: an <ic> has no name"
    if len(name) > 30 or not re.fullmatch(r"[A-Za-z0-9_()/.+-]+", name):
        return None, (f"{where}: {name[:40]}: names can be up to 30 letters, digits and - _ ( ) / . + "
                      "(no spaces or commas)")
    try:
        pins = int(ic.get("pins") or 0)
    except ValueError:
        pins = 0
    if pins < 4 or pins > 40 or pins % 2:
        return None, f"{where}: {name}: pins must be an even number from 4 to 40"
    volt = (ic.get("voltage") or "5V").strip()
    if volt not in VOLTAGES:
        return None, f"{where}: {name}: voltage must be one of {', '.join(VOLTAGES)} (not {volt})"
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
    for i, v in enumerate(vecs):
        for k, c in enumerate(v):
            if c not in ("G", "V"):
                continue
            zif = k + 1 if k < pins // 2 else 40 - (pins - 1 - k)
            if zif not in (GND_ZIF if c == "G" else VCC_ZIF):
                kind = "ground (G)" if c == "G" else "supply (V)"
                return None, (f"{where}: {name}: step {i}: the TL866A/CS can't put {kind} on "
                              f"chip pin {k + 1} (socket pin {zif})")
    tested = (ic.get("tested") or "yes").strip().lower() not in ("no", "false", "0")
    return ExtraIC(name, pins, volt, vecs, (ic.get("description") or "").strip(),
                   tested=tested, element=ic), None


def _read(path: str, source: str, res: LoadResult):
    if not os.path.isfile(path):
        return
    where = "built-in extra tests"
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
    """The app's extra tests; a name appears once (the first wins)."""
    res = LoadResult()
    _read(BUILTIN, "app", res)
    untested = untested_names()
    for x in res.ics:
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
    for f in (BUILTIN, UNTESTED):
        try:
            s = os.stat(f)
            st.append((f, s.st_mtime_ns, s.st_size))
        except OSError:
            st.append((f, 0, 0))
    return tuple(st)



def single_test_xml(name: str, pins: int, voltage: str, vectors: list) -> str:
    """A logicic.xml holding just one test, for --logicic (the 3.3 V copies of tests)."""
    e = ET.Element("ic", {"name": name, "type": "5", "voltage": voltage, "pins": str(pins)})
    for i, v in enumerate(vectors):
        ve = ET.SubElement(e, "vector", {"id": f"{i:02d}"})
        ve.text = " " + " ".join(v) + " "
    return ('<?xml version="1.0" encoding="utf-8"?>\n<logicic>\n  <database type="LOGIC">\n'
            '    <manufacturer name="Logic Ic">\n      ' + ET.tostring(e, encoding="unicode") +
            "\n    </manufacturer>\n  </database>\n</logicic>\n")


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
