# rt4k component tests

Two layers, both runnable without hardware:

- `test_protocol.cpp` builds the component's parsers (`rt4k_protocol.cpp`) with g++
  and checks them against the cases in `tests/test_control.py`: key names and
  aliases, `prof get`, `input`, `output` and `ver` replies, line cleanup and paths.
- `rt4k-host.yaml` is an ESPHome host build: the firmware runs as a Linux program
  with its UART on a pseudo-terminal, where `tests/fake_rt4k_pty.py` plays the RT4K.
  `test_host.py` then talks to it the way Home Assistant does, through aioesphomeapi:
  entities and their sub-device, the four actions, power and standby, the YAML
  actions and triggers, and two serial proxy sessions that change the line speed
  while a press waits (one returns to 9600, one leaves the RT4K at 500000).

## Running

    python3.13 -m venv /tmp/espenv
    /tmp/espenv/bin/pip install esphome==2026.11.3
    sh tests/esphome/run_host_tests.sh          # from the repository root

The script builds into `/tmp/rt4k-host-build`, starts the simulated RT4K on
`/tmp/rt4k-esp-tty` and the firmware on port 6053, and runs both test layers.
Logs go to `/tmp/rt4k-host-*.log`. To keep the firmware running for Home
Assistant or another client, start the two programs by hand:

    python3 tests/fake_rt4k_pty.py --link /tmp/rt4k-esp-tty
    /tmp/rt4k-host-build/.pioenvs/rt4k-host/program

## Notes

- The host UART does not apply speed changes, so on host builds the component
  sets the pseudo-terminal's speed itself whenever the UART's speed changes,
  including changes Home Assistant makes through the serial proxy.
- `rt4k-host.yaml` pulls ArduinoJson (needed for action responses) from GitHub
  through `esphome: libraries:`, for machines that cannot reach the PlatformIO
  registry. Normal builds do not need that line.
- Real ESP32 builds are not covered here. `hardware-checklist.md` lists what to
  check on a device.
