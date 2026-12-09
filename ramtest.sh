#!/usr/bin/env bash
# SRAM test through minipro's logic tester: 5 V logic levels only, never VPP.
# Writes a pattern to each address line and to each data line, reads it back,
# and says which line is bad. A self-test runs before and after (empty socket).
# Run:  bash ~/tl866-gui/ramtest.sh
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
RUN="$DIR/probe/ramtest-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN"; exec > >(tee "$RUN/ramtest.log") 2>&1; cd "$RUN"
XML="$RUN/sram_tests.xml"
python3 -c "import sys; sys.path.insert(0, '$DIR'); from tl866gui import ramtest; open('$XML','w').write(ramtest.logicic_xml())"

selftest() {
  echo; echo "== Self-test ($1). The socket must be EMPTY, lever up."
  read -r -p "Socket empty? Press Enter... " _
  out=$(minipro -t 2>&1); echo "$out" | tail -4
  if ! echo "$out" | grep -q "completed successfully"; then
    echo "Self-test did NOT pass. Stopping here. Clean the socket and run minipro -t again."; exit 1
  fi
}

selftest "before"
TESTS=("SRAM6116-TEST:6116 / 2016 (2K x 8, 24-pin)"
       "SRAM6264-TEST:6264 / 5564 (8K x 8, 28-pin)"
       "SRAM62128-TEST:62128 (16K x 8, 28-pin)"
       "SRAM62256-TEST:62256 / 61256 / 43256 (32K x 8, 28-pin)"
       "SRAM628128-TEST:628128 (128K x 8, 32-pin)"
       "SRAM628512-TEST:628512 / AS6C4008 (512K x 8, 32-pin)")
while true; do
  echo; echo "Which RAM? (battery-backed NVRAMs like DS1225 aren't listed: this test overwrites them)"
  for i in "${!TESTS[@]}"; do echo "  $((i+1))) ${TESTS[$i]#*:}"; done
  read -r -p "Number, or Enter when finished: " n
  [[ -z "$n" ]] && break
  [[ "$n" =~ ^[0-9]+$ ]] && (( n >= 1 && n <= ${#TESTS[@]} )) || { echo "Not in the list."; continue; }
  chip=${TESTS[$((n-1))]}; name=${chip%%:*}; label=${chip#*:}
  echo "Selected $label. Insert it at the lever end, pin 1 toward the lever, close the lever."
  read -r -p "Press Enter when it's in... " _
  minipro --logicic "$XML" -p "$name" -T > "$name.out" 2>&1
  python3 - "$DIR" "$name" "$name.out" <<'PY'
import sys; sys.path.insert(0, sys.argv[1])
from tl866gui import ramtest
name, out = sys.argv[2], open(sys.argv[3]).read()
ok, rows = ramtest.parse_logic_text(out)
if "Overcurrent" in out:
    print("OVERCURRENT: the programmer cut the power. Stop and run the self-test.")
elif not rows:
    print("The test didn't run; see", sys.argv[3])
elif ok:
    print(f"RESULT: PASS. All {len(rows)} steps read back correctly: address and data lines OK.")
else:
    print("RESULT: FAIL")
    for f in ramtest.explain(name, [], rows) or ["(errors found; see the table in " + sys.argv[3] + ")"]:
        print("  -", f)
PY
  read -r -p "Lift the lever, remove the chip, press Enter... " _
done
selftest "after"
echo; echo "Results: $RUN"
