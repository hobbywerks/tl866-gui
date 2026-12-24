"""DRAM quick check (2118, 4164, TMS4532/MSM3732, 4416, 41256, 4464/41464, 44256/514256,
411000/511000) built from minipro's logic-IC tester, like the SRAM test in ramtest.py: 5 V logic
levels only, never the programming voltage.

The tester is slow: it sets one pin per USB message, so a step takes tens of milliseconds, far
outside DRAM timing (a row may stay selected for about 10 µs, and every row needs a refresh within
2–4 ms). Holding a row selected longer doesn't harm the chip, and at room temperature DRAM cells
normally keep their data for a second or more, so the check keeps every write-then-read short:

* For each address pin, two cells that differ only in that pin, once as a row address and once
  as a column address, get opposite values and are read straight back. A stuck or open address
  pin makes the two cells the same cell, so the first read returns the second value.
* Opposite values (0/1, or complementary 4-bit patterns) also check every data line both ways.

It's a quick check of the pins and the decoders, not a full memory test: a few cells out of
65,536 or 262,144, and no refresh or speed test. Timing rule, as for any latch-style test on
this tester: address and data never change in the same step as /RAS, /CAS or /WE.
"""
from __future__ import annotations

import re

# Chip pin numbers (1-based) from the standard pinouts. "addr" is A0 upward (each pin carries a
# row bit and then a column bit). x1 parts have "din"/"dout"; x4 parts have "dq" and "oe".
# "high" pins are held at logic 1 (pin 1 of a 4164 is unused, or /REFRESH on a few makes);
# "low" pins at logic 0 (unused pins, and the 1M x 1's TF pin, which only acts above Vcc).
# "cols" lists the address lines (by number) that carry a column bit, when not all of them do, and
# "col0" is a column address bit held at 1 throughout (the TMS4532's good-half select).
# "exact" part numbers must match completely, "match" is a pattern for the whole part number.
CHIPS = {
    "DRAM4164-TEST": {          # 64K x 1, 16-pin
        "parts": ["4164", "4864", "4564", "3764"],
        "pins": 16, "addr": [5, 7, 6, 12, 11, 10, 13, 9],
        "din": 2, "dout": 14, "we": 3, "ras": 4, "cas": 15, "vcc": 8, "gnd": 16, "high": [1],
    },
    "DRAM2118-TEST": {          # 16K x 1, 16-pin, +5 V only (pin 1 is unused, or /RFSH on the MK4516)
        "parts": ["2118", "8118", "4816"], "exact": True, "match": r"(MK|MCM)4516",
        "pins": 16, "addr": [5, 7, 6, 12, 11, 10, 13],
        "din": 2, "dout": 14, "we": 3, "ras": 4, "cas": 15, "vcc": 8, "gnd": 16, "high": [1],
    },
    # 32K x 1: a 64K chip sold with one good half, chosen by A7 (pin 9) in the column address
    "DRAM4532L-TEST": {         # good half at column A7 = 0
        "parts": [], "match": r"4532\D*\d*\D*3$|3732\W*L|3732\D*\d+\W*L$",
        "pins": 16, "addr": [5, 7, 6, 12, 11, 10, 13, 9], "cols": [0, 1, 2, 3, 4, 5, 6],
        "din": 2, "dout": 14, "we": 3, "ras": 4, "cas": 15, "vcc": 8, "gnd": 16, "high": [1],
    },
    "DRAM4532H-TEST": {         # good half at column A7 = 1
        "parts": [], "match": r"4532\D*\d*\D*4$|3732\W*H|3732\D*\d+\W*H$",
        "pins": 16, "addr": [5, 7, 6, 12, 11, 10, 13, 9], "cols": [0, 1, 2, 3, 4, 5, 6], "col0": 0x80,
        "din": 2, "dout": 14, "we": 3, "ras": 4, "cas": 15, "vcc": 8, "gnd": 16, "high": [1],
    },
    "DRAM4416-TEST": {          # 16K x 4, 18-pin, pinned like the 4464; the column address is on A1-A6
        "parts": ["4416", "81416", "48416"], "exact": True,
        "pins": 18, "addr": [14, 13, 12, 11, 8, 7, 6, 10], "cols": [1, 2, 3, 4, 5, 6],
        "dq": [2, 3, 15, 17], "oe": 1, "we": 4, "ras": 5, "cas": 16, "vcc": 9, "gnd": 18,
    },
    "DRAM41256-TEST": {         # 256K x 1, 16-pin, A8 on pin 1
        "parts": ["41256", "50256", "81256", "4256"],
        "pins": 16, "addr": [5, 7, 6, 12, 11, 10, 13, 9, 1],
        "din": 2, "dout": 14, "we": 3, "ras": 4, "cas": 15, "vcc": 8, "gnd": 16,
    },
    "DRAM4464-TEST": {          # 64K x 4, 18-pin, /OE on pin 1
        "parts": ["4464", "41464", "50464", "81464"],
        "pins": 18, "addr": [14, 13, 12, 11, 8, 7, 6, 10],
        "dq": [2, 3, 15, 17], "oe": 1, "we": 4, "ras": 5, "cas": 16, "vcc": 9, "gnd": 18,
    },
    "DRAM44256-TEST": {         # 256K x 4, 20-pin; pin 5 unused (A9 on the 1M x 4 514400), held low
        "parts": ["44256", "514256", "814256", "424256", "44C256", "4C4256"],
        "pins": 20, "addr": [6, 7, 8, 9, 11, 12, 13, 14, 15],
        "dq": [1, 2, 18, 19], "oe": 16, "we": 3, "ras": 4, "cas": 17, "vcc": 10, "gnd": 20, "low": [5],
    },
    "DRAM411000-TEST": {        # 1M x 1, 18-pin; pin 4 unused or TF (test mode only above Vcc), held low
        "parts": ["411000", "421000", "511000", "41C1000", "81C1000", "4C1024"],
        "pins": 18, "addr": [5, 6, 7, 8, 10, 11, 12, 13, 14, 15],
        "din": 1, "dout": 17, "we": 2, "ras": 3, "cas": 16, "vcc": 9, "gnd": 18, "low": [4],
    },
}

