# RetroTINK for Home Assistant

<img src="custom_components/rt4k_hd15/brand/icon.png" alt="" width="96" align="right">

The integration is named **RetroTINK**; its folder and domain are `rt4k_hd15`. 
Final name of project TBD

Turn a RetroTINK 4K on and off, press any button of its remote, see and work
its on-screen menu, pick its profile, input and output resolution, browse and
manage its SD card, edit its profiles and install its firmware updates from
Home Assistant, using only the serial pins on the RT4K's HD-15 port. No USB
cable is involved.

An ESP32 running ESPHome sits next to the RT4K and passes the HD-15 serial line
through to Home Assistant as an ESPHome serial proxy. This custom integration
opens that port and speaks the RT4K's serial protocol itself: text commands for
folders, and the RT4K's framed, checksummed transfer protocol for file contents.

![The RetroTINK panel, shown with a simulated RT4K](docs/panel.png)

## What this integration does

- **RetroTINK**, a sidebar panel (rabbit icon) for administrators, with
  **Files**, **Remote** and **Console** tabs:
  - the RT4K's on-screen menu as it is right now, next to a remote control pad
    (see [Remote tab](#remote-tab))
  - a screenshot of what the TV shows, taken with one tap (see
    [Screenshots](#screenshots))
  - a box for typing the RT4K's own serial commands (see
    [Console tab](#console-tab))
  - browse folders, sort by name, size or date modified
  - download a file, or a folder or the whole SD card as a zip
  - upload with the Upload button or by dropping files on the file list
  - rename, move (enter a full path that starts with `/`), create folders, delete
    (folders with everything in them)
  - load a profile: `.rt4` files under `/profile` get a **Load profile** button
  - view and edit the settings inside any `.rt4` profile (see
    [Profile settings](#profile-settings) below)
  - wake the RT4K from standby
  - a transfer list with progress, speed, time left and cancel
  - built only from Home Assistant's own components, so it follows your theme,
    dark mode and the phone layout like the rest of Home Assistant
- **Controls** on the RT4K's device page (see
  [Remote, profile, input and output](#remote-profile-input-and-output)):
  - a remote entity: on while the RT4K answers, off in standby; it turns the
    RT4K on and off and presses any button of its IR remote
  - a profile picker, by default the profiles on the remote's 12 number buttons
  - input and output resolution pickers
  - a sensor with the loaded profile's name
  - a **Take screenshot** button and a **Screenshot** picture
- **Actions** for scripts and automations: `list_files`, `download`, `upload`,
  `delete`, `move`, `create_folder`, `load_profile`, `wake`,
  `get_profile_settings`, `set_profile_settings`, `take_screenshot` and
  `send_serial_command`.
- **Firmware updates** in **Settings > Updates**: the newest build on
  RetroTINK's experimental firmware page (or release builds only, if you
  choose), with its changelog, installed over the HD-15 line (see
  [Firmware updates](#firmware-updates)).
- A device for the RT4K, linked to the ESPHome device it is wired to.

## Requirements

- RetroTINK 4K Pro or CE on firmware **1.75.0 or newer from the experimental
  channel**. Older firmware answers on serial but has no file commands; the
  integration tells you so when you add it. Installing firmware updates over
  serial needs a build with the RT4K's serial installer: 1.87.0 is the oldest
  known to have it. The profile, input and output pickers need firmware that
  answers `prof get`, `input` and `output`, which 1.99.21 and later do; on
  firmware that does not, those pickers stay unavailable and the rest works.
- Home Assistant 2026.12 or newer (tested on 2026.12.2).
- ESPHome 2026.11 or newer (tested on 2026.11.3) on an ESP32 or ESP32-S3 board.
- An HD-15 (VGA) male plug or breakout, two 2.2 kΩ resistors, and a few wires.

## 1. Wire the ESP32 to the HD-15 port

| HD-15 pin | RT4K signal | ESP32 DevKitC | ESP32-S3-DevKitC-1 |
|---|---|---|---|
| 12 | RT4K TX (open drain) | GPIO16 (RX) | GPIO18 (RX) |
| 15 | RT4K RX | GPIO17 (TX) | GPIO17 (TX) |
| 10 (or 5) | ground | GND | GND |

- Put a 2.2 kΩ resistor from each of the two signal pins (the ESP32 RX and TX
  GPIOs above) to the ESP32's 3V3 pin. The RT4K's transmit line only pulls low,
  so without these the line never goes high.
- Leave pin 9 unconnected. On VGA-style ports it is the 5 V line, not a ground.
- Keep the HD-15 cable short, under a meter. It matters more at higher speeds.
- Power the ESP32 from its own USB supply.

The ESP32 drives its TX pin open drain as well, so the wiring is safe to share
with a VGA source on the same port.

## 2. Flash the ESP32

Full ESPHome configurations are in [`esphome/`](esphome/):

- [`rt4k-hd15-esp32.yaml`](esphome/rt4k-hd15-esp32.yaml) for a classic ESP32 DevKitC
  (ESP32-WROOM-32)
- [`rt4k-hd15-esp32s3.yaml`](esphome/rt4k-hd15-esp32s3.yaml) for an ESP32-S3-DevKitC-1

1. In the ESPHome Device Builder, create a device and replace its YAML with one
   of the files above.
2. Add the secrets it uses (Secrets, top right): `wifi_ssid`, `wifi_password`,
   `rt4k_hd15_api_key` and `rt4k_hd15_fallback_password`. The API key is 32
   random bytes in base64; [`esphome/secrets.yaml.example`](esphome/secrets.yaml.example)
   shows the format and how to make one.
3. Install it (the first time over USB), then add the device in Home Assistant
   when it is discovered, entering the same API key.

The ESP32 only relays bytes. It exposes one serial port named **RT4K HD-15**,
starts it at 9600 baud, and lets Home Assistant change the speed while a
session is open.

## 3. Install the integration

**HACS (custom repository)**: put this folder in a GitHub repository of your
own, then in HACS open the menu (three dots), choose **Custom repositories**,
add the repository URL with type **Integration**, download **RetroTINK**, and
restart Home Assistant. Change `your-account` in
`custom_components/rt4k_hd15/manifest.json` to your GitHub name so the
documentation links point at your copy.

**By hand**: copy `custom_components/rt4k_hd15` into the `custom_components`
folder of your Home Assistant configuration (for example with the Samba or
SSH add-on) and restart Home Assistant.

## 4. Add the RT4K

Go to **Settings > Devices & services > Add integration**, search for
**RetroTINK**, and pick the serial port named **RT4K HD-15**. With the
RT4K switched on, the integration looks for it at every HD-15 speed and reads
its model and firmware. Check **Add without testing the connection** if the RT4K
is off right now.

**RetroTINK** then appears in the sidebar for administrators.

## Options

Open the integration's **Configure** button. The options come in four
groups: Serial link, Profile picker, Firmware updates and Screenshots.

| Option | Default | What it does |
|---|---|---|
| Transfer speed | 115,200 baud | Speed used while a session is open. 500,000 is about three to four times faster on a short cable. If transfers fail, go back to 115,200. |
| Return the RT4K to 9600 baud | on | When the port is released, put the RT4K back at its default speed, so other serial tools and SVS-style switches find it there. |
| Release the port after | 20 s | Idle time before the integration lets go of the serial port. Only one program can use the serial proxy at a time. |
| Check power, profile, input and output every | 30 s | How often the controls ask the RT4K what it shows (see below). |
| The profile picker offers | the remote's number buttons | The profiles assigned to the remote's buttons 1 to 12, or every profile in a folder. |
| Folder for the profile picker | `/profile` | With the folder choice: `/profile` or a folder inside it. |
| Include its subfolders | off | With the folder choice: also the profiles in subfolders, up to 500. The full SD card pack holds thousands, so point it at a folder of your own. |
| Firmware updates follow | experimental builds | Experimental builds (the newest), or release builds only. See [Firmware updates](#firmware-updates). |
| The screenshot button takes a picture of | the output | The output (what the TV shows) or the input (what the RT4K receives), for the button entity and the action. The panel has its own choice. |

Measured through a real ESPHome serial proxy (on a PC, with a simulated RT4K):
about 10 KB/s at 115,200 baud and about 39 KB/s at 500,000 baud. A 23 KB
profile takes about 2 seconds at 115,200. Expect a little less over Wi-Fi.

## Remote, profile, input and output

![The RetroTINK's controls on its device page, shown with a simulated RT4K](docs/controls.png)

| Entity | What it does |
|---|---|
| `remote.retrotink_4k_pro` | On while the RT4K answers, off in standby. Turning it on sends `pwr on` and waits for the RT4K to answer (about 8 seconds); turning it off presses the remote's power button. `remote.send_command` presses buttons. |
| `select.retrotink_4k_pro_profile` | Loads a profile. Its list is the profiles on the remote's number buttons, shown as `3: Consoles/SNES 240p`, or the profiles of a folder (see [Options](#options)). The loaded profile is always in the list, even when it is neither. |
| `sensor.retrotink_4k_pro_loaded_profile` | The loaded profile's name; its `path` attribute is where it is on the SD card. |
| `select.retrotink_4k_pro_input` | The video input, named as in the RT4K's menu: HDMI, Front CVBS, Front YC, RCA YPbPr, SCART RGBS, HD15 RGBHV, HD15 YC-Enh and so on. |
| `select.retrotink_4k_pro_output_resolution` | The output resolution: 4K60, 4K50, 1080p60, 1080p50, 1440p60, 1440p50, 1080p100, 1440p100, 1080p120, 1440p120, 480p60, Custom 1 to Custom 4. |

The entity names follow your RT4K's device name. The pickers and the sensor are
unavailable while the RT4K is in standby, since it answers nothing then.

The profile list for the number buttons comes from `/profile/prof.map`, which
the RT4K writes when you assign a profile to a button in its Profiles menu. Until
a button has a profile, the picker lists only the loaded one; choose the folder
option to list a folder instead. The list is read again every 10 minutes (only
when `prof.map` changed), and right after the panel or an action changes files
under `/profile`.

### Remote buttons

`remote.send_command` takes these buttons, the RT4K's own names for them:

`pwr`, `menu`, `up`, `down`, `left`, `right`, `ok`, `back`, `diag`, `stat`,
`input`, `output`, `scaler`, `sfx`, `adc`, `col`, `aud`, `prof`, `prof1` to
`prof12`, `gain`, `phase`, `pause`, `safe`, `genlock`, `buffer`, `res4k`,
`res1080p`, `res1440p`, `res480p`, `res1` to `res4`, `aux1` to `aux8`.

The names hass-RT4K uses work too (`enter`, `diagnostics`, `profile3`, `4k`,
`custom2`, `auto_crop_4_3` and the rest), so automations written for it carry
over. `power_on` and `power_off` turn the RT4K on and off in the middle of a
sequence. The remote entity's `buttons` attribute lists them all. `num_repeats`
and `delay_secs` work as usual; `hold_secs` does nothing, since the serial port
has no way to hold a button (hold SAFE for safe mode on the real remote).

```yaml
# Open the menu and go two rows down
action: remote.send_command
target:
  entity_id: remote.retrotink_4k_pro
data:
  command: [menu, down, down]
  delay_secs: 0.2
```

```yaml
# Turn it on and load the profile on button 3
action: remote.send_command
target:
  entity_id: remote.retrotink_4k_pro
data:
  command: [power_on, prof3]
```

```yaml
# Switch to the SCART input
action: select.select_option
target:
  entity_id: select.retrotink_4k_pro_input
data:
  option: SCART RGBS
```

### How the state is kept current

Every 30 seconds (an option) the integration opens the serial port, asks `ver`,
`prof get`, `input` and `output` at the speed the RT4K is at (9600 baud unless a
session is open), and lets go of the port again. That is about 200 bytes and
under half a second. An RT4K in standby answers nothing, which is how the remote
entity knows it is off. While a transfer or a firmware install holds the port,
the check is skipped. Each action reads the result back at once, so the
entities change without waiting for the next check; a change made with the IR
remote shows up at the next check.

## Remote tab

![The Remote tab, shown with a simulated RT4K](docs/remote.png)

The panel's **Remote** tab shows the RT4K's on-screen menu as it is right now,
next to a remote control. It has the same rows in the same order as the menu
on the TV, drawn the way Home Assistant draws its own Settings pages. Each row
has an icon on a colored badge, its name, and a control for its value: a
switch for On and Off, minus and plus for a number, arrows for a choice, a
**Start** button for something to run, and an arrow for a page. A group's name
is a section header, the highlighted row is in your theme's color, its help
text is a hint under the list, the profile and firmware line is a row of
badges, and the RT4K's messages ("Profile Loaded") are alerts on top.

- **The pad** presses Menu, the arrows, OK, Back, Diag and Stat. A held arrow
  repeats. **More buttons** has the rest of the remote: Input, Output, Scaler,
  SFX, ADC, Color, Audio and Profiles, the 12 profile buttons, the resolution
  buttons, Auto gain, Auto phase, Pause, Safe mode, Genlock, Triple buffer and
  Aux 1 to 8. The power button turns the RT4K on and off.
- **Tap a row** to move the highlight to it, and tap it again for OK. The
  integration presses Up or Down one row at a time and looks at the screen
  after each press, so tapping a row never presses OK by itself.
- **A row's control** works from any row: the highlight moves there first.
  The arrows, or minus and plus, press Left and Right; **Start** presses OK;
  the switch presses Right from Off or Left from On, and the other way if the
  value didn't change. A dialog's buttons move the RT4K's choice to the
  button and press OK. A page below the main menu has a back arrow (Back).
- **Keyboard**: the arrow keys, Enter (OK), and Esc or Backspace (Back) work
  while the Remote tab is open.
- **TV view** (the screen button on the menu card) draws the menu with the
  RT4K's own font and colors, pixel for pixel, as the TV shows it.
- The tab has its own address, `/rt4k-files/remote`, so you can bookmark it or
  point a dashboard button at it. On a phone the tabs sit at the bottom and the
  menu fills the space above the pad.

The integration reads the screen only while a Remote tab is open and visible: a
closed browser tab, another tab of the panel or the app in the background
stops it. It looks right after each button press and about once a second
otherwise, and it asks about messages after each press. Every press gets the
screen read after it, even when nothing changed, which is how the controls
know a press has landed. Each look is about 4 KB, 0.4 seconds at the default
transfer speed of 115200 baud, so moving the highlight takes about 0.4 seconds
a row. A transfer or a firmware install always goes first, and the menu card
says it is waiting. The status check, the pickers and the remote entity keep
working meanwhile.

## Screenshots

![The Screenshot card in the Remote tab while a screenshot is read, shown with a simulated RT4K](docs/screenshot.png)

The RT4K can save a picture of its output or its input (firmware 1.99.9 or
newer). Take one with:

- the camera button on the **Screenshot** card in the panel's Remote tab. On a
  phone the camera button sits above the menu, and the picture opens in a
  dialog.
- the **Take screenshot** button on the RT4K's device page, or
- the `rt4k_hd15.take_screenshot` action.

The RT4K saves the full picture on its SD card, in `/screenshots`, and the
integration reads a copy 480 pixels wide to show in Home Assistant: on the
Screenshot card and as the **Screenshot** picture, which a picture card, a
notification or the media browser can show. The copy appears coarse first and
fills in as it is read. The last screenshot is kept when Home Assistant
restarts.

A screenshot takes a while, since a picture is big and the serial line is slow.
The reading times below are worked out from the measured transfer speeds; the
RT4K's own saving time comes from party-line's measurement of a 4K picture.

| | 1080p output | 4K output |
|---|---|---|
| The RT4K saves it | about 25 seconds | about a minute and a half |
| Reading the copy at 115,200 baud | about 2½ minutes | about 5 minutes |
| Reading the copy at 500,000 baud | about 40 seconds | about a minute and a half |

The chip under the picture chooses what the panel's camera button takes:
**Output** (what the TV shows) or **Input** (what the RT4K receives). The
button entity and the action take what the integration's options say, and the
action can name a source. **Cancel** (the cross under the progress bar) stops
reading the copy; the full picture stays on the SD card. While the copy is
read, the controls and the Remote tab's menu keep working; while the RT4K saves
the picture, button presses wait for it. File transfers and firmware installs
wait for the whole screenshot.

Take a screenshot of the input from a script and use the answer:

```yaml
- action: rt4k_hd15.take_screenshot
  data:
    source: input
  response_variable: shot
- action: persistent_notification.create
  data:
    message: >-
      Saved {{ shot.path }} ({{ shot.width }} × {{ shot.height }}),
      shown in {{ shot.image_entity_id }}
```

The answer has `path` (on the SD card), `source`, `width`, `height`, `hdr`,
`taken` and `image_entity_id`. The action waits until the copy is read.

Show the last screenshot on a dashboard (the entity's name follows the
device's name):

```yaml
type: picture-entity
entity: image.retrotink_4k_pro_screenshot
```

## Console tab

![The Console tab, shown with a simulated RT4K](docs/console.png)

The **Console** tab sends one line to the RT4K's serial console, as a terminal
would, and shows what the RT4K answers. Type a command and press Enter or
**Send**. The up and down arrow keys bring back earlier commands, and the chips
under the log send common ones: `ver`, `prof get`, `input`, `output` and
`snap`. The broom button clears the log. The tab's address is
`/rt4k-files/console`.

Some commands would get in the integration's way, so the console refuses them
and says why: file transfers (`get`, `put`, or anything with `-a`), speed
changes (`baud`) and firmware installs (`fwup`). Use the Files tab, the
integration's options and the firmware update for those.

For scripts, `rt4k_hd15.send_serial_command` does the same and answers with
the lines the RT4K sent back (none when it is in standby):

```yaml
- action: rt4k_hd15.send_serial_command
  data:
    command: remote menu
  response_variable: answer
```

`answer.reply` is the list of lines.

## Actions

Local paths must be in a folder Home Assistant may use: `/media` and
`/config/www` are allowed by default; add others with `allowlist_external_dirs`.
Paths on the RT4K start at the SD card root, for example `/profile/DV1/MENU.rt4`.

Back up every profile each night:

```yaml
automation:
  - alias: Back up RT4K profiles
    triggers:
      - trigger: time
        at: "03:00:00"
    actions:
      - action: rt4k_hd15.download
        data:
          path: /profile
          destination: /media/rt4k/backup
          overwrite: true
```

Restore them (a folder is copied with everything in it; a target ending in `/`
receives the source under its own name):

```yaml
action: rt4k_hd15.upload
data:
  source: /media/rt4k/backup/profile
  target: /profile/Restored/
  overwrite: true
```

Load a profile from a script or a dashboard button:

```yaml
action: rt4k_hd15.load_profile
data:
  path: /profile/Consoles/SNES 240p.rt4
```

List a folder and use the result:

```yaml
- action: rt4k_hd15.list_files
  data:
    path: /profile
  response_variable: listing
- action: notify.notify
  data:
    message: "{{ listing.entries | map(attribute='name') | join(', ') }}"
```

`wake` sends the RT4K's power-on request and waits up to 30 seconds for it to
answer. `delete` needs `recursive: true` for a folder that is not empty.
`take_screenshot` and `send_serial_command` are described under
[Screenshots](#screenshots) and [Console tab](#console-tab).

## Profile settings

Select a `.rt4` file in the **RetroTINK** panel (or **Edit settings** in its menu) to
open it. The integration reads the file over the HD-15 line, decodes it and
shows the settings grouped by the RT4K's own menu pages: input and output,
HDMI output, scaling and cropping, processing and effects (with the mask file),
advanced CRT effects, color correction, black frame insertion, deinterlacer,
HDMI receiver, ADC, sample rate detection, the composite and S-Video decoder,
audio input and OSD.

![The profile editor, shown with a simulated RT4K](docs/editor.png)

- **Signal**: settings the RT4K keeps per input mode (trims, scaling,
  kernels, ADC), per detected rate (with Sample Rate Detection) or per audio
  input are shown for the mode, rate and input picked here. Modes the profile
  already has settings for are listed first.
- Settings that only apply while another setting has some value (Scanline
  Strength needs a scanline Function, for example) are hidden or marked the way
  the RT4K menu does it.
- Changed settings show what they were, with an undo button. **Save** writes the
  file back; the menu also has **Save and load on RT4K**, **Save as new
  profile**, **Discard changes** and **Load on RT4K**.
- Before saving over the original, the integration reads the file again and
  stops if it changed on the card since you opened it, so an edit made on the
  RT4K itself is never overwritten without asking.
- Saving changes only the bytes of the settings you changed and writes a new
  checksum. Every other byte, including settings no map names, stays as it was.

### Profile actions

Read some settings (a setting can be named by its full name or by any part of
it that is unique):

```yaml
- action: rt4k_hd15.get_profile_settings
  data:
    path: /profile/SVS/S1_SNES.rt4
    settings:
      - Scanline › Function
      - Scanline › Strength
      - Top Trim
  response_variable: snes
```

Settings kept per input mode come back for each mode the profile uses.

Change settings, save to a copy and load it:

```yaml
action: rt4k_hd15.set_profile_settings
data:
  path: /profile/SVS/S1_SNES.rt4
  settings:
    Scanline › Function: Gaussian
    Scanline › Strength: 40
    Tube Shape: Cylindrical
    Top Trim: 6
  input_mode: 2   # for Top Trim, which is kept per input mode (2 is 240p)
  target: /profile/SVS/S1_SNES CRT.rt4
  load: true
```

List values are written as the RT4K menu shows them. Without `target` the
original file is changed.

## Firmware updates

The RT4K shows up in **Settings > Updates** like any other device, as
**Experimental firmware** with the newest build on RetroTINK's
[experimental firmware page](https://retrotink-llc.github.io/firmware/4k-experimental.html),
or, if you choose release builds in the options, as **Release firmware** with
the newest build on its
[release firmware page](https://retrotink-llc.github.io/firmware/4k.html).

![The firmware update dialog, shown with a simulated RT4K](docs/update.png)

- **Which builds**: the experimental page, unless the options say release
  builds only. The newest build is the one with the highest version number on
  the page, so a new build is offered as soon as RetroTINK posts it there.
  RetroTINK's release builds are experimental builds it later promotes, with
  the same numbers, and they come out less often. The newest release, 1.9.6,
  is older than any build that installs over serial (1.87.0 and newer), so
  with release builds nothing is offered until RetroTINK posts a newer
  release. Switching between the two takes effect at once.
- **When it looks**: every 15 minutes, like Home Assistant's other updates, and
  when you press **Check for updates** on the Updates page (the page is read at
  most once a minute). Each look is a conditional request, so when nothing
  changed almost nothing is downloaded. If the page cannot be reached, the last
  build it listed stays on offer.
- **Release notes**: the dialog shows the changelog of every build between the
  installed one and the newest (up to 20 builds), newest first, each under its
  version and date. **Read release announcement** opens the newest build on
  RetroTINK's page. The first line of its changelog is also the entity's
  release summary, for dashboards and automations.
- **Installed version**: asked from the RT4K (`ver`) once after Home Assistant
  starts and again when a new build appears, and refreshed by every session.
  If the RT4K does not answer, the last version it reported is shown.
- Nothing installs by itself: an install starts only when you press **Update**
  or call `update.install`. **Skip** hides a build until a newer one appears.

What **Update** does:

1. Downloads the build's zip from the link on the page (jsDelivr), or the same
   file from RetroTINK's GitHub repository if that fails, and checks it against
   the SHA-256 on the page. A file that does not match stops the update here.
2. Turns the RT4K on if it is in standby, and asks for its model and firmware.
   If it already runs that build, it stops and says so.
3. Copies `rt4kup.bin` and the one bitstream for your model to the SD card,
   where the zip puts them (the card root): `rt4k_*.rbf` for a 4K Pro,
   `rt4kce_*.rbf` for a 4K CE. That is about 5.7 MB for a 4K Pro and 3.7 MB for
   a 4K CE. It checks the free space first, sends `rt4kup.bin` last and checks
   each file's size on the card afterward; the RT4K checks the SHA-256 of each
   file it receives. If the card already holds both files at their full size,
   from an earlier attempt that stopped after the copy, the copy is skipped and
   the RT4K's own check in the next step decides. If it refuses them, they are
   copied again.
4. Asks the RT4K to check the files (`fwup check`). It reads both files before
   it answers, which takes a while, and it can print other lines first, so the
   integration waits up to a minute for the answer itself. The answer gives the
   version it would install, and the integration goes on only if that is the
   build you picked.
5. Starts the install (`fwup go`). The RT4K restarts and installs for about
   40 seconds (its LED turns pink, then blue), then comes back on at 9600 baud.
   It restarts straight after answering, so if its answer is lost the
   integration carries on waiting rather than reporting a failure.
6. Waits, then asks for the version every 5 seconds until the new build
   answers. After 2.5 minutes without an answer it sends a wake; after 5
   minutes it gives up and says what the LED means.

The copy takes most of the time: roughly 10 minutes for a 4K Pro at 115,200
baud, under 3 minutes at 500,000 (see [Options](#options)). Progress shows in
the update dialog and in the panel's transfer list, where the download and copy
can be canceled; once the RT4K starts installing it cannot. Other transfers
wait while an install runs. Profiles and every other file on the card are
kept, and older firmware files are not deleted.

To install a particular build, or go back to an earlier one, name its version
(the entity id follows your RT4K's device name):

```yaml
action: update.install
target:
  entity_id: update.retrotink_4k_pro_firmware
data:
  version: "1.99.26"
```

Any build on the experimental page from 1.87.0 on can be installed this way,
including the one already installed. Older builds are refused, because they
may not have the serial installer and the RT4K could then not be updated over
serial again; install those from the RT4K's menu.

An RT4K on a build without the serial installer gets the files copied, answers
that it cannot install over serial, and the update stops with a message saying
so. The files are then on the card, so you can finish the install from the
RT4K's own firmware update menu.

## Things to know

- Files the RT4K writes, including files uploaded over serial, are dated
  January 1, 2020, because the RT4K has no clock, so the panel leaves that date
  out. Other dates are shown as the card stores them.
- Transfers run one at a time; anything you start while one runs waits in the
  transfer list. A finished download stays ready to save again for 15 minutes.
- In the Home Assistant apps, a download that takes more than a few seconds to
  read from the RT4K ends with a toast, "*name* is ready", whose **Save**
  button saves the file (on Android, to Downloads). The download arrow on the
  finished transfer saves it again for 15 minutes.
- In the Home Assistant iPhone app (downloads need iOS 17 or newer), a
  download opens a sheet that shows spaces in the name as `%20`; the file
  itself keeps its real name. The app deletes its copy when the sheet closes,
  so save it first with the button that carries the file's name (Save to
  Files).
- Very large folders list slowly at 9600 baud. The integration switches to the
  transfer speed as soon as a session opens, so this only matters if the RT4K
  refuses the faster speed (the panel shows a warning when it does).
- While a session is open the integration holds the serial port. Use **Release
  serial port** in the panel's menu, or wait for the idle timeout, before using
  another serial tool on the same ESP32. An open Remote tab keeps the session
  open, since it reads the screen every second; close the tab first. The
  status check every 30 seconds opens the port for under a second; to keep it
  closed for longer, disable polling in the integration's system options, or
  raise the interval.
- Turning the RT4K on loads its start-up profile. To start on another one, send
  `[power_on, prof3]` (or the button you want) instead of turning it on.

## Troubleshooting

- **No reply**: the RT4K is off, in standby, or not wired right. Try **Wake RT4K**.
  Check TX and RX are not swapped (RT4K TX is pin 12) and that both pull-ups are
  in place. **Try again** in the panel searches every HD-15 speed, which finds
  an RT4K that another tool left at an unusual speed.
- **Port error**: the ESP32 is offline or Home Assistant lost its connection to
  it. Check the ESPHome device in Home Assistant.
- **Transfers fail or retry at higher speeds**: lower the transfer speed, shorten
  the HD-15 cable, or use 2.2 kΩ (not larger) pull-ups.
- **No file commands**: update the RT4K to 1.75.0 or newer from the experimental
  firmware channel.
- **Firmware update stopped**: the message says at which step. Until the RT4K
  starts installing, nothing on it has changed, and files already copied stay on
  the card; pressing **Update** again then skips the copy. If it stops answering
  while it installs, look at its LED: pink or blue means it is still
  installing, a red blink means the install failed and you can try again. For
  a report, turn on debug logging for the integration first: the log then shows
  every line the RT4K sent.
- Diagnostics: the integration's menu offers **Download diagnostics**, and debug
  logging is under `custom_components.rt4k_hd15`.

## License

Copyright (C) 2026 the rt4k-hd15 contributors.

The integration is licensed under the GNU General Public License, version 3
(GPL-3.0), see [LICENSE](LICENSE). It comes with no warranty.
