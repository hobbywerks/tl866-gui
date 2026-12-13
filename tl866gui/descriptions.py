"""Short descriptions of chips, shown next to the chip name and searchable in the chip picker.

Logic ICs: one line per part, written for this app and checked against manufacturers'
datasheets and the published 7400/4000-series part lists. minipro's logicic.xml groups some
parts that share one test (e.g. "7400,7437,74132"); those groups have their own entry.

Memory and other chips: built from the chip data (size, 8/16-bit organisation) plus the kind of
memory implied by the part-number family. Unknown families just show the organisation.
"""
from __future__ import annotations

import re

LOGIC = {
    # ---- 4000-series CMOS ---------------------------------------------------------------
    "4000": "Dual 3-input NOR gate plus inverter",
    "4001": "Quad 2-input NOR gate",
    "4002": "Dual 4-input NOR gate",
    "4007": "Dual complementary MOSFET pair plus inverter",
    "4008": "4-bit binary full adder",
    "4009": "Hex inverting buffer / level converter",
    "4010": "Hex non-inverting buffer / level converter",
    "4011": "Quad 2-input NAND gate",
    "4012": "Dual 4-input NAND gate",
    "4013": "Dual D flip-flop with set and reset",
    "4015": "Dual 4-bit serial-in, parallel-out shift register",
    "4016": "Quad bilateral (analog) switch",
    "40161": "4-bit synchronous binary counter, asynchronous clear",
    "40162": "Synchronous decade counter, synchronous clear",
    "40163": "4-bit synchronous binary counter, synchronous clear",
    "4017": "Decade counter with 10 decoded outputs",
    "40174": "Hex D flip-flop with clear",
    "40175": "Quad D flip-flop with clear",
    "4018": "Presettable divide-by-N counter",
    "4019": "Quad AND-OR select gate",
    "40192,74192": "Synchronous up/down decade counter, dual clock",
    "40193": "Synchronous 4-bit up/down binary counter, dual clock",
    "4020": "14-stage binary ripple counter",
    "4021": "8-stage shift register, parallel or serial in, serial out",
    "4022": "Divide-by-8 counter with 8 decoded outputs",
    "4023": "Triple 3-input NAND gate",
    "4024": "7-stage binary ripple counter",
    "4025": "Triple 3-input NOR gate",
    "4026": "Decade counter with 7-segment display outputs",
    "4027": "Dual J-K flip-flop with set and reset",
    "4028": "BCD to decimal (1-of-10) decoder",
    "4029": "Presettable up/down counter, binary or decade",
    "4030": "Quad 2-input XOR gate",
    "4031": "64-stage static shift register",
    "4034": "8-bit bidirectional parallel/serial bus register",
    "4035": "4-bit parallel-in, parallel-out shift register",
    "4040": "12-stage binary ripple counter",
    "4041": "Quad true/complement buffer",
    "4042": "Quad clocked D latch",
    "4043": "Quad NOR R-S latch, 3-state outputs",
    "4044": "Quad NAND R-S latch, 3-state outputs",
    "4048": "Expandable 8-input multifunction gate, 3-state output",
    "4049": "Hex inverting buffer / level converter",
    "4050": "Hex non-inverting buffer / level converter",
    "4051": "8-channel analog multiplexer/demultiplexer",
    "4052": "Dual 4-channel analog multiplexer/demultiplexer",
    "4053,744053": "Triple 2-channel analog multiplexer/demultiplexer",
    "4054": "4-segment LCD driver with latch",
    "4060": "14-stage binary ripple counter with oscillator",
    "4063": "4-bit magnitude comparator",
    "4066": "Quad bilateral (analog) switch, low on-resistance",
    "4067": "16-channel analog multiplexer/demultiplexer",
    "4068": "8-input NAND/AND gate",
    "4070,74386": "Quad 2-input XOR gate",
    "4071": "Quad 2-input OR gate",
    "4072": "Dual 4-input OR gate",
    "4073": "Triple 3-input AND gate",
    "4075": "Triple 3-input OR gate",
    "4076": "Quad D register, 3-state outputs",
    "4077,747266": "Quad 2-input XNOR gate",
    "4078": "8-input NOR/OR gate",
    "4081": "Quad 2-input AND gate",
    "4082": "Dual 4-input AND gate",
    "4085": "Dual 2-wide 2-input AND-OR-invert gate",
    "4093": "Quad 2-input NAND gate, Schmitt-trigger inputs",
    "4099": "8-bit addressable latch",
    "40104": "4-bit bidirectional universal shift register, 3-state outputs",
    "4501": "Triple gate: dual 4-input NAND and 2-input NOR/OR",
    "4503": "Hex non-inverting buffer, 3-state outputs",
    "4506": "Dual expandable AND-OR-invert gate, 3-state outputs",
    "4510": "Presettable BCD up/down counter",
    "4511": "BCD to 7-segment latch/decoder/driver",
    "4512": "8-channel data selector, 3-state output",
    "4514": "4-to-16 line decoder with latch, outputs high",
    "4515": "4-to-16 line decoder with latch, outputs low",
    "4516": "Presettable 4-bit binary up/down counter",
    "4518": "Dual BCD up counter",
    "4519": "4-bit AND/OR selector / quad 2-channel data selector",
    "4520": "Dual 4-bit binary up counter",
    "4529": "Dual 4-channel analog data selector",
    "4531": "13-input parity checker/generator",
    "4532": "8-bit priority encoder",
    "4539": "Dual 4-channel data selector/multiplexer",
    "4543": "BCD to 7-segment latch/decoder/driver for LCDs",
    "4555": "Dual 1-of-4 decoder/demultiplexer, outputs high",
    "4556": "Dual 1-of-4 decoder/demultiplexer, outputs low",
    "4572": "Hex gate: four inverters, one 2-input NAND, one 2-input NOR",

    # ---- 7400-series TTL / CMOS ----------------------------------------------------------
    "40106,7416,7414,7406,7405,7404,4584,4069":
        "Hex inverter (4069/7404; 7405/7406/7416 open-collector; 7414/40106/4584 Schmitt-trigger)",
    "7400,7437,74132": "Quad 2-input NAND gate (7437 buffer; 74132 Schmitt-trigger)",
    "7401": "Quad 2-input NAND gate, open-collector",
    "7402,7428,74128": "Quad 2-input NOR gate (7428/74128 buffer)",
    "7403,7438": "Quad 2-input NAND gate, open-collector (7438 buffer)",
    "7405@OC,7406@OC": "Hex inverter, open-collector",
    "7407": "Hex buffer, open-collector high-voltage outputs",
    "7407@OC,7417,741035": "Hex non-inverting buffer, open-collector",
    "7408": "Quad 2-input AND gate",
    "7409": "Quad 2-input AND gate, open-collector",
    "7410,7412": "Triple 3-input NAND gate (7412 open-collector)",
    "7411": "Triple 3-input AND gate",
    "7413,7440,7420,7418,74140":
        "Dual 4-input NAND gate (7413/7418 Schmitt-trigger; 7440/74140 buffer)",
    "7415": "Triple 3-input AND gate, open-collector",
    "7419": "Hex inverter, Schmitt-trigger inputs",
    "7421": "Dual 4-input AND gate",
    "7422": "Dual 4-input NAND gate, open-collector",
    "7424": "Quad 2-input NAND gate, Schmitt-trigger inputs",
    "7426": "Quad 2-input NAND gate, high-voltage open-collector",
    "7427": "Triple 3-input NOR gate",
    "7430": "8-input NAND gate",
    "7432": "Quad 2-input OR gate",
    "7433": "Quad 2-input NOR buffer, open-collector",
    "7442": "BCD to decimal decoder",
    "74445,7445": "BCD to decimal decoder/driver, open-collector",
    "7447": "BCD to 7-segment decoder/driver, open-collector",
    "7450": "Dual 2-wide 2-input AND-OR-invert gate, one expandable",
    "7451": "Dual AND-OR-invert gate",
    "7452": "Expandable 4-wide AND-OR gate",
    "7454": "4-wide 2-input AND-OR-invert gate",
    "74LS54": "4-wide AND-OR-invert gate (3-3-2-2 inputs)",
    "7455": "2-wide 4-input AND-OR-invert gate",
    "7458": "Dual AND-OR gate (3-3 and 2-2 inputs)",
    "7460": "Dual 4-input expander",
    "7461": "Triple 3-input expander",
    "7462": "AND-OR expander (3-3-2-2 inputs)",
    "7464": "4-wide AND-OR-invert gate (4-3-2-2 inputs)",
    "7465": "4-wide AND-OR-invert gate (4-3-2-2 inputs), open-collector",
    "7472": "J-K master-slave flip-flop with AND-gated inputs",
    "7473": "Dual J-K flip-flop with clear",
    "7474": "Dual D flip-flop with preset and clear",
    "7475": "4-bit bistable latch",
    "7476": "Dual J-K flip-flop with preset and clear",
    "7483": "4-bit binary full adder",
    "7485": "4-bit magnitude comparator",
    "7486": "Quad 2-input XOR gate",
    "7487": "4-bit true/complement, zero/one element",
    "7490": "Decade counter (divide by 2 and 5)",
    "7492": "Divide-by-12 counter (divide by 2 and 6)",
    "7493": "4-bit binary counter (divide by 2 and 8)",
    "7495": "4-bit parallel-access shift register",
    "7497": "Synchronous 6-bit binary rate multiplier",
    "74107": "Dual J-K flip-flop with clear",
    "74109": "Dual J-K positive-edge flip-flop with preset and clear",
    "74112": "Dual J-K negative-edge flip-flop with preset and clear",
    "74113": "Dual J-K negative-edge flip-flop with preset",
    "74114": "Dual J-K negative-edge flip-flop, common clock and clear",
    "74123": "Dual retriggerable monostable multivibrator",
    "74125": "Quad buffer, 3-state outputs (active-low enables)",
    "74126": "Quad buffer, 3-state outputs (active-high enables)",
    "74133": "13-input NAND gate",
    "74136": "Quad 2-input XOR gate, open-collector",
    "74137": "3-to-8 line decoder with address latch",
    "74138": "3-to-8 line decoder/demultiplexer",
    "74139": "Dual 2-to-4 line decoder/demultiplexer",
    "74145": "BCD to decimal decoder/driver, open-collector",
    "74147": "10-to-4 line priority encoder",
    "74148": "8-to-3 line priority encoder",
    "74149": "8-to-8 line priority encoder",
    "74150": "16-to-1 data selector/multiplexer",
    "74151": "8-to-1 data selector/multiplexer",
    "74153": "Dual 4-to-1 data selector/multiplexer",
    "74154": "4-to-16 line decoder/demultiplexer",
    "74155": "Dual 2-to-4 line decoder/demultiplexer",
    "74156": "Dual 2-to-4 line decoder/demultiplexer, open-collector",
    "74157": "Quad 2-to-1 data selector/multiplexer",
    "74158": "Quad 2-to-1 data selector/multiplexer, inverting",
    "74160": "Synchronous decade counter, asynchronous clear",
    "74161": "4-bit synchronous binary counter, asynchronous clear",
    "74162": "Synchronous decade counter, synchronous clear",
    "74163": "4-bit synchronous binary counter, synchronous clear",
    "74164": "8-bit serial-in, parallel-out shift register",
    "74165": "8-bit parallel-in, serial-out shift register",
    "74166": "8-bit parallel-in, serial-out shift register, synchronous load",
    "74168": "Synchronous up/down decade counter",
    "74173": "4-bit D register, 3-state outputs",
    "74174": "Hex D flip-flop with clear",
    "74175": "Quad D flip-flop with clear",
    "74177": "Presettable binary counter/latch",
    "74181": "4-bit arithmetic logic unit (ALU)",
    "74182": "Look-ahead carry generator",
    "74190,74191": "Synchronous up/down counter (74190 decade, 74191 binary)",
    "74193": "Synchronous 4-bit up/down binary counter, dual clock",
    "74194": "4-bit bidirectional universal shift register",
    "74195": "4-bit parallel-access shift register",
    "74237": "3-to-8 line decoder with address latch, outputs high",
    "74238": "3-to-8 line decoder/demultiplexer, outputs high",
    "74240": "Octal inverting buffer/line driver, 3-state outputs",
    "74241": "Octal buffer/line driver, 3-state outputs",
    "74242": "Quad bus transceiver, inverting",
    "74243": "Quad bus transceiver, non-inverting",
    "74244": "Octal buffer/line driver, 3-state outputs",
    "74245,7425": "Octal bus transceiver, 3-state (74245); dual 4-input NOR with strobe (7425)",
    "74247": "BCD to 7-segment decoder/driver, open-collector",
    "74248": "BCD to 7-segment decoder/driver, internal pull-ups",
    "74249": "BCD to 7-segment decoder/driver, open-collector",
    "74250": "16-to-1 data selector/multiplexer, 3-state output",
    "74251": "8-to-1 data selector/multiplexer, 3-state outputs",
    "74253": "Dual 4-to-1 data selector/multiplexer, 3-state outputs",
    "74257": "Quad 2-to-1 data selector/multiplexer, 3-state outputs",
    "74258": "Quad 2-to-1 data selector/multiplexer, inverting, 3-state outputs",
    "74259": "8-bit addressable latch",
    "74260": "Dual 5-input NOR gate",
    "74266": "Quad 2-input XNOR gate, open-collector",
    "74273": "Octal D flip-flop with clear",
    "74279": "Quad S-R latch",
    "74280": "9-bit parity generator/checker",
    "74283": "4-bit binary full adder, fast carry",
    "74290": "Decade counter (divide by 2 and 5)",
    "74292": "Programmable frequency divider/digital timer",
    "74293": "4-bit binary counter (divide by 2 and 8)",
    "74294": "Programmable frequency divider/digital timer",
    "74298": "Quad 2-input multiplexer with storage",
    "74299": "8-bit universal shift/storage register, 3-state",
    "74322": "8-bit shift register with sign extend, 3-state",
    "74323": "8-bit universal shift/storage register, synchronous clear, 3-state",
    "74347": "BCD to 7-segment decoder/driver, open-collector",
    "74348": "8-to-3 line priority encoder, 3-state outputs",
    "74354": "8-to-1 data selector/multiplexer with transparent registers, 3-state",
    "74356": "8-to-1 data selector/multiplexer with edge-triggered registers, 3-state",
    "74365": "Hex buffer, 3-state outputs (common enables)",
    "74366": "Hex inverting buffer, 3-state outputs (common enables)",
    "74367": "Hex buffer, 3-state outputs (4 + 2 enables)",
    "74368": "Hex inverting buffer, 3-state outputs (4 + 2 enables)",
    "74373": "Octal transparent D latch, 3-state outputs",
    "74374": "Octal D flip-flop, 3-state outputs",
    "74375": "4-bit bistable latch",
    "74377": "Octal D flip-flop with enable",
    "74378": "Hex D flip-flop with enable",
    "74379": "Quad D flip-flop with enable, complementary outputs",
    "74390": "Dual decade counter",
    "74393": "Dual 4-bit binary counter",
    "74395": "4-bit cascadable shift register, 3-state outputs",
    "74399": "Quad 2-input multiplexer with storage",
    "74490": "Dual decade counter",
    "74533": "Octal transparent D latch, inverting, 3-state outputs",
    "74534": "Octal D flip-flop, inverting, 3-state outputs",
    "74540": "Octal inverting buffer/line driver, 3-state outputs",
    "74541": "Octal buffer/line driver, 3-state outputs",
    "74563": "Octal transparent D latch, inverting, 3-state outputs",
    "74564": "Octal D flip-flop, inverting, 3-state outputs",
    "74573": "Octal transparent D latch, 3-state outputs",
    "74574": "Octal D flip-flop, 3-state outputs",
    "74589": "8-bit shift register with input latch, 3-state serial output",
    "74595": "8-bit shift register with output latches, 3-state outputs",
    "74597": "8-bit parallel-in, serial-out shift register with input latches",
    "74623": "Octal bus transceiver, non-inverting, 3-state",
    "74640": "Octal bus transceiver, inverting, 3-state",
    "74641": "Octal bus transceiver, non-inverting, open-collector",
    "74642": "Octal bus transceiver, inverting, open-collector",
    "74643": "Octal bus transceiver, mixed inverting/non-inverting, 3-state",
    "74644": "Octal bus transceiver, mixed inverting/non-inverting, open-collector",
    "74645": "Octal bus transceiver, non-inverting, 3-state",
    "74646": "Octal bus transceiver and register, 3-state",
    "74648": "Octal bus transceiver and register, inverting, 3-state",
    "74688": "8-bit identity comparator",
    "74906": "Hex open-drain buffer",

    # ---- other parts in minipro's logic list ---------------------------------------------
    "6821": "Peripheral interface adapter (PIA), 6800 family",
    "8212": "8-bit input/output port, 8080 family",
    "82C55A-5(OKI)": "Programmable peripheral interface (8255-compatible)",
    "LM339": "Quad voltage comparator",
    "PC827,LTV827": "Dual optocoupler, phototransistor outputs",
    "906114": "Commodore 64 PLA (906114-01)",

    # ---- extra tests shipped with this app (logic_extra.xml) --------------------------------
    "7491": "8-bit serial-in, serial-out shift register",
    "7496": "5-bit shift register, asynchronous preset and clear",
    "74135": "Quad exclusive-OR/NOR gate (C input high gives exclusive-NOR)",
    "74141": "BCD-to-decimal Nixie tube driver, open-collector outputs",
    "74169": "Synchronous 4-bit up/down binary counter",
    "74180": "9-bit odd/even parity generator/checker",
    "74196": "Presettable decade counter (divide by 2 and 5); a plain 74196 may fail, test a 74LS196",
    "74197": "Presettable 4-bit binary counter (divide by 2 and 8)",
    "74352": "Dual 4-to-1 data selector/multiplexer, inverting",
    "74353": "Dual 4-to-1 data selector/multiplexer, inverting, 3-state",
    "74381": "4-bit arithmetic logic unit, 8 functions",
    "74465": "Octal buffer, 3-state outputs (two active-low enables)",
    "74521": "8-bit identity comparator, active-low enable and P = Q output",
    "74590": "8-bit binary counter with output register, 3-state outputs",
    "74670": "4 × 4-bit register file, 3-state outputs",
    "74682": "8-bit magnitude comparator, P > Q and P = Q outputs (input pull-ups)",
    "74684": "8-bit magnitude comparator, P > Q and P = Q outputs",
    "4006": "18-stage static shift register (4 + 5 + 4 + 5 stages)",
    "4014": "8-stage shift register, synchronous parallel load",
    "4033": "Decade counter with 7-segment decoder and ripple blanking",
    "4059": "Programmable divide-by-N counter",
    "4086": "Expandable 4-wide 2-input AND-OR-invert gate, inhibit and enable",
    "4094": "8-stage shift-and-store bus register, 3-state outputs",
    "4095": "J-K flip-flop, gated (3-input AND) J and K, set and reset",
    "4096": "J-K flip-flop, gated J and K with inverting inputs, set and reset",
    "4507": "Quad exclusive-OR gate (same pinout as the 4030)",
    "4508": "Dual 4-bit latch with reset, 3-state outputs",
    "4526": "Programmable 4-bit binary down counter (divide-by-N)",
    "4530": "Dual 5-input majority logic gate",
    "4585": "4-bit magnitude comparator, cascadable",
    "40103": "8-bit synchronous down counter, presettable",
    "40105": "16 × 4-bit FIFO, 3-state outputs",
    "40147": "10-to-4 line priority encoder (BCD outputs)",
    "40160": "Synchronous decade counter, asynchronous reset",
    "40194": "4-bit bidirectional universal shift register",
    "40257": "Quad 2-to-1 data selector/multiplexer, 3-state outputs",
}