INIT_CYCLES = 8          # /RAS cycles a DRAM needs after power-up before it's used

# Picker entries: base name -> (test, pins, organisation, size in bytes). The 4464 and 41464 are
# the same 64K x 4 chip under different makers' numbers.
DEVICES = {
    "2118": ("DRAM2118-TEST", 16, "16K × 1", 2 * 1024),
    "TMS4532-3": ("DRAM4532L-TEST", 16, "32K × 1", 4 * 1024),
    "TMS4532-4": ("DRAM4532H-TEST", 16, "32K × 1", 4 * 1024),
    "MSM3732L": ("DRAM4532L-TEST", 16, "32K × 1", 4 * 1024),
    "MSM3732H": ("DRAM4532H-TEST", 16, "32K × 1", 4 * 1024),
    "4416": ("DRAM4416-TEST", 18, "16K × 4", 8 * 1024),
    "4164": ("DRAM4164-TEST", 16, "64K × 1", 8 * 1024),
    "41256": ("DRAM41256-TEST", 16, "256K × 1", 32 * 1024),
    "4464": ("DRAM4464-TEST", 18, "64K × 4", 32 * 1024),
    "41464": ("DRAM4464-TEST", 18, "64K × 4", 32 * 1024),
    "44256": ("DRAM44256-TEST", 20, "256K × 4", 128 * 1024),
    "514256": ("DRAM44256-TEST", 20, "256K × 4", 128 * 1024),
    "411000": ("DRAM411000-TEST", 18, "1M × 1", 128 * 1024),
    "511000": ("DRAM411000-TEST", 18, "1M × 1", 128 * 1024),
}
MAKER = "DRAM quick check"
# Tests not yet passed by a real, known-good chip. Remove a name once one passes.
UNTESTED = {"DRAM2118-TEST", "DRAM4532L-TEST", "DRAM4532H-TEST", "DRAM4416-TEST", "DRAM4464-TEST",
            "DRAM44256-TEST", "DRAM411000-TEST"}


def devices() -> list:
    """Chip entries for the picker: minipro's TL866A/CS list has no DRAM."""
    from .db import Device
    return [Device(name=f"{base}@DIP{pins}", base=base, package=f"DIP{pins}", maker=MAKER, type=4,
                   code_size=size, pins=pins, untested=test in UNTESTED, dram=test,
                   desc=f"{org} dynamic RAM")
            for base, (test, pins, org, size) in DEVICES.items()]


