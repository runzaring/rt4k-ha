"""Config flow for RetroTINK.

The RT4K is reached through an ESPHome serial proxy on an ESP that also runs
the rt4k ESPHome component, so the flow offers the serial proxies of ESPHome
devices that have the component. Where entries of the integration's earlier
name, rt4k_hd15, are still set up, it first offers to move one over.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from yarl import URL

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .client import (
    DEFAULT_BAUD,
    SUPPORTED_BAUDS,
    USB_BAUD,
    RT4KConnectionError,
    RT4KError,
    RT4KNoResponse,
    VersionInfo,
    normalize_path,
)
from .component import esphome_entry_id, find_component, is_usb_proxy
from .const import (
    CONF_FIRMWARE_CHANNEL,
    CONF_IDLE_CLOSE,
    CONF_PROFILE_FOLDER,
    CONF_PROFILE_SOURCE,
    CONF_PROFILE_SUBFOLDERS,
    CONF_RESTORE_BAUD,
    CONF_SCREENSHOT_SOURCE,
    CONF_SKIP_CHECK,
    CONF_TRANSFER_BAUD,
    DEFAULT_FIRMWARE_CHANNEL,
    DEFAULT_IDLE_CLOSE,
    DEFAULT_PROFILE_FOLDER,
    DEFAULT_PROFILE_SOURCE,
    DEFAULT_PROFILE_SUBFOLDERS,
    DEFAULT_RESTORE_BAUD,
    DEFAULT_SCREENSHOT_SOURCE,
    DEFAULT_TRANSFER_BAUD,
    DOMAIN,
    FIRMWARE_CHANNELS,
    MODEL_NAMES,
    SETUP_DOCS_URL,
    SHOT_SOURCES,
    SOURCE_BUTTONS,
    SOURCE_FOLDER,
)
from .earlier import CONF_MOVED_FROM, earlier_entries, earlier_label, moved_options
from .link import SerialLink
from .manager import RT4KManager

_LOGGER = logging.getLogger(__name__)

DEFAULT_OPTIONS = {
    CONF_TRANSFER_BAUD: DEFAULT_TRANSFER_BAUD,
    CONF_RESTORE_BAUD: DEFAULT_RESTORE_BAUD,
    CONF_IDLE_CLOSE: DEFAULT_IDLE_CLOSE,
    CONF_PROFILE_SOURCE: DEFAULT_PROFILE_SOURCE,
    CONF_PROFILE_FOLDER: DEFAULT_PROFILE_FOLDER,
    CONF_PROFILE_SUBFOLDERS: DEFAULT_PROFILE_SUBFOLDERS,
    CONF_FIRMWARE_CHANNEL: DEFAULT_FIRMWARE_CHANNEL,
    CONF_SCREENSHOT_SOURCE: DEFAULT_SCREENSHOT_SOURCE,
}

# The options form's sections, and the options in each
SECTION_SERIAL = "serial"
SECTION_PROFILES = "profile_picker"
SECTION_FIRMWARE = "firmware"
SECTION_SCREENSHOTS = "screenshots"
SECTIONS = {
    SECTION_SERIAL: (CONF_TRANSFER_BAUD, CONF_RESTORE_BAUD, CONF_IDLE_CLOSE),
    SECTION_PROFILES: (CONF_PROFILE_SOURCE, CONF_PROFILE_FOLDER, CONF_PROFILE_SUBFOLDERS),
    SECTION_FIRMWARE: (CONF_FIRMWARE_CHANNEL,),
    SECTION_SCREENSHOTS: (CONF_SCREENSHOT_SOURCE,),
}


def _profile_folder(text: str) -> str | None:
    """The folder as kept: /profile or a folder inside it; None if it is neither."""
    try:
        folder = normalize_path(text or DEFAULT_PROFILE_FOLDER)
    except ValueError:
        return None
    low = folder.lower()
    if low != "/profile" and not low.startswith("/profile/"):
        return None
    return folder


async def async_probe(url: str, home: int = DEFAULT_BAUD) -> VersionInfo:
    """Open the port, find the RT4K at any speed, leave it at its resting speed and close.

    home is that speed: 9600 on the HD-15 pins, 2,000,000 on USB.
    """
    link = SerialLink(url)
    client = await link.open(home)
    try:
        info = await client.detect(list(dict.fromkeys([home, *SUPPORTED_BAUDS])))
        if link.baudrate != home:
            try:
                await client.set_speed(home)
            except RT4KError:
                pass
        return info
    finally:
        await link.close()


def _new_options(hass: HomeAssistant, device: str) -> dict[str, Any]:
    """Options for a new entry: on USB the RT4K stays at its own 2,000,000 baud."""
    options = dict(DEFAULT_OPTIONS)
    if is_usb_proxy(hass, device):
        options[CONF_TRANSFER_BAUD] = USB_BAUD
    return options


def _named_for_rt4k(name: str) -> bool:
    low = name.lower()
    return "rt4k" in low or "retrotink" in low


async def async_component_ports(hass: HomeAssistant) -> list[SelectOptionDict]:
    """The serial proxies of ESPHome devices that also have the rt4k component.

    An ESP can carry other proxies too (the AUX-2 has four of its own), so the
    ones named for the RT4K come first, and the form picks the first.
    """
    try:
        from homeassistant.components.usb import async_scan_serial_ports  # noqa: PLC0415
    except ImportError:  # pragma: no cover - usb is a dependency
        return []
    named: list[SelectOptionDict] = []
    others: list[SelectOptionDict] = []
    seen: set[str] = set()
    for port in await async_scan_serial_ports(hass):
        url = str(port.device)
        entry_id = esphome_entry_id(url)
        if entry_id is None or url in seen or find_component(hass, entry_id) is None:
            continue
        seen.add(url)
        esphome_entry = hass.config_entries.async_get_entry(entry_id)
        device = esphome_entry.title if esphome_entry is not None else "ESPHome"
        name = URL(url).query.get("port_name") or getattr(port, "description", None) or url
        option = SelectOptionDict(value=url, label=f"{device}: {name}")
        (named if _named_for_rt4k(str(name)) else others).append(option)
    return named + others


def _port_schema(ports: list[SelectOptionDict]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_DEVICE): SelectSelector(
                SelectSelectorConfig(options=ports, mode=SelectSelectorMode.LIST)
            ),
            vol.Optional(CONF_SKIP_CHECK, default=False): BooleanSelector(),
        }
    )


async def _check(
    hass: HomeAssistant, device: str, skip: bool
) -> tuple[dict[str, str], dict[str, str], VersionInfo | None]:
    errors: dict[str, str] = {}
    placeholders: dict[str, str] = {"error": "", "firmware": ""}
    if skip:
        return errors, placeholders, None
    try:
        info = await async_probe(device, USB_BAUD if is_usb_proxy(hass, device) else DEFAULT_BAUD)
    except RT4KConnectionError as err:
        errors["base"] = "cannot_open"
        placeholders["error"] = str(err)
        return errors, placeholders, None
    except RT4KNoResponse:
        errors["base"] = "no_reply"
        return errors, placeholders, None
    except RT4KError as err:
        errors["base"] = "unknown_reply"
        placeholders["error"] = str(err)
        return errors, placeholders, None
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error while testing %s", device.split("?", 1)[0])
        errors["base"] = "unknown"
        return errors, placeholders, None
    if not info.supports_files:
        errors["base"] = "old_firmware"
        placeholders["firmware"] = info.firmware
    return errors, placeholders, info


class RT4KConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick the serial proxy that reaches the RT4K, on an ESP with the rt4k component."""

    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Offer to move an rt4k_hd15 entry over, when one is set up; else pick the port."""
        if earlier_entries(self.hass):
            return self.async_show_menu(step_id="user", menu_options=["move", "port"])
        return await self.async_step_port()

    async def async_step_move(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Move an entry of the earlier rt4k_hd15 integration over, with its settings."""
        earlier = {entry.entry_id: entry for entry in earlier_entries(self.hass)}
        if not earlier:
            return self.async_abort(reason="nothing_to_move")
        if user_input is not None and (old := earlier.get(user_input[CONF_MOVED_FROM])):
            device = str(old.data.get(CONF_DEVICE, ""))
            self._async_abort_entries_match({CONF_DEVICE: device})
            return self.async_create_entry(
                title=old.title,
                data={CONF_DEVICE: device, CONF_MOVED_FROM: old.entry_id},
                options=moved_options(old, _new_options(self.hass, device)),
            )
        choices = [
            SelectOptionDict(value=entry_id, label=earlier_label(entry))
            for entry_id, entry in earlier.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_MOVED_FROM, default=choices[0]["value"]): SelectSelector(
                    SelectSelectorConfig(options=choices, mode=SelectSelectorMode.LIST)
                ),
            }
        )
        return self.async_show_form(step_id="move", data_schema=schema)

    async def async_step_port(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the port and test it."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"error": "", "firmware": ""}
        ports = await async_component_ports(self.hass)
        if not ports:
            return self.async_abort(
                reason="no_component", description_placeholders={"url": SETUP_DOCS_URL}
            )
        if user_input is not None:
            device = user_input[CONF_DEVICE].strip()
            self._async_abort_entries_match({CONF_DEVICE: device})
            errors, placeholders, info = await _check(
                self.hass, device, user_input.get(CONF_SKIP_CHECK, False)
            )
            if not errors:
                title = MODEL_NAMES.get(info.model, "RetroTINK 4K") if info else "RetroTINK 4K"
                return self.async_create_entry(
                    title=title,
                    data={CONF_DEVICE: device},
                    options=_new_options(self.hass, device),
                )
        return self.async_show_form(
            step_id="port",
            data_schema=self.add_suggested_values_to_schema(
                _port_schema(ports), user_input or {CONF_DEVICE: ports[0]["value"]}
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Move the integration to another serial port."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"error": "", "firmware": ""}
        ports = await async_component_ports(self.hass)
        current = entry.data[CONF_DEVICE]
        if all(port["value"] != current for port in ports):
            # the one in use, even while its ESP lacks the component or is offline
            ports.append(SelectOptionDict(value=current, label=current.split("?", 1)[0]))
        if user_input is not None:
            device = user_input[CONF_DEVICE].strip()
            if device != entry.data[CONF_DEVICE]:
                self._async_abort_entries_match({CONF_DEVICE: device})
            manager = getattr(entry, "runtime_data", None)
            if isinstance(manager, RT4KManager):
                # free the port so the test below can open it
                await manager.async_reset()
            errors, placeholders, _ = await _check(
                self.hass, device, user_input.get(CONF_SKIP_CHECK, False)
            )
            if not errors:
                options = dict(entry.options)
                usb = is_usb_proxy(self.hass, device)
                if usb != is_usb_proxy(self.hass, current):
                    # from the HD-15 pins to USB or back: that port's own working speed
                    options[CONF_TRANSFER_BAUD] = USB_BAUD if usb else DEFAULT_TRANSFER_BAUD
                return self.async_update_reload_and_abort(
                    entry, data={**entry.data, CONF_DEVICE: device}, options=options
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _port_schema(ports), user_input or {CONF_DEVICE: current}
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> RT4KOptionsFlow:
        """Speed and session options."""
        return RT4KOptionsFlow()


class RT4KOptionsFlow(OptionsFlow):
    """Serial link, profile picker, firmware and screenshot options, in sections."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            given: dict[str, Any] = {}
            for name in SECTIONS:
                given.update(user_input.get(name) or {})
            folder = _profile_folder(str(given.get(CONF_PROFILE_FOLDER, "")))
            if folder is None:
                errors["base"] = "profile_folder"
            else:
                channel = given.get(CONF_FIRMWARE_CHANNEL, DEFAULT_FIRMWARE_CHANNEL)
                source = given.get(CONF_SCREENSHOT_SOURCE, DEFAULT_SCREENSHOT_SOURCE)
                return self.async_create_entry(
                    data={
                        CONF_TRANSFER_BAUD: int(given[CONF_TRANSFER_BAUD]),
                        CONF_RESTORE_BAUD: bool(given[CONF_RESTORE_BAUD]),
                        CONF_IDLE_CLOSE: int(given[CONF_IDLE_CLOSE]),
                        CONF_PROFILE_SOURCE: str(given[CONF_PROFILE_SOURCE]),
                        CONF_PROFILE_FOLDER: folder,
                        CONF_PROFILE_SUBFOLDERS: bool(given[CONF_PROFILE_SUBFOLDERS]),
                        CONF_FIRMWARE_CHANNEL: (
                            channel if channel in FIRMWARE_CHANNELS else DEFAULT_FIRMWARE_CHANNEL
                        ),
                        CONF_SCREENSHOT_SOURCE: (
                            source if source in SHOT_SOURCES else DEFAULT_SCREENSHOT_SOURCE
                        ),
                    }
                )
        options = {**DEFAULT_OPTIONS, **self.config_entry.options}
        schema = vol.Schema(
            {
                vol.Required(SECTION_SERIAL): section(
                    vol.Schema(
                        {
                            vol.Required(CONF_TRANSFER_BAUD): SelectSelector(
                                SelectSelectorConfig(
                                    options=[str(rate) for rate in SUPPORTED_BAUDS],
                                    mode=SelectSelectorMode.DROPDOWN,
                                    translation_key="transfer_baud",
                                )
                            ),
                            vol.Required(CONF_RESTORE_BAUD): BooleanSelector(),
                            vol.Required(CONF_IDLE_CLOSE): NumberSelector(
                                NumberSelectorConfig(
                                    min=5,
                                    max=600,
                                    step=1,
                                    unit_of_measurement="s",
                                    mode=NumberSelectorMode.BOX,
                                )
                            ),
                        }
                    ),
                    {"collapsed": False},
                ),
                vol.Required(SECTION_PROFILES): section(
                    vol.Schema(
                        {
                            vol.Required(CONF_PROFILE_SOURCE): SelectSelector(
                                SelectSelectorConfig(
                                    options=[SOURCE_BUTTONS, SOURCE_FOLDER],
                                    mode=SelectSelectorMode.LIST,
                                    translation_key="profile_source",
                                )
                            ),
                            vol.Required(CONF_PROFILE_FOLDER): TextSelector(),
                            vol.Required(CONF_PROFILE_SUBFOLDERS): BooleanSelector(),
                        }
                    ),
                    {"collapsed": False},
                ),
                vol.Required(SECTION_FIRMWARE): section(
                    vol.Schema(
                        {
                            vol.Required(CONF_FIRMWARE_CHANNEL): SelectSelector(
                                SelectSelectorConfig(
                                    options=list(FIRMWARE_CHANNELS),
                                    mode=SelectSelectorMode.LIST,
                                    translation_key="firmware_channel",
                                )
                            ),
                        }
                    ),
                    {"collapsed": False},
                ),
                vol.Required(SECTION_SCREENSHOTS): section(
                    vol.Schema(
                        {
                            vol.Required(CONF_SCREENSHOT_SOURCE): SelectSelector(
                                SelectSelectorConfig(
                                    options=list(SHOT_SOURCES),
                                    mode=SelectSelectorMode.LIST,
                                    translation_key="screenshot_source",
                                )
                            ),
                        }
                    ),
                    {"collapsed": False},
                ),
            }
        )
        if user_input is not None:
            suggested = user_input
        else:
            shown = {
                **options,
                CONF_TRANSFER_BAUD: str(options[CONF_TRANSFER_BAUD]),
            }
            suggested = {
                name: {key: shown[key] for key in keys} for name, keys in SECTIONS.items()
            }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
