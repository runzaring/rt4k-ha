"""The integration in Home Assistant 2026.12 against a mocked rt4k ESPHome component.

Needs pytest-homeassistant-custom-component; conftest.py says how to run it.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from collections.abc import AsyncIterator  # noqa: E402
from unittest.mock import AsyncMock, MagicMock, patch  # noqa: E402

from custom_components.rt4k.client import RT4KNoResponse  # noqa: E402
from custom_components.rt4k.component import (  # noqa: E402
    RT4KComponent,
    esphome_entry_id,
    find_component,
    firmware_version,
    is_usb_proxy,
    parse_version,
    proxy_port_type,
)
from custom_components.rt4k.const import DOMAIN  # noqa: E402
from custom_components.rt4k.control import ON, STANDBY  # noqa: E402
from custom_components.rt4k.manager import RT4KManager  # noqa: E402
from ha_mock import INPUT_OPTIONS, FakeESP, add_esp, rt4k_entry  # noqa: E402

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE  # noqa: E402
from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.helpers import (  # noqa: E402
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

REMOTE = "remote.retrotink_4k_pro"
PLAYER = "media_player.retrotink_4k_pro"
PROFILE = "select.retrotink_4k_pro_profile"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations: None) -> None:
    """Load custom_components/rt4k."""


@pytest.fixture(autouse=True)
def _no_outside(hass: HomeAssistant) -> AsyncIterator[None]:
    """No web server, firmware page or serial port: only the ESPHome side is mocked."""
    for domain in ("frontend", "http", "panel_custom", "usb", "websocket_api"):
        hass.config.components.add(domain)
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with (
        patch("custom_components.rt4k.update.FirmwareIndex.async_refresh", AsyncMock()),
        patch.object(RT4KManager, "_list_profiles", AsyncMock()),
    ):
        yield


async def _setup(hass: HomeAssistant, esp: FakeESP | None, **kwargs) -> RT4KManager:
    entry = rt4k_entry(esp, **kwargs)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry.runtime_data


async def _unload(hass: HomeAssistant, manager: RT4KManager) -> None:
    assert await hass.config_entries.async_unload(manager.entry.entry_id)
    await hass.async_block_till_done()


# ------------------------------------------------------------ helpers


def test_helpers() -> None:
    """Proxy URLs, versions and firmware texts."""
    assert esphome_entry_id("esphome-hass://esphome/01ABC?port_name=RT4K%20HD-15") == "01ABC"
    assert esphome_entry_id("socket://127.0.0.1:1") is None
    assert esphome_entry_id("/dev/ttyUSB0") is None
    assert parse_version("0.8.0") == (0, 8, 0)
    assert parse_version("v0.8") == (0, 8, 0)
    assert parse_version("unknown") is None
    assert firmware_version("FW Version: 1.99.29") == "1.99.29"
    assert firmware_version("") is None


async def test_find_component(hass: HomeAssistant) -> None:
    """The component's entities are found by unique ID on the sub-device that has its version."""
    esp = add_esp(hass)
    found = find_component(hass, esp.entry.entry_id)
    assert found is not None
    assert found.device_id == esp.sub_device.id
    assert found.entity_ids == esp.entity_ids
    # renaming an entity changes nothing: the unique ID finds it
    ent_reg = er.async_get(hass)
    ent_reg.async_update_entity(esp.entity_ids["power"], new_entity_id="switch.tink_power")
    assert find_component(hass, esp.entry.entry_id).entity_ids["power"] == "switch.tink_power"
    bare = add_esp(hass, component=False, title="Other", node="other", mac="11:22:33:44:55:66")
    assert find_component(hass, bare.entry.entry_id) is None


async def test_port_type(hass: HomeAssistant) -> None:
    """A USB serial proxy, from the ESPHome entry's device info or from the URL."""
    hd15 = add_esp(hass)
    usb = add_esp(
        hass, port_name="RT4K USB", port_type="USB_SERIAL", title="AUX-2", node="aux-2",
        mac="11:22:33:44:55:66",
    )
    assert proxy_port_type(hass, hd15.url) == "TTL"
    assert not is_usb_proxy(hass, hd15.url)
    assert proxy_port_type(hass, usb.url) == "USB_SERIAL"
    assert is_usb_proxy(hass, usb.url)
    named_by_device = f"esphome-hass://esphome/{hd15.entry.entry_id}?port_udev_id=usb-RT4K"
    assert is_usb_proxy(hass, named_by_device)
    assert proxy_port_type(hass, "socket://127.0.0.1:1") is None


# ------------------------------------------------------------ the component's state


