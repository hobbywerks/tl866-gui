"""SRAM tests built from minipro's logic-IC tester (5 V logic levels only, no VPP).

Writes a distinct byte to address 0 and to every single-address-line address
(1, 2, 4, ... 2^(n-1)), then reads them all back. A stuck or open address line
makes two of those cells alias, so a read comes back wrong at a known line. Data
lines are covered by the walking 0x55/0xAA and per-bit patterns.

Contention is avoided: pins are changed one at a time by the tester, so writes use
three steps (set address/data with /WE high, pull /WE low, release /WE) and an idle
step with /OE and /CS high separates reading from driving the data pins again.

The 1-bit and 4-bit chips (NARROW) aren't in minipro's chip list, so the app adds entries for them.
They have no /OE, so a chip selected with /WE high drives its data pins. Their writes therefore
pull /WE low first and then pulse /CS, and data is driven only while /CS is high or /WE is low.
/CS is always high while the address changes, which parts that latch the address on the falling
edge of /CS (such as the HM-6514) need. The values are the addresses' numbers in the list (0 to 14):
all different, so two addresses that fall on the same cell show up. A 1-bit chip gets them one bit
at a time, in four passes.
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
# 1-bit and 4-bit static RAMs: not in minipro's list, and not checked on a real chip until
# removed from UNTESTED. "data" pins are shared; "din"/"dout" are separate. "parts" must match the
# digits of the part number completely, "match" is a pattern. "thirsty" parts draw enough current
# to pull the programmer's 5 V supply down.
NARROW = {
    "SRAM2114-TEST": {          # 1K x 4, 18-pin
        "parts": ["2114", "9114", "5114", "6514", "2148", "2149", "6148"], "match": r"TMS40L?45",
        "pins": 18, "addr": [5, 6, 7, 4, 3, 2, 1, 17, 16, 15],
        "data": [14, 13, 12, 11], "cs": 8, "we": 10, "gnd": 9, "vcc": 18, "thirsty": True,
    },
    "SRAM2147-TEST": {          # 4K x 1, 18-pin
        "parts": ["2147", "6147"],
        "pins": 18, "addr": [1, 2, 3, 4, 5, 6, 12, 13, 14, 15, 16, 17],
        "din": [11], "dout": [7], "cs": 10, "we": 8, "gnd": 9, "vcc": 18, "thirsty": True,
    },
    "SRAM2167-TEST": {          # 16K x 1, 20-pin
        "parts": ["2167", "6167"],
        "pins": 20, "addr": [1, 2, 3, 4, 5, 6, 7, 13, 14, 15, 16, 17, 18, 19],
        "din": [12], "dout": [8], "cs": 11, "we": 9, "gnd": 10, "vcc": 20, "thirsty": True,
    },
    "SRAM2168-TEST": {          # 4K x 4, 20-pin
        "parts": ["2168", "6168"],
        "pins": 20, "addr": [1, 2, 3, 4, 5, 6, 7, 8, 16, 17, 18, 19],
        "data": [12, 13, 14, 15], "cs": 9, "we": 11, "gnd": 10, "vcc": 20, "thirsty": True,
    },
    "SRAM5101-TEST": {          # 256 x 4 CMOS, 22-pin: CE2 (17) high, output disable (18) low
        "parts": ["5101", "1822"],
        "pins": 22, "addr": [4, 3, 2, 1, 21, 5, 6, 7],
        "din": [9, 11, 13, 15], "dout": [10, 12, 14, 16],
        "cs": 19, "we": 20, "gnd": 8, "vcc": 22, "high": [17], "low": [18],
    },
}
CHIPS.update(NARROW)
UNTESTED = {"SRAM2114-TEST", "SRAM2147-TEST", "SRAM2167-TEST", "SRAM2168-TEST", "SRAM5101-TEST"}

# Picker entries for them: base name -> (test, pins, organisation, size in bytes)
DEVICES = {
    "2114": ("SRAM2114-TEST", 18, "1K × 4", 512),
    "2147": ("SRAM2147-TEST", 18, "4K × 1", 512),
    "2148": ("SRAM2114-TEST", 18, "1K × 4", 512),
    "2167": ("SRAM2167-TEST", 20, "16K × 1", 2048),
    "2168": ("SRAM2168-TEST", 20, "4K × 4", 2048),
    "5101": ("SRAM5101-TEST", 22, "256 × 4", 128),
    "6147": ("SRAM2147-TEST", 18, "4K × 1", 512),
    "6167": ("SRAM2167-TEST", 20, "16K × 1", 2048),
    "6168": ("SRAM2168-TEST", 20, "4K × 4", 2048),
    "6514": ("SRAM2114-TEST", 18, "1K × 4", 512),
}
MAKER = "Standard SRAM"
# old name used in the first test run
CHIPS["SRAM61256-TEST"] = CHIPS["SRAM62256-TEST"]


def devices() -> list:
    """Chip entries for the picker: minipro's TL866A/CS list has no 1-bit or 4-bit static RAM."""
    from .db import Device
    return [Device(name=f"{base}@DIP{pins}", base=base, package=f"DIP{pins}", maker=MAKER, type=4,
                   code_size=size, pins=pins, untested=test in UNTESTED, sram=test,
                   desc=f"{org} static RAM")
            for base, (test, pins, org, size) in DEVICES.items()]


