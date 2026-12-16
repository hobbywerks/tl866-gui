"""Image file formats: raw binary, Intel HEX and Motorola S-record.

Record files are decoded to a sparse {byte_address: value} map.  For 16-bit
(word-wide) EPROMs some tools write *word* addresses in the records: record
address N then means word N, i.e. bytes 2N and 2N+1.  ``word_addr=True``
converts those to byte addresses on reading and back on writing.
"""
from __future__ import annotations

import os

HEX_EXT = (".hex", ".ihex", ".ihx")
SREC_EXT = (".s19", ".s28", ".s37", ".srec", ".srecord", ".mot", ".mhx", ".s", ".sx", ".s1", ".s2", ".s3", ".exo")


def detect(path: str) -> str:
    """'ihex', 'srec' or 'bin'."""
    low = path.lower()
    if low.endswith(HEX_EXT):
        return "ihex"
    if low.endswith(SREC_EXT):
        return "srec"
    try:
        with open(path, "rb") as f:
            head = f.read(64).lstrip()
    except OSError:
        return "bin"
    if head[:1] == b":" and _looks_text(head):
        return "ihex"
    if len(head) > 1 and head[:1] in b"Ss" and head[1:2].isdigit() and _looks_text(head):
        return "srec"
    return "bin"


def _looks_text(b: bytes) -> bool:
    return all(c in b"\r\n\t " or 0x20 <= c < 0x7F for c in b)


# ---- reading ---------------------------------------------------------------
def parse_ihex(text: str) -> list[tuple[int, bytes]]:
    """Data records as (address as written, data)."""
    recs = []
    upper = 0
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise ValueError(f"Line {n} isn't an Intel HEX record.")
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError:
            raise ValueError(f"Line {n} has bad hex digits.")
        if len(rec) < 5 or len(rec) != rec[0] + 5 or sum(rec) & 0xFF:
            raise ValueError(f"Line {n} is damaged (wrong length or checksum).")
        addr, typ, data = rec[1] << 8 | rec[2], rec[3], rec[4:4 + rec[0]]
        if typ == 0:
            recs.append((upper + addr, data))
        elif typ == 1:
            break
        elif typ == 2:
            upper = (data[0] << 8 | data[1]) << 4
        elif typ == 4:
            upper = (data[0] << 8 | data[1]) << 16
    return recs


_SREC_ALEN = {"0": 2, "1": 2, "2": 3, "3": 4, "5": 2, "6": 3, "7": 4, "8": 3, "9": 2}


def parse_srec(text: str) -> list[tuple[int, bytes]]:
    recs = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if len(line) < 4 or line[0] not in "Ss" or line[1] not in "0123456789":
            raise ValueError(f"Line {n} isn't an S-record.")
        t = line[1]
        if t == "4":
            continue  # reserved type
        try:
            rec = bytes.fromhex(line[2:])
        except ValueError:
            raise ValueError(f"Line {n} has bad hex digits.")
        if len(rec) < 1 or rec[0] != len(rec) - 1 or (sum(rec) & 0xFF) != 0xFF:
            raise ValueError(f"Line {n} is damaged (wrong length or checksum).")
        al = _SREC_ALEN[t]
        if t in "123":
            recs.append((int.from_bytes(rec[1:1 + al], "big"), rec[1 + al:-1]))
        elif t in "789":
            break
    return recs


def read_records(path: str, word_addr: bool = False, kind: str | None = None) -> dict[int, int]:
    """Sparse {byte_address: value} map from an Intel HEX or S-record file.
    With word_addr, each record's address is a word address (byte address = 2x);
    the bytes of a record follow on consecutively from there. kind: 'ihex' or 'srec' to
    override what detect() finds."""
    text = open(path, encoding="ascii", errors="replace").read()
    recs = parse_srec(text) if (kind or detect(path)) == "srec" else parse_ihex(text)
    k = 2 if word_addr else 1
    mem: dict[int, int] = {}
    for a, data in recs:
        a *= k
        for i, b in enumerate(data):
            mem[a + i] = b
    return mem


