#!/bin/sh
# Build the rt4k component's parser tests and the host firmware, start the
# simulated RT4K and the firmware, and run the end-to-end checks.
#
#   python3.13 -m venv /tmp/espenv && /tmp/espenv/bin/pip install esphome==2026.11.3
#   tests/esphome/run_host_tests.sh            (from the repository root)
#
# ESPHOME_VENV picks another venv; logs go to /tmp/rt4k-host-*.log.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
VENV=${ESPHOME_VENV:-/tmp/espenv}
HERE="$ROOT/tests/esphome"
TTY=/tmp/rt4k-esp-tty

echo "== parser tests"
g++ -std=c++17 -Wall -I "$ROOT/esphome/components/rt4k" "$HERE/test_protocol.cpp" \
    "$ROOT/esphome/components/rt4k/rt4k_protocol.cpp" -o /tmp/rt4k-test-protocol
/tmp/rt4k-test-protocol

echo "== host build"
(cd "$HERE" && "$VENV/bin/esphome" compile rt4k-host.yaml > /tmp/rt4k-host-build.log 2>&1) || {
    tail -40 /tmp/rt4k-host-build.log; exit 1; }
PROGRAM=/tmp/rt4k-host-build/.pioenvs/rt4k-host/program

cleanup() {
    [ -n "${FW_PID:-}" ] && kill "$FW_PID" 2>/dev/null || true
    [ -n "${SIM_PID:-}" ] && kill "$SIM_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "== simulated RT4K and firmware"
python3 -I "$ROOT/tests/fake_rt4k_pty.py" --link "$TTY" > /tmp/rt4k-host-sim.log 2>&1 &
SIM_PID=$!
sleep 1.5
"$PROGRAM" > /tmp/rt4k-host-firmware.log 2>&1 &
FW_PID=$!
sleep 3

echo "== end-to-end checks"
"$VENV/bin/python" -I "$HERE/test_host.py"