def ic_xml(name: str) -> str:
    """One test as a logicic.xml <ic> entry (shown in the chip list)."""
    c = CHIPS[name]
    lines = [f'<ic name="{name}" type="5" voltage="5V" pins="{c["pins"]}">']
    lines += [f'  <vector id="{i:03d}"> {v} </vector>' for i, v in enumerate(vectors(c))]
    return "\n".join(lines + ["</ic>"])


def test_for(part: str) -> str | None:
    """Which test covers a part number such as TMS4164-15 or HM50464P."""
    up = part.upper()
    digits = re.sub(r"[^0-9]", " ", up).split()
    whole = up.split("@")[0].strip()
    for name, c in CHIPS.items():
        if "match" in c and re.search(rf"(?<![0-9])(?:{c['match']})", whole):
            return name
        for p in c["parts"]:
            if c.get("exact"):
                if p in digits:
                    return name
            elif p.isdigit():
                if any(d == p or (len(d) > len(p) and d.startswith(p)) for d in digits):
                    return name
            elif re.search(rf"(?<![0-9]){p}", up):       # KM44C256, MB81C1000: a letter in the number
                return name
    return None


def bits(c) -> int:
    return len(c.get("dq", [])) or 1


def test_plan(c):
    """[(kind, k, a, b)]: for address pin k as a row ("row") and a column ("col") address, the
    value a for the cell at row 0 / column 0 and b for the cell that differs in pin k."""
    n, w = len(c["addr"]), bits(c)
    full = (1 << w) - 1
    pats = [0b0101, 0b0011, 0b0000, 0b0110] if w == 4 else [0, 1]
    plan = []
    for k in range(n):
        for kind in ("row", "col"):
            if kind == "col" and k not in c.get("cols", range(n)):
                continue
            a = pats[(2 * k + (kind == "col")) % len(pats)] & full
            plan.append((kind, k, a, a ^ full))
    return plan


class _Builder:
    def __init__(self, c):
        self.c = c
        self.s = {"addr": 0, "data": None, "ras": 1, "cas": 1, "we": 1, "oe": 1}
        self.out, self.meta = [], []

    def step(self, expect=None, meta=None, **change):
        self.s.update(change)
        c, s = self.c, self.s
        v = ["X"] * c["pins"]
        v[c["gnd"] - 1], v[c["vcc"] - 1] = "G", "V"
        for i, p in enumerate(c["addr"]):
            v[p - 1] = str((s["addr"] >> i) & 1)
        for p in c.get("high", []):
            v[p - 1] = "1"
        for p in c.get("low", []):
            v[p - 1] = "0"
        v[c["ras"] - 1], v[c["cas"] - 1], v[c["we"] - 1] = str(s["ras"]), str(s["cas"]), str(s["we"])
        if "oe" in c:
            v[c["oe"] - 1] = str(s["oe"])
        if "dq" in c:
            for i, p in enumerate(c["dq"]):
                if expect is not None:
                    v[p - 1] = "H" if (expect >> i) & 1 else "L"
                elif s["data"] is not None:
                    v[p - 1] = str((s["data"] >> i) & 1)
        else:
            v[c["din"] - 1] = str(s["data"] or 0)
            if expect is not None:
                v[c["dout"] - 1] = "H" if expect & 1 else "L"
        self.out.append(" ".join(v))
        self.meta.append(meta)

    def write(self, row, col, val):
        # set up, /RAS, column with /WE low (early write: the chip doesn't drive the data pins),
        # /CAS latches the data, then release /CAS, /WE and /RAS one at a time
        self.step(addr=row, data=val)
        self.step(ras=0)
        self.step(addr=col, we=0)
        self.step(cas=0)
        self.step(cas=1)
        self.step(we=1)
        self.step(ras=1, data=None)

    def read(self, row, col, val, meta):
        self.step(addr=row, data=None)
        self.step(ras=0)
        self.step(addr=col)
        self.step(cas=0, oe=0, expect=val, meta=meta)
        self.step(cas=1, oe=1)
        self.step(ras=1)


