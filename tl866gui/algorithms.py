"""minipro's algorithm file (algorithm.xml) for the T56 and T76.

Those two programmers load their FPGA bitstreams from the computer for every chip. The bitstreams
can't be shipped with this app (or with minipro), so the user makes the file with minipro's own
build step and this app passes it to minipro with --algorithms. Nothing is downloaded here.
"""
from __future__ import annotations

import os

from .db import DATA_DIR

# minipro's README section that explains how to make the file
MINIPRO_HOWTO_URL = "https://gitlab.com/DavidGriffith/minipro#download-and-install-bitstream-algorithms-for-the-t56"
TAGS = {"t56": b"<algorithms_T56", "t76": b"<algorithms_T76"}   # sections minipro reads, per model
FILE_NAME = "algorithm.xml"

_checked: dict[tuple, bool] = {}


def has_section(path: str, model: str) -> bool:
    """Is path an algorithm file with a section for this model? (Cached by file size and time.)"""
    tag = TAGS.get(model)
    if not tag or not path:
        return False
    try:
        st = os.stat(path)
    except OSError:
        return False
    key = (path, st.st_mtime_ns, st.st_size, model)
    if key not in _checked:
        found = False
        try:
            with open(path, "rb") as f:
                tail = b""
                while chunk := f.read(1 << 20):
                    if tag in tail + chunk:
                        found = True
                        break
                    tail = chunk[-len(tag):]
        except OSError:
            pass
        _checked[key] = found
    return _checked[key]


def candidates(share_dir: str | None) -> list[str]:
    """Where to look when the user hasn't chosen a file: where minipro itself looks (its share
    folder, which `make install-algorithm` fills when minipro is installed on the system), and
    this app's own data folder."""
    dirs = [DATA_DIR, share_dir, "/usr/local/share/minipro", "/usr/share/minipro"]
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(os.path.join(d, FILE_NAME))
    return out


def find(model: str, chosen: str, share_dir: str | None) -> str:
    """The algorithm file to use for this model, or "" if there's none with its section."""
    if chosen and has_section(chosen, model):
        return chosen
    for p in candidates(share_dir):
        if has_section(p, model):
            return p
    return ""
