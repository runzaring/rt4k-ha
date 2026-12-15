# What has been checked

RetroTINK documents only a little of the RT4K's serial console. This page
goes through the integration part by part: where its knowledge comes from, and
what has run on a real RT4K.

In short: firmware installs, which copy files with the same transfers the
Files tab uses, have run on a real RT4K Pro. Most of the rest has run against
the simulated RT4K in `tests/`, which replays captures of real units.

## The rt4k component

The component's parsers, key names and path rules are a C++ copy of the
integration's, and `tests/esphome/test_protocol.cpp` checks them against the
same recorded replies and cases as `tests/test_control.py`. An ESPHome host
build of the component has run against the simulated RT4K, with a client that
talks to it the way Home Assistant does: its entities and sub-device, the four
actions, power and standby, the YAML actions and triggers, and serial proxy
sessions that change the line speed while a press waits. It has not yet run
on a real ESP32 or with a real RT4K; `tests/esphome/hardware-checklist.md`
lists what to check there. Neither has the AUX-2 over USB.

## Remote, profile, input and output

- **Recorded from a real RT4K Pro** (party-line's captures, firmware 1.99.21 and
  1.99.26): `remote <button>` is answered `Serial Remote: <button>` (seen for
  menu, down and pwr); `pwr on` wakes it, and it answers again about 8 seconds
  later with its start-up profile loaded, not the one it had before; the
  replies to `prof get`, `input` and `output` (`prof loaded=1 dir=/profile
  file=DV1/MENU.rt4`, `input=0 HDMI ic=2 model=0`, `output sel=0 live=0
  model=0`). In standby it answers nothing but `pwr on`.
- **From other projects' code, not recorded**: `input <number>` selects an input
  (Cruller's console knows the command and its reply). The input numbers are
  the ones a profile stores for its input, and the four inputs seen in replies
  (HDMI 0, RCA YPbPr 7, SCART RGBS 12, HD15 YPbPr 23) match them. The layout of
  `prof.map` comes from retrotink-skill, confirmed there on a 4K CE.
- **Inferred**: `output <number>` selects an output resolution, and `sel` in the
  reply is the Output Resolution number a profile stores (0 is 4K60, the RT4K's
  default). The integration reads the output back after every change and says
  so if it did not take. If `output <number>` is refused, it presses the
  remote's resolution button instead for 4K60, 1080p60, 1440p60, 480p60 and
  Custom 1 to 4.
- The input list leaves out HD15 YC-Enh on the 4K CE, and HDMI on the 6X CE.
  The 6X output list (no 4K, six custom slots) comes from the manual and has
  not been tried.
- On recent firmware AUX5 and AUX6 save a screenshot to the SD card, according
  to party-line, which keeps them out for that reason. The remote entity sends
  them like the real remote would.
- All of this was run against the simulated RT4K in `tests/`, through the
  integration and through the component's host build, not yet on the real
  console.

## Remote tab

- **Recorded from a real RT4K Pro** (party-line's captures, firmware 1.99.21):
  `osd -a` and its reply, 2048 character codes and 2048 color bytes in the
  RT4K's acknowledged transfer frames, 40 columns shown of a 64-column stride,
  32 rows. That capture was taken with the menu closed, when the plane holds a
  copy of the last message ("Profile Loaded") at its top left; the tests replay
  it. Also `osd2 state` and its reply.
- **From Cruller's notes and code**, which drive a real RT4K: `osd2 -a` (the
  message plane, drawn at the top right of the picture), `font -a` and the
  font's layout (256 glyphs of 8×16 pixels), the color byte (two bits each of
  red, green and blue, and two bits of background: none, light, green or red),
  the light background of the highlighted row and of the footer, and the reply
  when there is nothing to send.
- **Inferred from two screenshots of real menus** (firmware 1.96.0 and 1.99.14):
  how rows become a list. A box marks an entry or a group, tree branches mark a
  group's members, a value in a color of its own follows "Label:", gray values
  can't be changed, `<Start>` runs something, and the footer holds the profile
  and the firmware. A menu laid out some other way still shows, row by row,
  and the TV view always shows exactly what the RT4K sent.
- Tapping a row needs the highlighted row to have its light background. If the
  highlight does not move toward the row, the panel stops after two tries.
- **Made up here**: the icons and their colors come from the row's name, or
  its group's name (input, output, profiles, scaling, color, audio, timing,
  system); a name it doesn't recognize gets a plain tune icon. On and Off
  (also Enabled and Disabled, Yes and No) show as a switch, numbers as minus
  and plus, and other values as arrows: the RT4K doesn't say what a value's
  choices are, so there is no drop-down list, and the arrows step through them
  as the remote does.
- All of this was run against the simulated RT4K in `tests/`, whose menus
  (`fake_menu.py`) are modeled on those screenshots, not yet on the real
  console. On firmware without `osd -a` the menu card says so, and the pad
  still works.

