"""Running minipro and making sense of its output."""
from __future__ import annotations

import os
import re
import shutil

from PySide6.QtCore import QObject, QProcess, Signal

from .db import DATA_DIR

MANUFACTURERS = {  # JEDEC first byte (bank 1) and a few signature bytes
    0x01: "AMD/Spansion", 0x04: "Fujitsu", 0x07: "Hitachi", 0x1C: "EON", 0x1E: "Atmel (AVR)",
    0x1F: "Atmel", 0x20: "ST/SGS-Thomson", 0x29: "Microchip", 0x2C: "Micron", 0x31: "Catalyst",
    0x37: "AMIC", 0x40: "Mosel Vitelic", 0x4A: "Excel", 0x89: "Intel", 0x8F: "National",
    0x97: "Texas Instruments", 0x98: "Toshiba", 0x9D: "ISSI/PMC", 0xAD: "Hyundai/Hynix",
    0xB0: "Sharp", 0xBF: "SST", 0xC2: "Macronix", 0xC8: "GigaDevice", 0xDA: "Winbond (old)",
    0xEF: "Winbond",
}


def decode_id(value: int, nbytes: int | None = None) -> str:
    if value in (0, 0xFFFF, 0xFFFFFF, 0xFFFFFFFF):
        return "no ID (all 0 or all 1): empty socket, bad contact, or a chip without an ID"
    nbytes = nbytes or max(1, (value.bit_length() + 7) // 8)
    first = (value >> (8 * (nbytes - 1))) & 0xFF
    m = MANUFACTURERS.get(first)
    return f"maker 0x{first:02X} = {m}" if m else f"maker 0x{first:02X} = unknown"


def minipro_exe() -> str | None:
    return shutil.which("minipro")


def osccal_infoic(infoic: str, osccal_configs: set[str]) -> str | None:
    """Write a private copy of infoic.xml with extra "<name>_OSC" PIC entries
    whose code area is one word longer, so a read reaches the OSCCAL word.
    Regenerated whenever the installed file changes. Used for READS ONLY."""
    os.makedirs(DATA_DIR, exist_ok=True)
    out = os.path.join(DATA_DIR, "infoic_osc.xml")
    try:
        if os.path.getmtime(out) >= os.path.getmtime(infoic):
            return out
    except OSError:
        pass
    try:
        text = open(infoic, encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r'<database\s+type="INFOIC"\s*>', text)
    if not m:
        return None
    end = text.find("</database", m.end())
    section = text[m.end():end]
    clones = []
    for blk in re.finditer(r"<ic\b.*?/>", section, re.S):
        b = blk.group(0)
        cfg = re.search(r'config="([^"]*)"', b)
        size = re.search(r'code_memory_size="(0x[0-9a-fA-F]+)"', b)
        names = re.search(r'name="([^"]*)"', b)
        if not (cfg and size and names) or cfg.group(1) not in osccal_configs:
            continue
        new_names = ",".join(n.strip() + "_OSC" for n in names.group(1).split(",") if n.strip())
        b = b.replace(names.group(0), f'name="{new_names}"', 1)
        b = b.replace(size.group(0), f'code_memory_size="{hex(int(size.group(1), 16) + 2)}"', 1)
        clones.append("      " + b)
    if not clones:
        return None
    block = '    <custom\n        name="TL866GUI-OSCCAL"\n      >\n' + "\n".join(clones) + "\n    </custom\n    >\n  "
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text[:end] + block + text[end:])
    os.replace(tmp, out)
    return out


def flatpak_args(args: list[str]) -> list[str]:
    """Inside the Flatpak, point minipro at the bundled chip lists explicitly."""
    if not os.path.exists("/.flatpak-info") or "-t" in args or "-k" in args:
        return args
    out = list(args)
    if "--infoic" not in out and os.path.exists("/app/share/minipro/infoic.xml"):
        out = ["--infoic", "/app/share/minipro/infoic.xml"] + out
    if "--logicic" not in out and os.path.exists("/app/share/minipro/logicic.xml"):
        out = ["--logicic", "/app/share/minipro/logicic.xml"] + out
    return out


