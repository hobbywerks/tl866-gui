#!/usr/bin/env python3
"""Writes docs/EXTRA-LOGIC-TESTS.md: the table of the app's extra logic tests, tested and untested,
in part-number order (74 series, then 4000 series). tools/mark-tested.sh runs it after marking.
Run by hand:  python3 tools/extra-tests-page.py"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tl866gui.descriptions import logic_description  # noqa: E402

PKG = os.path.join(ROOT, "tl866gui")
OUT = os.path.join(ROOT, "docs", "EXTRA-LOGIC-TESTS.md")

ics = ET.parse(os.path.join(PKG, "logic_extra.xml")).getroot().iter("ic")
with open(os.path.join(PKG, "logic_extra_untested.txt")) as f:
    untested = {line.strip() for line in f if line.strip() and not line.startswith("#")}


def order(name):
    # 74 series first, then 4000 series; numeric within each (7491 before 74135)
    return (0 if name.startswith("74") else 1, int(re.sub(r"\D", "", name) or 0))


rows = []
for ic in sorted(ics, key=lambda e: order(e.get("name"))):
    name = ic.get("name")
    rows.append((name, logic_description(name), f"DIP{ic.get('pins')}", ic.get("voltage"),
                 str(len(ic.findall("vector"))), "Untested" if name in untested else "Tested"))

n_tested = sum(r[5] == "Tested" for r in rows)
lines = [
    "# Extra logic tests",
    "",
    f"TL866 Programmer adds tests for {len(rows)} logic chip types that minipro's own list doesn't have. "
    f"{n_tested} have passed on a real chip; the other {len(rows) - n_tested} are shown in the app as "
    "*(untested)*.",
    "",
    "Each test is for the part number, so it covers every maker and 5 V family of that part "
    "(e.g. 74LS169 and 74HC169, or CD4094BE and HEF4094BP), as minipro's own tests do.",
    "",
    "A FAIL on an untested chip may be the test's fault, so please report it on the "
    "[Issues page](https://github.com/hobbywerks/tl866-gui/issues), and a PASS on a known-good chip too. "
    "To suggest a new chip, give its part number and a link to its datasheet.",
    "",
    "| Chip | Description | Package | Supply | Test steps | Status |",
    "|---|---|---|---|---|---|",
]
lines += ["| " + " | ".join(r) + " |" for r in rows]
with open(OUT, "w") as f:
    f.write("\n".join(lines) + "\n")
print(f"Wrote {os.path.relpath(OUT, ROOT)}: {len(rows)} chips, {n_tested} tested.")
