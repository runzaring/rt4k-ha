# The RetroTINK panel

**RetroTINK** in the sidebar (the rabbit) opens the panel, for administrators.
It has five tabs: **Files**, **Favorites**, **Remote**, **Diagnostics** and
**Console**. Each tab has its own address (`/rt4k-files`,
`/rt4k-files/favorites`, `/rt4k-files/remote`, `/rt4k-files/diagnostics` and
`/rt4k-files/console`), so you can bookmark one or point a dashboard button at
it. On a phone the tabs sit at the bottom of the screen, and in a narrow window
they show only their icons.

The panel is built from Home Assistant's own components, so it follows your
theme and dark mode like the rest of Home Assistant.

- [Files](#files)
- [Favorites](#favorites)
- [Remote](#remote)
- [Screenshots](#screenshots)
- [Diagnostics](#diagnostics)
- [Console](#console)
- [Profile settings](#profile-settings)

## Files

![The Files tab, shown with a simulated RT4K](panel.png)

The Files tab is the RT4K's SD card:

- Browse folders and sort them by name, size or date modified.
- Download a file, or a folder or the whole card as a zip.
- Upload with the **Upload** button, or by dropping files on the list.
- Rename, move (enter a full path that starts with `/`), create folders and
  delete (a folder goes with everything in it).
- Profiles (`.rt4` files under `/profile`) get a star, which keeps them in
  [Favorites](#favorites), and a play button, which loads them. Tap a profile
  to open its [settings](#profile-settings).
- **Wake RT4K** brings it out of standby when it doesn't answer.
- The transfer list shows progress, speed and time left, and can cancel.

Transfers run one at a time; anything you start while one runs waits its
turn. A finished download stays ready to save again for 15 minutes.

## Favorites

![The Favorites tab, shown with a simulated RT4K](favorites.png)

Star a profile in Files, with the star next to its play button or **Add to
favorites** in its menu, and it joins the Favorites tab. Tap a favorite to
load it; the loaded one is marked **Loaded**. A favorite's menu loads it,
opens its settings, shows it in Files, moves it up or down the list, or
removes it, and a removed favorite can be put back with **Undo**.

Favorites are kept in Home Assistant, not on the RT4K, so they are the same in
every browser and stay through restarts. When a profile is renamed or moved in
the panel, its favorite follows it, and when it is deleted, its favorite goes
too. The list holds up to 100 profiles.

The same list is the **Favorite profile** picker on the RT4K's device page, for
dashboards and automations: see [Favorite profile](automations.md#favorite-profile).

## Remote

![The Remote tab, shown with a simulated RT4K](remote.png)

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

The integration reads the screen only while a Remote tab is open and visible: a
closed browser tab, another tab of the panel or the app in the background
stops it. It looks right after each button press and about once a second
otherwise, and it asks about messages after each press. Every press gets the
screen read after it, even when nothing changed, which is how the controls
know a press has landed. Each look is about 4 KB, 0.4 seconds at the default
transfer speed of 115200 baud, so moving the highlight takes about 0.4 seconds
a row. A transfer or a firmware install always goes first, and the menu card
says it is waiting. While the tab is open, the integration holds the serial
line, so the rt4k component waits and the RetroTINK 4K entities in ESPHome
keep their last values. The pickers and the remote entity still work,
between the tab's looks at the screen.

Where each part of this comes from, and what has been tried on a real RT4K, is
in [What has been checked](accuracy.md#remote-tab).

## Screenshots

![The Screenshot card in the Remote tab while a screenshot is read, shown with a simulated RT4K](screenshot.png)

The RT4K can save a picture of its output or its input (firmware 1.99.9 or
newer). Take one with:

- the camera button on the **Screenshot** card in the panel's Remote tab. On a
  phone the camera button sits above the menu, and the picture opens in a
  dialog.
- the **Take screenshot** button on the RT4K's device page, or
- the `rt4k.take_screenshot` action.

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

To take one from a script, or show the last one on a dashboard, see
[Screenshots](automations.md#screenshots) in the automation guide.

## Diagnostics

![The Diagnostics tab on a wide screen, shown with a simulated RT4K](diagnostics.png)

The RT4K's STAT button shows three status pages: the video source, audio
input, FPGA core, HDMI transmitter and microcontroller; the HDMI input
protocol analyzer; and the HDMI output with the TV's EDID. Its DIAG button
shows the diagnostic console, a log of what the RT4K did lately. The
Diagnostics tab reads all four off the screen and lays them out as cards: four
across on a wide screen, two on a medium one, and one under the other on a
phone.

Press **Read status screens** (after the first time, **Read again**). The
integration closes the menu if it is open, opens the status screen with STAT
and turns its pages with an arrow, then presses DIAG, reading the screen after
each press, and closes what it opened. Your TV shows each screen for a moment
while this happens; it takes a few seconds.
Labels and values become rows, like the attributes in Home Assistant's own
dialogs, and the console keeps the RT4K's tags. The copy button on each card
copies its text, for a forum post or a bug report.

The last reading is kept in Home Assistant with the time it was taken and the
firmware it came from, and it goes into the integration's **Download
diagnostics** file.

If something stays on the RT4K's screen that Back doesn't close, as **Enable
Debug OSD** in its OSD/Firmware menu does, the tab shows what is there instead
of pressing STAT and DIAG, and says so. The RT4K has to be on: in standby it
answers nothing, and the tab says that too.

These screens' layout comes from RetroTINK's manual, not yet from a real RT4K;
see [What has been checked](accuracy.md#diagnostics).

## Console

![The Console tab, shown with a simulated RT4K](console.png)

The **Console** tab sends one line to the RT4K's serial console, as a terminal
would, and shows what the RT4K answers. Type a command and press Enter or
**Send**. The up and down arrow keys bring back earlier commands, and the chips
under the log send common ones: `ver`, `prof get`, `input`, `output` and
`snap`. The broom button clears the log. The tab's address is
`/rt4k-files/console`.

Some commands would get in the integration's way, so the console refuses them
and says why: file transfers (`get`, `put`, or anything with `-a`), speed
changes (`baud`), firmware installs (`fwup`) and the screen and font reads
(`osd`, `osd2`, `font`). Use the Files tab, the integration's options, the
firmware update and the Remote tab for those.

Scripts can do the same with the ESPHome `rt4k_command` action: see
[Serial commands](automations.md#serial-commands).

## Profile settings

![The profile editor, shown with a simulated RT4K](editor.png)

Select a `.rt4` file in the **RetroTINK** panel (or **Edit settings** in its menu) to
open it. The integration reads the file over the serial line, decodes it and
shows the settings grouped by the RT4K's own menu pages: input and output,
HDMI output, scaling and cropping, processing and effects (with the mask file),
advanced CRT effects, color correction, black frame insertion, deinterlacer,
HDMI receiver, ADC, sample rate detection, the composite and S-Video decoder,
audio input and OSD.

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

How the settings are decoded, and what isn't known yet, is in
[What has been checked](accuracy.md#profile-settings). Scripts can read and
change settings too: see [Profile settings](automations.md#profile-settings)
in the automation guide.
