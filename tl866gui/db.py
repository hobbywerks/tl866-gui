"""Device database built from minipro's own infoic.xml and logicic.xml.

Only the TL866A/CS database ("INFOIC") is used. Each comma-separated name in
an <ic> entry becomes its own Device (one per package variant). The parsed
result is cached in ~/.cache/tl866-gui so later starts are instant.
"""
from __future__ import annotations

import os
import pickle
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace

CACHE_DIR = os.path.expanduser("~/.cache/tl866-gui")
DATA_DIR = os.path.expanduser("~/.local/share/tl866-gui")
CACHE_VERSION = 12

TYPE_NAMES = {1: "Memory", 2: "MCU", 3: "PLD/GAL", 4: "SRAM/NVRAM", 5: "Logic"}


@dataclass
class Config:
    name: str
    fuses: list = field(default_factory=list)   # [(name, mask, default)]
    locks: list = field(default_factory=list)
    num_uids: int = 0
    osccal_save: bool = False
    bg_mask: int = 0
    config_addr: int = 0   # byte addresses used in Intel HEX files (PIC)
    uid_addr: int = 0
    eep_addr: int = 0


@dataclass
class Device:
    name: str            # exact name minipro expects, e.g. "AM27C256@DIP28"
    base: str            # name without package, e.g. "AM27C256"
    package: str         # "DIP28", "SOIC8", ...
    maker: str
    type: int
    code_size: int = 0   # bytes
    data_size: int = 0   # bytes
    chip_id: int = 0
    config: str = "NULL"
    protocol: int = 0
    pins: int = 0
    voltages: int = 0
    flags: int = 0
    vectors: list = field(default_factory=list)  # logic ICs only
    voltage: str = ""                            # logic ICs only
    desc: str = ""                               # description given in an extra logic test file
    source: str = ""                             # "", or "app" for the extra logic tests
    untested: bool = False                       # extra logic test not yet run on a real chip
    test_name: str = ""                          # 3.3 V copy: the name of the 5 V test it copies

    @property
    def type_name(self) -> str:
        return TYPE_NAMES.get(self.type, "?")

    @property
    def description(self) -> str:
        """'32K × 8 EPROM', 'Quad 2-input NAND gate' ... ('' if unknown)."""
        from .descriptions import cached
        return cached(self)

    @property
    def is_pic(self) -> bool:
        return self.config.lower().startswith("pic")

    @property
    def word_mode(self) -> bool:
        """14-bit (or 12-bit) PIC words, stored little-endian 2 bytes each."""
        return self.is_pic

    @property
    def wide16(self) -> bool:
        """16-bit-wide parallel memory (27C1024/2048/4096 EPROMs, x16 flash such as 29F400/29LV160...):
        shown and saved as 16-bit words. The chip database marks these with flag 0x01000000; that flag
        is also set on PICs (handled as word_mode) and on 8-pin x16 serial EEPROMs, which stay bytes."""
        b = self.base.upper()
        if not (self.flags & 0x01000000) or self.is_pic or "PIC" in b or self.pins == 8 or "(X16)" in b:
            return False
        return re.search(r"(^|[A-Z])93(AA|LC|C|CS|LCS)\d", b) is None     # 14-pin x16 serial EEPROMs stay bytes

    @property
    def is_logic(self) -> bool:
        return self.type == 5

    @property
    def is_sram(self) -> bool:
        return self.type == 4 or (self.type == 1 and re.fullmatch(r"(6116|6264|61256|62256|62128).*", self.base) is not None)

    @property
    def is_uv_eprom(self) -> bool:
        """27xxx EPROM / OTP EPROM (programmed with VPP, no electrical erase), any maker prefix."""
        b = self.base.upper()
        if re.search(r"(^|[A-Z])(28|29|39|49|24|25|93)[A-Z]*\d", b) and not re.search(r"(^|[A-Z])27", b):
            return False
        return re.search(r"(^|[A-Z])27(C|LV|PC|HC|SF|BV|LC|L|P)?\d{2,}", b) is not None and self.type == 1

    def size_text(self) -> str:
        if self.is_logic:
            return f"{self.pins} pins"
        if self.wide16:
            w = self.code_size // 2
            s = (f"{w // 1024}K words" if w % 1024 == 0 else f"{w} words") + f" ({_human(self.code_size)})"
        elif self.word_mode:
            s = f"{self.code_size // 2} words"
        elif self.type == 3:
            s = f"{self.code_size} fuses"
        else:
            s = _human(self.code_size)
        if self.data_size:
            s += f" + {_human(self.data_size)}"
        return s