def to_image(mem: dict[int, int]) -> bytes:
    if not mem:
        return b""
    img = bytearray(b"\xff" * (max(mem) + 1))
    for a, b in mem.items():
        img[a] = b
    return bytes(img)


def read_image(path: str, word_addr: bool = False, kind: str | None = None) -> bytes:
    """Flat image of any supported file (gaps in record files are 0xFF). kind overrides detect()."""
    kind = kind or detect(path)
    if kind == "bin":
        return open(path, "rb").read()
    return to_image(read_records(path, word_addr, kind))


def record_span(path: str) -> tuple[int, int] | None:
    """Last byte address the data reaches if read as (byte addresses, word addresses)."""
    if detect(path) == "bin":
        return None
    text = open(path, encoding="ascii", errors="replace").read()
    recs = parse_srec(text) if detect(path) == "srec" else parse_ihex(text)
    recs = [(a, d) for a, d in recs if d]
    if not recs:
        return None
    return max(a + len(d) for a, d in recs) - 1, max(2 * a + len(d) for a, d in recs) - 1


def image_size(path: str) -> int:
    return len(read_image(path)) if detect(path) != "bin" else os.path.getsize(path)


# ---- writing ---------------------------------------------------------------
def srec_records(segments: list[tuple[int, bytes]], word_addr: bool = False, header: str = "tl866-gui",
                 skip_blank: bytes | None = None) -> list[str]:
    """S-records for (byte_address, data) segments; S1/S2/S3 picked by the top address."""
    div = 2 if word_addr else 1
    top = max((g[0] + len(g[1])) // div for g in segments) if segments else 0
    t, al = ("1", 2) if top <= 0x10000 else ("2", 3) if top <= 0x1000000 else ("3", 4)
    end = {"1": "9", "2": "8", "3": "7"}[t]
    out = [_srec("0", 0, 2, header.encode()[:32])]
    count = 0
    for g in segments:
        base, blob = g[0], g[1]
        skip = g[2] if len(g) > 2 else skip_blank
        for off in range(0, len(blob), 16):
            chunk = blob[off:off + 16]
            if skip and chunk == skip * (len(chunk) // len(skip)):
                continue
            out.append(_srec(t, (base + off) // div, al, chunk))
            count += 1
    if count < 0x10000:
        out.append(_srec("5", count, 2, b""))
    else:
        out.append(_srec("6", count, 3, b""))
    out.append(_srec(end, 0, al, b""))
    return out


def _srec(t: str, addr: int, al: int, data: bytes) -> str:
    body = bytes([al + len(data) + 1]) + addr.to_bytes(al, "big") + data
    return "S" + t + (body + bytes([0xFF - (sum(body) & 0xFF)])).hex().upper()


def ihex_records(segments: list[tuple[int, bytes]], word_addr: bool = False,
                 skip_blank: bytes | None = None) -> list[str]:
    div = 2 if word_addr else 1
    recs, upper = [], -1
    for g in segments:
        base, blob = g[0], g[1]
        skip = g[2] if len(g) > 2 else skip_blank
        for off in range(0, len(blob), 16):
            chunk = blob[off:off + 16]
            if skip and chunk == skip * (len(chunk) // len(skip)):
                continue
            addr = (base + off) // div
            if (addr >> 16) != upper:
                upper = addr >> 16
                recs.append(_ihex(0, 4, bytes([upper >> 8, upper & 0xFF])))
            recs.append(_ihex(addr & 0xFFFF, 0, chunk))
    recs.append(":00000001FF")
    return recs


def _ihex(addr: int, rtype: int, data: bytes) -> str:
    b = bytes([len(data), addr >> 8, addr & 0xFF, rtype]) + data
    return ":" + (b + bytes([(-sum(b)) & 0xFF])).hex().upper()


def swap16(b: bytes) -> bytes:
    out = bytearray(b)
    out[0::2], out[1::2] = b[1::2], b[0::2]
    return bytes(out)
