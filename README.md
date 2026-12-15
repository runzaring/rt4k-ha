# RetroTINK for Home Assistant

<img src="custom_components/rt4k/brand/icon.png" alt="" width="96" align="right">

Control a RetroTINK 4K from Home Assistant. Turn it on, switch inputs and
profiles, work its on-screen menu from your phone, keep your favorite profiles
a tap away, manage its SD card, edit profile settings and install new
firmware, all over the RT4K's serial port.

It comes in two parts. An ESP32 running ESPHome sits next to the RT4K, wired
to the serial pins on its HD-15 port, and runs the rt4k component from this
repository. That alone puts the RT4K's power, input, output resolution,
loaded profile and remote buttons in Home Assistant, through the ESPHome
integration. The RetroTINK integration, installed from HACS, adds the rest:
the SD card, favorites, the profile editor, screenshots, firmware updates and
a panel of its own. A Home Assistant Connect AUX-2 can take the ESP32's place
and reach the RT4K through its USB port instead.

![The Remote tab of the RetroTINK panel, shown with a simulated RT4K](docs/remote.png)

This is an independent community project. It is not made or supported by
RetroTINK.

## What it does

RetroTINK in the sidebar opens a panel with five tabs: Files, Favorites,
Remote, Diagnostics and Console. It is built from Home Assistant's own
components, so it follows your theme and works on a phone.

The Remote tab shows the RT4K's on-screen menu as a Home Assistant settings
page, next to a remote pad. Tap a row to go there, flip a switch or step a
value, and the integration presses the buttons. Profiles you star collect in
the Favorites tab, one tap from loading, and in a Favorite profile picker for
dashboards and automations. Any `.rt4` profile opens as a page of settings,
grouped the way the RT4K's own menus group them. The Files tab browses,
uploads, downloads, renames and deletes on the SD card, and the Diagnostics
tab turns the RT4K's STAT and DIAG screens into cards you can read and copy.

The RT4K is also a media player, with its input as the source, the loaded
profile as the title and the last screenshot as the picture, and the media
browser lists your favorites. New experimental firmware builds show up in
Settings > Updates with their changelog, and install over the same wire.

## Installing

The RT4K needs firmware 1.75.0 or newer from the experimental channel, and a
few features need newer builds, which the
[setup guide](docs/setup.md#requirements) lists. Home Assistant needs to be
2026.12 or newer, and ESPHome 2026.11.3 or newer.

The ESP32 connects to the HD-15 port with three wires and two 2.2 kΩ pull-up
resistors, as the [wiring table](docs/setup.md#wiring) shows. It runs one of
the ready-made configurations in [`esphome/`](esphome/), which fetch the rt4k
component from this repository when ESPHome builds them. The AUX-2 takes a
configuration of its own and a USB-C power splitter, both covered in
[Connecting over USB with an AUX-2](docs/aux-2.md).

The integration installs through HACS: add
`https://github.com/runzaring/rt4k-ha` as a custom repository of the type
Integration, download RetroTINK and restart Home Assistant. Then add
RetroTINK under Settings > Devices & services > Add integration and pick the
serial port named RT4K HD-15, or RT4K USB on an AUX-2. The
[setup guide](docs/setup.md) goes through all of it, along with the options.

If you used this integration before version 0.8.0, when it was called
rt4k_hd15, [Upgrading from rt4k_hd15](docs/upgrading.md) covers the move.

## A quick look

**Favorites** keeps the profiles you star in one list. The loaded one is
marked, and each one's menu can move it, open its settings or show it in
Files. They are kept in Home Assistant, so they are the same on every screen.

![The Favorites tab, shown with a simulated RT4K](docs/favorites.png)

**Diagnostics** reads the RT4K's three status pages and its diagnostic console
off the screen. They sit side by side on a wide screen, two across on a
medium one, and one under the other on a phone.

![The Diagnostics tab, shown with a simulated RT4K](docs/diagnostics.png)

**Profile settings** opens a profile like a settings page. Changed settings
show what they were, and saving writes back only what you changed.

![The profile editor, shown with a simulated RT4K](docs/editor.png)

The [panel guide](docs/panel.md) covers every tab, including screenshots and
the serial console.

## In automations

The RT4K's entities and actions work in scripts and automations like any
others. Turn it on and load a favorite:

```yaml
- action: media_player.turn_on
  target:
    entity_id: media_player.retrotink_4k_pro
- action: select.select_option
  target:
    entity_id: select.retrotink_4k_pro_favorite_profile
  data:
    option: Consoles/SNES 240p
```

Switch to the SCART input, with the input picker from ESPHome:

```yaml
- action: select.select_option
  target:
    entity_id: select.retrotink_4k_input
  data:
    option: SCART RGBS
```

Back up every profile at 3 AM:

```yaml
automation:
  - alias: Back up RT4K profiles
    triggers:
      - trigger: time
        at: "03:00:00"
    actions:
      - action: rt4k.download
        data:
          path: /profile
          destination: /media/rt4k/backup
          overwrite: true
```

The [automation guide](docs/automations.md) lists every entity, remote button
and action, and [Firmware updates](docs/firmware-updates.md) explains what an
update does.

## How it works

The RT4K has a serial console, on the serial pins of its HD-15 port and behind
its USB port. The rt4k component on the ESP32 talks to that console: every 2
seconds it asks the RT4K which profile is loaded and which input and output
it is on, and it turns the RT4K on and off, presses its remote's buttons and
loads profiles when asked. The same serial line is also an ESPHome serial
proxy. When the integration needs the SD card, the menu mirror, a screenshot
or a firmware install, it opens that proxy and speaks the RT4K's protocol
itself: text commands for most things, and the RT4K's framed, checksummed
transfers for file contents. The component waits while the integration holds
the line, and picks it back up afterwards.

RetroTINK doesn't document most of this protocol. What the integration and
the component know comes from captures of real units and from the community
projects credited below. Firmware installs, which copy files the same way the
Files tab does, have run on a real RT4K Pro. The menu mirror, the Diagnostics
tab, the rt4k component and some of the controls have so far run only
against a simulated RT4K built from those captures.
[What has been checked](docs/accuracy.md) goes through it part by part.

## Help

[Troubleshooting](docs/troubleshooting.md) covers the usual problems. For a
bug report, the integration's **Download diagnostics** (in the three-dot menu
on its page under Settings > Devices & services) collects what is useful,
debug logging for the integration shows every line the RT4K sends while the
integration holds the line, and the ESP32's log in ESPHome shows the
component's side.

## Contributing

Bug reports and pull requests are welcome. The tests run against a simulated
RT4K, so most of the integration, and the component in an ESPHome host build,
can be worked on without one. The [development notes](docs/development.md)
explain how.

## License

Copyright (C) 2026 the rt4k-ha contributors.

The integration and the rt4k component are licensed under the GNU General
Public License, version 3 (GPL-3.0), see [LICENSE](LICENSE). They come with
no warranty.
