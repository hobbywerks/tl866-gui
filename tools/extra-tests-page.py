#!/usr/bin/env python3
"""Writes docs/EXTRA-LOGIC-TESTS.md (shown as "Extra chip tests"): a summary, then the app's extra logic tests, tested and untested,
in part-number order (74 series, then 4000 series), then the DRAM quick checks (dramtest.py) and the
1-bit and 4-bit static RAMs (ramtest.py). tools/mark-tested.sh runs it after marking.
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
    rows.append((name, logic_description(name), f"DIP{ic.get('pins')}",
                 str(len(ic.findall("vector"))), "Untested" if name in untested else "Tested"))

# DRAM quick checks: built in tl866gui/dramtest.py, one picker entry per part number
from tl866gui import dramtest  # noqa: E402

# Where each DRAM type turns up: a few well-known examples, not a complete list
USES = {
    "TMS4532-3": "ZX Spectrum 48K (upper 32 KB)",
    "TMS4532-4": "ZX Spectrum 48K (upper 32 KB)",
    "MSM3732L": "ZX Spectrum 48K (upper 32 KB)",
    "MSM3732H": "ZX Spectrum 48K (upper 32 KB)",
    "4416": "Commodore 16, Commodore 128 (80-column video memory)",
    "4164": "Commodore 64 (early boards), Apple IIe, IBM PC, Atari 800XL, Amstrad CPC 464, "
            "TRS-80 Color Computer 2",
    "41256": "IBM PC/XT (256–640 KB boards), Atari 520ST and 1040ST, Macintosh 512K",
    "4464": "Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s)",
    "41464": "Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s)",
    "44256": "VGA cards, 286 and 386 PC motherboards",
    "514256": "VGA cards, 286 and 386 PC motherboards",
    "411000": "286 and 386 PC motherboards and memory cards",
    "511000": "286 and 386 PC motherboards and memory cards",
}


def kbits(n_bytes):
    k = n_bytes * 8 // 1024
    return f"{k // 1024} Mbit" if k >= 1024 else f"{k} Kbit"


def kbytes(n_bytes):
    return f"{n_bytes // 1024} KB"


drams = []
for part, (test, pins, org, size) in dramtest.DEVICES.items():
    c = dramtest.CHIPS[test]
    drams.append((part, org, f"{kbits(size)} ({kbytes(size)})", f"DIP{pins}",
                  str(len(dramtest.vectors(c))), USES.get(part, ""),
                  "Untested" if test in dramtest.UNTESTED else "Tested"))
drams.sort(key=lambda r: (int(r[3][3:]), int(re.search(r"\d+", r[0]).group()), r[0]))

# 1-bit and 4-bit static RAMs: built in tl866gui/ramtest.py
from tl866gui import ramtest  # noqa: E402
SRAM_COVERS = {
    "2114": "9114, 5114, TMS4045", "2148": "2149, 6148", "6514": "(address latched by chip select)",
    "5101": "CDP1822", "2147": "", "6147": "", "2167": "", "6167": "", "2168": "", "6168": "",
}
srams = []
for part, (test, pins, org, size) in ramtest.DEVICES.items():
    srams.append((part, org, f"{size} bytes" if size < 1024 else kbytes(size), f"DIP{pins}",
                  str(len(ramtest.vectors(ramtest.CHIPS[test]))), SRAM_COVERS[part],
                  "Untested" if test in ramtest.UNTESTED else "Tested"))
srams.sort(key=lambda r: (int(r[3][3:]), int(r[0])))


def tested_text(rows, what):
    n = sum(r[-1] == "Tested" for r in rows)
    if n == 0:
        return "None has passed on a real chip yet."
    if n == len(rows):
        return f"All {n} have passed on a real chip."
    return f"{n} have passed on a real chip; the other {len(rows) - n} {'is' if len(rows) - n == 1 else 'are'} untested."


n_tested = sum(r[4] == "Tested" for r in rows)


def count_tested(group):
    return sum(r[-1] == "Tested" for r in group)


lines = [
    "# Extra chip tests",
    "",
    "TL866 Programmer adds tests for chips that minipro's own lists don't have. They run like "
    "minipro's logic tests, at 5 V logic levels, and never use the programming voltage. "
    "Every pass below was on a TL866A. They run on the TL866II+, T48, T56 and T76 too, but haven't "
    "been tried on those yet.",
    "",
    "| Group | Chips | Passed on a real chip |",
    "|---|---|---|",
    f"| [Logic ICs](#logic-ics) (74 and 4000 series) | {len(rows)} | {n_tested} |",
    f"| [DRAM quick checks](#dram-quick-checks) | {len(drams)} | {count_tested(drams)} |",
    f"| [1-bit and 4-bit static RAMs](#1-bit-and-4-bit-static-rams) | {len(srams)} | {count_tested(srams)} |",
    "",
    "A test that hasn't passed on a real chip yet is shown in the app as *(untested)*. A FAIL on one "
    "of those may be the test's fault, so please report it on the "
    "[Issues page](https://github.com/hobbywerks/tl866-gui/issues), and a PASS on a known-good chip too. "
    "To suggest a new chip, give its part number and a link to its datasheet.",
    "",
    "## Logic ICs",
    "",
    f"Tests for {len(rows)} logic chip types. " + tested_text(rows, "logic"),
    "",
    "Each test is for the part number, so it covers every maker and 5 V family of that part "
    "(e.g. 74LS169 and 74HC169, or CD4094BE and HEF4094BP), as minipro's own tests do.",
    "",
    "| Chip | Description | Package | Test steps | Status |",
    "|---|---|---|---|---|",
]
lines += ["| " + " | ".join(r) + " |" for r in rows]
lines += [
    "",
    "## DRAM quick checks",
    "",
    f"Quick checks for {len(drams)} DRAM part numbers. " + tested_text(drams, "dram"),
    "",
    "minipro's list has no DRAM. The check writes a few cells for each address and data line and "
    "reads each one straight back. The programmer is far too slow for DRAM timing, so it relies on the "
    "cells holding their data for that moment, which they do at room temperature. It finds dead chips "
    "and bad address lines, data lines and decoders, but it isn't a full memory test.",
    "",
    "The 4464 and 41464, the 44256 and 514256, and the 411000 and 511000 are the same chip under "
    "different makers' numbers, and each pair shares one test. Makers' part numbers such as TMS4164, "
    "HM50464, KM44C256 or MB81C1000 find these entries too. The TMS4532 "
    "and MSM3732 are 64K chips sold as 32K with one good half, so pick the entry that matches the "
    "marking: the last digit of a TMS4532 (3 or 4), or the letter of an MSM3732 (L or H). The 4116 and "
    "other DRAMs that need +12 V and −5 V can't be tested.",
    "",
    "| Chip | Organization | Size | Package | Test steps | Found in (examples) | Status |",
    "|---|---|---|---|---|---|---|",
]
lines += ["| " + " | ".join(r) + " |" for r in drams]
lines += [
    "",
    "## 1-bit and 4-bit static RAMs",
    "",
    f"Tests for {len(srams)} static RAM part numbers. " + tested_text(srams, "sram"),
    "",
    "minipro's RAM list has only 8-bit chips. The test checks every address and data line, as the "
    "test for the larger static RAMs does. Testing overwrites the chip's contents.",
    "",
    "The older and faster types draw a lot of current, which can pull the programmer's 5 V supply down, "
    "so a good 2114, 2147, 2148, 2167 or 2168 may fail. A PASS is still a PASS. The 5101 and other "
    "CMOS types draw much less.",
    "",
    "| Chip | Organization | Size | Package | Test steps | Also covers | Status |",
    "|---|---|---|---|---|---|---|",
]
lines += ["| " + " | ".join(r) + " |" for r in srams]
with open(OUT, "w") as f:
    f.write("\n".join(lines) + "\n")
print(f"Wrote {os.path.relpath(OUT, ROOT)}: {len(rows)} logic chips, {n_tested} tested; "
      f"{len(drams)} DRAMs, {sum(r[-1] == 'Tested' for r in drams)} tested; "
      f"{len(srams)} static RAMs, {sum(r[-1] == 'Tested' for r in srams)} tested.")
