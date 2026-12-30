"""Device database built from minipro's own infoic.xml and logicic.xml.

One database per programmer model (MODELS): the TL866A/CS use minipro's "INFOIC" list, the
TL866II+, T48 and T56 share "INFOIC2PLUS" (filtered by the model bits in pin_map, as minipro's
-l counts do) and the T76 has "INFOICT76". Each comma-separated name in an <ic> entry becomes its
own Device (one per package variant). The parsed result is cached per model in
~/.cache/tl866-gui so later starts are instant.
"""
from __future__ import annotations

import os
import pickle
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

CACHE_DIR = os.path.expanduser("~/.cache/tl866-gui")
DATA_DIR = os.path.expanduser("~/.local/share/tl866-gui")
CACHE_VERSION = 14

# minipro's -q name -> (shown name, database in infoic.xml, model bit in pin_map or 0)
MODELS = {
    "tl866a": ("TL866A/CS", "INFOIC", 0),
    "tl866ii": ("TL866II+", "INFOIC2PLUS", 0x20000000),
    "t48": ("T48", "INFOIC2PLUS", 0x40000000),
    "t56": ("T56", "INFOIC2PLUS", 0x10000000),
    "t76": ("T76", "INFOICT76", 0),
}
# models this app has been checked on with a real programmer; the others get a one-time notice
TESTED_MODELS = {"tl866a"}
# the 87C51/87C52 family's protocol in each list (all with a 64-byte "User" area: the encryption table)
ENCRYPTION_PROTOCOL = {"INFOIC": 0x85, "INFOIC2PLUS": 0x22, "INFOICT76": 0x22}
MODEL_BITS = 0x70000000           # pin_map bits that limit an INFOIC2PLUS entry to some models
NEEDS_ALGORITHMS = {"t56", "t76"}  # these load their FPGA bitstreams from minipro's algorithm.xml
# Maker groups shown under another name. The T76 list has a group named after the software
# its chips were imported from; it holds chips from many makers.
MAKER_NAMES = {"XGPRO_T76_V1319_REFRESH": "More T76 chips (various makers)"}
ZIF_PINS = {"t56": 48, "t76": 48}  # socket size where it isn't 40
NO_SELFTEST = {"t56", "t76"}       # minipro has no hardware self-test (-t) for these
NO_CALIBRATION = {"t48"}           # minipro can't read the AVR factory calibration bytes on these


def model_name(model: str) -> str:
    return MODELS.get(model, (model,))[0]


def settings_key(model: str, key: str) -> str:
    """Per-model settings (last chip, recent chips, saved voltages). The TL866A/CS keeps the keys
    it had before other models were supported, so nothing saved earlier is lost."""
    return key if model == "tl866a" else f"{model}/{key}"


def model_from_found(found: str) -> str:
    """minipro's "Found ..." model ("TL866A", "TL866CS", "TL866II+", "T48", ...) -> MODELS key."""
    f = found.upper()
    if f in ("TL866A", "TL866CS"):
        return "tl866a"
    if f.startswith("TL866II"):
        return "tl866ii"
    return {"T48": "t48", "T56": "t56", "T76": "t76"}.get(f, "")

TYPE_NAMES = {1: "Memory", 2: "MCU", 3: "PLD/GAL", 4: "RAM/NVRAM", 5: "Logic"}


def _parse_xml(path: str) -> ET.Element:
    """Reads one of minipro's XML files. minipro's own reader accepts things strict XML doesn't,
    such as "--" inside a comment (found in newer infoic.xml files), so if the strict read fails,
    read it again with the comments blanked out; they hold nothing the app uses. Line breaks
    are kept, so an error still points at the right line."""
    try:
        return ET.parse(path).getroot()
    except ET.ParseError:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
        text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
        return ET.fromstring(text)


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
    banks: int = 0                               # 27C400…27C322 through an adapter: 512 KB banks
    carrier: str = ""                            # ...and the chip minipro runs as for each bank
    dram: str = ""                               # DRAM added by this app: its quick-check test
    sram: str = ""                               # 1-bit or 4-bit static RAM added by this app: its test
    encryption_table: bool = False               # 87C51/87C52 family: see has_encryption_table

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
    def has_encryption_table(self) -> bool:
        """87C51/87C52 family: minipro's 64-byte "User" area is the encryption table, which can be
        programmed but not read back, so a blank check of it means nothing. Set when the list is
        loaded: the protocol number differs between the models' lists (ENCRYPTION_PROTOCOL)."""
        return self.encryption_table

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
        if self.dram:
            from .dramtest import DEVICES
            return f"{DEVICES[self.base][2]} ({_human(self.code_size)})"
        if self.sram:
            from .ramtest import DEVICES
            return f"{DEVICES[self.base][2]} ({_human(self.code_size)})"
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


