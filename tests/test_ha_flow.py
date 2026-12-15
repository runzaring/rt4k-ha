"""Setting RetroTINK up in Home Assistant 2026.12, and moving entries of its earlier name over.

Needs pytest-homeassistant-custom-component; conftest.py says how to run it.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from collections.abc import AsyncIterator  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from typing import Any  # noqa: E402
from unittest.mock import AsyncMock, MagicMock, patch  # noqa: E402

from custom_components.rt4k.client import RT4KNoResponse, VersionInfo  # noqa: E402
from custom_components.rt4k.const import DOMAIN  # noqa: E402
from custom_components.rt4k.earlier import (  # noqa: E402
    ISSUE_EARLIER_FOLDER,
    OLD_DOMAIN,
    async_check_earlier_folder,
    earlier_folder,
    remove_earlier_folder,
)
from custom_components.rt4k.manager import RT4KManager  # noqa: E402
from custom_components.rt4k.repairs import EarlierFolderFlow  # noqa: E402
from custom_components.rt4k.screenshot import encode_png  # noqa: E402
from ha_mock import FakeESP, add_esp, rt4k_entry  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState  # noqa: E402
from homeassistant.const import STATE_ON  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import (  # noqa: E402
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

SCAN = "homeassistant.components.usb.async_scan_serial_ports"
PROBE = "custom_components.rt4k.config_flow.async_probe"
PRO = VersionInfo(model="RT4KPRO", firmware="1.99.29", build=None)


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


@pytest.fixture
def config_dir(hass: HomeAssistant, tmp_path: Path) -> Any:
    """A config folder of the test's own, for files the integration keeps or deletes."""
    before = hass.config.config_dir
    hass.config.config_dir = str(tmp_path)
    yield tmp_path
    hass.config.config_dir = before


def _ports(*esps: FakeESP, extra: tuple[str, ...] = ()) -> list[SimpleNamespace]:
    ports = [SimpleNamespace(device=esp.url, description="ESPHome serial proxy") for esp in esps]
    ports += [SimpleNamespace(device=url, description="Other port") for url in extra]
    return ports


def _choices(result: dict[str, Any], field: str) -> list[dict[str, str]]:
    for key, selector in result["data_schema"].schema.items():
        if str(key) == field:
            return list(selector.config["options"])
    raise AssertionError(f"no {field} in the form")


async def _unload_all(hass: HomeAssistant) -> None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# ------------------------------------------------------------ a new RetroTINK


async def test_user_flow(hass: HomeAssistant) -> None:
    """Only proxies on ESPs with the component are offered, the RT4K's own first."""
    esp = add_esp(hass)
    aux = add_esp(
        hass, port_name="RS-232 Port 1", title="AUX-2", node="aux-2", mac="11:22:33:44:55:66"
    )
    bare = add_esp(hass, component=False, title="Plain", node="plain", mac="22:33:44:55:66:77")
    with patch(SCAN, AsyncMock(return_value=_ports(aux, bare, esp, extra=("/dev/ttyUSB0",)))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "port"
        assert [choice["value"] for choice in _choices(result, "device")] == [esp.url, aux.url]
        assert _choices(result, "device")[0]["label"] == "AV Controller: RT4K HD-15"
        with patch(PROBE, AsyncMock(return_value=PRO)) as probe:
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {"device": esp.url}
            )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "RetroTINK 4K Pro"
    assert result["data"] == {"device": esp.url}
    assert result["options"]["transfer_baud"] == 115200
    probe.assert_awaited_once_with(esp.url, 9600)
    await hass.async_block_till_done()
    await _unload_all(hass)


async def test_user_flow_errors(hass: HomeAssistant) -> None:
    """A silent RT4K is an error on the form; skipping the check adds it anyway."""
    esp = add_esp(hass)
    with patch(SCAN, AsyncMock(return_value=_ports(esp))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        with patch(PROBE, AsyncMock(side_effect=RT4KNoResponse("silent"))):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {"device": esp.url}
            )
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": "no_reply"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"device": esp.url, "skip_check": True}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "RetroTINK 4K"
    await hass.async_block_till_done()
    # the same proxy again is refused
    with patch(SCAN, AsyncMock(return_value=_ports(esp))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"device": esp.url, "skip_check": True}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    await _unload_all(hass)


