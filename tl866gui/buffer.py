"""The edit buffer (code / data / config) and file loading and saving."""
from __future__ import annotations

import os

from . import formats
from .db import Config, Device


class Buffer:
    def __init__(self, dev: Device | None = None, cfg: Config | None = None, osccal: bool = False):
        self.dev, self.cfg = dev, cfg
        self.osccal = osccal  # code area includes the extra OSCCAL word
        size = (dev.code_size + (2 if osccal else 0)) if dev else 0
        self.code = bytearray(self._blank(size))
        self.data = bytearray(b"\xff" * (dev.data_size if dev else 0))
        self.config: dict[str, int] = {}
        if cfg:
            for name, _mask, dflt in cfg.fuses + cfg.locks:
                self.config[name] = dflt
            for i in range(cfg.num_uids):
                self.config[f"user_id{i}"] = 0x3FFF if dev and dev.word_mode else 0xFF
        self.loaded_from = ""
        self.from_chip = False

    def clear(self, areas: tuple[str, ...], how: str):
        """how: 'blank' (the chip's erased value), '00' or 'ff'; anything else leaves them alone."""
        for area in areas:
            blob = self.code if area == "code" else self.data
            if how == "blank":
                blob[:] = self._blank(len(blob)) if area == "code" else b"\xff" * len(blob)
            elif how in ("00", "ff"):
                blob[:] = bytes([0 if how == "00" else 0xFF]) * len(blob)

    def _blank(self, size: int) -> bytes:
        if self.dev and self.dev.word_mode:
            return b"\xff\x3f" * (size // 2)
        return b"\xff" * size

    # ---- checksums -----------------------------------------------------
    def checksum(self) -> int:
        """Plain 32-bit byte sum of code + data (the usual programmer checksum)."""
        code = self.code[: self.dev.code_size] if (self.dev and self.osccal) else self.code
        return (sum(code) + sum(self.data)) & 0xFFFFFFFF

    # ---- OSCCAL ----------------------------------------------------------
    def osccal_word(self) -> int | None:
        if not self.osccal or len(self.code) < 2:
            return None
        return self.code[-2] | (self.code[-1] << 8)

    # ---- files -----------------------------------------------------------
    def load(self, path: str, word_addr: bool = False, swap: bool = False, kind: str | None = None) -> list[str]:
        """Loads .bin, Intel HEX or S-record into the buffer. Returns notes for the user.
        word_addr: record addresses are 16-bit word addresses.  swap: swap the bytes
        of each 16-bit word (for word-wide EPROM images stored high byte first)."""
        notes = []
        kind = kind or formats.detect(path)
        if kind != "bin":
            mem = formats.read_records(path, word_addr, kind)
            if swap:
                mem = {a ^ 1: v for a, v in mem.items()}
            notes = self._load_mem(mem)
            notes[0] = ("S-record: " if kind == "srec" else "Intel HEX: ") + notes[0]
            if word_addr:
                notes.append("record addresses read as word addresses")
            if swap:
                notes.append("bytes swapped in each word")
        else:
            return self.load_bytes(open(path, "rb").read(), path, swap)
        self.loaded_from = path
        self.from_chip = False
        return notes

    def load_bytes(self, raw: bytes, path: str, swap: bool = False) -> list[str]:
        """Loads a binary image (already read from path, perhaps converted) into code memory."""
        notes = []
        if swap:
            raw = formats.swap16(raw[: len(raw) // 2 * 2])
            notes.append("bytes swapped in each word")
        n = min(len(raw), len(self.code))
        self.code[:n] = raw[:n]
        notes.insert(0, f"{n} bytes loaded into code memory")
        if len(raw) > len(self.code):
            notes.append(f"WARNING: file is {len(raw)} bytes; {len(raw) - len(self.code)} bytes past the end of the device were ignored")
        elif len(raw) < len(self.code):
            notes.append(f"file is smaller than the device ({len(raw)} of {len(self.code)} bytes); the rest is unchanged")
        self.loaded_from = path
        self.from_chip = False
        return notes

    def _load_mem(self, mem: dict[int, int]) -> list[str]:
        notes = []
        cfg, dev = self.cfg, self.dev
        code_n = data_n = out = 0
        cfg_words = {}
        for a, v in sorted(mem.items()):
            if dev and dev.word_mode and cfg and cfg.config_addr:
                if a < len(self.code):
                    self.code[a] = v; code_n += 1
                elif cfg.eep_addr and cfg.eep_addr <= a < cfg.eep_addr + 2 * len(self.data):
                    if (a - cfg.eep_addr) % 2 == 0:
                        self.data[(a - cfg.eep_addr) // 2] = v; data_n += 1
                elif cfg.uid_addr <= a < cfg.uid_addr + 2 * cfg.num_uids:
                    cfg_words.setdefault(("uid", (a - cfg.uid_addr) // 2), [0xFF, 0xFF])[(a - cfg.uid_addr) % 2] = v
                elif cfg.config_addr <= a < cfg.config_addr + 2 * max(1, len(cfg.fuses)):
                    cfg_words.setdefault(("cfg", (a - cfg.config_addr) // 2), [0xFF, 0xFF])[(a - cfg.config_addr) % 2] = v
                else:
                    out += 1
            else:
                if a < len(self.code):
                    self.code[a] = v; code_n += 1
                else:
                    out += 1
        for (kind, i), (lo, hi) in sorted(cfg_words.items()):
            w = lo | (hi << 8)
            if kind == "uid":
                self.config[f"user_id{i}"] = w
                notes.append(f"user ID {i} = 0x{w:04X}")
            elif cfg and i < len(cfg.fuses):
                self.config[cfg.fuses[i][0]] = w
                notes.append(f"config {cfg.fuses[i][0]} = 0x{w:04X}")
        if dev and dev.word_mode:
            notes.insert(0, f"{code_n // 2} code words")
        else:
            notes.insert(0, f"{code_n} code bytes")
        if data_n:
            notes.insert(1, f"{data_n} EEPROM bytes")
        if out:
            notes.append(f"WARNING: {out} bytes lie outside this device's memory and were ignored")
        return notes

    def save_bin(self, path: str, area: str = "code"):
        open(path, "wb").write(bytes(self.code if area == "code" else self.data))

    def segments(self, swap: bool = False) -> list[tuple]:
        """(byte_address, data, blank_pattern) for every area, in HEX/S-record address space."""
        dev, cfg = self.dev, self.cfg
        code = formats.swap16(bytes(self.code)) if swap else bytes(self.code)
        segs = [(0, code, b"\xff\x3f" if dev and dev.word_mode else None)]
        if dev and dev.word_mode and cfg and cfg.config_addr:
            if self.data and cfg.eep_addr:
                eep = bytearray()
                for v in self.data:
                    eep += bytes([v, 0])
                segs.append((cfg.eep_addr, bytes(eep)))
            uid = bytearray()
            for i in range(cfg.num_uids):
                w = self.config.get(f"user_id{i}", 0x3FFF)
                uid += bytes([w & 0xFF, w >> 8])
            if uid:
                segs.append((cfg.uid_addr, bytes(uid)))
            cw = bytearray()
            for name, _m, _d in cfg.fuses:
                w = self.config.get(name, 0x3FFF)
                cw += bytes([w & 0xFF, w >> 8])
            if cw:
                segs.append((cfg.config_addr, bytes(cw)))
        return segs

    def save_ihex(self, path: str, word_addr: bool = False, swap: bool = False):
        recs = formats.ihex_records(self.segments(swap), word_addr)
        open(path, "w").write("\n".join(recs) + "\n")

    def save_srec(self, path: str, word_addr: bool = False, swap: bool = False):
        recs = formats.srec_records(self.segments(swap), word_addr, header=os.path.basename(path))
        open(path, "w").write("\n".join(recs) + "\n")

    # helpers for minipro I/O
    def write_area_file(self, folder: str, area: str, std_size: int | None = None) -> str:
        p = os.path.join(folder, f"buf_{area}.bin")
        blob = self.code if area == "code" else self.data
        if std_size is not None:
            blob = blob[:std_size]
        open(p, "wb").write(bytes(blob))
        return p
