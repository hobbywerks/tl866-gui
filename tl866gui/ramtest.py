"""SRAM tests built from minipro's logic-IC tester (5 V logic levels only, no VPP).

Writes a distinct byte to address 0 and to every single-address-line address
(1, 2, 4, ... 2^(n-1)), then reads them all back. A stuck or open address line
makes two of those cells alias, so a read comes back wrong at a known line. Data
lines are covered by the walking 0x55/0xAA and per-bit patterns.

Contention is avoided: pins are changed one at a time by the tester, so writes use
three steps (set address/data with /WE high, pull /WE low, release /WE) and an idle
step with /OE and /CS high separates reading from driving the data pins again.
"""
from __future__ import annotations

# Chip pin numbers (1-based) for each signal, from the standard JEDEC byte-wide SRAM
# pinouts. "high" pins are held at logic 1 (e.g. the active-high CE2 of a 6264).
# "parts" lists the part numbers each test covers (any maker prefix).
CHIPS = {
    "SRAM6116-TEST": {          # 2K x 8, 24-pin
        "parts": ["6116", "2016", "2128", "6516"],
        "pins": 24, "addr": [8, 7, 6, 5, 4, 3, 2, 1, 23, 22, 19],
        "data": [9, 10, 11, 13, 14, 15, 16, 17],
        "cs": 18, "oe": 20, "we": 21, "gnd": 12, "vcc": 24,
    },
    "SRAM6264-TEST": {          # 8K x 8, 28-pin, CE2 on pin 26
        "parts": ["6264", "5564", "2064", "7164"],
        "pins": 28, "addr": [10, 9, 8, 7, 6, 5, 4, 3, 25, 24, 21, 23, 2],
        "data": [11, 12, 13, 15, 16, 17, 18, 19],
        "cs": 20, "oe": 22, "we": 27, "gnd": 14, "vcc": 28, "high": [26],
    },
    "SRAM62128-TEST": {         # 16K x 8, 28-pin
        "parts": ["62128", "6128"],
        "pins": 28, "addr": [10, 9, 8, 7, 6, 5, 4, 3, 25, 24, 21, 23, 2, 26],
        "data": [11, 12, 13, 15, 16, 17, 18, 19],
        "cs": 20, "oe": 22, "we": 27, "gnd": 14, "vcc": 28,
    },
    "SRAM62256-TEST": {         # 32K x 8, 28-pin (also 61256, 43256, 55256, 71256)
        "parts": ["62256", "61256", "43256", "55256", "71256", "51256"],
        "pins": 28, "addr": [10, 9, 8, 7, 6, 5, 4, 3, 25, 24, 21, 23, 2, 26, 1],
        "data": [11, 12, 13, 15, 16, 17, 18, 19],
        "cs": 20, "oe": 22, "we": 27, "gnd": 14, "vcc": 28,
    },
    "SRAM628128-TEST": {        # 128K x 8, 32-pin, CE2 on pin 30
        "parts": ["628128", "581024", "621024"],
        "pins": 32, "addr": [12, 11, 10, 9, 8, 7, 6, 5, 27, 26, 23, 25, 4, 28, 3, 31, 2],
        "data": [13, 14, 15, 17, 18, 19, 20, 21],
        "cs": 22, "oe": 24, "we": 29, "gnd": 16, "vcc": 32, "high": [30],
    },
    "SRAM628512-TEST": {        # 512K x 8, 32-pin
        "parts": ["628512", "624096", "4008"],
        "pins": 32, "addr": [12, 11, 10, 9, 8, 7, 6, 5, 27, 26, 23, 25, 4, 28, 3, 31, 2, 30, 1],
        "data": [13, 14, 15, 17, 18, 19, 20, 21],
        "cs": 22, "oe": 24, "we": 29, "gnd": 16, "vcc": 32,
    },
}
# old name used in the first test run
CHIPS["SRAM61256-TEST"] = CHIPS["SRAM62256-TEST"]


def test_for(part: str) -> str | None:
    """Which test covers a part number such as HM6264LP-15 or UM61256."""
    import re
    digits = re.sub(r"[^0-9]", " ", part.upper()).split()
    for name, c in CHIPS.items():
        if name == "SRAM61256-TEST":
            continue
        for p in c["parts"]:
            if any(d == p or (len(d) > len(p) and d.startswith(p)) for d in digits):
                return name
    return None