def test_for(part: str) -> str | None:
    """Which test covers a part number such as HM6264LP-15 or UM61256."""
    import re
    digits = re.sub(r"[^0-9]", " ", part.upper()).split()
    for name, c in CHIPS.items():
        if name == "SRAM61256-TEST":
            continue
        if name in NARROW:
            if any(p in digits for p in c["parts"]) or ("match" in c and re.search(c["match"], part.upper())):
                return name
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


# ---- 1-bit and 4-bit chips ----------------------------------------------------
def _narrow_vec(c, addr, data=None, read=None, cs=1, we=1):
    v = ["X"] * c["pins"]
    v[c["gnd"] - 1], v[c["vcc"] - 1] = "G", "V"
    for i, p in enumerate(c["addr"]):
        v[p - 1] = str((addr >> i) & 1)
    for p in c.get("din", []):                  # separate data inputs are always driven
        v[p - 1] = "0"
    if data is not None:
        for i, p in enumerate(c.get("din") or c["data"]):
            v[p - 1] = str((data >> i) & 1)
    if read is not None:
        for i, p in enumerate(c.get("dout") or c["data"]):
            v[p - 1] = "H" if (read >> i) & 1 else "L"
    v[c["cs"] - 1], v[c["we"] - 1] = str(cs), str(we)
    for p in c.get("high", []):
        v[p - 1] = "1"
    for p in c.get("low", []):
        v[p - 1] = "0"
    return " ".join(v)


def _narrow_build(c):
    """(vectors, meta): meta[i] is None, or (address index or None, shift, expected) for a read."""
    pins = c.get("dout") or c["data"]
    width, n = len(pins), len(c["addr"])
    full = (1 << width) - 1
    addrs = [0] + [1 << k for k in range(n)]
    out, meta = [], []

    def step(m=None, **kw):
        out.append(_narrow_vec(c, **kw))
        meta.append(m)

    def write(a, d):                            # /WE goes low before /CS, and /CS rises before /WE
        step(addr=a, data=d)
        step(addr=a, data=d, we=0)
        step(addr=a, data=d, we=0, cs=0)
        step(addr=a, data=d, we=0)
        step(addr=a, data=d)

    def read(a, d, m):
        step(addr=a)
        step(m, addr=a, read=d, cs=0)
        step(addr=a)

    step(addr=0)
    for shift in range(0, 4, width):
        for i, a in enumerate(addrs):
            write(a, (i >> shift) & full)
        for i, a in enumerate(addrs):
            d = (i >> shift) & full
            read(a, d, (i, shift, d))
    top = (1 << n) - 1                          # then every data line both ways at the top address
    for d in ([0x5, 0xA, 0x1, 0x2, 0x4, 0x8, 0xF, 0x0] if width == 4 else [0, 1, 0, 1]):
        write(top, d)
        read(top, d, (None, 0, d))
    step(addr=0)
    return out, meta


