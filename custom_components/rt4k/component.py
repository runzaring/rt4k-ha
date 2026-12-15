"""The rt4k ESPHome component on the ESP that carries the RT4K's serial port.

The component owns power, the remote keys, the input, the output resolution and
the loaded profile. This finds its entities and actions from the ESPHome config
entry that the serial proxy's URL names, follows their states and calls them.

Its entities are found by unique ID, which Home Assistant builds as
``{mac}/{device_id}/{type}/{name}`` from the names the component gives them, so
renaming an entity in Home Assistant changes nothing here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
import re
from typing import Any

from yarl import URL

from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    HomeAssistant,
    State,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .client import RT4KCommandError, RT4KConnectionError
from .control import ON, STANDBY, LiveState, component_profile

_LOGGER = logging.getLogger(__name__)

ESPHOME = "esphome"
PROXY_SCHEME = "esphome-hass"
# the device name the ESPHome config entry keeps (homeassistant.components.esphome.const)
CONF_DEVICE_NAME = "device_name"

# The component's entities: role -> (Home Assistant platform, ESPHome type, name)
POWER = "power"
INPUT = "input"
OUTPUT = "output"
PROFILE = "profile"
FIRMWARE = "firmware"
TRANSFER = "transfer"
VERSION = "version"
ENTITIES: dict[str, tuple[str, str, str]] = {
    POWER: ("switch", "switch", "Power"),
    INPUT: ("select", "select", "Input"),
    OUTPUT: ("select", "select", "Output resolution"),
    PROFILE: ("sensor", "text_sensor", "Loaded profile"),
    FIRMWARE: ("sensor", "text_sensor", "Firmware"),
    TRANSFER: ("binary_sensor", "binary_sensor", "File transfer in progress"),
    VERSION: ("sensor", "text_sensor", "Component version"),
}
_ROLES = {(kind, name): role for role, (_platform, kind, name) in ENTITIES.items()}

# Its actions, which Home Assistant names esphome.<node>_rt4k_<action>
ACTION_PREFIX = "rt4k_"
# The console's wait for the first line of a reply, in seconds
COMMAND_TIMEOUT = 2.0

# ESPHome's port type for a serial proxy on a USB host port, as on the AUX-2
USB_PORT_TYPE = "USB_SERIAL"
# query keys of a proxy URL that names the USB device behind the port
_USB_QUERY_KEYS = ("port_udev_id", "port_usb_vid")

_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_FIRMWARE_RE = re.compile(r"\d+(?:\.\d+)+")


def esphome_entry_id(url: str) -> str | None:
    """The ESPHome config entry an esphome-hass:// serial proxy URL names, else None."""
    try:
        parsed = URL(url)
    except ValueError:
        return None
    if parsed.scheme != PROXY_SCHEME:
        return None
    return parsed.path.strip("/") or None


@callback
def proxy_port_type(hass: HomeAssistant, url: str) -> str | None:
    """The type ESPHome gives the serial proxy the URL names ('TTL', 'USB_SERIAL'), when known."""
    entry_id = esphome_entry_id(url)
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None or entry.domain != ESPHOME:
        return None
    # the ESP's last device info, which the ESPHome integration keeps while it is offline
    device_info = getattr(getattr(entry, "runtime_data", None), "device_info", None)
    name = URL(url).query.get("port_name")
    for proxy in getattr(device_info, "serial_proxies", None) or ():
        if name is not None and getattr(proxy, "name", None) == name:
            return getattr(getattr(proxy, "port_type", None), "name", None)
    return None


@callback
def is_usb_proxy(hass: HomeAssistant, url: str) -> bool:
    """The serial proxy reaches the RT4K's USB port, not its HD-15 pins."""
    if proxy_port_type(hass, url) == USB_PORT_TYPE:
        return True
    try:
        query = URL(url).query
    except ValueError:
        return False
    return any(key in query for key in _USB_QUERY_KEYS)


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    """'0.8.0' -> (0, 8, 0); None when the text holds no version."""
    if not text:
        return None
    match = _VERSION_RE.search(text)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)


def firmware_version(text: str | None) -> str | None:
    """The firmware version in the Firmware sensor's text ('1.99.29'), else None."""
    if not text:
        return None
    match = _FIRMWARE_RE.search(text)
    return match.group(0) if match else None


@dataclass(frozen=True)
class Found:
    """Where the component's entities are: their device, and each one's entity ID."""

    device_id: str | None
    entity_ids: dict[str, str]


