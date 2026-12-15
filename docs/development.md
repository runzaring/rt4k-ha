# Development

The repository holds two things that are released together under one version
number: the Home Assistant integration in `custom_components/rt4k/`, which
HACS installs, and the ESPHome component in `esphome/components/rt4k/`, which
ESPHome fetches when it builds. The integration needs a component of the same
minor version, and raises a repair when the two don't match.

## The integration

- `client.py` is the RT4K protocol (no Home Assistant imports), `rtl1.py` the
  transfer framing, `link.py` the byte link over the serial proxy, and
  `manager.py` the session and jobs.
- `component.py` follows the rt4k component on the ESP that carries the serial
  proxy: it finds the component's entities by unique ID in the ESPHome config
  entry that the proxy's URL names, follows their states and calls the
  component's actions. While the integration holds the port, `manager.py`
  sends presses, profile loads and input changes through its own session
  instead, since the component waits then.
- `control.py` holds the remote buttons, inputs, output resolutions and the
  parsers for the RT4K's replies about them (no Home Assistant imports;
  `tests/test_control.py` covers it). `remote.py`, `media_player.py` and
  `select.py` are the controls, built on the component's state.
- `earlier.py` moves an entry over from the earlier name, rt4k_hd15, and
  `repairs.py` deletes the folder HACS leaves behind after the rename.
- `download.py` names downloads so that browsers and the Home Assistant
  Android app keep the file's name (`tests/test_download.py`).
- `screenshot.py` reads the RT4K's screenshot files (uncompressed PNGs with
  one stored block per row, so any row can be fetched on its own) and makes
  the small copy (no Home Assistant imports; `tests/test_screenshot.py`, which
  also covers the console's command checks). `button.py` and `image.py` are
  the screenshot button and picture, and the Console tab is
  `frontend/rt4k-console.js`.
- `brand/` holds the integration's icon, which Home Assistant 2026.3 and later
  show on the integration's page and on the firmware update.
- `osd.py` turns the RT4K's screen into the rows the Remote tab shows (no Home
  Assistant imports; `tests/test_osd.py`), and `mirror.py` reads the screen
  while a panel follows it (`tests/test_mirror.py`). The websocket commands
  are `rt4k/mirror` (a subscription: the font once, then the screen each
  time it changes, and once after each press, whose number it carries in
  `answers`) and `rt4k/press` (which replies with that number as `press`).
  The tab itself is `frontend/rt4k-remote.js`.
- `favorites.py` keeps the favorites in order and follows renames, moves and
  deletes (no Home Assistant imports; `tests/test_favorites.py`). `manager.py`
  saves them with Home Assistant's storage helper, in
  `.storage/rt4k.<entry id>`, together with the last status reading.
  `select.py` has the Favorite profile picker.
- `screens.py` reads the STAT and DIAG screens with the remote's buttons and
  turns them into pages (no Home Assistant imports; `tests/test_screens.py`).
  The websocket commands are `rt4k/read_status_screens` and, for favorites,
  `rt4k/favorite`. The tab is `frontend/rt4k-diagnostics.js`.
- `media_player.py` is the media player. Its media browser lists favorites
  and the Profile picker's list, and playing an item loads that profile.
- `profile.py` reads and writes `.rt4` files (no Home Assistant imports);
  `tests/test_profile.py` covers it.
- `firmware.py` reads RetroTINK's firmware page and plans an install (no Home
  Assistant imports); `update.py` is the update entity. `tests/test_firmware.py`
  covers both the page reader and the serial install against the simulated
  RT4K. Set `RT4K_FIRMWARE_PAGE_HTML` to a saved copy of the page to test
  against it as well.
- To try updates without RetroTINK's site, serve a copy of the page and its
  zips yourself and start Home Assistant with the environment variable
  `RT4K_FIRMWARE_PAGE` set to that page's URL (and `RT4K_RELEASE_PAGE` for
  the release page). `fake_rt4k_pty.py --firmware 1.99.26` plays an RT4K on
  an older build, and `--no-fwup` one without the serial installer.

## The ESPHome component

- `rt4k_protocol.cpp` holds the parsers, key names and path rules, with no
  ESPHome imports, so that `tests/esphome/test_protocol.cpp` can build it with
  g++ and check it against the same cases as `tests/test_control.py`.
- `rt4k.cpp` shares the line with the serial proxy, polls the RT4K, runs the
  queue of presses and loads, and publishes the entities and the four Home
  Assistant actions. `__init__.py` is the YAML schema, with the fixed entity
  names the integration relies on.
- `tests/esphome/rt4k-host.yaml` is an ESPHome host build: the firmware runs
  as a Linux program with its UART on a pseudo-terminal, where the simulated
  RT4K answers, and `tests/esphome/test_host.py` talks to it the way Home
  Assistant does, through aioesphomeapi. `sh tests/esphome/run_host_tests.sh`
  runs both, and [the tests' README](../tests/esphome/README.md) has the
  details. Real ESP32 builds aren't covered there;
  `tests/esphome/hardware-checklist.md` lists what to check on a device.

## The simulated RT4K

- `tests/` holds a simulated RT4K (`fake_rt4k.py`) built from captures of real
  units, and the client tests: `cd tests && python -m pytest`.
- `tests/fake_rt4k_pty.py` serves the simulated RT4K on a Linux pseudo-terminal,
  so the whole integration, or the component's host build, can be tried
  without the console. It paces replies at the simulated line speed and
  garbles bytes when the two ends disagree on speed, like the real wire.
  `--card <folder>` serves a folder (a copy of your SD card, say) instead of
  the built-in sample card. It keeps an input, an output resolution and a
  loaded profile that the remote's buttons change, and loads
  `--startup-profile` when woken; `--input`, `--output` and `--asleep` set how
  it starts, and `--no-status` plays firmware without `prof get`, `input` and
  `output`. `--snap-seconds`, `--snap-output`, `--snap-input` and
  `--snap-hdr` set how long its screenshots take to save, their sizes and
  whether they are HDR. Its remote buttons work a simulated on-screen menu
  (`tests/fake_menu.py`: the main menu, Scaling/Crop Setup, Advanced Settings
  and a Save dialog, plus messages, three made-up STAT pages and a DIAG
  console of its recent lines), drawn with GNU Unifont when Pillow and the
  font are installed. `--no-osd` plays firmware without the screen commands.

## Releases

A release sets the same version in `custom_components/rt4k/manifest.json` and
in the component's Component version, tags it, and moves the `release` branch
to the tag. The example configurations fetch the component from `release`
with `refresh: always`, so installing an ESP's configuration again picks up
the component that matches the newest integration.