class Step:
    def __init__(self, label: str, args: list[str], allow_fail: bool = False):
        self.label, self.args, self.allow_fail = label, args, allow_fail
        self.output = ""
        self.exit_code = None


class Runner(QObject):
    """Runs a list of minipro Steps one after another."""
    started_step = Signal(int, object)      # index, Step
    text = Signal(str)                      # a cleaned line of output
    progress = Signal(int)                  # percent within the current step
    step_done = Signal(int, object)
    all_done = Signal(bool, list)           # ok, steps

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc: QProcess | None = None
        self.steps: list[Step] = []
        self.i = 0
        self._buf = ""
        self.cancelled = False
        self.expected_model = ""             # db.MODELS key of the chip list in use
        self.algorithms = ""                 # minipro's algorithm file, passed to every step (T56/T76)
        self.refused = ""                    # minipro's "Found ..." model when it isn't expected_model

    def busy(self) -> bool:
        return self.proc is not None

    def run(self, steps: list[Step], cwd: str | None = None):
        self.steps, self.i, self.cancelled, self.cwd = steps, 0, False, cwd
        self.refused = ""
        self._next()

    def cancel(self, kill: bool = True):
        """Stops after the current step. kill=True also stops a read in progress;
        writes are never killed half-way (kill=False)."""
        self.cancelled = True
        if kill and self.proc is not None:
            self.proc.kill()

    def _next(self):
        if self.cancelled or self.i >= len(self.steps):
            ok = not self.cancelled and all(s.exit_code == 0 or s.allow_fail for s in self.steps[: self.i])
            self.proc = None
            self.all_done.emit(ok, self.steps)
            return
        step = self.steps[self.i]
        self.started_step.emit(self.i, step)
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        if self.cwd:
            p.setWorkingDirectory(self.cwd)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._finished)
        p.errorOccurred.connect(self._error)
        self._buf = ""
        self.proc = p
        args = flatpak_args(step.args)
        if self.algorithms and "--algorithms" not in args:
            args = ["--algorithms", self.algorithms] + args
        p.start(minipro_exe() or "minipro", args)

    def _error(self, err):
        if err == QProcess.FailedToStart:
            self.text.emit("minipro could not be started. Is it installed and on the PATH?")
            self.steps[self.i].exit_code = -1
            self.proc = None
            self.all_done.emit(False, self.steps)

    def _read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        step = self.steps[self.i]
        step.output += data
        self._buf += data
        parts = re.split(r"[\r\n]", self._buf)
        self._buf = parts.pop()
        for line in parts:
            self._line(line)
        m = re.findall(r"(\d{1,3})%", self._buf)
        if m:
            self.progress.emit(int(m[-1]))

    def _line(self, line: str):
        line = line.replace("\x1b[K", "").rstrip()
        m = re.match(r"Found (TL866\S*|T\d\d)(?=\s|$)", line)
        if m and self.expected_model:
            from .db import model_from_found
            if model_from_found(m.group(1)) != self.expected_model and not self.refused:
                # minipro prints this when it opens the programmer, before it touches the chip
                self.refused = m.group(1)
                self.cancelled = True
                if self.proc is not None:
                    self.proc.kill()
                return
        if not line or re.match(r"(Found TL866|Device code:|Serial code:|USB speed:|Using overridden database)", line):
            return
        m = re.findall(r"(\d{1,3})%", line)
        if m and re.fullmatch(r".*\.{2,}\s*\d{1,3}%\s*", line):
            self.progress.emit(int(m[-1]))
            return
        self.text.emit(line)

    def _finished(self, code, status):
        step = self.steps[self.i]
        if self._buf.strip():
            self._line(self._buf)
        step.exit_code = code if status == QProcess.NormalExit else -1
        self.step_done.emit(self.i, step)
        self.i += 1
        if step.exit_code != 0 and not step.allow_fail:
            self.proc = None
            self.all_done.emit(False, self.steps)
            return
        self._next()


