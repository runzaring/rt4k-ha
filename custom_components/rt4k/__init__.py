"""RetroTINK: browse and manage the RT4K's SD card over its serial port.

The serial port is an ESPHome serial proxy wired to the RT4K's HD-15 serial
pins or its USB port, which Home Assistant offers as an ``esphome-hass://``
port. The same ESP runs the rt4k ESPHome component, which owns power, the
remote keys, the input, the output resolution and the loaded profile. This
integration adds what needs the SD card or Home Assistant itself: the panel,
the file services, a firmware update entity fed by one of RetroTINK's firmware
pages (experimental builds unless the options say release builds), thin remote
and media player entities over the component, pickers for profile and favorite
profile, and a screenshot button and image.

Before 0.8.0 the integration was rt4k_hd15; earlier.py moves those entries over.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    PANEL_ELEMENT,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL,
    STATIC_URL,
)
from .earlier import CONF_MOVED_FROM, OLD_DOMAIN, async_check_earlier_folder, async_move_earlier
from .http_api import async_register_views
from .manager import RT4KConfigEntry, RT4KManager, async_remove_store, screenshot_file
from .services import async_setup_services
from .websocket_api import async_setup_websocket_api

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.MEDIA_PLAYER,
    Platform.REMOTE,
    Platform.SELECT,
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
            "rt4k-diagnostics.js",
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

    @callback
    def _entry_changed(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        # the last rt4k_hd15 entry gone: its folder can go too
        if entry.domain == OLD_DOMAIN and change is ConfigEntryChange.REMOVED:
            hass.async_create_task(async_check_earlier_folder(hass), eager_start=False)

    async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _entry_changed)
    await async_check_earlier_folder(hass)
    return True


async def _async_register_panel(hass: HomeAssistant) -> None:
    if hass.data.get(_DATA_PANEL):
        return
    panel_hash = hass.data.get(f"{DOMAIN}_panel_hash", "0")
    try:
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
    except ValueError:
        # an rt4k_hd15 entry that was not moved over still shows its own panel there
        _LOGGER.warning(
            "The RetroTINK panel still belongs to the earlier rt4k_hd15 integration. Add "
            "RetroTINK again to move that entry over, or delete it, then reload this one"
        )
        return
    hass.data[_DATA_PANEL] = True


async def async_setup_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Set up one RT4K."""
    manager = RT4KManager(hass, entry)
    entry.runtime_data = manager
    manager.async_setup_device()
    if entry.data.get(CONF_MOVED_FROM):
        # added again after the rename: bring over the rt4k_hd15 entry it was made from
        await async_move_earlier(
            hass, entry, store=manager.store, screenshot=screenshot_file(hass, entry.entry_id)
        )
    await manager.async_load_screenshot()
    await manager.async_load_store()
    await _async_register_panel(hass)
    manager.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))


async def _async_options_updated(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """New speed or idle settings apply from the next session; a new folder lists again."""
    manager = entry.runtime_data
    await manager.async_reset()
    manager.mark_profile_list_stale()
    manager.notify_options()


async def async_remove_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Forget the RT4K's kept screenshot, favorites and status screens."""
    ir.async_delete_issue(hass, DOMAIN, f"component_{entry.entry_id}")
    path = screenshot_file(hass, entry.entry_id)
    await hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))
    await async_remove_store(hass, entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
    """Release the port and, with the last RT4K gone, the panel."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    await entry.runtime_data.async_shutdown()
    others = [
        e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]
    if not others and hass.data.pop(_DATA_PANEL, False):
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
