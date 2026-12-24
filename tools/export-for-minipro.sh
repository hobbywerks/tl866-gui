#!/bin/bash
# Print the extra logic tests that have passed on a real chip, ready to paste into
# minipro's logicic.xml (inside <manufacturer name="Logic Ic">). The DRAM quick checks
# (built in tl866gui/dramtest.py, not in logic_extra.xml) that have passed are added at the end.
#   bash tools/export-for-minipro.sh > tests-for-minipro.xml
# Give names to export only those:  bash tools/export-for-minipro.sh 74169 4094 4164
d="$(dirname "$0")/../tl866gui"
python3 - "$d" "$@" <<'PY'
import re, sys
d, want = sys.argv[1], set(sys.argv[2:])
untested = {l.strip() for l in open(f"{d}/logic_extra_untested.txt") if l.strip() and not l.startswith("#")}
src = open(f"{d}/logic_extra.xml").read()
n = 0
for block, name in re.findall(r'(      <ic name="([^"]+)".*?</ic>)', src, re.S):
    if name in untested or (want and name not in want):
        continue
    print(block); n += 1
# DRAM quick checks: a name may be the test's (DRAM4164-TEST) or a part it covers (4164)
sys.path.insert(0, f"{d}/..")
from tl866gui import dramtest, ramtest
for name, c in dramtest.CHIPS.items():
    if name in dramtest.UNTESTED or (want and name not in want and not want & set(c["parts"])):
        continue
    print("\n".join("      " + l for l in dramtest.ic_xml(name).splitlines())); n += 1
# 1-bit and 4-bit static RAMs (built in tl866gui/ramtest.py) that have passed
for name, c in ramtest.NARROW.items():
    if name in ramtest.UNTESTED or (want and name not in want and not want & set(c["parts"])):
        continue
    print("\n".join("      " + l for l in ramtest.ic_xml(name).splitlines())); n += 1
print(f"{n} test(s) exported", file=sys.stderr)
PY
