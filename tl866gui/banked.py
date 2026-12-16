"""27C400 / 27C800 / 27C160 / 27C322: 16-bit UV EPROMs that minipro's TL866A/CS chip list doesn't have.

They're programmed through a 48-pin "27C4096-style" adapter: minipro runs as a 27C4096 (512 KB),
and the adapter's bank setting (switches or a rotary selector) drives the chip's top address
lines. The app works one 512 KB bank at a time and asks the user to change the bank setting
in between. This module has the chip entries, the bank arithmetic and the file checks
(byte order, copier headers); the dialogs and minipro runs are in mainwindow.py.
"""
from __future__ import annotations

from dataclasses import dataclass

from .formats import swap16

CARRIER = "AM27C4096@DIP40"      # the TL866A/CS entry every operation runs as
BANK = 0x80000                   # 512 KB = one 27C4096
ADAPTER_MAKER = "EPROM adapter"  # the picker's group for these chips
# Program dialog presets: the ST datasheets of the 27C400 (2000), 27C800, 27C160 and 27C322 all give
# VPP 12.5 V ± 0.25 V and 50 µs program pulses (the 1999 27C400 sheet: 100 µs)
START_VOLTS = {"vpp": "12.5", "pulse": "50"}

# base name: (banks, package)
CHIPS = {
    "27C400": (1, "DIP40"),
    "27C800": (2, "DIP42"),
    "27C160": (4, "DIP42"),
    "27C322": (8, "DIP42"),
}


def devices(c) -> list:
    """Chip entries for the picker, built on the 27C4096's entry c."""
    from .db import Device
    out = []
    for base, (banks, pkg) in CHIPS.items():
        size = banks * BANK
        mb = size // (1024 * 1024)
        size_txt = f"{mb} MB" if mb else f"{size // 1024} KB"
        out.append(Device(
            name=f"{base}@{pkg}", base=base, package=pkg, maker=ADAPTER_MAKER, type=1,
            code_size=size, chip_id=0, protocol=c.protocol, pins=int(pkg[3:]), voltages=c.voltages,
            flags=c.flags, desc=f"16-bit UV EPROM, {size_txt}; needs a 48-pin 27C4096-style adapter",
            banks=banks, carrier=CARRIER))
    return out


def bank_range(n: int) -> tuple[int, int]:
    """Byte offsets (first, last) of bank n (counted from 1)."""
    return (n - 1) * BANK, n * BANK - 1


ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"]


def bank_words(n: int, total: int) -> str:
    """'bank 3 of 8 (the third 512 KB, addresses 100000–17FFFF)'."""
    a, b = bank_range(n)
    if total == 1:
        return f"bank 1 (addresses {a:06X}–{b:06X})"
    return f"bank {n} of {total} (the {ORDINALS[n - 1]} 512 KB, addresses {a:06X}–{b:06X})"


