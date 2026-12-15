"""Moving an RT4K over from the integration's earlier name, rt4k_hd15 (before 0.8.0).

Home Assistant ties a config entry to its integration's domain, so an rt4k_hd15
entry can't become an rt4k one in place. Adding RetroTINK offers to move one
over instead: the new entry takes its title, serial proxy and options, and its
first setup moves the entities (keeping their entity IDs, names and history),
the device's area and name, the favorites, the status screens and the last
screenshot, then removes the old entry.

HACS installs the renamed integration next to the old custom_components/rt4k_hd15
folder and leaves that folder behind. Once no rt4k_hd15 entry is left, a repair
issue offers to delete it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
from typing import Any

from yarl import URL

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_DEVICE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.storage import STORAGE_DIR, Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

OLD_DOMAIN = "rt4k_hd15"
# set on a new entry until its first setup has moved the old one over
CONF_MOVED_FROM = "moved_from"
# The entities that carry over, by (platform, key); the input and output
# pickers and the loaded profile sensor are the rt4k ESPHome component's now
MOVED_ENTITIES = frozenset(
    {
        ("remote", "remote"),
        ("media_player", "media_player"),
        ("select", "profile"),
        ("select", "favorite"),
        ("button", "screenshot"),
        ("image", "screenshot"),
        ("update", "firmware"),
    }
)
ISSUE_EARLIER_FOLDER = "earlier_folder"
_STORE_VERSION = 1


@callback
def earlier_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    """The rt4k_hd15 entries still set up, which can be moved over."""
    entries = hass.config_entries.async_entries(
        OLD_DOMAIN, include_ignore=False, include_disabled=True
    )
    return sorted(entries, key=lambda entry: (entry.title.lower(), entry.entry_id))


def earlier_label(entry: ConfigEntry) -> str:
    """'RetroTINK 4K Pro (RT4K HD-15)': the entry's title and its port's name."""
    url = str(entry.data.get(CONF_DEVICE, ""))
    try:
        port = URL(url).query.get("port_name") or url.split("?", 1)[0]
    except ValueError:
        port = url
    return f"{entry.title} ({port})" if port else entry.title


def moved_options(entry: ConfigEntry, defaults: dict[str, Any]) -> dict[str, Any]:
    """The old entry's options that 0.8.0 still has (not the poll interval), over the defaults."""
    options = dict(defaults)
    for key, value in entry.options.items():
        if key in defaults:
            options[key] = value
    return options


def _old_store(hass: HomeAssistant, old_id: str) -> Store[dict[str, Any]]:
    return Store(hass, _STORE_VERSION, f"{OLD_DOMAIN}.{old_id}")


def _old_screenshot(hass: HomeAssistant, old_id: str) -> Path:
    return Path(hass.config.path(STORAGE_DIR, OLD_DOMAIN, f"{old_id}.png"))


async def async_move_earlier(
    hass: HomeAssistant, entry: ConfigEntry, *, store: Store[dict[str, Any]], screenshot: Path
) -> None:
    """Move the rt4k_hd15 entry that entry was made from over to it, then remove that one.

    Runs in entry's first setup, after its device exists and before its
    entities, favorites and screenshot load. store and screenshot are where
    entry keeps its own.
    """
    old_id = str(entry.data[CONF_MOVED_FROM])
    old = hass.config_entries.async_get_entry(old_id)
    if old is not None and old.domain != OLD_DOMAIN:
        old = None
    if old is not None and old.state is ConfigEntryState.LOADED:
        # its entities must be unloaded to move, and it must let go of the serial port
        if not await hass.config_entries.async_unload(old_id):
            _LOGGER.warning("The earlier RetroTINK entry %s did not unload cleanly", old.title)
    moved = _move_entities(hass, entry, old_id)
    _move_device_details(hass, entry, old_id)
    await _move_store(hass, old_id, store)
    await hass.async_add_executor_job(_move_screenshot, _old_screenshot(hass, old_id), screenshot)
    if old is not None:
        await hass.config_entries.async_remove(old_id)
    data = {key: value for key, value in entry.data.items() if key != CONF_MOVED_FROM}
    hass.config_entries.async_update_entry(entry, data=data)
    _LOGGER.info(
        "Moved %s over from the earlier rt4k_hd15 integration, with %d of its entities",
        entry.title,
        moved,
    )
    await async_check_earlier_folder(hass)


