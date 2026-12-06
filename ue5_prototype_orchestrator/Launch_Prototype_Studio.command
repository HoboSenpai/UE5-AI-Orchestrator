#!/bin/bash
cd "$(dirname "$0")"

if ! command -v python3 &> /dev/null; then
    osascript -e 'display alert "Python 3.10+ Not Found" message "Please install Python 3.10+ from python.org, then double-click Launch_Prototype_Studio.command again."'
    exit 1
fi

if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"; then
    osascript -e 'display alert "Python 3.10+ Required" message "Your Python version is older than 3.10. Please upgrade Python and try again."'
    exit 1
fi

if [ ! -d ".venv" ]; then
    python3 -m venv .venv || exit 1
    .venv/bin/python -m pip install --upgrade pip || exit 1
    .venv/bin/python -m pip install -r requirements.txt || exit 1
fi

.venv/bin/python gui_app.py