def logic_description(name: str) -> str:
    return LOGIC.get(name, "")


# ---- memory and other chips --------------------------------------------------------------
_FAMILIES = [
    (r"27[A-Z]*\d", "EPROM"),
    (r"28F\d|29[A-Z]*\d|(39|49)[A-Z]*\d|50(FW|LPW|FLW|LP)\d|82802", "flash memory"),
    (r"28[A-Z]*\d|58(C|V)\d", "parallel EEPROM"),
    (r"(24|85|34)[A-Z]*\d", "I²C serial EEPROM"),
    (r"(25|95)[A-Z]*\d", "SPI serial memory"),
    (r"93[A-Z]*\d", "Microwire serial EEPROM"),
]
_NVRAM = re.compile(r"^(DS12|DS16|BQ40|BQ43|M48Z|MK48Z|STK1)")


def _kind(base: str) -> str:
    s = base.upper().split("@")[0].split("(")[0]
    if _NVRAM.match(s):
        return "non-volatile SRAM"
    s = re.sub(r"^[A-Z]+-?", "", s)                  # maker prefix: AM, AT, M, MX, SST, S-, ...
    for pat, kind in _FAMILIES:
        if re.match(pat, s):
            return kind
    for pat, kind in _FAMILIES:                       # e.g. R1EX24C02, HN58X2416
        if re.search(r"(?<![0-9])(?:" + pat + ")", s):
            return kind
    return ""


