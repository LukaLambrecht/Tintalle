#!/usr/bin/bash


# Run Tintalle in a single command,
# including the activation of the virtual environment


# work from the directory of this script, wherever it is called from
cd "$(dirname "$(readlink -f "$0")")"

# activate virtual environment
source venv-tintalle/bin/activate

# start Tintalle
# (any arguments are passed on, e.g. ./tintalle.sh -m web --host all)
python tintalle.py "$@"