def _human(n: int) -> str:
    if n >= 1024 * 1024 and n % (1024 * 1024) == 0:
        return f"{n // (1024 * 1024)} MB"
    if n >= 1024 and n % 1024 == 0:
        return f"{n // 1024} KB"
    return f"{n} B"


def _int(s, default=0):
    try:
        return int(s, 0)
    except (TypeError, ValueError):
        return default


def find_share_dir() -> str | None:
    exe = shutil.which("minipro")
    if exe:
        try:
            out = subprocess.run([exe, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10).stdout
            m = re.search(r"Share dir:\s*(\S+)", out)
            if m and os.path.isdir(m.group(1)):
                return m.group(1)
        except Exception:
            pass
    for d in ("/app/share/minipro", "/usr/local/share/minipro", "/usr/share/minipro",
              "/opt/homebrew/share/minipro"):          # last: Homebrew on Apple Silicon Macs
        if os.path.isfile(os.path.join(d, "infoic.xml")):
            return d
    return None


def can_run_3v3(pins: int, vectors: list) -> bool:
    """Whether the TL866A/CS can run this logic test at 3.3 V: its 3.3 V supply reaches only
    ZIF 40 (the chip's last pin) and the 3.3 V job grounds ZIF 16, so at most 28 pins."""
    from .logicextra import GND_ZIF
    if not vectors or pins > 28 or pins % 2:
        return False
    for v in vectors:
        if len(v) != pins:
            return False
        for k, c in enumerate(v):
            zif = k + 1 if k < pins // 2 else 40 - (pins - 1 - k)
            if c == "V" and zif != 40:
                return False
            if c == "G" and (zif not in GND_ZIF or zif in (16, 40)):
                return False
        if v[-1] != "V":
            return False
    return True


class Database:
    def __init__(self, share_dir: str):
        self.share_dir = share_dir
        self.infoic = os.path.join(share_dir, "infoic.xml")
        self.logicic = os.path.join(share_dir, "logicic.xml")
        self.devices: list[Device] = []
        self.by_name: dict[str, Device] = {}
        self.configs: dict[str, Config] = {}
        self.logic_problems: list[str] = []
        self._load()

    # ---- loading -------------------------------------------------------
    def _stamp(self):
        st = []
        for f in (self.infoic, self.logicic):
            try:
                s = os.stat(f)
                st.append((f, s.st_mtime_ns, s.st_size))
            except OSError:
                st.append((f, 0, 0))
        from . import logicextra
        return (CACHE_VERSION, tuple(st), logicextra.stamp())

    def _load(self):
        os.makedirs(CACHE_DIR, exist_ok=True)
        cache = os.path.join(CACHE_DIR, "devices.pickle")
        stamp = self._stamp()
        try:
            with open(cache, "rb") as f:
                saved = pickle.load(f)
            if saved["stamp"] == stamp:
                self.devices, self.configs = saved["devices"], saved["configs"]
                self.logic_problems = saved.get("logic_problems", [])
                self._index()
                return
        except Exception:
            pass
        self._parse_infoic()
        self._parse_logicic()
        self._add_3v3_tests()
        self._index()
        try:
            with open(cache, "wb") as f:
                pickle.dump({"stamp": stamp, "devices": self.devices, "configs": self.configs,
                             "logic_problems": self.logic_problems}, f)
        except OSError:
            pass

    def _index(self):
        self.by_name = {}
        for d in self.devices:               # first one wins, as in minipro
            self.by_name.setdefault(d.name.upper(), d)

    def _parse_infoic(self):
        root = ET.parse(self.infoic).getroot()
        for cfgs in root.findall("configurations"):
            for c in cfgs.findall("config"):
                cfg = Config(
                    name=c.get("name"),
                    num_uids=_int(c.get("num_uids")),
                    osccal_save=c.get("osccal_save") == "1",
                    bg_mask=_int(c.get("bg_mask")),
                    config_addr=_int(c.get("config_addr")),
                    uid_addr=_int(c.get("uid_addr")),
                    eep_addr=_int(c.get("eep_addr")),
                )
                for tag, dest in (("fuse", cfg.fuses), ("lock", cfg.locks)):
                    for f in c.iter(tag):
                        parts = [_int(x) for x in (f.text or "").split(",")] + [0, 0]
                        dest.append((f.get("name"), parts[0], parts[1]))
                self.configs[cfg.name] = cfg
        db = next((d for d in root.findall("database") if d.get("type") == "INFOIC"), None)
        if db is None:
            return
        overrides: dict[str, Device] = {}
        for group in db:
            maker = (group.get("name") or "?").strip()
            for ic in group.iter("ic"):
                names = [n.strip() for n in (ic.get("name") or "").split(",") if n.strip()]
                pd = _int(ic.get("package_details"))
                pins = (pd >> 24) & 0xFF
                for n in names:
                    base, _, pkg = n.partition("@")
                    if not pkg:
                        pkg = f"DIP{pins}" if pins and pins != 0xFF else ""
                    d = Device(
                        name=n, base=base, package=pkg, maker=maker,
                        type=_int(ic.get("type")),
                        code_size=_int(ic.get("code_memory_size")),
                        data_size=_int(ic.get("data_memory_size")),
                        chip_id=_int(ic.get("chip_id")),
                        config=ic.get("config") or "NULL",
                        protocol=_int(ic.get("protocol_id")),
                        pins=pins if pins != 0xFF else 0,
                        voltages=_int(ic.get("voltages")),
                        flags=_int(ic.get("flags")),
                    )
                    if group.tag == "custom":   # a <custom> entry overrides the stock one
                        overrides[n.upper()] = d
                    else:
                        self.devices.append(d)
        if overrides:
            self.devices = [x for x in self.devices if x.name.upper() not in overrides]
            self.devices.extend(overrides.values())

    def _parse_logicic(self):
        from . import logicextra
        extra = logicextra.load()
        self.logic_problems = extra.problems
        for x in extra.ics:                  # first, so they replace minipro's tests of the same name
            self.devices.append(Device(
                name=x.name, base=x.name, package=f"DIP{x.pins}", maker="Logic", type=5, pins=x.pins,
                vectors=x.vectors, voltage=x.voltage, desc=x.description, source=x.source,
                untested=not x.tested))
        if not os.path.isfile(self.logicic):
            return
        root = ET.parse(self.logicic).getroot()
        for db in root.findall("database"):
            for group in db:
                for ic in group.iter("ic"):
                    vecs = [v.text.split() for v in ic.findall("vector") if v.text]
                    n = ic.get("name")
                    self.devices.append(Device(
                        name=n, base=n, package=f"DIP{ic.get('pins')}", maker="Logic",
                        type=5, pins=_int(ic.get("pins")), vectors=vecs,
                        voltage=ic.get("voltage") or "5V",
                    ))

    def _add_3v3_tests(self):
        """A 3.3 V copy of every logic test the TL866A/CS can run at 3.3 V (see can_run_3v3),
        for 74LVC, 74LV ... parts. Named "7400 (3.3 V)"; minipro gets it as voltage="3V3"."""
        seen, copies = set(), []
        for d in self.devices:
            if not d.is_logic or d.name.upper() in seen:
                continue
            seen.add(d.name.upper())     # first one wins, as in _index
            if d.voltage == "5V" and can_run_3v3(d.pins, d.vectors):
                copies.append(replace(d, name=f"{d.name} (3.3 V)", voltage="3V3", test_name=d.name))
        self.devices.extend(copies)

    # ---- lookups -------------------------------------------------------
    def get(self, name: str) -> Device | None:
        return self.by_name.get((name or "").upper())

    def config_for(self, dev: Device) -> Config | None:
        return self.configs.get(dev.config)

    def has_osccal(self, dev: Device) -> bool:
        c = self.config_for(dev)
        return bool(c and c.osccal_save and dev.word_mode)


# ---- search ----------------------------------------------------------------
_MAKER_PREFIX = re.compile(r"^(SN|DM|MC|HD|MM|CD|HEF|N|S|F|UPD|MB|TC|M)(?=74|54|40|45)")
_LOGIC_FAMILY = re.compile(r"^(74|54)(ALS|ALVC|ALVT|AHCT|AHC|ACT|AC|AVC|AUP|AUC|HCT|HC|LVC|LVT|LVX|LV|LS|AS|FCT|F|S|L|H|C|ABT|BCT)?(\d+)(?![0-9G])")      # not 74xx1G08 single gates (no DIP)
# families rated for 3.6 V or less (74LV: some older parts): tested at 3.3 V, never at 5 V
_LOW_VOLTAGE = re.compile(r"^(74|54)(ALVC|ALVT|AVC|AUP|LVC|LVT|LVX|LV)(\d+)")
# rated for 2.7 V or less: below anything the TL866A/CS can supply, so no test
_TOO_LOW = re.compile(r"^(74|54)(AUC)(\d+)")

UNSUPPORTED_HINTS = {
    "Z80": "CPU", "6502": "CPU", "6800": "CPU", "6809": "CPU", "8080": "CPU", "8085": "CPU",
    "8086": "CPU", "8088": "CPU", "68000": "CPU", "8250": "UART", "16550": "UART", "6850": "UART",
    "8251": "UART", "MAX232": "RS-232 transceiver", "MAX233": "RS-232 transceiver",
    "555": "analog timer", "556": "analog timer", "LM": "analog part", "NE5": "analog part",
    "TL07": "op-amp", "UA7": "op-amp", "78": "voltage regulator", "79": "voltage regulator",
    "4164": "DRAM", "41256": "DRAM", "4116": "DRAM", "41464": "DRAM",
    "2114": "4-bit static RAM", "2102": "1-bit static RAM",
}


def normalise(q: str) -> str:
    """74LS151, SN74151N, 74HC151, 54LS151 -> 74151; other names just upper-cased."""
    s = q.upper().replace(" ", "").replace("-", "")
    s = _MAKER_PREFIX.sub("", s)
    m = _LOGIC_FAMILY.match(s)
    if m:
        s = "74" + m.group(3)                           # 54-series = military-range 74-series
        if re.fullmatch(r"74(4[05]\d{2,3})", s):        # 74HC4051, 74HCT4094 ... = CMOS 4051, 4094
            s = s[2:]
    m = re.fullmatch(r"(?:MC)?14(\d{3})(B|UB)?[A-Z]*", s)  # Motorola MC14013B = 4013; 14526BCP = 4526
    if m:
        s = "4" + m.group(1)
    m = re.fullmatch(r"(4[05]\d{2,3})(B|UB|BE|BCN|BCP|BF|AE|BM|BP|BT|N|P|E)", s)
    if m:                                               # CD4014BE, HEF4094BP, MC14... -> 4014, 4094
        s = m.group(1)
    return s


def military_hint(q: str) -> str | None:
    """A note when a 54-series part is typed in: it uses the 74-series test."""
    s = _MAKER_PREFIX.sub("", q.upper().replace(" ", "").replace("-", ""))
    m = _LOGIC_FAMILY.match(s)
    if not m or m.group(1) != "54":
        return None
    as74 = "74" + (m.group(2) or "") + m.group(3)
    return (f"<b>{q}</b> is a 54-series part: the military-temperature version of the {as74}, "
            f"with the same function and DIP pinout. It uses the {normalise(q)} test.")


def _strip(q: str) -> str:
    return _MAKER_PREFIX.sub("", q.upper().replace(" ", "").replace("-", ""))


def logic_voltage(q: str) -> str:
    """The supply a logic part typed in gets tested at: "3V3" for 74LVC, 74LV ... parts,
    "none" for parts rated below 3.3 V (74AUC), "" for everything else (5 V)."""
    s = _strip(q)
    if _TOO_LOW.match(s):
        return "none"
    return "3V3" if _LOW_VOLTAGE.match(s) else ""


def voltage_hint(q: str, found: bool = True) -> str | None:
    """A note when a low-voltage logic part is typed in."""
    s = _strip(q)
    m = _TOO_LOW.match(s)
    if m:
        return (f"<b>{q}</b> is a 74{m.group(2)} part, rated for 2.7 V or less. The TL866A/CS can't "
                "test logic chips below 3.3 V, so there's no test for it here. Keep it out of the socket.")
    m = _LOW_VOLTAGE.match(s)
    if not m:
        return None
    if found:
        return (f"<b>{q}</b> is a 74{m.group(2)} part, so its test runs at 3.3 V instead of 5 V.")
    return (f"<b>{q}</b> is a 74{m.group(2)} part, which is tested at 3.3 V. The TL866A/CS can supply "
            "3.3 V only to the chip's last pin, and this chip has no test that fits, so there's no "
            "test for it here. Keep it out of the socket.")


def unsupported_hint(q: str, matches: list | None = None) -> str | None:
    """A sentence explaining that the part typed in is something the TL866 can't handle (a CPU,
    DRAM, ...), unless a supported chip's name actually starts with it."""
    s = normalise(q)
    kind = next((v for k, v in UNSUPPORTED_HINTS.items() if s.startswith(k)), None)
    if not kind:
        return None
    if matches and any(normalise(d.base).startswith(s) for d in matches):
        return None
    a = "an" if kind[0] in "aeiouAEIOU" else "a"
    return (f"<b>{q}</b> looks like {a} {kind}. The TL866 can't read or test {kind}s: it handles "
            "memories, microcontrollers, GALs, static RAM and 74/40-series logic.")


def search(devices: list[Device], query: str, type_filter: int | None = None, limit: int = 3000):
    """Return (exact_or_substring, similar) lists of devices."""
    q = query.strip().upper()
    pool = devices if type_filter is None else [d for d in devices if d.type == type_filter]
    if not q:
        return pool[:limit], []
    nq = normalise(q)
    lv = logic_voltage(q)            # 74LVC00: only the 3.3 V tests; 74HC00: only the 5 V ones
    # plain words ("nand", "decade counter", "flash") also search the descriptions
    words = q.split() if re.search(r"[A-Z]{3}", q) and not re.search(r"\d{3}", q) else []
    exact, prefix, sub, similar = [], [], [], []
    for d in pool:
        if d.is_logic and (lv == "none" or (lv == "3V3") != (d.voltage == "3V3")):
            continue
        n = d.name.upper()
        b = d.base.upper()
        if b == q or n == q or (d.is_logic and b == nq):
            exact.append(d)
        elif b.startswith(q) or (nq != q and b.startswith(nq)):
            prefix.append(d)
        elif q in n or (nq != q and nq in b):
            sub.append(d)
        elif words and all(w in d.description.upper() for w in words):
            sub.append(d)
        elif len(nq) >= 3 and _similar(nq, b):
            similar.append(d)
    return (exact + prefix + sub)[:limit], similar[:200]


def _similar(q: str, b: str) -> bool:
    # digits-only match: "27128" finds "TMS27C128" (letters inside a part number)
    qd = re.sub(r"[^0-9]", "", q)
    bd = re.sub(r"[^0-9]", "", b)
    return len(qd) >= 4 and qd == bd