class Database:
    def __init__(self, share_dir: str, model: str = "tl866a"):
        self.model = model if model in MODELS else "tl866a"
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
        return (CACHE_VERSION, self.model, tuple(st), logicextra.stamp())

    def _load(self):
        os.makedirs(CACHE_DIR, exist_ok=True)
        cache = os.path.join(CACHE_DIR, f"devices-{self.model}.pickle")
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
        self._index()
        try:
            with open(cache, "wb") as f:
                pickle.dump({"stamp": stamp, "devices": self.devices, "configs": self.configs,
                             "logic_problems": self.logic_problems}, f)
        except OSError:
            pass

    def _index(self):
        self.by_name = {}
        self._add_banked()
        self._add_dram()
        self._add_sram()
        for d in self.devices:               # first one wins, as in minipro
            self.by_name.setdefault(d.name.upper(), d)

    def _add_banked(self):
        """27C400…27C322 (through a 27C4096-style adapter): not in minipro's TL866A/CS list, so
        added here, after the cache, built on the 27C4096's entry. TL866A/CS only: the other
        models' lists have their own entries for these chips."""
        from . import banked
        self.devices = [d for d in self.devices if not getattr(d, "banks", 0)]
        if self.model != "tl866a":
            return
        carrier = next((d for d in self.devices if d.name.upper() == banked.CARRIER.upper()), None)
        if carrier is not None:
            self.devices.extend(banked.devices(carrier))

    def _add_dram(self):
        """The DRAM quick checks (dramtest.DEVICES): no DRAM in minipro's TL866A/CS list, so added here."""
        from . import dramtest
        self.devices = [d for d in self.devices if not getattr(d, "dram", "")]
        self.devices.extend(dramtest.devices())

    def _add_sram(self):
        """The 1-bit and 4-bit static RAMs (ramtest.DEVICES): not in minipro's list, so added here."""
        from . import ramtest
        self.devices = [d for d in self.devices if not getattr(d, "sram", "")]
        self.devices.extend(ramtest.devices())

    def _parse_infoic(self):
        root = _parse_xml(self.infoic)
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
        _, dbtype, bit = MODELS[self.model]
        db = next((d for d in root.findall("database") if d.get("type") == dbtype), None)
        if db is None:
            return
        overrides: dict[str, Device] = {}
        seen: set[str] = set()
        for group in db:
            maker = (group.get("name") or "?").strip()
            maker = MAKER_NAMES.get(maker, maker)
            for ic in group.iter("ic"):
                names = [n.strip() for n in (ic.get("name") or "").split(",") if n.strip()]
                if bit:
                    # minipro takes the first entry of a name whatever the model, so a name is
                    # offered only if its first entry is for this model (or for all of them)
                    only = _int(ic.get("pin_map")) & MODEL_BITS
                    ok = not only or bool(only & bit)
                    fresh = [n for n in names if n.upper() not in seen]
                    seen.update(n.upper() for n in names)
                    if not ok:
                        continue
                    names = fresh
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
                        encryption_table=(_int(ic.get("type")) == 2 and
                                          _int(ic.get("protocol_id")) == ENCRYPTION_PROTOCOL.get(dbtype)),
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
        root = _parse_xml(self.logicic)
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

    # ---- lookups -------------------------------------------------------
    def get(self, name: str) -> Device | None:
        return self.by_name.get((name or "").upper())

    def config_for(self, dev: Device) -> Config | None:
        return self.configs.get(dev.config)

    def has_osccal(self, dev: Device) -> bool:
        """PIC OSCCAL word read through the app's "_OSC" entries: TL866A/CS list only."""
        c = self.config_for(dev)
        return self.model == "tl866a" and bool(c and c.osccal_save and dev.word_mode)


