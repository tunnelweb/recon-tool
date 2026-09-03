#!/usr/bin/env bash
# opens the recon tool gui on linux. just run:  ./run.sh
set -u
cd "$(dirname "$0")"

# use the venv if theres one, otherwise fall back to whatever python is around
if [ -x .venv/bin/python ]; then
    PY=.venv/bin/python
else
    PY="${PYTHON:-python3}"
fi

if ! "$PY" -c "import tkinter" 2>/dev/null; then
    cat <<'EOF'
This Python has no tkinter, so the window cannot open.
Install it, then run this again:

  Debian/Ubuntu   sudo apt install python3-tk
  Fedora          sudo dnf install python3-tkinter
  Arch            sudo pacman -S tk
  openSUSE        sudo zypper install python313-tk
EOF
    exit 1
fi

exec "$PY" gui.py
