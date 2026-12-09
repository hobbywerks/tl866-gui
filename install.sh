#!/usr/bin/env bash
# tl866-gui setup: build and install minipro from source, set up a Python venv
# with PySide6, then rerun probe.sh. Does not touch any chip or the
# programmer's firmware (minipro's -F firmware update is never used).
# Run:  bash ~/tl866-gui/install.sh
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR/probe"
LOG="$DIR/probe/install-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee "$LOG") 2>&1
sec() { printf '\n===== %s =====\n' "$*"; }

sec "Any old minipro builds lying around?"
find "$HOME" -maxdepth 4 -type f -name minipro -perm -u+x 2>/dev/null || true
ls -l /usr/local/share/minipro 2>/dev/null || echo "(no /usr/local/share/minipro)"

sec "Build dependencies (sudo)"
sudo apt-get update
sudo apt-get install -y build-essential pkg-config git libusb-1.0-0-dev zlib1g-dev python3-venv

sec "Get minipro source"
SRC="$HOME/src/minipro"
mkdir -p "$HOME/src"
if [ -d "$SRC/.git" ]; then
  git -C "$SRC" fetch --tags --prune
else
  git clone https://gitlab.com/DavidGriffith/minipro.git "$SRC"
fi
cd "$SRC"
TAG=$(git tag --sort=-creatordate | head -1)
echo "Latest release tag: $TAG"
git checkout -q "$TAG"
git log -1 --format='%h %cd %s' --date=short

sec "Build and install"
make clean >/dev/null 2>&1 || true
make -j"$(nproc)"
sudo make install
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=04d8 || true
hash -r

sec "minipro check"
command -v minipro
minipro --version
echo
echo "Close MiniPro under Wine if it's open: only one program can use the TL866 at a time."
minipro -k || echo "(presence check failed; unplug and replug the TL866, then rerun probe.sh)"

sec "Python venv with PySide6 (about 200 MB download)"
read -r -p "Create $DIR/.venv and install PySide6 now? [Y/n] " a
if [[ ! "$a" =~ ^[Nn] ]]; then
  python3 -m venv "$DIR/.venv"
  "$DIR/.venv/bin/pip" install --upgrade pip
  "$DIR/.venv/bin/pip" install PySide6
  "$DIR/.venv/bin/python" -c 'import PySide6; print("PySide6", PySide6.__version__)'
else
  echo "Skipped venv."
fi

sec "Rerunning probe.sh"
bash "$DIR/probe.sh"