async def test_no_component(hass: HomeAssistant) -> None:
    """No ESP with both a serial proxy and the component: stop, pointing at the setup guide."""
    bare = add_esp(hass, component=False)
    with patch(SCAN, AsyncMock(return_value=_ports(bare))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_component"
    assert result["description_placeholders"]["url"].endswith("/docs/setup.md")


async def test_usb_entry(hass: HomeAssistant) -> None:
    """A USB proxy is probed from 2,000,000 baud and keeps that speed for sessions."""
    esp = add_esp(hass, port_name="RT4K USB", port_type="USB_SERIAL")
    with patch(SCAN, AsyncMock(return_value=_ports(esp))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        with patch(PROBE, AsyncMock(return_value=PRO)) as probe:
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {"device": esp.url}
            )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["transfer_baud"] == 2000000
    probe.assert_awaited_once_with(esp.url, 2000000)
    await hass.async_block_till_done()
    await _unload_all(hass)


async def test_reconfigure_to_usb(hass: HomeAssistant) -> None:
    """Moving an entry from the HD-15 pins to USB gives it USB's working speed."""
    hd15 = add_esp(hass)
    usb = add_esp(
        hass, port_name="RT4K USB", port_type="USB_SERIAL", title="AUX-2", node="aux-2",
        mac="11:22:33:44:55:66",
    )
    entry = rt4k_entry(hd15)
    entry.add_to_hass(hass)
    with patch(SCAN, AsyncMock(return_value=_ports(hd15, usb))):
        result = await entry.start_reconfigure_flow(hass)
        assert result["step_id"] == "reconfigure"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"device": usb.url, "skip_check": True}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["device"] == usb.url
    assert entry.options["transfer_baud"] == 2000000
    await hass.async_block_till_done()
    await _unload_all(hass)


# ------------------------------------------------------------ moving an rt4k_hd15 entry over

OLD_ENTITIES = (
    ("remote", "remote", "retrotink_4k_pro"),
    ("media_player", "media_player", "retrotink_4k_pro"),
    ("select", "profile", "retrotink_4k_pro_profile"),
    ("select", "favorite", "retrotink_4k_pro_favorite_profile"),
    ("button", "screenshot", "retrotink_4k_pro_take_screenshot"),
    ("image", "screenshot", "retrotink_4k_pro_screenshot"),
    ("update", "firmware", "retrotink_4k_pro_firmware"),
    ("select", "input", "retrotink_4k_pro_input"),
    ("select", "output", "retrotink_4k_pro_output_resolution"),
    ("sensor", "loaded_profile", "retrotink_4k_pro_loaded_profile"),
)
SHOT_META = {
    "source": "output",
    "path": "/screenshots/snap 1.png",
    "width": 8,
    "height": 4,
    "preview_width": 4,
    "preview_height": 2,
    "hdr": False,
    "taken": "2026-12-13T05:00:00+00:00",
}


def _old_entry(hass: HomeAssistant, esp: FakeESP, hass_storage: dict[str, Any]) -> MockConfigEntry:
    """An rt4k_hd15 0.7.2 entry with its device, entities and favorites, its code gone."""
    old = MockConfigEntry(
        domain=OLD_DOMAIN,
        version=1,
        title="RetroTINK 4K Pro",
        data={"device": esp.url},
        options={
            "transfer_baud": 500000,
            "restore_baud": True,
            "idle_close": 30,
            "poll_interval": 5,
            "profile_source": "folder",
            "profile_folder": "/profile/DV1",
            "profile_subfolders": False,
            "firmware_channel": "experimental",
            "screenshot_source": "input",
        },
    )
    old.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Living room")
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=old.entry_id,
        identifiers={(OLD_DOMAIN, old.entry_id)},
        manufacturer="RetroTINK",
        name="RetroTINK 4K Pro",
    )
    dev_reg.async_update_device(device.id, area_id=area.id, name_by_user="Tink")
    ent_reg = er.async_get(hass)
    for platform, key, object_id in OLD_ENTITIES:
        ent_reg.async_get_or_create(
            platform,
            OLD_DOMAIN,
            f"{old.entry_id}_{key}",
            config_entry=old,
            device_id=device.id,
            suggested_object_id=object_id,
        )
    ent_reg.async_update_entity("remote.retrotink_4k_pro", name="Tink remote", icon="mdi:rabbit")
    hass_storage[f"{OLD_DOMAIN}.{old.entry_id}"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{OLD_DOMAIN}.{old.entry_id}",
        "data": {"favorites": ["/profile/SNES.rt4"], "status_screens": None, "status_planes": []},
    }
    return old


