# Firmware updates

The RT4K shows up in **Settings > Updates** like any other device, as
**Experimental firmware** with the newest build on RetroTINK's
[experimental firmware page](https://retrotink-llc.github.io/firmware/4k-experimental.html),
or, if you choose release builds in the options, as **Release firmware** with
the newest build on its
[release firmware page](https://retrotink-llc.github.io/firmware/4k.html).

![The firmware update dialog, shown with a simulated RT4K](update.png)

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
- **Installed version**: the Firmware sensor of the rt4k component on the
  ESP32, which reads it with `ver`. Without the component, it is asked from
  the RT4K once after Home Assistant starts and again when a new build
  appears, and refreshed by every session. If the RT4K does not answer, the
  last version it reported is shown.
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
   40 seconds (its LED turns pink, then blue), then comes back on at its
   resting speed: 9600 baud on the HD-15 pins, 2,000,000 over USB.
   It restarts straight after answering, so if its answer is lost the
   integration carries on waiting rather than reporting a failure.
6. Waits, then asks for the version every 5 seconds until the new build
   answers. After 2.5 minutes without an answer it sends a wake; after 5
   minutes it gives up and says what the LED means.

The copy takes most of the time: roughly 10 minutes for a 4K Pro at 115,200
baud, under 3 minutes at 500,000 (see [Options](setup.md#options)). Progress shows in
the update dialog and in the panel's transfer list, where the download and copy
can be canceled; once the RT4K starts installing it cannot. Other transfers
wait while an install runs, and so does the rt4k component, whose entities
hold their last values until the RT4K is back. Profiles and every other file
on the card are kept, and older firmware files are not deleted.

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

What has been tried on a real RT4K is in
[What has been checked](accuracy.md#firmware-updates).