def build(c):
    """(vectors, meta): meta[i] is None, or (kind, k, which, expected) for a checked read."""
    b = _Builder(c)
    b.step()                                              # power up, everything inactive
    for _ in range(INIT_CYCLES):
        b.step(ras=0)
        b.step(ras=1)
    c0 = c.get("col0", 0)
    for kind, k, a, v in test_plan(c):
        other = (1 << k, c0) if kind == "row" else (0, c0 | 1 << k)
        b.write(0, c0, a)
        b.write(*other, v)
        b.read(0, c0, a, (kind, k, "base", a))
        b.read(*other, v, (kind, k, "other", v))
    b.step()
    return b.out, b.meta


def vectors(c):
    return build(c)[0]


def logicic_xml() -> str:
    parts = ['<?xml version="1.0" encoding="utf-8"?>', "<logicic>", '  <database type="LOGIC">',
             '    <custom name="DRAM quick checks (tl866-gui)">']
    for name in CHIPS:
        parts += ["      " + line for line in ic_xml(name).splitlines()]
    parts += ["    </custom>", "  </database>", "</logicic>", ""]
    return "\n".join(parts)


def explain(name: str, pins_hdr: list[str], rows) -> list[str]:
    """Turn minipro's logic-test table into findings: which address or data lines are suspect."""
    findings = _explain(name, rows)
    if name.startswith("DRAM4532"):
        this, other = ("TMS4532-3 and MSM3732L", "TMS4532-4 and MSM3732H")
        if name == "DRAM4532H-TEST":
            this, other = other, this
        findings.append(f"Check the marking: this test is only for the {this}. The {other} have the other "
                        "half good, so they fail it")
    return findings


def _explain(name: str, rows) -> list[str]:
    c = CHIPS[name]
    _vecs, meta = build(c)
    data_pins = c.get("dq") or [c["dout"]]
    every = set(range(len(data_pins)))
    groups, reads, failed = {}, 0, 0
    tally = {(b, lvl): [0, 0] for b in every for lvl in (0, 1)}      # (bit, expected) -> [reads, wrong]
    for i, m in enumerate(meta):
        if m is None or i >= len(rows):
            continue
        kind, k, which, want = m
        wrong = {bit for bit, p in enumerate(data_pins) if rows[i][1][p - 1].endswith("-")}
        groups.setdefault((kind, k), {})[which] = wrong
        reads += 1
        failed += bool(wrong)
        for b in every:
            t = tally[(b, (want >> b) & 1)]
            t[0] += 1
            t[1] += b in wrong
    if reads and failed == reads:
        return ["no cell kept its data: check that the chip is the right way round and fully in "
                "the socket, or the chip is dead"]
    # a data line stuck at one level: wrong on every read that expects the other level, never
    # otherwise. Checked first: on a x1 chip it would otherwise look like address faults.
    stuck = {}
    for b in every:
        (n0, w0), (n1, w1) = tally[(b, 0)], tally[(b, 1)]
        if n1 and w1 == n1 and w0 == 0:
            stuck[b] = 0
        elif n0 and w0 == n0 and w1 == 0:
            stuck[b] = 1
    if stuck:
        return [f"{'DQ%d' % (b + 1) if 'dq' in c else 'Q'} (pin {data_pins[b]}) always reads {lvl}: "
                "that data line looks stuck or not connected" for b, lvl in sorted(stuck.items())]
    addr_bad, bad_bits = {}, set()
    for (kind, k), g in groups.items():
        base, other = g.get("base", set()), g.get("other", set())
        if base == every and not other:
            # the first cell came back with the second cell's value (every bit flipped) while the
            # second read was right: the two cells are one, so pin k, which tells them apart,
            # isn't working
            addr_bad.setdefault(k, set()).add(kind)
        else:
            bad_bits |= base | other
    findings = []
    for k in sorted(addr_bad):
        how = " and ".join({"row": "row", "col": "column"}[x] for x in ("row", "col") if x in addr_bad[k])
        findings.append(f"A{k} (chip pin {c['addr'][k]}) looks stuck or not connected: two cells that "
                        f"differ only in A{k} as a {how} address turned out to be the same cell")
    if bad_bits:
        names = [f"DQ{b + 1} (pin {data_pins[b]})" if "dq" in c else f"Q (pin {data_pins[b]})"
                 for b in sorted(bad_bits)]
        findings.append("data lines with errors: " + ", ".join(names))
    return findings


if __name__ == "__main__":
    import sys
    open(sys.argv[1] if len(sys.argv) > 1 else "dram_tests.xml", "w").write(logicic_xml())
