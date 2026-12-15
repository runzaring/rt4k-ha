# Troubleshooting

If adding the integration stops at a message that no ESPHome device with the
rt4k component is connected, the ESP32 doesn't run the component yet, or Home
Assistant hasn't seen its new entities. Install the ESP32's configuration from
the [ready-made files](../esphome/) or add the component to your own (see
[Setting up](setup.md#the-esphome-device)), then reload the ESP32 under
Settings > Devices & services > ESPHome if it still isn't listed.

If Home Assistant raises a repair saying the rt4k component is missing, too old
or too new, the remote, the media player and the profile pickers stay
unavailable until it is fixed, while files, the profile editor, screenshots
and firmware installs keep working. A component that is too old needs the
ESP32's configuration installed again from the ESPHome Device Builder, which
fetches the matching component. When the integration is the older one,
update RetroTINK in HACS.

If the RT4K doesn't answer, it is off, in standby, or not wired right. The
Power switch on the RetroTINK 4K device shows off then, and the panel offers
**Wake RT4K**. Check that TX and RX are not swapped (RT4K TX is pin 12) and
that both pull-ups are in place. **Try again** in the panel searches every
speed, which finds an RT4K that another tool left at an unusual one, and the
component does the same on its own every so often while the RT4K stays
silent.

If the panel shows a port error, the ESP32 is offline or Home Assistant lost
its connection to it. Check the ESP32's device under Settings > Devices &
services > ESPHome.

If transfers fail or keep retrying at higher speeds, lower **Speed while
working**, shorten the HD-15 cable, or use 2.2 kΩ (not larger) pull-ups.

If the integration says the RT4K has no file commands, update it to 1.75.0 or
newer from the experimental firmware channel.

If a firmware update stops, its message says at which step. Until the RT4K
starts installing, nothing on it has changed, and files already copied stay
on the card, so pressing **Update** again skips the copy. If it stops
answering while it installs, look at its LED: pink or blue means it is still
installing, and a red blink means the install failed and you can try again.

If Diagnostics says something stayed on the screen, a menu or a status screen
is held open, often by **Enable Debug OSD** in the RT4K's OSD/Firmware menu.
Turn that off, or close the screen with the remote, and read again. If it says
a screen did not close, press Back (or DIAG) on the RT4K's remote. A reading
presses only STAT, DIAG and Back.

If the RetroTINK 4K entities in ESPHome stop changing for a while, the
integration is holding the serial line, and File transfer in progress is on.
The component waits meanwhile, and catches up about a second after the
integration lets go. That happens once the panel has been idle for the time
set in the options, 20 seconds by default, or right away with **Release
serial port** in the panel's menu.

If a remote press, a profile load or an input change takes a long time to go
through, a transfer or a firmware install is probably running, and controls
wait for it to finish. A press sent during a 513 KB download at 115,200 baud
took 42 seconds.

If the log says the RetroTINK panel still belongs to the earlier rt4k_hd15
integration, an rt4k_hd15 entry from before 0.8.0 is still set up. Add
RetroTINK again and move it over, as
[Upgrading from rt4k_hd15](upgrading.md) describes, then reload RetroTINK.

For a bug report, the integration's menu offers **Download diagnostics**,
which includes the last status reading. Debug logging for
`custom_components.rt4k` shows every line the RT4K sent while the integration
held the line, and the ESP32's log in ESPHome shows the component's side.

## Good to know

Files the RT4K writes, including files uploaded over serial, are dated
January 1, 2020, because the RT4K has no clock, so the panel leaves that date
out. Other dates are shown as the card stores them.

Transfers run one at a time; anything you start while one runs waits in the
transfer list. A finished download stays ready to save again for 15 minutes.

In the Home Assistant apps, a download that takes more than a few seconds to
read from the RT4K ends with a toast, "*name* is ready", whose **Save**
button saves the file (on Android, to Downloads). The download arrow on the
finished transfer saves it again for 15 minutes.

In the Home Assistant iPhone app (downloads need iOS 17 or newer), a
download opens a sheet that shows spaces in the name as `%20`; the file
itself keeps its real name. The app deletes its copy when the sheet closes,
so save it first with the button that carries the file's name (Save to
Files).

Very large folders list slowly at 9600 baud. The integration switches to the
transfer speed as soon as a session opens, so this only matters if the RT4K
refuses the faster speed (the panel shows a warning when it does).

While a session is open the integration holds the serial port. Use **Release
serial port** in the panel's menu, or wait for the idle timeout, to hand the
line back to the component sooner. An open Remote tab keeps the session open,
since it reads the screen every second, so close the tab first.

Turning the RT4K on loads its start-up profile. To start on another one, send
`[power_on, prof3]` (or the button you want) instead of turning it on.
