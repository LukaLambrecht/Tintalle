#!/usr/bin/bash


# Run Tintalle in a single command,
# including the activation of the virtual environment


# work from the directory of this script, wherever it is called from
cd "$(dirname "$(readlink -f "$0")")"

# start Tintalle with the python of the virtual environment
# (calling it directly, instead of sourcing venv-tintalle/bin/activate,
#  keeps working if the Tintalle directory is moved, since activate
#  contains the absolute path of the directory it was created in)
# (any arguments are passed on, e.g. ./tintalle.sh -m web --host all)
exec venv-tintalle/bin/python tintalle.py "$@"
