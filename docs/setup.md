# Setting up

This page covers the requirements, the wiring, the ESPHome device, the
integration and its options. The [README](../README.md) has the short
version. For a Home Assistant Connect AUX-2 on the RT4K's USB port instead of
an ESP32 on its HD-15 pins, see [Connecting over USB with an AUX-2](aux-2.md),
then come back here for the integration.

## Requirements

The RT4K, a 4K Pro or 4K CE, needs firmware 1.75.0 or newer from the
experimental channel. Older firmware answers on serial but has no file
commands, and the integration says so when you add it. Installing firmware
updates over serial needs a build with the RT4K's serial installer, and
1.87.0 is the oldest known to have it. The loaded profile, input and output
need firmware that answers `prof get`, `input` and `output`, which 1.99.21 and
later do. On firmware that doesn't, those entities stay unknown and the rest
works.

Home Assistant needs to be 2026.12 or newer (tested on 2026.12.2), and ESPHome
2026.11.3 or newer (tested on 2026.11.3), on an ESP32 or ESP32-S3 board. The
wiring takes an HD-15 (VGA) male plug or breakout, two 2.2 kΩ resistors and a
few wires.

## Wiring

| HD-15 pin | RT4K signal | ESP32 DevKitC | ESP32-S3-DevKitC-1 |
|---|---|---|---|
| 12 | RT4K TX (open drain) | GPIO16 (RX) | GPIO18 (RX) |
| 15 | RT4K RX | GPIO17 (TX) | GPIO17 (TX) |
| 10 (or 5) | ground | GND | GND |

Each of the two signal pins, the ESP32 RX and TX GPIOs above, also needs a
2.2 kΩ resistor to the ESP32's 3V3 pin. The RT4K's transmit line only pulls
low, so without them the line never goes high. Leave pin 9 unconnected: on
VGA-style ports it is the 5 V line, not a ground. Keep the HD-15 cable short,
under a meter, which matters more at higher speeds, and power the ESP32 from
its own USB supply.

The ESP32 drives its TX pin open drain as well, so the wiring is safe to share
with a VGA source on the same port.

## The ESPHome device

The ready-made configurations are in [`esphome/`](../esphome/):
[`rt4k-hd15-esp32.yaml`](../esphome/rt4k-hd15-esp32.yaml) for a classic ESP32
DevKitC (ESP32-WROOM-32), and
[`rt4k-hd15-esp32s3.yaml`](../esphome/rt4k-hd15-esp32s3.yaml) for an
ESP32-S3-DevKitC-1. In the ESPHome Device Builder, create a device and
replace its YAML with one of them. They use four secrets, which go under
Secrets at the top right: `wifi_ssid`, `wifi_password`, `rt4k_hd15_api_key`
and `rt4k_hd15_fallback_password`. The API key is 32 random bytes in base64,
and [`esphome/secrets.yaml.example`](../esphome/secrets.yaml.example) shows
the format and how to make one. The first install goes over USB, and Home
Assistant then discovers the device and asks for the same API key.

