# Upgrading from rt4k_hd15

Before version 0.8.0 this integration was called RetroTINK 4K HD-15, with the
domain `rt4k_hd15`, and lived in the repository runzaring/rt4k-hd15. Version
0.8.0 renamed it to RetroTINK, with the domain `rt4k`, in runzaring/rt4k-ha,
and moved power, the remote's buttons, the input, the output resolution and
the loaded profile into the rt4k ESPHome component on the ESP32. Upgrading
touches both the ESP32 and the integration, in either order. Until both are
done, the parts that need the other one stay unavailable, and files, the
profile editor and firmware installs keep working throughout.

## The ESP32

If the ESP32's configuration came from one of the ready-made files in
[`esphome/`](../esphome/), replace it with the new version of the same file
and install it. The device name, the secrets and the serial port's name are
unchanged, so Home Assistant keeps the device, and ESPHome adds a RetroTINK 4K
device under it with the component's entities.

A configuration of your own needs the component added, as
[Setting up](setup.md#adding-the-component-to-another-configuration) shows.
Take out anything in it that talked to the RT4K by itself, such as polling,
keepalives or scripts that pressed buttons. The component does that now, and
two writers on one line garble each other.

## The integration

HACS follows the renamed repository, so 0.8.0 arrives as an ordinary update.
It installs the new integration in `custom_components/rt4k` and leaves the
old `custom_components/rt4k_hd15` folder where it was, so after the restart
the old version is still running and the new one isn't set up yet. Without
HACS, copy `custom_components/rt4k` next to the old folder and restart.

Then add RetroTINK under Settings > Devices & services > Add integration.
While an rt4k_hd15 entry exists, the first screen offers **Move the earlier
setup over** or **Set up another RetroTINK**. Moving keeps the entry's name,
serial port, options, favorites, status screens and last screenshot, and the
remote, media player, profile pickers, screenshot button and picture, and
firmware update keep their entity IDs, names, areas and history. The old entry
is then removed. Its input and output pickers and its loaded profile sensor go
with it, since the component's entities replace them, and so does the poll
interval option, since the component keeps the state now.

Once no rt4k_hd15 entry is left, Repairs offers to delete the old folder,
after checking that it holds this integration's earlier version, and Home
Assistant then needs one more restart.

## Automations

Actions move from `rt4k_hd15.` to `rt4k.`, apart from three that the
component took over, and the entities that moved to ESPHome have new entity
IDs.

| Before | Now |
|---|---|
| `rt4k_hd15.list_files`, `download`, `upload`, `delete`, `move`, `create_folder`, `get_profile_settings`, `set_profile_settings` and `take_screenshot` | The same names under `rt4k.` |
| `rt4k_hd15.load_profile` | `esphome.<esp>_rt4k_load_profile`, the Profile picker, or `media_player.play_media` |
| `rt4k_hd15.wake` | `switch.turn_on` on the Power switch, or `remote.turn_on` |
| `rt4k_hd15.send_serial_command` | `esphome.<esp>_rt4k_command`, whose answer has `lines` where the old one had `reply` |
| `select.<rt4k>_input` | `select.retrotink_4k_input` |
| `select.<rt4k>_output_resolution` | `select.retrotink_4k_output_resolution` |
| `sensor.<rt4k>_loaded_profile` | `sensor.retrotink_4k_loaded_profile`, which holds the profile's path under `/profile` |

Here `<esp>` is the ESP32's name with dashes as underscores (`rt4k_hd15` for
the ready-made files), `<rt4k>` is the entity name your RT4K had, such as
`retrotink_4k_pro`, and `retrotink_4k` is the RetroTINK 4K device from
ESPHome. The [automation guide](automations.md) covers each of them.