## Diagnostics

- **From RetroTINK's manual**, as summarized in retrotink-skill: STAT shows
  three status pages, with the video source, audio input, FPGA core, HDMI
  transmitter and microcontroller on the first, the HDMI input protocol
  analyzer on the second, and the HDMI output and the sink's EDID on the
  third. DIAG shows the diagnostic console of recent operations, and **Enable
  Debug OSD** keeps one of them on screen.
- **From Cruller's notes**: the console is drawn on the menu plane, as lines
  like `[MCU] Welcome to the RT4K Pro` and `[HDMI GEN] Pipeline Width: 4`.
- **From a real RT4K**: STAT opens and closes the status screen, and an arrow
  turns its pages. The reader presses Right to turn them, then Down if Right
  changes nothing, and STAT last, for firmware that steps through the pages
  with it. The first page has been read off a real RT4K; the other two not yet.
- **Not known yet**: how the status pages are laid out on screen. The reader
  is built to cope with that. It reads a row as a label and a value when it
  looks like one and as plain text otherwise, stops when a page repeats or the
  screen closes, and closes what it opened, or says so when it could not.
- **Made up here**: the simulated RT4K's status pages and console lines are
  invented in that shape, for the tests and the pictures, and so is the way
  its arrows wrap round from the last page to the first.

## Profile settings

- **The file format is certain.** A profile is a 128-byte header (the text
  `RT4K Profile`, then a CRC-16/XMODEM of the body at byte 0x20, the rest zero)
  followed by the 22,876-byte settings block (settings version 109, the same on
  firmware 1.92 through 1.99.x). All 1,112 profiles on RetroTINK's official SD
  card image 1.9.6 match this exactly, with correct checksums.
- **Where each setting lives comes from three community maps**, bundled in
  `custom_components/rt4k/profile_maps/`. RetroTINK does not publish it.
  - Cruller's map (172 settings): recorded by stepping every menu item on an
    RT4K Pro on firmware 1.92 and seeing which bytes changed.
  - RetroTINK's WebCtl schema (22 settings: Advanced CRT Effects and
    Multi-frame Glow), checked on a 4K CE on 1.99.12.
  - party-line's catalog (14 more settings: bezel details, rolling BFI,
    variable MPRT, MiSTer DV1), measured with `peek`/`poke` on an RT4K Pro on
    1.99.21 and 1.99.26.
  - The mask file path at body offset 0x10, from retrotink-skill; every
    official profile holds a valid path or nothing there.
- Checked against the 1,112 official profiles: every value of every mapped
  setting re-encodes to the same bytes, except floats shown rounded to their
  step (the color matrix, gains) and the 4-byte Input Source, which are only
  written when you change them.
- **Known gaps**, shown in the editor rather than hidden:
  - A few list settings hold values the 1.92 map never saw, probably options
    added by newer firmware: Horizontal/Vertical Kernel value 8 (in about 10%
    of official profiles), Auto Dec. Phase 0 (most profiles; likely "not set"),
    and rare values of Linear Light, RoTATE and Min. BFI Limit. The editor
    shows them as *Unknown (0x..)* and keeps them unless you pick another value.
  - Number ranges are the ones the menu reached on firmware 1.92. Official
    profiles hold values past them (ADC gains up to 1.36, decimation phase up to
    12), so the editor accepts anything the bytes can store and marks values
    outside the mapped range.
  - Settings added after 1.99.26, and any the maps missed, are not shown. They
    are never changed.

## Firmware updates

- **The page and the downloads are certain.** The page reader was checked
  against RetroTINK's page as published on December 12, 2026 (177 builds, 1.99.28
  the newest): every build's version, date, download link, SHA-256 and
  changelog. Only a file that matches the SHA-256 on the page is ever copied.
- **The install commands come from other people's tools, not from RetroTINK's
  documentation.** `fwup check` and `fwup go`, their replies, the 40-second
  install and the LED colors come from Cruller and retrotink-skill, which use
  them on real RT4Ks. The first real install from Home Assistant (0.3.0, on an
  RT4K Pro) copied the files but gave up on `fwup check`: the RT4K printed
  another line first and then took more than two seconds to answer, and 0.3.0
  stopped listening after two. 0.3.1 waits for the answer itself, up to a
  minute, as Cruller does, and the simulated RT4K in `tests/` now answers that
  way too. 0.3.1 then installed 1.99.28 on that RT4K Pro from the update
  dialog. Only the 4K Pro has been updated this way so far.
- **Which bitstream a model needs is read from the file names in the zip**:
  `rt4k_` for the 4K Pro, `rt4kce_` for the 4K CE and `rt6x_` for the 6X. No
  build has a 6X CE file, so a 6X CE gets the 6X one. A model the integration
  does not recognize gets every bitstream in the zip.