async def test_entities_follow_the_component(hass: HomeAssistant) -> None:
    """The remote and media player show what the component's entities show."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    assert manager.component.usable
    assert hass.states.get(REMOTE).state == STATE_ON
    player = hass.states.get(PLAYER)
    assert player.state == "on"
    assert player.attributes["source"] == "HDMI"
    assert player.attributes["source_list"] == INPUT_OPTIONS
    assert player.attributes["media_title"] == "MENU"
    assert player.attributes["media_channel"] == "HDMI to 4K60"
    # not in the list (none was read): shown by its path under /profile
    assert hass.states.get(PROFILE).state == "DV1/MENU"

    esp.set("input", "SCART RGBS")
    esp.set("profile", "")
    await hass.async_block_till_done()
    player = hass.states.get(PLAYER)
    assert player.attributes["source"] == "SCART RGBS"
    assert "media_title" not in player.attributes

    esp.set("power", STATE_OFF)
    await hass.async_block_till_done()
    assert hass.states.get(REMOTE).state == STATE_OFF
    assert hass.states.get(PLAYER).state == "off"
    # the profile picker needs the RT4K on
    assert hass.states.get(PROFILE).state == STATE_UNAVAILABLE

    esp.set("power", STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert hass.states.get(REMOTE).state == STATE_UNAVAILABLE
    await _unload(hass, manager)


async def test_device_via_component(hass: HomeAssistant) -> None:
    """The RetroTINK device is shown as connected via the component's sub-device."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, manager.entry.entry_id), manager.entry.entry_id
    )
    assert device is not None
    assert device.via_device_id == esp.sub_device.id
    assert device.sw_version == "1.99.29"
    assert device.manufacturer == "RetroTINK"
    # a new firmware shows on the device
    esp.set("firmware", "1.99.30")
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get(device.id)
    assert device.sw_version == "1.99.30"
    await _unload(hass, manager)


async def test_without_component(hass: HomeAssistant) -> None:
    """An ESP without the component: a repair issue, the device via the ESP, controls unavailable."""
    esp = add_esp(hass, component=False)
    manager = await _setup(hass, esp)
    assert not manager.component.installed
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"component_{manager.entry.entry_id}")
    assert issue is not None
    assert issue.translation_key == "component_missing"
    assert issue.learn_more_url.endswith("/docs/setup.md")
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, manager.entry.entry_id), manager.entry.entry_id
    )
    assert device.via_device_id == esp.main_device.id
    assert hass.states.get(REMOTE).state == STATE_UNAVAILABLE
    assert hass.states.get(PLAYER).state == STATE_UNAVAILABLE
    await _unload(hass, manager)


async def test_version_issues(hass: HomeAssistant) -> None:
    """Another version series raises an issue and makes the controls unavailable."""
    esp = add_esp(hass, version="0.7.0")
    manager = await _setup(hass, esp)
    issues = ir.async_get(hass)
    issue_id = f"component_{manager.entry.entry_id}"
    assert issues.async_get_issue(DOMAIN, issue_id).translation_key == "component_old"
    assert issues.async_get_issue(DOMAIN, issue_id).translation_placeholders["series"] == "0.8"
    assert hass.states.get(REMOTE).state == STATE_UNAVAILABLE

    esp.set("version", "0.9.1")
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, issue_id).translation_key == "component_new"

    esp.set("version", "0.8.3")
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    assert hass.states.get(REMOTE).state == STATE_ON

    # the component's entities going away brings the issue back
    er.async_get(hass).async_remove(esp.entity_ids["version"])
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, issue_id).translation_key == "component_missing"
    await _unload(hass, manager)


# ------------------------------------------------------------ control through the component


async def test_remote_presses_through_the_action(hass: HomeAssistant) -> None:
    """send_command calls the component's press action, once per button and repeat."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    await hass.services.async_call(
        "remote",
        "send_command",
        {"entity_id": REMOTE, "command": ["menu", "OK"], "num_repeats": 2, "delay_secs": 0},
        blocking=True,
    )
    assert esp.presses == ["menu", "ok", "menu", "ok"]
    await _unload(hass, manager)


async def test_power(hass: HomeAssistant) -> None:
    """Turning off and on goes through the Power switch; on waits until the RT4K answers."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    await hass.services.async_call("remote", "turn_off", {"entity_id": REMOTE}, blocking=True)
    await hass.async_block_till_done()
    assert esp.power_calls == [False]
    assert manager.live.power == STANDBY
    assert await manager.async_power(True) == "woken"
    assert esp.power_calls == [False, True]
    assert manager.live.power == ON
    # already on: nothing to do
    assert await manager.async_power(True) == "awake"
    assert esp.power_calls == [False, True]
    await _unload(hass, manager)


async def test_power_on_without_answer(hass: HomeAssistant) -> None:
    """The RT4K not coming on within the wait is an error, after the switch was turned on."""
    esp = add_esp(hass)
    esp.set("power", STATE_OFF)
    manager = await _setup(hass, esp)
    esp.power_sticks = True
    with patch("custom_components.rt4k.manager.POWER_ON_SECONDS", 0.3):
        with pytest.raises(RT4KNoResponse):
            await manager.async_power(True)
    assert esp.power_calls == [True]
    await _unload(hass, manager)


