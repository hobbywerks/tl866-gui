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
    """'bank 3 of 8 (the third 512 KB: words 080000–0BFFFF, file bytes 100000–17FFFF)'.
    Word addresses as in the hex view and the datasheets; byte offsets as in the file."""
    a, b = bank_range(n)
    where = f"words {a // 2:06X}–{b // 2:06X}, file bytes {a:06X}–{b:06X}"
    if total == 1:
        return f"bank 1 ({where})"
    return f"bank {n} of {total} (the {ORDINALS[n - 1]} 512 KB: {where})"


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
# The checks look for a few well-known header texts and first words of ROM images. What the user
# sees describes the finding in general terms (byte order, header, copier header, interleaving).
@dataclass
class Advice:
    """What a file check found. swap: suggest swapping bytes (True/False), or None (no opinion)."""
    swap: bool | None = None
    text: str = ""          # explanation for the dialog
    strip: int = 0          # bytes of copier header to remove first
    interleaved: bool = False   # stored in interleaved blocks: needs converting
    real_size: int = 0      # ROM size given by the file's own header, 0 if unknown


def _inner_header_ok(img: bytes) -> bool:
    """A little-endian ROM header (title, then checksum and complement) at 0x7FC0 or 0xFFC0."""
    for base in (0x7FC0, 0xFFC0):
        if len(img) >= base + 0x20:
            comp = img[base + 0x1C] | (img[base + 0x1D] << 8)
            chk = img[base + 0x1E] | (img[base + 0x1F] << 8)
            title = img[base:base + 21]
            if comp ^ chk == 0xFFFF and all(32 <= c < 127 for c in title):
                return True
    return False


def is_interleaved(raw: bytes) -> bool:
    """A 512-byte header (bytes 8, 9 = AA BB), then 16 KB blocks with odd and even bytes apart."""
    return len(raw) > 512 and (len(raw) - 512) % 0x4000 == 0 and raw[8] == 0xAA and raw[9] == 0xBB


def deinterleave(raw: bytes) -> bytes:
    """Undo the interleave: in each 16 KB block, the first 8 KB holds the odd bytes and the second
    8 KB the even bytes. The result is a plain image, high byte first."""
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


# The 4-character maker mark that game cartridge headers carry in their 16-byte system field
# at 0x100 (sometimes after a leading space), and version texts found in 256 KB ROM images whose
# first word reads the same in both byte orders. Kept as bytes: they're only patterns to match.
_HEADER_MARK = bytes.fromhex("53454741")
_TEXTS = (b"$VER:", bytes.fromhex("414d49474120524f4d"), bytes.fromhex("4b69636b7374617274"),
          bytes.fromhex("44696167524f4d"))
_CPU = ("so the file is stored high byte first, as the CPU sees it. It needs its bytes swapped "
        "for the EPROM.")
_AS_IS = "so the file is already in EPROM order. Use it as is."


