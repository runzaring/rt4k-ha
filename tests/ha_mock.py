"""A mocked ESPHome side for the test_ha_*.py files: an ESP that runs the rt4k component.

It registers what Home Assistant's ESPHome integration would: the ESPHome
config entry, the ESP's device and the RetroTINK 4K sub-device, the component's
entities (by the unique IDs ESPHome gives them) with their states, and the
component's actions in the esphome domain. Calls to the actions and to the
Power switch are recorded, and the switch changes the Power state as the
component does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er

MAC = "AA:BB:CC:DD:EE:FF"
SUB_DEVICE = "2716582958"
NODE = "av-controller"
INPUT_OPTIONS = ["HDMI", "Front CVBS", "SCART RGBS"]
OUTPUT_OPTIONS = ["4K60", "1080p60"]

# role -> (Home Assistant platform, ESPHome type, name, first state)
ENTITIES: dict[str, tuple[str, str, str, str]] = {
    "power": ("switch", "switch", "Power", STATE_ON),
    "input": ("select", "select", "Input", "HDMI"),
    "output": ("select", "select", "Output resolution", "4K60"),
    "profile": ("sensor", "text_sensor", "Loaded profile", "DV1/MENU.rt4"),
    "firmware": ("sensor", "text_sensor", "Firmware", "1.99.29"),
    "transfer": ("binary_sensor", "binary_sensor", "File transfer in progress", STATE_OFF),
    "version": ("sensor", "text_sensor", "Component version", "0.8.0"),
}


@dataclass
class FakeESP:
    """What the mocked ESPHome side holds, and what was asked of it."""

    hass: HomeAssistant
    entry: MockConfigEntry
    main_device: dr.DeviceEntry
    sub_device: dr.DeviceEntry
    port_name: str
    entity_ids: dict[str, str] = field(default_factory=dict)
    presses: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    commands: list[dict[str, Any]] = field(default_factory=list)
    power_calls: list[bool] = field(default_factory=list)
    # what the next load_profile answers: None for success, else the RT4K's reply
    load_error: str | None = None
    # turn the Power switch on without the RT4K answering (it stays off)
    power_sticks: bool = False

    @property
    def url(self) -> str:
        """The serial proxy's URL, as the usb integration lists it."""
        return f"esphome-hass://esphome/{self.entry.entry_id}?port_name={quote(self.port_name)}"

    def set(self, role: str, state: str, **attributes: Any) -> None:
        """Set one of the component's states, keeping its attributes unless given."""
        entity_id = self.entity_ids[role]
        old = self.hass.states.get(entity_id)
        attrs = dict(old.attributes) if old is not None else {}
        attrs.update(attributes)
        self.hass.states.async_set(entity_id, state, attrs)


def proxy_info(name: str, port_type: str) -> SimpleNamespace:
    """The device info the ESPHome entry keeps, with one serial proxy."""
    proxy = SimpleNamespace(name=name, port_type=SimpleNamespace(name=port_type))
    return SimpleNamespace(device_info=SimpleNamespace(serial_proxies=[proxy]))


def add_esp(
    hass: HomeAssistant,
    *,
    component: bool = True,
    version: str = "0.8.0",
    port_name: str = "RT4K HD-15",
    port_type: str = "TTL",
    title: str = "AV Controller",
    node: str = NODE,
    mac: str = MAC,
) -> FakeESP:
    """An ESPHome entry for an ESP with a serial proxy and, unless told not to, the component."""
    entry = MockConfigEntry(
        domain="esphome",
        title=title,
        unique_id=mac.lower(),
        data={"host": "127.0.0.1", "port": 6053, "password": "", "device_name": node},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = proxy_info(port_name, port_type)
    dev_reg = dr.async_get(hass)
    main = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, mac.lower())},
        manufacturer="Espressif",
        name=title,
    )
    sub = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", f"{mac}_{SUB_DEVICE}")},
        name="RetroTINK 4K",
    )
    sub = dev_reg.async_update_device(sub.id, via_device_id=main.id) or sub
    esp = FakeESP(hass, entry, main, sub, port_name)
    if component:
        ent_reg = er.async_get(hass)
        for role, (platform, kind, name, state) in ENTITIES.items():
            reg_entry = ent_reg.async_get_or_create(
                platform,
                "esphome",
                f"{mac}/{SUB_DEVICE}/{kind}/{name}",
                config_entry=entry,
                device_id=sub.id,
                suggested_object_id=f"retrotink_4k_{name.lower().replace(' ', '_')}",
            )
            esp.entity_ids[role] = reg_entry.entity_id
            attributes: dict[str, Any] = {}
            if role == "input":
                attributes["options"] = list(INPUT_OPTIONS)
            elif role == "output":
                attributes["options"] = list(OUTPUT_OPTIONS)
            hass.states.async_set(reg_entry.entity_id, version if role == "version" else state, attributes)
        _register_actions(esp, node)
    return esp


def _register_actions(esp: FakeESP, node: str) -> None:
    hass = esp.hass
    prefix = f"{node.replace('-', '_')}_rt4k_"

    async def press(call: ServiceCall) -> None:
        esp.presses.append(call.data["key"])

    async def load_profile(call: ServiceCall) -> None:
        if esp.load_error is not None:
            raise HomeAssistantError(esp.load_error)
        esp.loads.append(call.data["path"])

    async def command(call: ServiceCall) -> ServiceResponse:
        esp.commands.append(dict(call.data))
        if call.data["text"] == "ver":
            return {"answered": True, "lines": ["RT4KPRO", "FW Version: 1.99.29"]}
        return {"answered": False, "lines": []}

    hass.services.async_register("esphome", f"{prefix}press", press)
    hass.services.async_register("esphome", f"{prefix}load_profile", load_profile)
    hass.services.async_register(
        "esphome", f"{prefix}command", command, supports_response=SupportsResponse.ONLY
    )

    async def turn(call: ServiceCall) -> None:
        on = call.service == "turn_on"
        assert call.data[ATTR_ENTITY_ID] in ([esp.entity_ids["power"]], esp.entity_ids["power"])
        esp.power_calls.append(on)
        if on and esp.power_sticks:
            return
        esp.set("power", STATE_ON if on else STATE_OFF)

    hass.services.async_register("switch", "turn_on", turn)
    hass.services.async_register("switch", "turn_off", turn)


def rt4k_entry(esp: FakeESP | None = None, **kwargs: Any) -> MockConfigEntry:
    """A RetroTINK entry on the ESP's serial proxy, with the options a new entry gets."""
    from custom_components.rt4k.config_flow import DEFAULT_OPTIONS  # noqa: PLC0415
    from custom_components.rt4k.const import DOMAIN  # noqa: PLC0415

    url = kwargs.pop("url", None) or (esp.url if esp is not None else "socket://127.0.0.1:1")
    return MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=1,
        title=kwargs.pop("title", "RetroTINK 4K Pro"),
        data={"device": url, **kwargs.pop("data", {})},
        options={**DEFAULT_OPTIONS, **kwargs.pop("options", {})},
        **kwargs,
    )