def used_banks(code: bytes | bytearray) -> int:
    """Banks up to the last byte that isn't FF (at least 1)."""
    end = len(code)
    while end > 0 and code[end - 1] == 0xFF:
        end -= 1
    return max(1, (end + BANK - 1) // BANK)


def fill_copies(code: bytearray, length: int) -> int:
    """Repeat the first `length` bytes to the end of the buffer. Returns the number of copies."""
    if length <= 0 or length >= len(code):
        return 1
    img = bytes(code[:length])
    for off in range(length, len(code), length):
        n = min(length, len(code) - off)
        code[off:off + n] = img[:n]
    return (len(code) + length - 1) // length


def is_blank(b: bytes) -> bool:
    return b.count(0xFF) == len(b)


def kind_of(base: str) -> str:
    """'322' for the 27C322 (its own adapter mode-switch position), 'other' for the rest."""
    return "322" if base.upper() == "27C322" else "other"


# ---- file checks -------------------------------------------------------------------------------
@dataclass
class Advice:
    """What a file check found. swap: suggest swapping bytes (True/False), or None (no opinion)."""
    what: str = ""          # 'Genesis / Mega Drive ROM' ...
    swap: bool | None = None
    text: str = ""          # explanation for the dialog
    strip: int = 0          # bytes of copier header to remove first
    smd: bool = False       # interleaved .SMD file: needs converting
    real_size: int = 0      # size given by the file's own header (Genesis), 0 if unknown


def _snes_header_ok(img: bytes) -> bool:
    for base in (0x7FC0, 0xFFC0):
        if len(img) >= base + 0x20:
            comp = img[base + 0x1C] | (img[base + 0x1D] << 8)
            chk = img[base + 0x1E] | (img[base + 0x1F] << 8)
            title = img[base:base + 21]
            if comp ^ chk == 0xFFFF and all(32 <= c < 127 for c in title):
                return True
    return False


def is_smd(raw: bytes) -> bool:
    """Genesis .SMD: a 512-byte header (bytes 8, 9 = AA BB) then 16 KB interleaved blocks."""
    return len(raw) > 512 and (len(raw) - 512) % 0x4000 == 0 and raw[8] == 0xAA and raw[9] == 0xBB


def smd_to_bin(raw: bytes) -> bytes:
    """Undo the .SMD interleave: in each 16 KB block, the first 8 KB holds the odd bytes and the
    second 8 KB the even bytes. The result is a plain ROM image in CPU (68000) order."""
    out = bytearray()
    body = raw[512:]
    for off in range(0, len(body), 0x4000):
        blk = body[off:off + 0x4000]
        half = len(blk) // 2
        part = bytearray(len(blk))
        part[1::2] = blk[:half]
        part[0::2] = blk[half:]
        out += part
    return bytes(out)


def _readable(b: bytes, words: tuple[bytes, ...]) -> bool:
    return any(w in b for w in words)


def check_file(raw: bytes) -> Advice:
    """Looks for a known kind of image and says whether its bytes need swapping for the EPROM.
    minipro's 16-bit buffers are low byte first; images for 68000 systems are high byte first."""
    if is_smd(raw):
        return Advice("Genesis / Mega Drive .SMD file", smd=True, text=(
            "This is an .SMD file: a Genesis ROM stored interleaved in 16 KB blocks with a 512-byte "
            "header. It isn't a plain image, so it can't be burned as it is. It can be converted "
            "to a plain image now."))
    a = Advice()
    if len(raw) % 1024 == 512 and len(raw) > 512:
        body = raw[512:]
        if _snes_header_ok(body):
            return Advice("SNES ROM with a copier header", swap=False, strip=512, text=(
                "This file starts with a 512-byte copier header (common on .SMC files). It isn't part "
                "of the game and doesn't belong on the EPROM. The SNES needs no byte swap."))
        a.strip = 512
        a.text = ("This file is 512 bytes over a multiple of 1 KB, which usually means a 512-byte copier "
                  "header at the start. ")
    head = raw[0x100:0x104]
    if head == b"SEGA":
        size = 0
        if len(raw) >= 0x1A8:
            end = int.from_bytes(raw[0x1A4:0x1A8], "big")
            size = end + 1 if 0 < end < 0x1000000 else 0
        return Advice("Genesis / Mega Drive ROM", swap=True, real_size=size, text=(
            '"SEGA" at 0x100 reads normally, so the file is in the 68000\'s byte order (high byte '
            "first). It must be byte-swapped for the EPROM."))
    if head == b"ESAG":
        return Advice("Genesis / Mega Drive ROM", swap=False, text=(
            '"SEGA" at 0x100 reads "ESAG", so the bytes are already swapped for the EPROM. Use it as is.'))
    w = raw[:2]
    text_words = (b"$VER:", b"AMIGA ROM", b"Kickstart", b"DiagROM")
    if w == b"\x11\x14":
        return Advice("Amiga Kickstart or DiagROM", swap=True, text=(
            "The file starts 11 14, so it's in the 68000's byte order (high byte first). "
            "It must be byte-swapped for the EPROM."))
    if w == b"\x14\x11":
        return Advice("Amiga Kickstart or DiagROM", swap=False, text=(
            "The file starts 14 11, so the bytes are already swapped for the EPROM. Use it as is."))
    if w == b"\x11\x11":
        sample = raw[:0x40000]
        if _readable(sample, text_words):
            return Advice("Amiga ROM", swap=True, text=(
                "Text in the file reads normally, so it's in the 68000's byte order (high byte first). "
                "It must be byte-swapped for the EPROM."))
        if _readable(swap16(sample[: len(sample) // 2 * 2]), text_words):
            return Advice("Amiga ROM", swap=False, text=(
                "Text in the file reads only with the bytes swapped, so it's already in EPROM order. "
                "Use it as is."))
    if a.strip:
        a.what = "a file with a copier header?"
        a.text += "No SNES header was found after it, though, so check before removing it."
        return a
    return Advice()
