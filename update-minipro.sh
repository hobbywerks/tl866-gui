#!/usr/bin/env bash
# Move the Flatpak to a newer minipro, in one go:
#   bash ~/tl866-gui/update-minipro.sh            # newest minipro release
#   bash ~/tl866-gui/update-minipro.sh 0.7.5      # a specific minipro tag
# It updates the pin in the Flatpak manifest, raises the app's version, builds the
# Flatpak, checks the new chip lists automatically, and then lists the hardware checks
# and the commands to publish the release.
set -eu
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
MANIFEST="$DIR/flatpak/io.github.hobbywerks.tl866-gui.yml"
INIT="$DIR/tl866gui/__init__.py"
APP=io.github.hobbywerks.tl866-gui
REPO=https://gitlab.com/DavidGriffith/minipro.git

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

# minipro is pinned either to a release tag or to a commit (with a "master after X.Y.Z" comment)
CUR_TAG=$(sed -n 's/^ *tag: *//p' "$MANIFEST" | head -1)
CUR_COMMIT=$(sed -n 's/^ *commit: *//p' "$MANIFEST" | head -1)
BASE=$(sed -n 's/.*master after \([0-9][0-9.]*\).*/\1/p' "$MANIFEST" | head -1)
if [ -n "$CUR_TAG" ]; then
  CUR="$CUR_TAG"
elif [ -n "$CUR_COMMIT" ]; then
  CUR="commit ${CUR_COMMIT:0:7} (after $BASE)"
else
  die "couldn't find the minipro tag or commit in $MANIFEST"
fi

if [ $# -ge 1 ]; then
  NEW="$1"
else
  say "Looking up minipro's releases"
  NEW=$(git ls-remote --tags --refs "$REPO" | sed 's#.*refs/tags/##' | grep -E '^v?[0-9]+(\.[0-9]+)*$' \
        | sort -V | tail -1) || true
  [ -n "$NEW" ] || die "couldn't read minipro's release list (no internet?)"
fi
git ls-remote --exit-code --tags "$REPO" "refs/tags/$NEW" >/dev/null || die "minipro has no release called $NEW"

echo "Flatpak uses minipro $CUR; newest is $NEW."
if [ "$NEW" = "$CUR" ]; then
  echo "Nothing to do."
  exit 0
fi
if [ -z "$CUR_TAG" ] && [ -n "$BASE" ] && \
   [ "$(printf '%s\n%s\n' "${NEW#v}" "$BASE" | sort -V | tail -1)" = "$BASE" ]; then
  echo "The pinned commit is newer than release $NEW, so nothing to do."
  exit 0
fi

OLDVER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$INIT")
NEWVER=$(echo "$OLDVER" | awk -F. -v OFS=. '{ $NF = $NF + 1; print }')
read -r -p "Update to minipro $NEW and make app version $NEWVER? [Y/n] " a
case "${a:-y}" in [Yy]*) ;; *) echo "Nothing changed."; exit 0 ;; esac

say "Updating the pin and the version"
if [ -n "$CUR_TAG" ]; then
  sed -i "s/^\( *tag: *\)$CUR_TAG\$/\1$NEW/" "$MANIFEST"
else    # replace the commit pin and its comment with the release tag
  sed -i -e "/^ *# master after /d" -e "/^ *# per-chip voltage lists in -d/d" \
         -e "s/^\( *\)commit: *$CUR_COMMIT\$/\1tag: $NEW/" "$MANIFEST"
fi
sed -i "s/^__version__ = \".*\"/__version__ = \"$NEWVER\"/" "$INIT"
grep -n "tag:" "$MANIFEST" | head -1
cat "$INIT"

say "Building the Flatpak (several minutes)"
bash "$DIR/flatpak/build-flatpak.sh"

say "Automatic checks"
SHARE="$DIR/flatpak/build-dir/files/share/minipro"
fail=0
ver=$(flatpak run --command=minipro "$APP" --version 2>&1 | head -3 || true)
echo "$ver"
echo "$ver" | grep -q "$NEW" || { echo "!! minipro inside the Flatpak doesn't report $NEW"; fail=1; }

PY="$DIR/.venv/bin/python"; [ -x "$PY" ] || PY=python3
CHECKDIR=$(mktemp -d)   # a scratch home, so these checks don't touch your own cache or files
HOME="$CHECKDIR" "$PY" - "$DIR" "$SHARE" <<'EOF' || fail=1
import os, sys
sys.path.insert(0, sys.argv[1])
from tl866gui.db import Database
db = Database(sys.argv[2])
chips = [d for d in db.devices if not d.is_logic]
logic = [d for d in db.devices if d.is_logic]
print(f"Chip list: {len(chips):,} chips, {len(logic):,} logic ICs")
bad = 0
for name in ("AM27C256@DIP28", "ATMEGA328P", "PIC12F675", "AM27C4096@DIP40"):
    ok = any(d.name == name for d in db.devices)
    print(f"  {name:20s} {'found' if ok else 'MISSING'}")
    bad += not ok
if not any(d.base == "74151" for d in logic) or not all(d.vectors for d in logic[:20]):
    print("  logic IC test vectors: NOT READABLE"); bad += 1
else:
    print("  logic IC test vectors: readable")
try:
    from tl866gui.runner import osccal_infoic
    import re
    cfgs = {c.name for c in db.configs.values() if c.osccal_save}
    out = osccal_infoic(db.infoic, cfgs)
    n = len(re.findall(r'_OSC[",]', open(out).read())) if out else 0
    print(f"  PIC OSCCAL read entries: {n}" if n else "  PIC OSCCAL read entries: NONE MADE"); bad += not n
except ImportError:
    print("  PIC OSCCAL check skipped (needs the run.sh Python)")
if len(chips) < 10000:
    print("  far fewer chips than expected"); bad += 1
sys.exit(1 if bad else 0)
EOF
rm -rf "$CHECKDIR"

if [ "$fail" != 0 ]; then
  say "Something looks wrong"
  echo "Don't publish this build. The previous release is unaffected. Ask for help with the output above."
  echo "To undo the version change:  cd $DIR && git checkout -- flatpak/ tl866gui/__init__.py"
  exit 1
fi

say "Automatic checks passed. Now check with the programmer (Flatpak version, from the menu):"
cat <<EOF
  1. Tools > Hardware self-test        (empty socket)
  2. An EPROM: Read ID, Read, Verify
  3. A PIC12F629/675: Read             (the OSCCAL value shows, marked orange)
  4. A logic IC: Test
EOF

say "Then publish:"
cat <<EOF
  cd $DIR
  git add -A
  git commit -m "$NEWVER: minipro $NEW"
  git push
Then on GitHub: Releases > Draft a new release, tag v$NEWVER, and attach the two files from
dist/ (tl866-gui-$NEWVER-$(flatpak --default-arch).flatpak and its .sha256).
Then build the same version on the other processor (x86_64 PC or Raspberry Pi 5):
git pull, run flatpak/build-flatpak.sh, choose 2 (same code), and attach its two files too.
EOF