def _vec(c, addr=None, data=None, read=None, cs=1, oe=1, we=1):
    v = ["X"] * c["pins"]
    v[c["gnd"] - 1] = "G"
    v[c["vcc"] - 1] = "V"
    for i, p in enumerate(c["addr"]):
        v[p - 1] = str((addr >> i) & 1) if addr is not None else "0"
    for i, p in enumerate(c["data"]):
        if data is not None:
            v[p - 1] = str((data >> i) & 1)
        elif read is not None:
            v[p - 1] = "H" if (read >> i) & 1 else "L"
        else:
            v[p - 1] = "X"          # not driven
    v[c["cs"] - 1], v[c["oe"] - 1], v[c["we"] - 1] = str(cs), str(oe), str(we)
    for p in c.get("high", []):
        v[p - 1] = "1"
    return " ".join(v)


def test_plan(c):
    """(address, value) pairs: address 0 plus one address per address line, then data-bit patterns."""
    n = len(c["addr"])
    plan = [(0, 0x00)] + [(1 << k, (0x5A + 37 * (k + 1)) & 0xFF or 0x81) for k in range(n)]
    # data lines: walking patterns at the top address, re-written and re-read each time
    top = (1 << n) - 1
    data_tests = [0x55, 0xAA, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0xFF, 0x00]
    return plan, top, data_tests


def vectors(c):
    plan, top, data_tests = test_plan(c)
    out = [_vec(c, 0)]                                    # power up, everything idle
    for a, d in plan:                                     # write the address-line pattern
        out += [_vec(c, a, data=d, cs=0), _vec(c, a, data=d, cs=0, we=0), _vec(c, a, data=d, cs=0)]
    out.append(_vec(c, 0))                                # idle: stop driving data
    for a, d in plan:                                     # read it all back
        out.append(_vec(c, a, read=d, cs=0, oe=0))
    for d in data_tests:                                  # data lines at the top address
        out += [_vec(c, top), _vec(c, top, data=d, cs=0), _vec(c, top, data=d, cs=0, we=0),
                _vec(c, top, data=d, cs=0), _vec(c, top), _vec(c, top, read=d, cs=0, oe=0)]
    out.append(_vec(c, 0))
    return out


def logicic_xml() -> str:
    parts = ['<?xml version="1.0" encoding="utf-8"?>', "<logicic>", '  <database type="LOGIC">',
             '    <custom name="SRAM tests (tl866-gui)">']
    for name, c in CHIPS.items():
        if name == "SRAM61256-TEST":
            continue
        parts.append(f'      <ic name="{name}" type="5" voltage="5V" pins="{c["pins"]}">')
        for i, v in enumerate(vectors(c)):
            parts.append(f'        <vector id="{i:02d}"> {v} </vector>')
        parts.append("      </ic>")
    parts += ["    </custom>", "  </database>", "</logicic>", ""]
    return "\n".join(parts)


def explain(name: str, pins_hdr: list[str], rows) -> list[str]:
    """Turn minipro's logic-test table into findings: which address/data lines are suspect."""
    c = CHIPS[name]
    plan, top, data_tests = test_plan(c)
    n_write = 1 + 3 * len(plan) + 1
    findings, bad_bits = [], set()
    for j, (a, d) in enumerate(plan):
        idx = n_write + j
        if idx >= len(rows):
            break
        cells = rows[idx][1]
        got = d
        for bit, p in enumerate(c["data"]):
            cell = cells[p - 1]
            if cell.endswith("-"):
                got ^= 1 << bit
        if got != d:
            alias = [b for b, v in plan if v == got and b != a]
            if alias:
                # the cell we read holds another address's value: those two addresses overlap,
                # so the address line that tells them apart isn't working
                diff = (a ^ alias[0])
                k = diff.bit_length() - 1
                findings.append(f"A{k} (chip pin {c['addr'][k]}) looks stuck or not connected: "
                                f"address 0x{a:X} returned the byte written to 0x{alias[0]:X}")
            else:
                where = "address 0" if a == 0 else f"A{a.bit_length() - 1} test address 0x{a:X}"
                findings.append(f"{where}: wrote 0x{d:02X}, read 0x{got:02X}")
    base = n_write + len(plan)
    for k, d in enumerate(data_tests):
        idx = base + 6 * k + 5
        if idx >= len(rows):
            break
        for bit, p in enumerate(c["data"]):
            if rows[idx][1][p - 1].endswith("-"):
                bad_bits.add(bit)
    if bad_bits:
        findings.append("data lines with errors: " + ", ".join(f"D{b} (pin {c['data'][b]})" for b in sorted(bad_bits)))
    return findings


def parse_logic_text(out: str):
    """minipro's logic-test table -> (passed, rows). No Qt needed."""
    import re
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
    rows = []
    for line in out.splitlines():
        m = re.match(r"^(\d{4}):\s+(.*)$", line)
        if m:
            rows.append((m.group(1), re.findall(r"[A-Za-z01]-?", m.group(2))))
    return "Logic test successful" in out, rows


if __name__ == "__main__":
    import sys
    open(sys.argv[1] if len(sys.argv) > 1 else "sram_tests.xml", "w").write(logicic_xml())