def _narrow_explain(c, rows) -> list[str]:
    pins = c.get("dout") or c["data"]
    names = [f"DO{b + 1}" if len(pins) > 1 else "DOUT" for b in range(len(pins))] if "dout" in c else \
            [f"I/O{b + 1}" for b in range(len(pins))]
    _out, meta = _narrow_build(c)
    got, bad_bits, seen = {}, set(), [set() for _ in pins]
    wrong = False
    for r, m in enumerate(meta):
        if m is None or r >= len(rows):
            continue
        idx, shift, want = m
        val = want
        for bit, p in enumerate(pins):
            if rows[r][1][p - 1].endswith("-"):
                val ^= 1 << bit
                wrong = True
                if idx is None:
                    bad_bits.add(bit)
            seen[bit].add((val >> bit) & 1)
        if idx is not None:
            got[idx] = got.get(idx, 0) | val << shift
    if not wrong:
        return []
    stuck = [b for b in range(len(pins)) if len(seen[b]) == 1]
    if len(stuck) == len(pins) > 1 or (len(pins) == 1 and stuck):
        return ["no cell kept its data: check that the chip is the right way round and fully in "
                "the socket, or the chip is dead"]
    if stuck:                                   # a stuck data line makes every address look wrong
        return [f"{names[b]} (pin {pins[b]}) always reads {min(seen[b])}: that data line looks stuck "
                "or not connected" for b in stuck]
    findings, lines = [], {}
    for i, val in sorted(got.items()):
        if val == i:
            continue
        if val <= len(c["addr"]):               # it holds the value written to another address
            a, b = (0 if x == 0 else 1 << (x - 1) for x in (i, val))
            pair = [k for k in range(len(c["addr"])) if ((a ^ b) >> k) & 1]
            lines.setdefault(tuple(pair), (a, b))
        else:
            where = "address 0" if i == 0 else f"the A{i - 1} test address"
            findings.append(f"{where}: wrote {i:X}, read {val:X} (hex)")
    # lines that fall on address 0 and on each other move together; a line on its own is stuck
    paired = {k for p in lines if len(p) > 1 for k in p}
    for pair in sorted(lines):
        if len(pair) == 1:
            k = pair[0]
            if k in paired:
                continue
            findings.append(f"A{k} (chip pin {c['addr'][k]}) looks stuck or not connected: two addresses "
                            f"that differ only in A{k} turned out to be the same cell")
        else:
            findings.append(" and ".join(f"A{k} (chip pin {c['addr'][k]})" for k in pair) +
                            " look shorted together or not connected")
    if bad_bits:
        findings.append("data lines with errors: " +
                        ", ".join(f"{names[b]} (pin {pins[b]})" for b in sorted(bad_bits)))
    return findings or ["some cells read back wrong: see the table"]


def test_plan(c):
    """(address, value) pairs: address 0 plus one address per address line, then data-bit patterns."""
    n = len(c["addr"])
    plan = [(0, 0x00)] + [(1 << k, (0x5A + 37 * (k + 1)) & 0xFF or 0x81) for k in range(n)]
    # data lines: walking patterns at the top address, re-written and re-read each time
    top = (1 << n) - 1
    data_tests = [0x55, 0xAA, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0xFF, 0x00]
    return plan, top, data_tests


def vectors(c):
    if "oe" not in c:
        return _narrow_build(c)[0]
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


def ic_xml(name: str) -> str:
    """One test as a logicic.xml <ic> entry (shown in the chip list)."""
    c = CHIPS[name]
    lines = [f'<ic name="{name}" type="5" voltage="5V" pins="{c["pins"]}">']
    lines += [f'  <vector id="{i:03d}"> {v} </vector>' for i, v in enumerate(vectors(c))]
    return "\n".join(lines + ["</ic>"])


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
    if name in NARROW:
        return _narrow_explain(c, rows)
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
