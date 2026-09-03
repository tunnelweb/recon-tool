#!/usr/bin/env bash
# builds recon tool into a single standalone binary (linux).
# run it from inside this folder:  ./build.sh
set -u

cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "Checking for tkinter..."
if ! "$PY" -c "import tkinter" 2>/dev/null; then
    cat <<'EOF'

FAILED: this Python has no tkinter, so the GUI cannot build or run.
Most distributions ship it as a separate package:

  Debian/Ubuntu   sudo apt install python3-tk
  Fedora          sudo dnf install python3-tkinter
  Arch            sudo pacman -S tk
  openSUSE        sudo zypper install python313-tk

Install it and run this script again.
EOF
    exit 1
fi

echo "Installing dependencies..."
"$PY" -m pip install -r requirements.txt || {
    echo
    echo "FAILED installing requirements.txt - see errors above."
    echo "If pip says the environment is externally managed, either make a venv:"
    echo "    $PY -m venv .venv && . .venv/bin/activate"
    echo "or re-run pip with --break-system-packages."
    exit 1
}

"$PY" -m pip install pyinstaller || {
    echo
    echo "FAILED installing pyinstaller - see errors above."
    exit 1
}

echo
echo "clearing out the last build, a stale cache is usually why the binary says module not found..."
rm -rf build dist

echo
echo "Building RSeconTool ..."
# --add-data uses ":" here, windows uses ";" - thats the only real difference
# from build.bat, plus no --icon since pyinstaller only embeds one on windows
"$PY" -m PyInstaller --onefile --windowed --name RSeconTool \
    --add-data "assets:assets" \
    --hidden-import=dns.resolver \
    --hidden-import=dns.rdatatype \
    --hidden-import=PIL._tkinter_finder \
    --collect-submodules=modules \
    gui.py || {
    echo
    echo "BUILD FAILED - see the errors above for what went wrong."
    exit 1
}

if [ ! -f dist/RSeconTool ]; then
    echo
    echo "Build reported success but dist/RSeconTool is missing - something's wrong."
    exit 1
fi

chmod +x dist/RSeconTool

# png for the desktop entry, .ico is a windows format and freedesktop wont read it
"$PY" - <<'PYICON' 2>/dev/null || echo "(couldn't make the png icon, no big deal)"
from PIL import Image
Image.open("assets/icon.ico").convert("RGBA").save("packaging/recon-tool.png")
PYICON

echo
echo "Portable binary done: dist/RSeconTool"
echo "(move that one file anywhere and run it - no install needed)"
echo
echo "If you want it in your applications menu, there's a .desktop template"
echo "in packaging/recon-tool.desktop - edit the Exec path and drop it in"
echo "~/.local/share/applications/"
