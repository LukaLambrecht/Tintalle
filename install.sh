#!/usr/bin/env bash

# Install script for Tintalle.
# Creates the virtual environment (if needed) and installs/updates all requirements.
# Safe to re-run, e.g. to update packages.
# Usage: ./install.sh [--recreate]
#   --recreate: delete the existing virtual environment and build it from scratch.

set -euo pipefail

# work from the directory of this script, wherever it is called from
cd "$(dirname "$(readlink -f "$0")")"
VENV=venv-tintalle

# optionally start from scratch
if [[ "${1:-}" == "--recreate" ]]; then
    echo "Removing existing virtual environment..."
    rm -rf "$VENV"
fi

# create virtual environment if needed
if [[ ! -d "$VENV" ]]; then
    echo "Creating virtual environment in $VENV..."
    python3 -m venv "$VENV"
fi

# install/update requirements
# (via "python -m pip" rather than bin/pip, which contains the absolute
#  path of the directory the venv was created in, so breaks if it is moved)
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install --upgrade -r requirements.txt

echo "Done. Run ./tintalle.sh to start Tintalle."
