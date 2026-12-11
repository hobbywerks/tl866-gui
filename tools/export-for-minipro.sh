#!/bin/bash
# Print the extra logic tests that have passed on a real chip, ready to paste into
# minipro's logicic.xml (inside <manufacturer name="Logic Ic">).
#   bash tools/export-for-minipro.sh > tests-for-minipro.xml
# Give names to export only those:  bash tools/export-for-minipro.sh 74169 4094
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
print(f"{n} test(s) exported", file=sys.stderr)
PY
