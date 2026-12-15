# Automations and scripts

The RT4K shows up in Home Assistant as two devices. ESPHome adds one named
RetroTINK 4K, under the ESP32, with the rt4k component's entities and
actions: power, the input, the output resolution, the loaded profile and the
remote's buttons. The RetroTINK integration adds one of its own, named for
the model, with the remote, the media player, the profile pickers, the
screenshot and the firmware update, and it adds actions for the SD card and
profile settings.

Entity IDs follow the devices' names, and the ESPHome actions follow the
ESP32's name. The examples here use the names the ready-made configurations
give: `retrotink_4k` for the ESPHome device, `retrotink_4k_pro` for the
integration's, and `rt4k_hd15` for the ESP32 itself.

- [Entities](#entities)
- [Favorite profile](#favorite-profile)
- [Media player](#media-player)
- [Remote buttons](#remote-buttons)
- [How the state is kept current](#how-the-state-is-kept-current)
- [ESPHome actions](#esphome-actions)
- [On the ESP32 itself](#on-the-esp32-itself)
- [File actions](#file-actions)
- [Screenshots](#screenshots)
- [Serial commands](#serial-commands)
- [Profile settings](#profile-settings)

## Entities

From ESPHome, on the RetroTINK 4K device:

| Entity | What it does |
|---|---|
| `switch.retrotink_4k_power` | On while the RT4K answers, off in standby. Turning it on sends `pwr on`, and turning it off presses the remote's power button. |
| `select.retrotink_4k_input` | The video input, named as in the RT4K's menu: HDMI, Front CVBS, Front YC, RCA YPbPr, SCART RGBS, HD15 RGBHV, HD15 YC-Enh and so on. |
| `select.retrotink_4k_output_resolution` | The output resolution: 4K60, 4K50, 1080p60, 1080p50, 1440p60, 1440p50, 1080p100, 1440p100, 1080p120, 1440p120, 480p60, Custom 1 to Custom 4. |
| `sensor.retrotink_4k_loaded_profile` | The loaded profile, as its path under `/profile`: `Consoles/SNES 240p.rt4`. |
| `sensor.retrotink_4k_firmware` | The firmware version the RT4K reports. |
| `binary_sensor.retrotink_4k_file_transfer_in_progress` | On while the RetroTINK integration holds the serial line, for a transfer, the Remote tab, a screenshot or a firmware install. |
| `button.retrotink_4k_menu`, `button.retrotink_4k_up` and so on | One button for each key of the remote. Menu, the four arrows, OK, Back and Profile 1 to Profile 12 are enabled. The rest, from Power button and Diagnostics to AUX 8, are there but disabled until you enable them. |

The Model and Component version sensors, under Diagnostic, say which model
answered and which version of the component the ESP32 runs.

From the RetroTINK integration, on the RetroTINK 4K Pro device:

| Entity | What it does |
|---|---|
| `remote.retrotink_4k_pro` | On while the RT4K answers, off in standby. Turning it on or off works the Power switch above, and turning it on waits until the RT4K answers, about 8 seconds. `remote.send_command` presses buttons. |
| `media_player.retrotink_4k_pro` | The RT4K as a media player: on or off, its input as the source, the loaded profile as the title and the last screenshot as the picture. See [Media player](#media-player). |
| `select.retrotink_4k_pro_favorite_profile` | Loads one of your favorites. See [Favorite profile](#favorite-profile). |
| `select.retrotink_4k_pro_profile` | Loads a profile. Its list is the profiles on the remote's number buttons, shown as `3: Consoles/SNES 240p`, or the profiles of a folder (see [Options](setup.md#options)). The loaded profile is always in the list, even when it is neither. |
| `button.retrotink_4k_pro_take_screenshot` | Takes a screenshot. See [Screenshots](#screenshots). |
| `image.retrotink_4k_pro_screenshot` | The last screenshot. |
| `update.retrotink_4k_pro_firmware` | New firmware builds. See [Firmware updates](firmware-updates.md). |

The pickers are unavailable while the RT4K is in standby, since it answers
nothing then. The remote, the media player and the pickers also need the
rt4k component on the ESP32. Without it, or with a component version that
doesn't match the integration's, they stay unavailable and Home Assistant
raises a repair that says what to do. Screenshots, files and firmware
updates work either way.

The profile list for the number buttons comes from `/profile/prof.map`, which
the RT4K writes when you assign a profile to a button in its Profiles menu. Until
a button has a profile, the picker lists only the loaded one; choose the folder
option to list a folder instead. The list is read again every 10 minutes (only
when `prof.map` changed), and right after the panel or an action changes files
under `/profile`.

## Favorite profile

`select.retrotink_4k_pro_favorite_profile` lists the profiles you starred, by
folder and name (`Consoles/SNES 240p`), in the order of the panel's Favorites
tab. Choosing one loads it. While a favorite is loaded, it shows that one, and
its `path` attribute says where the profile is on the SD card; while any other
profile is loaded, it shows nothing.

Use it as you would an `input_select` helper: put it on a dashboard, use it in
a trigger or a condition, or set it with `select.select_option`. An
integration can't create `input_select` helpers, so it is a select entity,
which dashboards and automations treat the same way.

```yaml
# Load a favorite
action: select.select_option
target:
  entity_id: select.retrotink_4k_pro_favorite_profile
data:
  option: Consoles/SNES 240p
```

```yaml
# Run something when a favorite is loaded
triggers:
  - trigger: state
    entity_id: select.retrotink_4k_pro_favorite_profile
    to: Consoles/SNES 240p
```

## Media player

![The media player's dialog, shown with a simulated RT4K](media-player.png)

`media_player.retrotink_4k_pro` shows what the RT4K is doing in a form that
media cards and the media browser understand. It is on while the RT4K
answers and off in standby, and turning it on and off works like the remote
entity. Its source is the input, and picking a source switches the RT4K to
it. Its title is the loaded profile's name, with the input and output
resolution under it (`HDMI to 4K60`), and its picture is the last screenshot.
Browsing it lists your favorites and the profiles in the Profile picker, and
playing one loads it.

```yaml
# Load a profile through the media player
action: media_player.play_media
target:
  entity_id: media_player.retrotink_4k_pro
data:
  media_content_id: /profile/Consoles/SNES 240p.rt4
  media_content_type: channel
```

## Remote buttons

`remote.send_command`, the ESPHome `rt4k_press` action and the component's
own `rt4k.press` take these buttons, the RT4K's own names for them:

`pwr`, `menu`, `up`, `down`, `left`, `right`, `ok`, `back`, `diag`, `stat`,
`input`, `output`, `scaler`, `sfx`, `adc`, `col`, `aud`, `prof`, `prof1` to
`prof12`, `gain`, `phase`, `pause`, `safe`, `genlock`, `buffer`, `res4k`,
`res1080p`, `res1440p`, `res480p`, `res1` to `res4`, `aux1` to `aux8`.

The names hass-RT4K uses work too (`enter`, `diagnostics`, `profile3`, `4k`,
`custom2`, `auto_crop_4_3` and the rest), so automations written for it carry
over. `power_on` and `power_off` turn the RT4K on and off in the middle of a
sequence. The remote entity's `buttons` attribute lists them all. With
`remote.send_command`, `num_repeats` and `delay_secs` work as usual, and
`hold_secs` does nothing, since the serial port has no way to hold a button
(hold SAFE for safe mode on the real remote).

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
  entity_id: select.retrotink_4k_input
data:
  option: SCART RGBS
```

## How the state is kept current

The rt4k component keeps the state. Every 2 seconds (`poll_interval` in its
YAML) it asks the RT4K `prof get`, `input` and `output`, and the entities
change as soon as an answer does, whether the change came from Home
Assistant, the IR remote or the RT4K's own menu. That is about 150 bytes, a
fraction of a second at 9600 baud. An RT4K in standby answers nothing, which
is how the Power switch knows it is off, and the component then asks `ver`
every 2 seconds until it answers again. After `pwr on` it gives the RT4K 30
seconds to start up before it takes silence for standby.

While the RetroTINK integration holds the serial line, for a transfer, the
Remote tab, a screenshot or a firmware install, the component waits and File
transfer in progress is on. The entities keep their last values meanwhile. A
change made in that time, such as a profile loaded from the panel's file
list, shows on them once the integration lets go: 20 seconds after the panel
was last used (the idle option), plus about a second for the component to
read it again.

Presses, profile loads and input changes made meanwhile wait for whatever the
integration is doing. Behind one of the Remote tab's looks at the screen that
is under a second, but behind a file transfer it can be much longer: a press
sent during a 513 KB download at 115,200 baud took 42 seconds to go through.

## ESPHome actions

The component offers four actions to Home Assistant, named after the ESP32,
such as `esphome.rt4k_hd15_rt4k_press`. Every field is required, which is how
ESPHome actions work. The first three wait until the RT4K has done what was
asked, and fail with the RT4K's reply when it didn't.

| Action | Fields | What it does |
|---|---|---|
| `rt4k_press` | `key` | Presses one remote button, by the names under [Remote buttons](#remote-buttons). `power_on` and `power_off` turn the RT4K on and off. |
| `rt4k_load_profile` | `path` | Loads a profile, given as `/profile/Consoles/SNES 240p.rt4` or as `Consoles/SNES 240p.rt4`. |
| `rt4k_svs` | `input`, `new` | Tells the RT4K's SVS mode which input is active, which loads that input's profile from `/profile/SVS`: `SVS NEW INPUT=<input>` with `new: true`, or `SVS CURRENT INPUT=<input>` with `new: false`. |
| `rt4k_command` | `text`, `timeout` | Sends one line to the RT4K's console and answers with what came back. See [Serial commands](#serial-commands). |

```yaml
# Load a profile through the ESP32
action: esphome.rt4k_hd15_rt4k_load_profile
data:
  path: /profile/Consoles/SNES 240p.rt4
```

```yaml
# Tell SVS that input 3 is on
action: esphome.rt4k_hd15_rt4k_svs
data:
  input: 3
  new: true
```

## On the ESP32 itself

The component also works inside the ESP32's own YAML, without Home Assistant.
It has four actions, `rt4k.press`, `rt4k.load_profile`, `rt4k.svs` and
`rt4k.command`, which take the same values as the Home Assistant actions
above (`rt4k.command` waits 3 seconds by default), and three triggers.
`on_power` gives `x`, true when the RT4K came on and false when it went to
standby. `on_profile_loaded` gives `x`, the profile's path under `/profile`.
`on_input` gives `x`, the input's number, and `name`, its name. The triggers
fire when something changes, not on every poll.

A console switch wired to the same ESP32 can tell SVS which console is on,
and a button can open the menu. With `svs_keepalive` set, the component
repeats `SVS CURRENT INPUT` for as long as SVS expects it:

```yaml
rt4k:
  id: tink
  uart_id: rt4k_uart
  serial_proxy_id: rt4k_serial_proxy
  device_id: retrotink
  svs_keepalive: 2s
  on_profile_loaded:
    - logger.log:
        format: "Loaded %s"
        args: ['x.c_str()']

binary_sensor:
  - platform: gpio
    pin:
      number: GPIO4
      mode:
        input: true
        pullup: true
      inverted: true
    name: Console 3 selected
    on_press:
      - rt4k.svs: 3

button:
  - platform: template
    name: RT4K menu
    on_press:
      - rt4k.press: menu
```

## File actions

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
      - action: rt4k.download
        data:
          path: /profile
          destination: /media/rt4k/backup
          overwrite: true
```

Restore them (a folder is copied with everything in it; a target ending in `/`
receives the source under its own name):

```yaml
action: rt4k.upload
data:
  source: /media/rt4k/backup/profile
  target: /profile/Restored/
  overwrite: true
```

List a folder and use the result:

```yaml
- action: rt4k.list_files
  data:
    path: /profile
  response_variable: listing
- action: notify.notify
  data:
    message: "{{ listing.entries | map(attribute='name') | join(', ') }}"
```

`rt4k.delete` needs `recursive: true` for a folder that is not empty,
`rt4k.move` renames or moves a file or folder, and `rt4k.create_folder` makes
a folder. To load a profile, use the Profile picker, the media player or the
ESPHome `rt4k_load_profile` action; to turn the RT4K on, its Power switch or
the remote entity.

## Screenshots

The **Take screenshot** button takes what the integration's options say: the
output or the input. The `rt4k.take_screenshot` action can name a source,
and it waits until the copy is read; [Screenshots](panel.md#screenshots) in the
panel guide says how long that takes.

Take a screenshot of the input from a script and use the answer:

```yaml
- action: rt4k.take_screenshot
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
`taken` and `image_entity_id`.

Show the last screenshot on a dashboard (the entity's name follows the
device's name):

```yaml
type: picture-entity
entity: image.retrotink_4k_pro_screenshot
```

## Serial commands

The ESPHome `rt4k_command` action sends one line to the RT4K's console, as the
panel's Console tab does, and answers with the lines the RT4K sent back.
`timeout` is how many seconds to wait for the first line, and 0 means the
default of 2 seconds. Commands that would get in the integration's way are
refused: file transfers (`get`, `put`), the screen and font reads (`osd`,
`osd2`, `font`), speed changes (`baud`) and firmware installs (`fwup`).

```yaml
- action: esphome.rt4k_hd15_rt4k_command
  data:
    text: remote menu
    timeout: 0
  response_variable: answer
```

`answer.lines` is the list of lines, and `answer.answered` is false when the
RT4K said nothing, as in standby.

## Profile settings

Read some settings (a setting can be named by its full name or by any part of
it that is unique):

```yaml
- action: rt4k.get_profile_settings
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
action: rt4k.set_profile_settings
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