@callback
def find_component(hass: HomeAssistant, esphome_entry: str) -> Found | None:
    """The component's entities in an ESPHome entry, found by the device that has its version.

    None when the entry has no Component version entity, the one entity every
    rt4k component has.
    """
    ent_reg = er.async_get(hass)
    by_device: dict[str, dict[str, er.RegistryEntry]] = {}
    for entry in er.async_entries_for_config_entry(ent_reg, esphome_entry):
        parts = entry.unique_id.split("/", 3)
        if len(parts) != 4:
            continue
        role = _ROLES.get((parts[2], parts[3]))
        if role is None or entry.domain != ENTITIES[role][0]:
            continue
        by_device.setdefault(parts[1], {})[role] = entry
    for number in sorted(by_device, key=lambda text: (len(text), text)):
        roles = by_device[number]
        if VERSION in roles:
            return Found(
                device_id=roles[VERSION].device_id,
                entity_ids={role: entry.entity_id for role, entry in roles.items()},
            )
    return None


class RT4KComponent:
    """The rt4k component of one RT4K, as Home Assistant's ESPHome integration shows it.

    on_change runs when a state of one of its entities changes, and when its
    entities appear, go or move.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        url: str,
        on_change: Callable[[], None],
        *,
        series: tuple[int, int] | None = None,
    ) -> None:
        self.hass = hass
        self.esphome_entry = esphome_entry_id(url)
        self.series = series
        self.found: Found | None = None
        self._on_change = on_change
        self._registry_unsub: CALLBACK_TYPE | None = None
        self._state_unsub: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------ following it

    @callback
    def async_start(self) -> None:
        """Find the entities and follow them and the registry."""
        self._resolve()
        if self._registry_unsub is None:
            self._registry_unsub = self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_updated
            )

    @callback
    def async_stop(self) -> None:
        """Stop following."""
        for unsub in (self._registry_unsub, self._state_unsub):
            if unsub is not None:
                unsub()
        self._registry_unsub = self._state_unsub = None

    @callback
    def _resolve(self) -> bool:
        """Look the entities up again; True when anything about them changed."""
        found = find_component(self.hass, self.esphome_entry) if self.esphome_entry else None
        if found == self.found:
            return False
        self.found = found
        if self._state_unsub is not None:
            self._state_unsub()
            self._state_unsub = None
        if found is not None and found.entity_ids:
            self._state_unsub = async_track_state_change_event(
                self.hass, list(found.entity_ids.values()), self._state_changed
            )
        return True

    @callback
    def _registry_updated(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        entity_id = event.data["entity_id"]
        domains = {platform for platform, _kind, _name in ENTITIES.values()}
        if entity_id.split(".", 1)[0] not in domains and (
            "old_entity_id" not in event.data
            or str(event.data["old_entity_id"]).split(".", 1)[0] not in domains
        ):
            return
        if self._resolve():
            self._on_change()

    @callback
    def _state_changed(self, _event: Event[Any]) -> None:
        self._on_change()

    # ------------------------------------------------------------ what it shows

    @property
    def installed(self) -> bool:
        """The ESP's entities include the component's."""
        return self.found is not None

    @property
    def device_id(self) -> str | None:
        """Home Assistant's ID of the device its entities are on."""
        return self.found.device_id if self.found is not None else None

    def entity_id(self, role: str) -> str | None:
        """The entity ID of one of its entities, if it has it."""
        return self.found.entity_ids.get(role) if self.found is not None else None

    def state(self, role: str) -> State | None:
        """The state object of one of its entities."""
        entity_id = self.entity_id(role)
        return self.hass.states.get(entity_id) if entity_id is not None else None

    def value(self, role: str) -> str | None:
        """An entity's state, None while unknown or unavailable."""
        state = self.state(role)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        return state.state

    @property
    def version(self) -> tuple[int, int, int] | None:
        """The version its Component version entity shows, once known."""
        return parse_version(self.value(VERSION))

    @property
    def version_text(self) -> str | None:
        """Component version as shown."""
        return self.value(VERSION)

    @property
    def mismatch(self) -> str | None:
        """'old' or 'new' when its version is not of this integration's series."""
        version = self.version
        if self.series is None or version is None:
            if self.value(VERSION) is not None and version is None:
                return "old"
            return None
        if version[:2] == self.series:
            return None
        return "old" if version[:2] < self.series else "new"

    @property
    def usable(self) -> bool:
        """Found, and not of another version series: its entities and actions can be used."""
        return self.found is not None and self.mismatch is None

    @property
    def connected(self) -> bool:
        """Its Power entity has a state, so the ESP is connected to Home Assistant."""
        return self.value(POWER) is not None

    @property
    def firmware(self) -> str | None:
        """The RT4K's firmware version from the Firmware sensor ('1.99.29')."""
        return firmware_version(self.value(FIRMWARE))

    @property
    def transferring(self) -> bool:
        """Its File transfer in progress sensor is on."""
        return self.value(TRANSFER) == STATE_ON

    def input_options(self) -> list[str]:
        """The inputs its Input select offers."""
        state = self.state(INPUT)
        options = state.attributes.get("options") if state is not None else None
        return [str(option) for option in options] if isinstance(options, list) else []

    def live_state(self) -> LiveState:
        """Power, profile, input and output as its entities show them."""
        power_text = self.value(POWER)
        if power_text == STATE_ON:
            power: str | None = ON
        elif power_text == STATE_OFF:
            power = STANDBY
        else:
            power = None
        if power != ON:
            return LiveState(power=power)
        return LiveState(
            power=ON,
            profile=component_profile(self.value(PROFILE)),
            input=self.value(INPUT),
            output=self.value(OUTPUT),
        )

    def diagnostics(self) -> dict[str, Any]:
        """What was found, without the MAC address."""
        return {
            "esphome_entry": self.esphome_entry is not None,
            "found": self.found is not None,
            "entities": sorted(self.found.entity_ids) if self.found is not None else [],
            "version": self.version_text,
            "mismatch": self.mismatch,
            "connected": self.connected,
            "transferring": self.transferring,
        }

    # ------------------------------------------------------------ using it

    def _node_name(self) -> str:
        entry = (
            self.hass.config_entries.async_get_entry(self.esphome_entry)
            if self.esphome_entry
            else None
        )
        name = entry.data.get(CONF_DEVICE_NAME) if entry is not None else None
        if not name:
            raise RT4KConnectionError("The ESP has not connected to Home Assistant yet")
        return str(name)

    def action_name(self, action: str) -> str:
        """The Home Assistant name of one of its actions, in the esphome domain."""
        return f"{self._node_name().replace('-', '_')}_{ACTION_PREFIX}{action}"

    async def _call(
        self, action: str, data: dict[str, Any], *, want_response: bool = False
    ) -> dict[str, Any] | None:
        name = self.action_name(action)
        if not self.hass.services.has_service(ESPHOME, name):
            raise RT4KConnectionError(
                f"Home Assistant has no action esphome.{name}. Check that the ESP is "
                "connected and that its configuration has the rt4k component"
            )
        supports = self.hass.services.supports_response(ESPHOME, name)
        return_response = supports is SupportsResponse.ONLY or (
            want_response and supports is SupportsResponse.OPTIONAL
        )
        try:
            result = await self.hass.services.async_call(
                ESPHOME, name, data, blocking=True, return_response=return_response
            )
        except ServiceValidationError as err:
            raise ValueError(str(err)) from err
        except HomeAssistantError as err:
            raise RT4KCommandError(str(err)) from err
        return result if isinstance(result, dict) else None

    async def _entity_service(self, role: str, domain: str, service: str, **data: Any) -> None:
        entity_id = self.entity_id(role)
        if entity_id is None:
            name = ENTITIES[role][2]
            raise RT4KConnectionError(f"The rt4k component has no {name} entity")
        try:
            await self.hass.services.async_call(
                domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
            )
        except ServiceValidationError as err:
            raise ValueError(str(err)) from err
        except HomeAssistantError as err:
            raise RT4KCommandError(str(err)) from err

    async def press(self, key: str) -> None:
        """One press of a remote button, by the RT4K's own name for it ('menu', 'prof3')."""
        await self._call("press", {"key": key})

    async def load_profile(self, relative: str) -> str | None:
        """Load a profile by its path under /profile; the RT4K's reply, when it gives one."""
        result = await self._call("load_profile", {"path": relative}, want_response=True)
        if result is None:
            return None
        reply = result.get("reply")
        return str(reply) if reply is not None else None

    async def command(self, text: str, *, timeout: float = COMMAND_TIMEOUT) -> list[str]:
        """Send a command line; the lines the RT4K answers."""
        result = await self._call(
            "command", {"text": text, "timeout": float(timeout)}, want_response=True
        )
        if result is None:
            return []
        lines = result.get("lines")
        if isinstance(lines, list):
            return [str(line) for line in lines]
        reply = result.get("reply")
        if isinstance(reply, str):
            return reply.splitlines()
        return []

    async def set_power(self, on: bool) -> None:
        """Turn the Power switch on (`pwr on`) or off (standby)."""
        await self._entity_service(POWER, "switch", SERVICE_TURN_ON if on else SERVICE_TURN_OFF)

    async def select_input(self, name: str) -> None:
        """Pick an input on the Input select."""
        await self._entity_service(INPUT, "select", "select_option", option=name)


@callback
def main_device_id(hass: HomeAssistant, esphome_entry: str | None) -> str | None:
    """The ESP's own device in an ESPHome entry (not one of its sub-devices)."""
    if not esphome_entry:
        return None
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), esphome_entry)
    for device in devices:
        if device.via_device_id is None:
            return device.id
    return devices[0].id if devices else None