async def test_standby_refuses_presses(hass: HomeAssistant) -> None:
    """A press while the component says standby is refused, not queued."""
    esp = add_esp(hass)
    esp.set("power", STATE_OFF)
    manager = await _setup(hass, esp)
    with pytest.raises(HomeAssistantError, match="standby"):
        await hass.services.async_call(
            "remote", "send_command", {"entity_id": REMOTE, "command": ["menu"]}, blocking=True
        )
    assert esp.presses == []
    await _unload(hass, manager)


async def test_select_source(hass: HomeAssistant) -> None:
    """The media player's source picks the input on the component's Input select."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    with patch.object(RT4KComponent, "select_input", AsyncMock()) as select_input:
        await hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": PLAYER, "source": "SCART RGBS"},
            blocking=True,
        )
    select_input.assert_awaited_once_with("SCART RGBS")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "media_player", "select_source", {"entity_id": PLAYER, "source": "Nope"}, blocking=True
        )
    await _unload(hass, manager)


async def test_component_entity_services(hass: HomeAssistant) -> None:
    """The component's Input select and Power switch, called as Home Assistant does."""
    esp = add_esp(hass)
    calls: list[ServiceCall] = []

    async def record(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("select", "select_option", record)
    component = RT4KComponent(hass, esp.url, lambda: None, series=(0, 8))
    component.async_start()
    await component.select_input("SCART RGBS")
    assert calls[0].data == {"entity_id": esp.entity_ids["input"], "option": "SCART RGBS"}
    await component.set_power(False)
    assert esp.power_calls == [False]
    assert component.live_state().power == STANDBY
    component.async_stop()


async def test_load_profile(hass: HomeAssistant) -> None:
    """Profiles load through the component's load_profile action, by their path under /profile."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    manager.profile_paths = (("1: Menu", "/profile/DV1/MENU.rt4"), ("2: SNES", "/profile/SNES.rt4"))
    manager._publish_live(manager.live)
    await hass.async_block_till_done()
    assert hass.states.get(PROFILE).attributes["options"] == ["1: Menu", "2: SNES"]
    await hass.services.async_call(
        "select", "select_option", {"entity_id": PROFILE, "option": "2: SNES"}, blocking=True
    )
    await hass.services.async_call(
        "media_player",
        "play_media",
        {"entity_id": PLAYER, "media_content_type": "profile", "media_content_id": "/profile/A/B.rt4"},
        blocking=True,
    )
    assert esp.loads == ["SNES.rt4", "A/B.rt4"]
    # a refusal from the RT4K reaches the caller
    esp.load_error = "prof load: file not found"
    with pytest.raises(HomeAssistantError, match="file not found"):
        await hass.services.async_call(
            "media_player",
            "play_media",
            {"entity_id": PLAYER, "media_content_type": "profile", "media_content_id": "x.rt4"},
            blocking=True,
        )
    await _unload(hass, manager)


async def test_console_through_the_command_action(hass: HomeAssistant) -> None:
    """A typed command goes to the component's command action, which answers with lines."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    lines = await manager.async_typed_command("ver")
    assert lines == ["RT4KPRO", "FW Version: 1.99.29"]
    assert esp.commands == [{"text": "ver", "timeout": 2.0}]
    # the console still refuses what would upset a session
    with pytest.raises(ValueError):
        await manager.async_typed_command("fwup")
    await _unload(hass, manager)


async def test_open_session_takes_the_commands(hass: HomeAssistant) -> None:
    """While the integration holds the port, presses go through its own session instead."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    client = MagicMock()
    client.is_lost = False
    client.press = AsyncMock()
    manager._client = client
    try:
        await manager.async_press("menu")
    finally:
        manager._client = None
        manager._cancel_idle()
    client.press.assert_awaited_once_with("menu")
    assert esp.presses == []
    # with the port free again, the action is used
    await manager.async_press("back")
    assert esp.presses == ["back"]
    await _unload(hass, manager)


async def test_missing_action_is_an_error(hass: HomeAssistant) -> None:
    """Without the press action (the ESP offline), a press says what is missing."""
    esp = add_esp(hass)
    manager = await _setup(hass, esp)
    hass.services.async_remove("esphome", "av_controller_rt4k_press")
    with pytest.raises(HomeAssistantError, match="esphome.av_controller_rt4k_press"):
        await hass.services.async_call(
            "remote", "send_command", {"entity_id": REMOTE, "command": ["menu"]}, blocking=True
        )
    await _unload(hass, manager)


async def test_usb_resting_speed(hass: HomeAssistant) -> None:
    """On a USB proxy the RT4K rests at 2,000,000 baud, which sessions start at."""
    esp = add_esp(hass, port_name="RT4K USB", port_type="USB_SERIAL")
    manager = await _setup(hass, esp, options={"transfer_baud": 2000000})
    assert manager.usb
    assert manager.home_baud == 2000000
    assert manager._last_baud == 2000000
    await _unload(hass, manager)
    hd15 = add_esp(hass, title="Other", node="other", mac="11:22:33:44:55:66")
    manager = await _setup(hass, hd15, title="RetroTINK 4K CE")
    assert not manager.usb
    assert manager.home_baud == 9600
    await _unload(hass, manager)
