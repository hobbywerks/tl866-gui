#!/usr/bin/env bash
# Builds the tl866-gui Flatpak on this machine, installs it for this user,
# and writes tl866-gui-<version>-<arch>.flatpak, the single file to attach to a GitHub release.
# Run:  bash ~/tl866-gui/flatpak/build-flatpak.sh
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
APP=io.github.hobbywerks.tl866-gui
KDE=6.10
cd "$HERE"
LOG="$HERE/../probe/flatpak-build-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$HERE/../probe"
exec > >(tee "$LOG") 2>&1

# Don't build a version that's already released: offer to raise it first.
INIT="$HERE/../tl866gui/__init__.py"
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$INIT")
if git -C "$HERE/.." ls-remote --exit-code --tags origin "refs/tags/v$VER" >/dev/null 2>&1; then
  NEXT=$(echo "$VER" | awk -F. -v OFS=. '{ $NF = $NF + 1; print }')
  echo "Version $VER is already released on GitHub."
  read -r -p "Make this build version $NEXT? [Y/n] " a
  case "${a:-y}" in
    [Yy]*) sed -i "s/^__version__ = \".*\"/__version__ = \"$NEXT\"/" "$INIT"; echo "Now version $NEXT." ;;
    *) echo "Building $VER anyway (don't publish it as a new release)." ;;
  esac
fi

echo "== Tools"
if ! command -v flatpak-builder >/dev/null; then
  sudo apt-get install -y flatpak flatpak-builder
fi
flatpak --version; flatpak-builder --version
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

echo "== KDE $KDE runtime and SDK (one-time, about 1 GB)"
flatpak install --user -y --noninteractive flathub org.kde.Platform//$KDE org.kde.Sdk//$KDE

# the app's ID before 0.4.0; remove it so the menu doesn't show two copies
flatpak uninstall --user -y --noninteractive org.tl866gui.TL866GUI 2>/dev/null || true

echo "== Build"
flatpak-builder --user --install --force-clean --repo="$HERE/repo" \
  --state-dir="$HERE/.flatpak-builder" "$HERE/build-dir" "$HERE/$APP.yml"

echo "== Single-file bundle for other machines (attach this to a GitHub release)"
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$HERE/../tl866gui/__init__.py")
ARCH=$(flatpak --default-arch)
mkdir -p "$HERE/../dist"
BUNDLE="$(cd "$HERE/../dist" && pwd)/tl866-gui-$VER-$ARCH.flatpak"
flatpak build-bundle "$HERE/repo" "$BUNDLE" $APP \
  --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo
ls -lh "$BUNDLE"
(cd "$(dirname "$BUNDLE")" && sha256sum "$(basename "$BUNDLE")" | tee "$(basename "$BUNDLE").sha256")

echo "== Quick check inside the Flatpak"
flatpak run --command=minipro $APP --version 2>&1 | head -12 || true
echo
echo "Done. Start it from the menu (TL866 Programmer) or with:  flatpak run $APP"
echo "Log: $LOG"