def check_file(raw: bytes) -> Advice:
    """Looks for a known kind of image and says whether its bytes need swapping for the EPROM.
    minipro's 16-bit buffers are low byte first; many ROM images are stored high byte first."""
    if is_interleaved(raw):
        return Advice(interleaved=True, text=(
            "This file is stored interleaved in 16 KB blocks after a 512-byte header, so it isn't a "
            "plain image and can't be burned as it is. It can be converted to a plain image now."))
    a = Advice()
    if len(raw) % 1024 == 512 and len(raw) > 512:
        if _inner_header_ok(raw[512:]):
            return Advice(swap=False, strip=512, text=(
                "This file starts with a 512-byte copier header. It isn't part of the ROM and doesn't "
                "belong on the EPROM. The image after it needs no byte swap."))
        a.strip = 512
        a.text = ("This file is 512 bytes over a multiple of 1 KB, which usually means a 512-byte copier "
                  "header at the start. No ROM header was found after it, though, so check before "
                  "removing it.")
        return a
    field = raw[0x100:0x110]                    # the header's 16-byte system field
    if len(field) == 16 and _HEADER_MARK in field:
        size = 0
        if len(raw) >= 0x1A8:
            end = int.from_bytes(raw[0x1A4:0x1A8], "big")
            size = end + 1 if 0 < end < 0x1000000 else 0
        return Advice(swap=True, real_size=size, text="The header text at 0x100 reads normally, " + _CPU)
    if len(field) == 16 and _HEADER_MARK in swap16(field):
        return Advice(swap=False, text="The header text at 0x100 reads with each pair of bytes swapped, "
                                       + _AS_IS)
    w = raw[:2]
    if w == b"\x11\x14":
        return Advice(swap=True, text=("The file's first word (11 14) shows it's stored high byte first, as "
                                       "the CPU sees it. It needs its bytes swapped for the EPROM."))
    if w == b"\x14\x11":
        return Advice(swap=False, text="The file's first word (14 11) shows it's already in EPROM order. "
                                       "Use it as is.")
    if w == b"\x11\x11":
        sample = raw[:0x40000]
        if _readable(sample, _TEXTS):
            return Advice(swap=True, text="Text in the file reads normally, " + _CPU)
        if _readable(swap16(sample[: len(sample) // 2 * 2]), _TEXTS):
            return Advice(swap=False, text="Text in the file reads only with the bytes swapped, " + _AS_IS)
    return Advice()


# ---- why a bank didn't verify -----------------------------------------------------------------
def _ndiff(a: bytes, b: bytes) -> int:
    """Number of bytes that differ (a and b the same length)."""
    n = len(a)
    x = (int.from_bytes(a, "little") ^ int.from_bytes(b, "little")).to_bytes(n, "little")
    return n - x.count(0)


def _line_model(want: bytes, k: int, high: bool) -> bytes:
    """What the chip would give back if word address line A<k> were stuck at 0 (or 1)."""
    s = 2 << k                                   # bytes per half period of A<k>
    if high:
        return b"".join(want[o + s:o + 2 * s] * 2 for o in range(0, len(want), 2 * s))
    return b"".join(want[o:o + s] * 2 for o in range(0, len(want), 2 * s))


@dataclass
class Diagnosis:
    kind: str           # "match", "bank", "blank", "address", "data", "unstable", "differs"
    text: str           # for the dialog (HTML allowed)
    short: str          # for the status line and the log
    other_bank: int = 0


def diagnose(got: bytes, code: bytes | bytearray, n: int, banks: int,
             fail: tuple[int, int] | None = None) -> Diagnosis:
    """Compares a re-read of bank n (got) with the buffer (code, all banks) after a failed verify.
    fail: (byte offset, chip value) that the failed verify reported, if known."""
    a = (n - 1) * BANK
    want = bytes(code[a:a + BANK])
    got = bytes(got[:BANK])
    reseat = ("Press the chip fully into the adapter and the adapter into the socket, clean the pins, "
              "and try again.")
    if got == want:
        return Diagnosis("match", (
            "A second read of the bank matches the buffer, so the failed verify was a one-off. With the "
            "adapter's bank setting unchanged in between, that's almost always a moment of bad contact. "
            + reseat), "a second read matches the buffer: a one-off, most likely bad contact")
    nd = _ndiff(got, want)
    for m in range(1, banks + 1):                # the adapter is on another bank
        if m == n:
            continue
        other = bytes(code[(m - 1) * BANK:m * BANK])
        if other != want and (got == other or _ndiff(got, other) * 100 < nd):
            return Diagnosis("bank", (
                f"The chip's data matches <b>bank {m}</b> of the buffer, not bank {n}: the adapter is "
                f"probably set to bank {m}. Set it to bank {n} and try again."),
                f"the chip gives bank {m}'s data: the adapter is probably set to bank {m}", m)
    if is_blank(got):
        return Diagnosis("blank", (
            "The bank reads blank (all FF). Either it isn't programmed, or the chip isn't being read: "
            "check the adapter is set to the right bank, its mode switch is in the right position for "
            "this chip, and the chip and adapter are seated. " + reseat),
            "the bank reads blank (all FF)")
    if got.count(0) == len(got):
        return Diagnosis("blank", "The bank reads all 00: the chip isn't being read. " + reseat,
                         "the bank reads all 00")
    tol = max(0, nd // 100)                      # a line that's only nearly always wrong still counts
    for k in range(18):                          # word address lines A0–A17 inside the bank
        for high in (False, True):
            if _ndiff(got, _line_model(want, k, high)) <= tol:
                lvl = 1 if high else 0
                return Diagnosis("address", (
                    f"The data fits <b>address line A{k} reading as {lvl}</b> all the time: that pin "
                    "isn't making contact (or is shorted). " + reseat),
                    f"address line A{k} reads as {lvl}: a contact problem")
    x = (int.from_bytes(got, "little") ^ int.from_bytes(want, "little")).to_bytes(len(got), "little")
    lo = hi = 0
    for v in set(x[0::2]):
        lo |= v
    for v in set(x[1::2]):
        hi |= v
    mask = lo | (hi << 8)
    if mask and mask & (mask - 1) == 0 and nd >= 4:   # one bit, wrong in more than a stray byte or two
        b = mask.bit_length() - 1
        half = got[0::2] if b < 8 else got[1::2]
        bit = 1 << (b % 8)
        ones = sum(1 for v in set(half) if v & bit)
        how = ("stuck at 1" if ones and all(v & bit for v in set(half)) else
               "stuck at 0" if not ones else "wrong")
        return Diagnosis("data", (
            f"Only <b>data line D{b}</b> is wrong ({how}); every other bit matches. That pin isn't "
            "making contact (or is shorted). " + reseat),
            f"data line D{b} is {how}: a contact problem")
    if fail is not None:
        off, val = fail
        now = got[off] if off < len(got) else None
        if now is not None and now != val:
            return Diagnosis("unstable", (
                f"The chip gives different data each time it's read (byte 0x{off:X} read 0x{val:02X} "
                f"in the verify and 0x{now:02X} now). That's a bad contact. " + reseat),
                "the chip gives different data on each read: bad contact")
    first = next(i for i in range(len(got)) if got[i] != want[i])
    return Diagnosis("differs", (
        f"A second read gives the same kind of result: {nd:,} bytes of the bank differ from the buffer, "
        f"the first at word 0x{(a + first) // 2:06X} (byte 0x{a + first:06X}). It isn't another bank or "
        "a single address or data line, so the chip doesn't hold the buffer's data here: it may "
        "have been programmed with something else, or need erasing. A bad contact on several pins "
        "can also do this."),
        f"{nd:,} bytes differ; not a bank setting or a single line")
