# rt4k component: first build on real hardware

The host build covers the logic against a simulated RT4K. These checks cover
what it cannot: the ESP32 toolchain, real UART timing, the RT4K's own replies
and boot time, and Home Assistant's handling of the actions. Run them with
ESPHome 2026.11.3 or newer and Home Assistant 2026.12 or newer.

## Build and install

- [ ] `esphome/rt4k-hd15-esp32.yaml` (or the S3 one) compiles with no errors.
      Until the `release` branch exists, point `external_components` at the local
      folder: `source: {type: local, path: <repo>/esphome/components}`.
- [ ] The device's log shows `RetroTINK 4K:` in its config dump with
      `Component version: 0.8.0` and the line speed you configured.
- [ ] With the RT4K on, the log shows `RT4KPRO, firmware ...` and `RT4K on` within
      a few seconds of boot.

## Entities (Settings, Devices, the ESP, then RetroTINK 4K)

- [ ] A RetroTINK 4K device shows under the ESP, with Power, Input, Output
      resolution, Loaded profile, and the diagnostics Firmware, Model, File
      transfer in progress and Component version.
- [ ] Firmware matches the RT4K's menu, and Model is RT4KPRO (or your model).
- [ ] Loaded profile shows the profile path under /profile, for example
      `Consoles/SNES 240p.rt4`.
- [ ] Input and Output resolution match what the RT4K shows.
- [ ] 19 key buttons are enabled (menu, back, OK, the arrows, profiles 1 to 12);
      the other 33 are there but disabled.

## Control

- [ ] Power off puts the RT4K in standby, and the switch stays off.
- [ ] Power on wakes it. The switch turns on at once and stays on through the
      boot (up to 30 seconds of silence is allowed), then the entities refresh.
- [ ] Menu, the arrows, OK and Back drive the on-screen menu.
- [ ] A profile button loads that profile, and Loaded profile follows.
- [ ] Choosing an input switches the RT4K to it.
- [ ] Choosing an output resolution switches it (4K60 and 1080p60 at least).
- [ ] In Developer tools, Actions: `esphome.<device>_rt4k_press` with
      `key: menu` works, and `key: jump` returns an error.
- [ ] `esphome.<device>_rt4k_load_profile` with a profile path loads it; a path
      that does not exist returns an error naming `prof load fail`.
- [ ] `esphome.<device>_rt4k_command` with `text: ver`, `timeout: 2` and
      "return response" on answers with the version lines.

## Sharing the line with the integration

- [ ] The RetroTINK integration opens the serial proxy: the Files tab of the
      RetroTINK panel lists the SD card, and File transfer in progress turns on
      while it works.
- [ ] Copy a large file (a few MB) to and from the card at the integration's
      transfer speed. It completes, and the RT4K stays responsive afterwards.
- [ ] Press a key button during a transfer. It goes out when the transfer ends,
      or fails after 10 seconds with "A file transfer is running".
- [ ] After the transfer, the log shows `Home Assistant let go of the RT4K line`,
      then the RT4K answers at 9600 and the entities refresh.
- [ ] Turn the integration's "Return the RT4K to its resting speed afterward"
      option off, transfer a file, and check the log shows the RT4K found at the
      transfer speed (expected warning) and that control still works. Turn the
      option back on.
- [ ] A screenshot from the integration completes.

## SVS (only with SVS switches on the HD-15 line)

- [ ] Selecting a console sends `SVS NEW INPUT=n` and the RT4K loads that SVS
      profile.
- [ ] With `svs_keepalive` set, the log shows `SVS CURRENT INPUT=n` going out at
      that interval only while nothing holds the line.
- [ ] An SVS change during a file transfer is applied when the transfer ends.

## AUX-2 over USB (only if used)

- [ ] `esphome/rt4k-aux-2.yaml` compiles and the RT4K USB port shows as a serial
      proxy.
- [ ] Power, input, output and keys work over USB at 2,000,000 baud.
- [ ] Unplugging the RT4K's USB cable turns Power off, and plugging it back in
      brings it back on within a few polls.
