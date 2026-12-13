#!/bin/bash
# Mark extra logic tests as checked on a real chip:  bash tools/mark-tested.sh 4094 74169 ...
# Removes the names from tl866gui/logic_extra_untested.txt and rewrites docs/EXTRA-LOGIC-TESTS.md.
# Commit and rebuild afterwards.
# With no names, lists which tests are untested and which are tested.
d="$(dirname "$0")/../tl866gui"
u="$d/logic_extra_untested.txt"
all=$(grep -o '<ic name="[^"]*"' "$d/logic_extra.xml" | cut -d'"' -f2)
if [ $# -eq 0 ]; then
    echo "Untested:"; grep -v '^#' "$u" | grep . | tr '\n' ' '; echo
    echo -n "Tested:   "; for n in $all; do grep -qx "$n" "$u" || echo -n "$n "; done; echo
    exit 0
fi
for n in "$@"; do
    if ! echo "$all" | grep -qx "$n"; then echo "$n: not in logic_extra.xml"
    elif grep -qx "$n" "$u"; then sed -i "/^$n\$/d" "$u"; echo "$n: marked tested"
    else echo "$n: already tested"; fi
done
python3 "$(dirname "$0")/extra-tests-page.py"