async def test_move_earlier_entry(
    hass: HomeAssistant, hass_storage: dict[str, Any], config_dir: Path
) -> None:
    """Moving keeps the entity IDs and their names, the options, favorites, area and screenshot."""
    esp = add_esp(hass)
    old = _old_entry(hass, esp, hass_storage)
    old_shot = config_dir / ".storage" / OLD_DOMAIN / f"{old.entry_id}.png"
    old_shot.parent.mkdir(parents=True)
    rows = [bytes([x, y, 0]) * 4 for x, y in ((1, 2), (3, 4))]
    old_shot.write_bytes(encode_png(4, 2, rows, meta=SHOT_META))

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["move", "port"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "move"}
    )
    assert result["step_id"] == "move"
    assert _choices(result, "moved_from") == [
        {"value": old.entry_id, "label": "RetroTINK 4K Pro (RT4K HD-15)"}
    ]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"moved_from": old.entry_id}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.title == "RetroTINK 4K Pro"
    assert entry.data == {"device": esp.url}
    assert entry.options["transfer_baud"] == 500000
    assert entry.options["profile_folder"] == "/profile/DV1"
    assert entry.options["screenshot_source"] == "input"
    assert "poll_interval" not in entry.options
    assert hass.config_entries.async_get_entry(old.entry_id) is None

    ent_reg = er.async_get(hass)
    remote = ent_reg.async_get("remote.retrotink_4k_pro")
    assert remote.platform == DOMAIN
    assert remote.config_entry_id == entry.entry_id
    assert remote.unique_id == f"{entry.entry_id}_remote"
    assert (remote.name, remote.icon) == ("Tink remote", "mdi:rabbit")
    for platform, key, object_id in OLD_ENTITIES:
        moved = ent_reg.async_get(f"{platform}.{object_id}")
        if key in ("input", "output", "loaded_profile"):
            assert moved is None
        else:
            assert moved is not None and moved.platform == DOMAIN, f"{platform}.{object_id}"
    assert not [e for e in ent_reg.entities.values() if e.entity_id.endswith("_2")]
    assert hass.states.get("remote.retrotink_4k_pro").state == STATE_ON

    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert device.area_id == ar.async_get(hass).async_get_area_by_name("Living room").id
    assert device.name_by_user == "Tink"
    assert remote.device_id == device.id
    assert not dr.async_entries_for_config_entry(dev_reg, old.entry_id)

    manager: RT4KManager = entry.runtime_data
    assert manager.favorites == ["/profile/SNES.rt4"]
    assert f"{OLD_DOMAIN}.{old.entry_id}" not in hass_storage
    assert manager.screenshot is not None and manager.screenshot.path == "/screenshots/snap 1.png"
    assert not old_shot.exists()
    assert (config_dir / ".storage" / DOMAIN / f"{entry.entry_id}.png").is_file()
    await _unload_all(hass)


async def test_move_to_a_used_proxy(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    """An earlier entry on a proxy that is set up already is refused."""
    esp = add_esp(hass)
    old = _old_entry(hass, esp, hass_storage)
    rt4k_entry(esp).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "move"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"moved_from": old.entry_id}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_new_beside_earlier(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    """Setting up another RetroTINK while an earlier entry exists goes to the port form."""
    esp = add_esp(hass)
    _old_entry(hass, esp, hass_storage)
    with patch(SCAN, AsyncMock(return_value=_ports(esp))):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "port"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "port"


# ------------------------------------------------------------ the leftover folder


def _write_folder(config_dir: Path, documentation: str) -> Path:
    folder = config_dir / "custom_components" / OLD_DOMAIN
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps({"domain": OLD_DOMAIN, "documentation": documentation, "version": "0.7.2"})
    )
    (folder / "__init__.py").write_text("")
    return folder


def test_earlier_folder_checks(tmp_path: Path) -> None:
    """Only this project's earlier folder is recognized, and deleting it leaves others alone."""
    assert earlier_folder(str(tmp_path)) is None
    folder = _write_folder(tmp_path, "https://github.com/someone-else/other")
    assert earlier_folder(str(tmp_path)) is None
    assert remove_earlier_folder(str(tmp_path)) is False
    assert folder.is_dir()
    (folder / "manifest.json").write_text(
        json.dumps({"domain": OLD_DOMAIN, "documentation": "https://github.com/your-account/rt4k-hd15"})
    )
    assert earlier_folder(str(tmp_path)) == folder
    assert remove_earlier_folder(str(tmp_path)) is True
    assert not folder.exists()
    assert remove_earlier_folder(str(tmp_path)) is True


async def test_earlier_folder_repair(
    hass: HomeAssistant, hass_storage: dict[str, Any], config_dir: Path
) -> None:
    """The repair shows once no rt4k_hd15 entry needs the folder, and deletes it."""
    folder = _write_folder(config_dir, "https://github.com/runzaring/rt4k-hd15")
    esp = add_esp(hass)
    old = _old_entry(hass, esp, hass_storage)
    issues = ir.async_get(hass)
    await async_check_earlier_folder(hass)
    assert issues.async_get_issue(DOMAIN, ISSUE_EARLIER_FOLDER) is None

    flow = EarlierFolderFlow()
    flow.hass = hass
    flow.handler = DOMAIN
    flow.flow_id = "fix"
    result = await flow.async_step_confirm({})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "still_used"
    assert folder.is_dir()

    # set up the integration, so removing the earlier entry raises the issue
    entry = rt4k_entry(esp)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(old.entry_id)
    await hass.async_block_till_done()
    issue = issues.async_get_issue(DOMAIN, ISSUE_EARLIER_FOLDER)
    assert issue is not None and issue.is_fixable
    assert issue.translation_placeholders == {"folder": f"custom_components/{OLD_DOMAIN}"}

    result = await flow.async_step_init()
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm"
    result = await flow.async_step_confirm({})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert not folder.exists()
    await async_check_earlier_folder(hass)
    assert issues.async_get_issue(DOMAIN, ISSUE_EARLIER_FOLDER) is None
    await _unload_all(hass)
