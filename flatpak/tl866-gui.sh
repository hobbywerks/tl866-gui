#!/bin/sh
# Launcher inside the Flatpak: point Python at the bundled PySide6 and the app.
SITE=$(echo /app/lib/python3*/site-packages)
export PYTHONPATH="/app/lib/tl866gui:$SITE${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m tl866gui "$@"
