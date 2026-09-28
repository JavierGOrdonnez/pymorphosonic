#!/bin/sh
# set sh strict mode
set -o errexit
set -o nounset
IFS=$(printf '\n\t')

echo "starting service as"
echo   User    : "$(id "$(whoami)")"
echo   Workdir : "$(pwd)"
echo "..."
echo

# package pymorphosonic is installed into the locked /opt/venv (uv sync --frozen)

# ── oSPARC lifecycle; any phase failing => non-zero exit, no success zip ──
python3 -m pymorphosonic setup
python3 -m pymorphosonic run
python3 -m pymorphosonic teardown
