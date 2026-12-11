#!/bin/bash
# Mark extra logic tests as checked on a real chip:  tools/mark-tested.sh 4094 74169 ...
# Changes tested="no" to tested="yes" in tl866gui/logic_extra.xml. Commit and rebuild afterwards.
# With no names, lists the tests that are still untested.
f="$(dirname "$0")/../tl866gui/logic_extra.xml"
if [ $# -eq 0 ]; then
    echo "Untested:"; grep -o '<ic name="[^"]*" tested="no"' "$f" | cut -d'"' -f2 | tr '\n' ' '; echo
    echo "Tested:";   grep -o '<ic name="[^"]*" tested="yes"' "$f" | cut -d'"' -f2 | tr '\n' ' '; echo
    exit 0
fi
for n in "$@"; do
    if grep -q "<ic name=\"$n\" tested=\"no\"" "$f"; then
        sed -i "s/<ic name=\"$n\" tested=\"no\"/<ic name=\"$n\" tested=\"yes\"/" "$f"; echo "$n: marked tested"
    elif grep -q "<ic name=\"$n\" tested=\"yes\"" "$f"; then echo "$n: already tested"
    else echo "$n: not in $f"; fi
done