The configurations fetch the rt4k component from this repository's `release`
branch each time ESPHome builds them, so installing again after an update of
the integration picks up the matching component. In Home Assistant, the
ESPHome integration shows two devices: the ESP32 itself, named RT4K HD-15,
and a RetroTINK 4K device under it with the component's entities, which the
[automation guide](automations.md#entities) lists. These work on their own,
before the RetroTINK integration is installed. The serial line also shows up
as a serial port named **RT4K HD-15**, which the integration opens for files.

### The component's settings

The `rt4k:` block takes these settings. The first three are required, and
the rest have defaults.

| Setting | Default | What it does |
|---|---|---|
| `uart_id` | | The UART wired to the RT4K. |
| `serial_proxy_id` | | The serial proxy on that UART, which the integration opens. |
| `device_id` | | The device under `esphome: devices:` that holds the RT4K's entities. |
| `model` | `rt4k` | `rt4k` for a 4K Pro, `rt4k_ce` for a 4K CE or `rt6x_ce` for a 6X CE. It sets the input and output lists. |
| `poll_interval` | 2 s | How often the component asks the RT4K for its loaded profile, input and output. 500 ms at the least. |
| `svs_keepalive` | 0 s (off) | For SVS setups: after an SVS load, repeats `SVS CURRENT INPUT` this often, as the RT4K's SVS mode expects. |
| `scan_speeds` | on | While the RT4K stays silent, also tries the other line speeds now and then, which finds an RT4K that another tool left at an unusual speed. |
| `home_assistant_actions` | on | Offers the four `rt4k_*` actions to Home Assistant. |
| `remote_buttons` | on | Adds a button entity for each of the remote's keys. |

### Adding the component to another configuration

An ESP that already does other things, such as one that also switches
consoles, can carry the RT4K too. Its configuration needs a UART on the
RT4K's line, a serial proxy on that UART, the RetroTINK 4K device and the
component. These are the parts the ready-made files add, with the classic
ESP32's pins:

```yaml
esphome:
  # with the device's own name and settings
  min_version: 2026.11.3
  devices:
    - id: retrotink
      name: RetroTINK 4K
      relation: via

external_components:
  - source: github://runzaring/rt4k-ha@release
    components: [rt4k]
    refresh: always

uart:
  - id: rt4k_uart
    tx_pin:
      number: GPIO17
      mode:
        output: true
        open_drain: true
    rx_pin:
      number: GPIO16
      mode:
        input: true
        pullup: true
    baud_rate: 9600
    rx_buffer_size: 8192
    tx_buffer_size: 4096

serial_proxy:
  - id: rt4k_serial_proxy
    name: RT4K HD-15
    uart_id: rt4k_uart
    port_type: TTL

rt4k:
  uart_id: rt4k_uart
  serial_proxy_id: rt4k_serial_proxy
  device_id: retrotink
```

Nothing else on the ESP should write to that UART. The component does the
polling, button presses and SVS keepalives that a hand-written configuration
would, and two writers on one line garble each other. For transfer speeds
above 115,200 baud, the ready-made files also set `loop_interval: 4ms` under
`esphome:`, because the serial proxy forwards at most 256 bytes per pass of
the main loop.

## Installing the integration

With HACS, open HACS's menu (the three dots) and choose **Custom
repositories**. Add `https://github.com/runzaring/rt4k-ha` with the type
**Integration**, then find **RetroTINK** in HACS, download it and restart Home
Assistant. Without HACS, copy `custom_components/rt4k` into the
`custom_components` folder of your Home Assistant configuration, over a Samba
share or SSH for example, and restart.

## Adding the RT4K

Under **Settings > Devices & services > Add integration**, search for
**RetroTINK** and pick the serial port named **RT4K HD-15**. The list only
holds the serial ports of ESPHome devices that run the rt4k component, and
ports named RT4K or RetroTINK come first. With the RT4K switched on, the
integration looks for it at every speed and reads its model and firmware.
**Add without testing the connection** skips that while the RT4K is off.

If an rt4k_hd15 setup from before version 0.8.0 is still there, the first
screen offers to move it over instead; see
[Upgrading from rt4k_hd15](upgrading.md).

**RetroTINK** then appears in the sidebar for administrators. The
integration's entities sit on a device of their own, named for the model
(RetroTINK 4K Pro, for example), which shows as connected via the RetroTINK
4K device from ESPHome.

## Options

Open the integration's **Configure** button. The options come in four
groups: Serial link, Profile picker, Firmware updates and Screenshots.

| Option | Default | What it does |
|---|---|---|
| Speed while working | 115,200 baud on the HD-15 pins, 2,000,000 over USB | The speed each session asks the RT4K for. On the HD-15 pins, 500,000 is about three to four times faster on a short cable; if transfers fail, go back to 115,200. Over USB, keep 2,000,000. |
| Return the RT4K to its resting speed afterward | on | When the port is released, puts the RT4K back at 9600 baud on the HD-15 pins, or 2,000,000 over USB. The rt4k component and any SVS switch on the HD-15 pins expect it there, so keep this on. |
| Release the port after this long idle | 20 s | Idle time before the integration lets go of the serial port. The component waits while the integration holds it, so a short time keeps the ESPHome entities current. |
| The profile picker offers | the remote's number buttons | The profiles assigned to the remote's buttons 1 to 12, or every profile in a folder. |
| Folder for the profile picker | `/profile` | With the folder choice: `/profile` or a folder inside it. |
| Include its subfolders | off | With the folder choice: also the profiles in subfolders, up to 500. The full SD card pack holds thousands, so point it at a folder of your own. |
| Follow | experimental builds | Which firmware page the firmware update follows: experimental builds (the newest), or release builds only. See [Firmware updates](firmware-updates.md). |
| The screenshot button takes a picture of | the output | The output (what the TV shows) or the input (what the RT4K receives), for the button entity and the action. The panel has its own choice. |

Measured through a real ESPHome serial proxy (on a PC, with a simulated RT4K),
transfers run at about 10 KB/s at 115,200 baud and about 39 KB/s at 500,000
baud. A 23 KB profile takes about 2 seconds at 115,200. Expect a little less
over Wi-Fi.