# ---- output parsers --------------------------------------------------------
def parse_id(out: str):
    """Returns dict(kind, got, expected, rev)."""
    m = re.search(r"(?:Invalid Chip ID|Chip ID mismatch): expected 0x([0-9A-Fa-f]+), got 0x([0-9A-Fa-f]+)", out)
    if m:
        return {"kind": "mismatch", "expected": int(m.group(1), 16), "got": int(m.group(2), 16),
                "nbytes": (len(m.group(1)) + 1) // 2}
    m = re.search(r"Chip ID: 0x([0-9A-Fa-f]+)(?:, Rev\.0x([0-9A-Fa-f]+))?\s+OK", out)
    if m:
        return {"kind": "ok", "got": int(m.group(1), 16), "rev": m.group(2), "nbytes": (len(m.group(1)) + 1) // 2}
    return None


def parse_config(text: str) -> dict[str, int]:
    vals = {}
    for line in text.splitlines():
        m = re.match(r"\s*([A-Za-z_][\w]*)\s*=\s*(0x[0-9A-Fa-f]+|\d+)", line)
        if m:
            vals[m.group(1)] = int(m.group(2), 0)
    return vals


def format_config(vals: dict[str, int]) -> str:
    return "".join(f"{k} = 0x{v:02x}\n" for k, v in vals.items())


def parse_logic(out: str):
    """Returns (ok, header_pins, rows[(id, [cells])])."""
    # minipro colours each cell (ESC[0m / ESC[0;91m); the digits and "m" in those codes must not
    # be read as cells.
    # minipro writes the table to stdout (sent in 4 KB blocks) and its verdict to stderr (sent at
    # once), so on a long table the verdict can land in the middle of a row, even inside a colour
    # code: take it out before anything else, which also rejoins the row.
    verdict = re.compile(r"Logic test (successful\.|failed: \d+ errors encountered\.)\n?")
    ok = any(m.group(1).startswith("successful") for m in verdict.finditer(out))
    out = verdict.sub("", out)
    out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", out)
    pins, rows = [], []
    for line in out.splitlines():
        if re.match(r"^\s+1\s+2\s+3", line):
            pins = line.split()
        m = re.match(r"^(\d{4}):\s+(.*)$", line)
        if m:
            rows.append((m.group(1), re.findall(r"[A-Za-z01]-?", m.group(2))))
    return ok, pins, rows


def parse_selftest(out: str):
    """Returns {(kind, pin): ok}, shorted[(pin, while_pin)], overcurrent dict, summary.
    Reads the TL866A/CS and TL866II+ wording ("VPP driver pin 3 is OK") and the T48's
    ("VPP pin 3 state is Good", "Logic 0 pin 5 state is Good", once per logic level)."""
    res, shorted, oc = {}, [], {}

    def mark(kind, pin, ok):
        res[(kind, pin)] = ok and res.get((kind, pin), True)     # a pin fails if any level fails

    for line in out.splitlines():
        m = re.match(r"(VPP|VCC|GND) driver pin (\d+) is (OK|Bad)", line)
        if m:
            mark(m.group(1), int(m.group(2)), m.group(3) == "OK")
        m = re.match(r"(VPP|VCC|GND) pin (\d+) state is (Good|Bad)", line)
        if m:
            mark(m.group(1), int(m.group(2)), m.group(3) == "Good")
        m = re.match(r"Overcurrent protection detected while testing (VPP|VCC|GND) pin driver (\d+)", line)
        if m:
            mark(m.group(1), int(m.group(2)), False)
        m = re.match(r"Overcurrent protection detected while testing (?:Logic level|logic \d pin) driver (\d+)", line)
        if m:
            mark("Logic", int(m.group(1)), False)
        m = re.match(r"Logic (\d) pin (\d+) (?:is (OK|Bad)|state is (Good|Bad))", line)
        if m:
            mark("Logic", int(m.group(2)), (m.group(3) or m.group(4)) in ("OK", "Good"))
        m = re.match(r"Unexpected state of pin (\d+) when testing (?:logic(?: \d)?|VPP|VCC|GND) pin (\d+)", line)
        if m:
            shorted.append((int(m.group(1)), int(m.group(2))))
        m = re.match(r"(VPP|VCC) overcurrent protection (is OK|failed)", line)
        if m:
            oc[m.group(1)] = m.group(2) == "is OK"
    summary = next((l for l in out.splitlines() if l.startswith("Hardware test")), "")
    return res, shorted, oc, summary
