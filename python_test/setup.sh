#!/bin/sh
set -eu
test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python3 -m venv "$test_dir/.venv"
"$test_dir/.venv/bin/python" -m pip install -r "$test_dir/requirements.txt"
if ! command -v ghdl >/dev/null 2>&1; then
    "$test_dir/.venv/bin/python" "$test_dir/install_ghdl.py"
fi
