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

# package resolution (src layout): /home/scu/src/pymorphosonic
export PYTHONPATH="/home/scu/src${PYTHONPATH:+:$PYTHONPATH}"

# ── oSPARC lifecycle; any phase failing => non-zero exit, no success zip ──
python3 -m pymorphosonic setup
python3 -m pymorphosonic run
python3 -m pymorphosonic teardown
