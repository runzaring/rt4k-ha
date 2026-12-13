"""RetroTINK: browse and manage the RT4K's SD card over its HD-15 serial port.

The serial port is normally an ESPHome serial proxy wired to the HD-15 serial
pins, which Home Assistant offers as an ``esphome-hass://`` port. Each RT4K
also gets a firmware update entity fed by one of RetroTINK's firmware pages
(experimental builds unless the options say release builds), a remote, pickers
for profile, input and output, and a screenshot button and image.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PANEL_ELEMENT, PANEL_ICON, PANEL_TITLE, PANEL_URL, STATIC_URL
from .coordinator import RT4KLiveCoordinator
from .http_api import async_register_views
from .manager import RT4KConfigEntry, RT4KManager, screenshot_file
from .services import async_setup_services
from .websocket_api import async_setup_websocket_api

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.UPDATE,
]

_FRONTEND_DIR = Path(__file__).parent / "frontend"
_DATA_PANEL = f"{DOMAIN}_panel_registered"


def _panel_hash() -> str:
    """Short hash of the panel script, so browsers load it again after any change."""
    try:
        digest = hashlib.sha256()
        for name in (
            "rt4k-files-panel.js",
            "rt4k-profile-editor.js",
            "rt4k-remote.js",
            "rt4k-console.js",
        ):
            digest.update((_FRONTEND_DIR / name).read_bytes())
        return digest.hexdigest()[:12]
    except OSError:
        return "0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket commands, HTTP endpoints, services and panel files."""
    async_setup_websocket_api(hass)
    async_register_views(hass)
    async_setup_services(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(_FRONTEND_DIR), cache_headers=False)]
    )
    hass.data[f"{DOMAIN}_panel_hash"] = await hass.async_add_executor_job(_panel_hash)
    return True


async def _async_register_panel(hass: HomeAssistant) -> None:
    if hass.data.get(_DATA_PANEL):
        return
    hass.data[_DATA_PANEL] = True
    panel_hash = hass.data.get(f"{DOMAIN}_panel_hash", "0")
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/rt4k-files-panel.js?v={panel_hash}",
        require_admin=True,
        config={"domain": DOMAIN},
    )


async def async_setup_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Set up one RT4K."""
    manager = RT4KManager(hass, entry)
    entry.runtime_data = manager
    manager.coordinator = RT4KLiveCoordinator(hass, entry, manager)
    manager.async_setup_device()
    await manager.async_load_screenshot()
    await _async_register_panel(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    @callback
    def first_poll(_hass: HomeAssistant) -> None:
        # once Home Assistant runs, so a slow serial bridge does not hold up its start
        entry.async_create_background_task(
            hass, manager.coordinator.async_refresh(), f"{DOMAIN} first poll"
        )

    entry.async_on_unload(async_at_started(hass, first_poll))


async def _async_options_updated(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """New speed or idle settings apply from the next session; a new folder lists again."""
    manager = entry.runtime_data
    await manager.async_reset()
    if manager.coordinator is not None:
        manager.coordinator.apply_options()
    manager.mark_profile_list_stale()
    manager.notify_options()
    await manager.async_refresh_live()


async def async_remove_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Forget the RT4K's kept screenshot."""
    path = screenshot_file(hass, entry.entry_id)
    await hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))


async def async_unload_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Release the port and, with the last RT4K gone, the panel."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    await entry.runtime_data.async_shutdown()
    others = [
        e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]
    if not others and hass.data.pop(_DATA_PANEL, False):
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