def memory_description(dev) -> str:
    """'32K × 8 EPROM', '256K × 16 flash memory', 'Microcontroller' ..."""
    t = dev.type
    if t == 2:
        b = dev.base.upper()
        fam = ("PIC microcontroller" if "PIC" in b else
               "AVR microcontroller" if re.match(r"AT(MEGA|TINY|90)", b) else
               "8051-family microcontroller" if re.search(r"(^|[A-Z])(89|87|51)C?\w*\d", b) and
               ("AT89" in b or "W78" in b or "SST89" in b or "P89" in b or "87C" in b or "STC" in b)
               else "Microcontroller")
        return fam
    if t == 3:
        return "Programmable logic (GAL/PAL/PLD)"
    size = dev.code_size
    if size <= 0:
        return ""
    width = 16 if getattr(dev, "wide16", False) else 8
    words = size // (width // 8)
    org = _count(words) + f" × {width}"
    kind = "static RAM" if t == 4 else _kind(dev.base)
    return f"{org} {kind}" if kind else org


def _count(n: int) -> str:
    if n >= 1 << 20 and n % (1 << 20) == 0:
        return f"{n >> 20}M"
    if n >= 1 << 10 and n % (1 << 10) == 0:
        return f"{n >> 10}K"
    return str(n)


def describe(dev) -> str:
    if dev.is_logic:
        d = getattr(dev, "desc", "") or logic_description(dev.base)
        if getattr(dev, "untested", False):
            d = (d + " " if d else "") + "(untested)"
        return d
    return memory_description(dev)


_CACHE: dict[tuple, str] = {}


def cached(dev) -> str:
    k = (dev.name, getattr(dev, "source", ""), getattr(dev, "desc", ""), getattr(dev, "untested", False))
    v = _CACHE.get(k)
    if v is None:
        v = _CACHE[k] = describe(dev) or ""
    return v