@callback
def _move_entities(hass: HomeAssistant, entry: ConfigEntry, old_id: str) -> int:
    ent_reg = er.async_get(hass)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    prefix = f"{old_id}_"
    moved = 0
    for reg_entry in er.async_entries_for_config_entry(ent_reg, old_id):
        if reg_entry.platform != OLD_DOMAIN or not reg_entry.unique_id.startswith(prefix):
            continue
        key = reg_entry.unique_id[len(prefix) :]
        if (reg_entry.domain, key) not in MOVED_ENTITIES:
            continue
        unique_id = f"{entry.entry_id}_{key}"
        if ent_reg.async_get_entity_id(reg_entry.domain, DOMAIN, unique_id) is not None:
            continue
        try:
            ent_reg.async_update_entity_platform(
                reg_entry.entity_id,
                DOMAIN,
                new_config_entry_id=entry.entry_id,
                new_unique_id=unique_id,
                new_device_id=device.id if device is not None else None,
            )
        except ValueError as err:
            _LOGGER.warning("Could not move %s over: %s", reg_entry.entity_id, err)
            continue
        moved += 1
    return moved


@callback
def _move_device_details(hass: HomeAssistant, entry: ConfigEntry, old_id: str) -> None:
    """The area, name and labels someone gave the old device."""
    dev_reg = dr.async_get(hass)
    old = dev_reg.async_get_device_by_identifier((OLD_DOMAIN, old_id), old_id)
    new = dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    if old is None or new is None:
        return
    changes: dict[str, Any] = {}
    if old.area_id and not new.area_id:
        changes["area_id"] = old.area_id
    if old.name_by_user and not new.name_by_user:
        changes["name_by_user"] = old.name_by_user
    if old.labels and not new.labels:
        changes["labels"] = set(old.labels)
    if changes:
        dev_reg.async_update_device(new.id, **changes)


async def _move_store(hass: HomeAssistant, old_id: str, store: Store[dict[str, Any]]) -> None:
    """Favorites and status screens, from .storage/rt4k_hd15.<entry id>."""
    old_store = _old_store(hass, old_id)
    try:
        data = await old_store.async_load()
    except Exception:  # noqa: BLE001 - a damaged old store only loses favorites
        _LOGGER.warning("Could not read the earlier RetroTINK favorites", exc_info=True)
        return
    if isinstance(data, dict) and data:
        await store.async_save(data)
    await old_store.async_remove()


def _move_screenshot(source: Path, target: Path) -> None:
    if not source.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(source, target)
    source.unlink(missing_ok=True)
    try:
        source.parent.rmdir()
    except OSError:
        pass  # not empty: another earlier entry's screenshot is still there


# ------------------------------------------------------------ the leftover folder


def earlier_folder(config_dir: str) -> Path | None:
    """custom_components/rt4k_hd15, when it holds this project's earlier version."""
    folder = Path(config_dir, "custom_components", OLD_DOMAIN)
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("domain") != OLD_DOMAIN:
        return None
    if not str(manifest.get("documentation", "")).rstrip("/").endswith("/rt4k-hd15"):
        return None
    return folder


def remove_earlier_folder(config_dir: str) -> bool:
    """Delete custom_components/rt4k_hd15 if it holds the earlier version; True once gone."""
    folder = earlier_folder(config_dir)
    if folder is None:
        return not Path(config_dir, "custom_components", OLD_DOMAIN).exists()
    if folder.is_symlink():
        folder.unlink()
    else:
        shutil.rmtree(folder)
    return True


async def async_check_earlier_folder(hass: HomeAssistant) -> None:
    """Offer to delete the leftover folder once no rt4k_hd15 entry needs it."""
    folder = await hass.async_add_executor_job(earlier_folder, hass.config.config_dir)
    if folder is None or earlier_entries(hass):
        ir.async_delete_issue(hass, DOMAIN, ISSUE_EARLIER_FOLDER)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_EARLIER_FOLDER,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_EARLIER_FOLDER,
        translation_placeholders={"folder": f"custom_components/{OLD_DOMAIN}"},
    )
