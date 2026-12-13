"""Config flow for RetroTINK."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_DEVICE
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    SerialPortSelector,
    TextSelector,
)

from .client import (
    DEFAULT_BAUD,
    SUPPORTED_BAUDS,
    RT4KConnectionError,
    RT4KError,
    RT4KNoResponse,
    VersionInfo,
    normalize_path,
)
from .const import (
    CONF_FIRMWARE_CHANNEL,
    CONF_IDLE_CLOSE,
    CONF_POLL_INTERVAL,
    CONF_PROFILE_FOLDER,
    CONF_PROFILE_SOURCE,
    CONF_PROFILE_SUBFOLDERS,
    CONF_RESTORE_BAUD,
    CONF_SCREENSHOT_SOURCE,
    CONF_SKIP_CHECK,
    CONF_TRANSFER_BAUD,
    DEFAULT_FIRMWARE_CHANNEL,
    DEFAULT_IDLE_CLOSE,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PROFILE_FOLDER,
    DEFAULT_PROFILE_SOURCE,
    DEFAULT_PROFILE_SUBFOLDERS,
    DEFAULT_RESTORE_BAUD,
    DEFAULT_SCREENSHOT_SOURCE,
    DEFAULT_TRANSFER_BAUD,
    DOMAIN,
    FIRMWARE_CHANNELS,
    MODEL_NAMES,
    SHOT_SOURCES,
    SOURCE_BUTTONS,
    SOURCE_FOLDER,
)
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
    CONF_POLL_INTERVAL: DEFAULT_POLL_INTERVAL,
    CONF_FIRMWARE_CHANNEL: DEFAULT_FIRMWARE_CHANNEL,
    CONF_SCREENSHOT_SOURCE: DEFAULT_SCREENSHOT_SOURCE,
}

# The options form's sections, and the options in each
SECTION_SERIAL = "serial"
SECTION_PROFILES = "profile_picker"
SECTION_FIRMWARE = "firmware"
SECTION_SCREENSHOTS = "screenshots"
SECTIONS = {
    SECTION_SERIAL: (CONF_TRANSFER_BAUD, CONF_RESTORE_BAUD, CONF_IDLE_CLOSE, CONF_POLL_INTERVAL),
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


async def async_probe(url: str) -> VersionInfo:
    """Open the port, find the RT4K at any speed, leave it at 9600 and close."""
    link = SerialLink(url)
    client = await link.open(DEFAULT_BAUD)
    try:
        info = await client.detect([DEFAULT_BAUD, *SUPPORTED_BAUDS])
        if link.baudrate != DEFAULT_BAUD:
            try:
                await client.set_speed(DEFAULT_BAUD)
            except RT4KError:
                pass
        return info
    finally:
        await link.close()


def _port_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_DEVICE): SerialPortSelector(),
            vol.Optional(CONF_SKIP_CHECK, default=False): BooleanSelector(),
        }
    )


async def _check(
    device: str, skip: bool
) -> tuple[dict[str, str], dict[str, str], VersionInfo | None]:
    errors: dict[str, str] = {}
    placeholders: dict[str, str] = {"error": "", "firmware": ""}
    if skip:
        return errors, placeholders, None
    try:
        info = await async_probe(device)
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
    """Pick the serial port that reaches the RT4K's HD-15 serial pins."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the port and test it."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"error": "", "firmware": ""}
        if user_input is not None:
            device = user_input[CONF_DEVICE].strip()
            self._async_abort_entries_match({CONF_DEVICE: device})
            errors, placeholders, info = await _check(
                device, user_input.get(CONF_SKIP_CHECK, False)
            )
            if not errors:
                title = MODEL_NAMES.get(info.model, "RetroTINK 4K") if info else "RetroTINK 4K"
                return self.async_create_entry(
                    title=title, data={CONF_DEVICE: device}, options=dict(DEFAULT_OPTIONS)
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_port_schema(), user_input or {}),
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
        if user_input is not None:
            device = user_input[CONF_DEVICE].strip()
            if device != entry.data[CONF_DEVICE]:
                self._async_abort_entries_match({CONF_DEVICE: device})
            manager = getattr(entry, "runtime_data", None)
            if isinstance(manager, RT4KManager):
                # free the port so the test below can open it
                await manager.async_reset()
            errors, placeholders, _ = await _check(device, user_input.get(CONF_SKIP_CHECK, False))
            if not errors:
                return self.async_update_reload_and_abort(entry, data={CONF_DEVICE: device})
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _port_schema(), user_input or {CONF_DEVICE: entry.data[CONF_DEVICE]}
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
                        CONF_POLL_INTERVAL: int(given[CONF_POLL_INTERVAL]),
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
                            vol.Required(CONF_POLL_INTERVAL): NumberSelector(
                                NumberSelectorConfig(
                                    min=10,
                                    max=3600,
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
