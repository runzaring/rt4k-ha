# Connect the RetroTINK 4K to the AUX-2 over USB

The RetroTINK 4K's USB-C port is its power input and also a serial port. Behind it is an FTDI FT232R that speaks the same text and file-transfer protocol as the HD-15 serial pins, at up to 2,000,000 baud. The Home Assistant Connect AUX-2 has a USB host port, and with a custom ESPHome build it can run the rt4k ESPHome component on that link. The component gives Home Assistant the RT4K's power, input, output resolution, loaded profile and remote buttons as a RetroTINK 4K device under the AUX-2. It also passes the link on as a serial proxy named RT4K USB, which the RetroTINK integration uses for the SD card's files, the profile editor, screenshots and firmware updates.

Power is the complication. The RT4K needs 5 V at 2 A or more, and the whole AUX-2 runs on a 5 V, 2 A input, so its USB port can't power the RT4K. The RT4K stays on its own power supply, and a splitter sends only the data lines to the AUX-2.

## The splitter

The splitter should keep 5 V off its data side. The [8086 Consultancy USB-C/PWR Splitter](https://www.pishop.us/product/usb-c-pwr-splitter/) does: it's a small board with three USB-C sockets, DATA/POWER for the RT4K, POWER for the RT4K's supply and DATA for the AUX-2, and its DATA socket carries only D+, D- and ground. [Waveshare](https://www.waveshare.com/usb-c-power-splitter.htm) and [Geekworm](https://geekworm.com/products/usb-pwr-splitter) sell the same kind of board, labelled DEVICE, POWER and PC on the Waveshare and RPI4, PWR and USB on the Geekworm. Any of them also needs a short USB-C cable to the RT4K and a USB-C to USB-A cable to the AUX-2.

USB-C "OTG adapters with charging" won't work. They're wired for a phone acting as the USB host, and here the RT4K is the device.

A splitter whose data side isn't documented is easy to test. Connect it to the RT4K and plug only its data side into the RT4K's power supply. If the RT4K stays off, the data side carries no power. If it turns on, 5 V passes through. That can still work, because the AUX-2 firmware below switches off the power on its USB-A port, but don't connect that splitter to the AUX-2 until the firmware is installed.

## AUX-2 firmware

The AUX-2 ships with signed firmware that only accepts updates from Nabu Casa, so running your own build takes one install over USB-C. After that, installs go over the network as usual.

Open ESPHome Device Builder (2026.11.3 or newer), find the AUX-2 among the discovered devices and select **Take control**. Replace its YAML with the config below, keeping the `name:`, API `key:` and `wifi:` lines Device Builder generated. The config pulls in Nabu Casa's own package, so everything else the AUX-2 does keeps working. The rt4k component comes from the RetroTINK integration's repository, and Device Builder fetches its newest copy every time it installs.

```yaml
# Home Assistant Connect AUX-2 with the RetroTINK 4K on its USB-A port.
# ESPHome 2026.11.3 or newer.
#
# Everything the AUX-2 normally does comes from Nabu Casa's package below. The
# rest adds the RT4K: its USB serial port as a serial proxy for the RetroTINK
# integration (SD card files, the profile editor, screenshots and
# firmware installs), and the rt4k component for power, input, output
# resolution, loaded profile and the remote's buttons.

substitutions:
  name: connect-aux-2-xxxxxx              # keep the name Device Builder gave yours
  friendly_name: Home Assistant Connect AUX-2

packages:
  NabuCasa.aux-2: github://NabuCasa/aux-2/packages/aux-2.yaml@main

esphome:
  name: ${name}
  name_add_mac_suffix: false
  friendly_name: ${friendly_name}
  # The serial proxy's tap, which the rt4k component uses, is in 2026.11.3
  min_version: 2026.11.3
  # The RT4K's entities sit on their own device in Home Assistant, under the AUX-2
  devices:
    - id: retrotink
      name: RetroTINK 4K
      relation: via

api:
  encryption:
    key: PUT-YOUR-KEY-HERE                # keep the key Device Builder made

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password

# The rt4k component, from the repository's release branch. ESPHome fetches the
# newest copy each time it builds, so installing again after an update of the
# RetroTINK integration picks up the matching component.
external_components:
  - source: github://runzaring/rt4k-ha@release
    components: [rt4k]
    refresh: always

# --- RetroTINK 4K on the USB-A port ------------------------------------------
# The RT4K's USB serial chip is an FTDI FT232R (USB id 0403:6001).
usb_uart:
  - id: usb_uart_rt4k
    type: FT232
    channels:
      - id: uch_rt4k
        baud_rate: 2000000                # the RT4K's USB speed; Home Assistant sets it per session
        buffer_size: 8192                 # room for whole file-transfer frames

# Shows up in Home Assistant as the "RT4K USB" serial port
serial_proxy:
  - id: rt4k_usb_proxy
    name: RT4K USB
    uart_id: uch_rt4k
    port_type: USB_SERIAL

rt4k:
  id: tink
  uart_id: uch_rt4k
  serial_proxy_id: rt4k_usb_proxy
  device_id: retrotink
  model: rt4k            # rt4k (4K Pro), rt4k_ce or rt6x_ce: sets the input and output lists
  poll_interval: 2s

# The RT4K runs on its own supply through the splitter, so the AUX-2 keeps
# the power on its USB-A port switched off.
switch:
  - id: !extend usb_device_power_switch
    restore_mode: ALWAYS_OFF
```

For the first install, take the AUX-2 off its PoE or USB-C power (it runs from one source at a time), connect its USB-C port to your computer, and choose **Install** > **Plug into this computer** in Chrome or Edge. If that option is greyed out, Home Assistant isn't open over HTTPS: use **Manual download** in factory format instead and flash the file from [web.esphome.io](https://web.esphome.io). Put the AUX-2 back on its normal power afterwards. Home Assistant may ask for the encryption key, which is the `key:` value in the YAML. An AUX-2 that already runs a Device Builder build can skip the cable and install wirelessly.

Device Builder warns that NVS encryption burns a key into eFuse. That comes from Nabu Casa's package, and their factory firmware uses the same setting.

With your own build installed, Nabu Casa's firmware updates stop arriving through Home Assistant. Reinstalling from Device Builder picks up the latest version of their package from GitHub, and their [web installer](https://support.nabucasa.com/hc/en-us/articles/40527754954653) restores the factory firmware. Disconnect the RT4K's data cable before restoring it, because the factory firmware turns the USB-A port's power back on.

## Wiring

Once the AUX-2 runs the new firmware, connect the splitter's device socket (DATA/POWER on the 8086 board) to the RT4K with the short USB-C cable, the RT4K's power supply to the POWER socket, and the DATA socket to the AUX-2's USB-A port. Keep the cables on the power side short and don't use extensions. The RT4K needs at least 4.75 V at its jack, and the splitter adds a little resistance.

The HD-15 serial pins aren't involved, so an SVS switch or anything else connected there can stay. The AUX-2's USB-A port does belong to the RT4K from here on, so it can't host a ZWA-2, ZBT-2 or other stick at the same time.

## Home Assistant

The AUX-2's entry in the ESPHome integration now has a RetroTINK 4K device under it, with a Power switch, Input and Output resolution pickers, the loaded profile, the firmware version and buttons for the remote's menu, arrow, OK, back and twelve profile keys. These need nothing else installed. Buttons for the rest of the remote's keys are there too, disabled until they're turned on in the entity settings.

The RetroTINK integration installs through HACS, as a custom repository of the Integration type: <https://github.com/runzaring/rt4k-ha>. After Home Assistant restarts, add it from **Settings** > **Devices & services** > **Add integration**. Its list of serial proxies covers every ESPHome device that runs the rt4k component, which on the AUX-2 includes its own ports, such as RS-232 Port 1 and USB Zigbee. **RT4K USB** comes first and is already selected. The RT4K has to be on, not in standby, for the connection test. If the integration already runs on another port, open its entry's menu and use **Reconfigure** to move it to RT4K USB.

On RT4K USB the integration keeps the RT4K at 2,000,000 baud, its USB speed, and transfers files at that speed too, including for an entry moved over from the HD-15 port.

To check the link, open **RetroTINK** in the sidebar. The RT4K should show as connected at 2,000,000 baud with its SD card's folders listed, and downloading a profile from its menu runs a full file transfer.

## Troubleshooting

If adding the integration stops at a message that no ESPHome device with the rt4k component is connected, or RT4K USB isn't in its list, the install didn't finish or Home Assistant hasn't picked up the new firmware yet. Reloading the AUX-2 under **Settings** > **Devices & services** > **ESPHome** fixes the second case.

If the RetroTINK 4K device shows the power off while the RT4K is on, or the panel says the RT4K did not answer, the AUX-2 isn't reaching it. Check the data cable and which splitter socket it's in, then select **Try again** in the panel, which tries every speed. The AUX-2's logs in Device Builder show whether it sees the RT4K at all: replug the data cable and look for `Found FTDI type R chip based device`.

If transfers keep retrying or failing, set **Speed while working** to 1000000. RT4K firmware 1.75 to 1.86 drops data during file transfers at 2,000,000 baud, as measured by [party-line](https://github.com/JudoChinX/party-line). If 1000000 still fails, try 500000.

Occasional failures can also come from traffic on the HD-15 port. The RT4K handles one command at a time, so an SVS switch's keepalives or a controller that polls it can stall a transfer. The integration retries failed blocks by itself. If it keeps happening, pause that traffic while transfers run.

If the RT4K restarts by itself, its supply voltage is probably sagging below 4.75 V. Plug its supply straight into the splitter and shorten the cables on that side.

The rt4k component and the RetroTINK integration are released together. When a repair in Home Assistant asks to update the rt4k component, installing the AUX-2's configuration again from Device Builder fetches the matching one. When it asks to update the RetroTINK integration, the update is in HACS.

## The RS-232 and Grove ports

Neither suits the RT4K. The RS-232 ports swing ±5 V and the RT4K's HD-15 serial pins use 3.3 V logic, so a direct connection can damage the RT4K. A MAX3232 module with its own 3.3 V supply would fix the levels, but the result is a slower link than USB. The Grove port is wired for I²C at 5 V logic, through a level shifter with 5.1 kΩ pull-ups to 5 V, which would hold the RT4K's 3.3 V pins at 5 V. Both would also share the RT4K's one HD-15 receive pin, pin 15, with anything already using it.

## References

The AUX-2 details come from Nabu Casa's [specifications](https://support.nabucasa.com/hc/en-us/articles/40528929207453) and [serial ports](https://support.nabucasa.com/hc/en-us/articles/40528797748125) pages, its [ESPHome package](https://github.com/NabuCasa/aux-2/blob/main/packages/aux-2.yaml), the [ESPHome device page](https://devices.esphome.io/devices/Home-Assistant-Connect-AUX-2) and the [launch post](https://www.home-assistant.io/blog/2026/11/11/no-device-left-behind-home-assistant-connect-aux-2/). The RT4K's power and serial details come from the [ConsoleMods wiki](https://consolemods.org/wiki/AV:RetroTINK-4K), and the USB serial side from ESPHome's [USB UART docs](https://esphome.io/components/usb_uart/).

The rt4k component and the RetroTINK integration are developed at [github.com/runzaring/rt4k-ha](https://github.com/runzaring/rt4k-ha), which is also the place to report problems.