# ---- search ----------------------------------------------------------------
_MAKER_PREFIX = re.compile(r"^(SN|DM|MC|HD|MM|CD|HEF|N|S|F|UPD|MB|TC|M)(?=74|54|40|45)")
_LOGIC_FAMILY = re.compile(r"^(74|54)(ALS|AHCT|AHC|ACT|AC|HCT|HC|LV|LS|AS|FCT|F|S|L|H|C|ABT|BCT)?(\d+)")
# families rated for 3.6 V or less: logic tests on the TL866A/CS always run at 5 V, so these get no test
_LOW_VOLTAGE = re.compile(r"^(74|54)(ALVC|ALVT|AVC|AUC|AUP|LVC|LVT|LVX)(\d+)")

UNSUPPORTED_HINTS = {
    "Z80": "CPU", "6502": "CPU", "6800": "CPU", "6809": "CPU", "8080": "CPU", "8085": "CPU",
    "8086": "CPU", "8088": "CPU", "68000": "CPU", "8250": "UART", "16550": "UART", "6850": "UART",
    "8251": "UART", "MAX232": "RS-232 transceiver", "MAX233": "RS-232 transceiver",
    "555": "analog timer", "556": "analog timer", "LM": "analog part", "NE5": "analog part",
    "TL07": "op-amp", "UA7": "op-amp", "78": "voltage regulator", "79": "voltage regulator",
    "4116": "three-supply DRAM", "4027": "three-supply DRAM",
    "2102": "2102-type static RAM",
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


def low_voltage(q: str) -> bool:
    """True for a 74LVC, 74LVT, 74ALVC ... part: rated for 3.6 V or less, so no 5 V logic test."""
    return bool(_LOW_VOLTAGE.match(_MAKER_PREFIX.sub("", q.upper().replace(" ", "").replace("-", ""))))


def voltage_hint(q: str) -> str | None:
    """A note when a low-voltage logic part is typed in: logic tests always run at 5 V."""
    s = _MAKER_PREFIX.sub("", q.upper().replace(" ", "").replace("-", ""))
    m = _LOW_VOLTAGE.match(s)
    if m:
        return (f"<b>{q}</b> is a 74{m.group(2)} part, rated for 3.6 V or less. Logic tests on the "
                "TL866A/CS always run at 5 V, so there's no test for it here. Keep it out of the socket.")
    m = _LOGIC_FAMILY.match(s)
    if m and m.group(2) == "LV":
        return (f"<b>{q}</b> is a 74LV part. Logic tests always run at 5 V. Most 74LV parts (74LV-A, "
                "and NXP's 74LV) are rated to 5.5 V, but some older ones only to 3.6 V: check its "
                "datasheet before testing it.")
    return None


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
            "memories, microcontrollers, GALs, most static RAM, some DRAMs and 74/40-series logic.")


def shows_as(d: Device, type_filter: int) -> bool:
    """Whether the chip list shows d under a type. The DRAM quick checks run as logic tests,
    so those DRAMs show under Logic IC as well as RAM/NVRAM."""
    return d.type == type_filter or (type_filter == 5 and bool(d.dram))


def search(devices: list[Device], query: str, type_filter: int | None = None, limit: int = 3000):
    """Return (exact_or_substring, similar) lists of devices."""
    q = query.strip().upper()
    pool = devices if type_filter is None else [d for d in devices if shows_as(d, type_filter)]
    if not q:
        return pool[:limit], []
    nq = normalise(q)
    no_logic = low_voltage(q)                           # 74LVC00 etc.: don't offer the 5 V 7400 test
    # plain words ("nand", "decade counter", "flash") also search the descriptions
    words = q.split() if re.search(r"[A-Z]{3}", q) and not re.search(r"\d{3}", q) else []
    exact, prefix, sub, similar = [], [], [], []
    from .dramtest import test_for as _dram_test_for
    from .ramtest import test_for as _sram_test_for
    dram_test = _dram_test_for(q) if re.search(r"\d{4}", q) else None
    sram_test = _sram_test_for(q) if re.search(r"\d{4}|40L45", q) else None
    for d in pool:
        if no_logic and d.is_logic:
            continue
        n = d.name.upper()
        b = d.base.upper()
        if b == q or n == q or (d.is_logic and b == nq):
            exact.append(d)
        elif d.dram and dram_test and d.dram == dram_test:   # TMS4164-15, HM50464P ...
            exact.append(d)
        elif d.sram and d.sram == sram_test:                 # HM6148, CDP1822, TMS4045 ...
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
