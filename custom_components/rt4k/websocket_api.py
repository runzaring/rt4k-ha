"""Websocket commands used by the RetroTINK panel (admin only)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import functools
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback

from .client import (
    RT4KConnectionError,
    RT4KError,
    RT4KExists,
    RT4KNoResponse,
    RT4KNotEmpty,
    RT4KNotFound,
    RT4KUnsupported,
)
from .const import DOMAIN, SHOT_SOURCES
from .control import resolve_key
from .manager import RT4KManager, RT4KProfileChanged, async_get_settings_map
from .profile import ProfileError

_ERROR_CODES: list[tuple[type[Exception], str]] = [
    (RT4KProfileChanged, "profile_changed"),
    (ProfileError, "profile_invalid"),
    (RT4KNotFound, "rt4k_not_found"),
    (RT4KExists, "rt4k_exists"),
    (RT4KNotEmpty, "rt4k_not_empty"),
    (RT4KNoResponse, "rt4k_no_reply"),
    (RT4KUnsupported, "rt4k_unsupported"),
    (RT4KConnectionError, "rt4k_port_error"),
    (RT4KError, "rt4k_error"),
    (ValueError, "invalid_format"),
]


def get_manager(hass: HomeAssistant, entry_id: str | None) -> RT4KManager:
    """The manager of a loaded entry; the only one when entry_id is None."""
    entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if entry_id is None:
        if len(entries) == 1:
            return entries[0].runtime_data
        raise ValueError("Say which RT4K to use (more than one or none is set up)")
    for entry in entries:
        if entry.entry_id == entry_id:
            return entry.runtime_data
    raise ValueError("That RT4K is not set up or not loaded")


def _handler(
    func: Callable[[HomeAssistant, RT4KManager, dict[str, Any]], Awaitable[Any]],
) -> Callable[..., Awaitable[None]]:
    """Run func and turn its result or error into a websocket reply."""

    @functools.wraps(func)
    async def wrapper(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
    ) -> None:
        try:
            manager = get_manager(hass, msg.get("entry_id"))
            result = await func(hass, manager, msg)
        except Exception as err:  # noqa: BLE001
            for kind, code in _ERROR_CODES:
                if isinstance(err, kind):
                    connection.send_error(msg["id"], code, str(err))
                    return
            raise
        connection.send_result(msg["id"], result)

    return wrapper


ENTRY = vol.Optional("entry_id")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/entries"})
@callback
def ws_entries(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the configured RT4Ks."""
    result = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        item: dict[str, Any] = {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "loaded": entry.state is ConfigEntryState.LOADED,
        }
        if entry.state is ConfigEntryState.LOADED:
            item["status"] = entry.runtime_data.status()
        result.append(item)
    connection.send_result(msg["id"], result)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe", ENTRY: str})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Follow one RT4K's connection state and jobs."""
    try:
        manager = get_manager(hass, msg.get("entry_id"))
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return

    @callback
    def forward(event: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], event))

    connection.subscriptions[msg["id"]] = manager.async_add_listener(forward)
    connection.send_result(msg["id"])
    connection.send_message(
        websocket_api.event_message(
            msg["id"],
            {"type": "snapshot", "entry_id": manager.entry.entry_id, **manager.snapshot()},
        )
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/connect",
        ENTRY: str,
        vol.Optional("full_scan", default=False): bool,
    }
)
@websocket_api.async_response
@_handler
async def ws_connect(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Open the session (or reuse it) and report the RT4K's details."""
    return await manager.async_connect(full_scan=msg["full_scan"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/list", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_list(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """List a folder."""
    listing = await manager.async_list(msg["path"])
    return {
        "path": listing.path,
        "entries": [entry.as_dict() for entry in listing.entries],
        "reported": listing.reported,
        "complete": listing.complete,
        "truncated": listing.truncated,
    }


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/stat", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_stat(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Look up one path; null when it does not exist."""
    entry = await manager.async_stat(msg["path"])
    return entry.as_dict() if entry else None


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/df", ENTRY: str})
@websocket_api.async_response
@_handler
async def ws_df(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """SD card space."""
    disk = await manager.async_disk_free()
    return {"total_kib": disk.total_kib, "free_kib": disk.free_kib}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/mkdir", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_mkdir(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Create a folder."""
    await manager.async_mkdir(msg["path"])
    return {}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/move",
        ENTRY: str,
        vol.Required("source"): str,
        vol.Required("target"): str,
        vol.Optional("overwrite", default=False): bool,
    }
)
@websocket_api.async_response
@_handler
async def ws_move(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Rename or move."""
    await manager.async_move(msg["source"], msg["target"], overwrite=msg["overwrite"])
    return {}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/delete",
        ENTRY: str,
        vol.Required("path"): str,
        vol.Optional("recursive", default=False): bool,
    }
)
@websocket_api.async_response
@_handler
async def ws_delete(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Start deleting a file or folder."""
    job = manager.async_start_delete(msg["path"], recursive=msg["recursive"])
    return {"job_id": job.id}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/load_profile", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_load_profile(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Load a profile from /profile."""
    return {"profile": await manager.async_load_profile(msg["path"])}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/favorite",
        ENTRY: str,
        vol.Required("path"): str,
        vol.Optional("favorite", default=True): bool,
        vol.Optional("index"): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.async_response
@_handler
async def ws_favorite(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Star or unstar a profile; with index, move it to that place. The list as it is now."""
    favorites = manager.async_set_favorite(msg["path"], msg["favorite"], msg.get("index"))
    return {"favorites": favorites}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/read_status_screens", ENTRY: str}
)
@websocket_api.async_response
@_handler
async def ws_read_status_screens(
    hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]
) -> Any:
    """Press STAT and DIAG and read what they show; "status_screens" events tell the progress."""
    return await manager.async_read_status_screens()


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/download", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_download(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Start a download; fetch the result from the download URL when the job is done."""
    job = manager.async_start_download(msg["path"])
    return {"job_id": job.id}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/cancel", ENTRY: str, vol.Required("job_id"): str}
)
@websocket_api.async_response
@_handler
async def ws_cancel(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Cancel a job."""
    return {"cancelled": manager.async_cancel_job(msg["job_id"])}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clear_jobs", ENTRY: str})
@websocket_api.async_response
@_handler
async def ws_clear_jobs(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Forget finished jobs."""
    return {"removed": manager.async_clear_jobs()}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/wake", ENTRY: str})
@websocket_api.async_response
@_handler
async def ws_wake(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Wake the RT4K from standby."""
    return {"result": await manager.async_power(True)}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/mirror", ENTRY: str})
@callback
def ws_mirror(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Follow the RT4K's on-screen menu; it is read only while someone follows it.

    Events: {"type": "font", "font": {...}} once per firmware, and
    {"type": "screen", "power", "menu", "message", "planes", "note", ...}
    whenever what the RT4K shows changes.
    """
    try:
        manager = get_manager(hass, msg.get("entry_id"))
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return

    @callback
    def forward(event: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], event))

    connection.send_result(msg["id"])
    connection.subscriptions[msg["id"]] = manager.mirror.watch(forward)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/press", ENTRY: str, vol.Required("key"): str}
)
@websocket_api.async_response
@_handler
async def ws_press(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Press a remote button (or power_on / power_off) from the panel's remote."""
    key = resolve_key(msg["key"])
    press = await manager.async_press(key, quiet=True)
    # the menu mirror's first screen after it carries this number in "answers"
    return {"key": key, "press": press}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/screenshot",
        ENTRY: str,
        vol.Optional("source"): vol.In(SHOT_SOURCES),
    }
)
@websocket_api.async_response
@_handler
async def ws_screenshot(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Take a screenshot (or join the one being taken); its progress comes as job events.

    The small copy comes from the screenshot URL; "screenshot" events say when it changes.
    """
    job = manager.async_start_screenshot(msg.get("source"))
    return {"job_id": job.id}


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/command", ENTRY: str, vol.Required("command"): str}
)
@websocket_api.async_response
@_handler
async def ws_command(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Send a typed command line to the RT4K's serial console; the lines it answers."""
    reply = await manager.async_typed_command(msg["command"])
    return {"command": msg["command"].strip(), "reply": reply}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/release", ENTRY: str})
@websocket_api.async_response
@_handler
async def ws_release(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Return the RT4K to 9600 baud and free the serial port now."""
    await manager.async_reset()
    return {}


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/profile_schema"})
@websocket_api.async_response
async def ws_profile_schema(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The settings map: every setting the editor knows, its group and its values."""
    settings_map = await async_get_settings_map(hass)
    connection.send_result(msg["id"], settings_map.schema())


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/profile_read", ENTRY: str, vol.Required("path"): str}
)
@websocket_api.async_response
@_handler
async def ws_profile_read(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Download a profile and decode its settings."""
    return await manager.async_read_profile(msg["path"])


EDIT = vol.Schema(
    {
        vol.Required("id"): str,
        vol.Required("value"): vol.Any(str, int, float, None),
        vol.Optional("element"): vol.All(int, vol.Range(min=0, max=127)),
        vol.Optional("slot"): vol.All(int, vol.Range(min=0, max=31)),
    }
)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/profile_save",
        ENTRY: str,
        vol.Required("path"): str,
        vol.Required("edits"): [EDIT],
        vol.Optional("target"): str,
        vol.Optional("overwrite", default=False): bool,
        vol.Optional("load", default=False): bool,
        vol.Optional("check", default=True): bool,
    }
)
@websocket_api.async_response
@_handler
async def ws_profile_save(hass: HomeAssistant, manager: RT4KManager, msg: dict[str, Any]) -> Any:
    """Write edited settings back to the card (or to a new file), and load it if asked."""
    return await manager.async_save_profile(
        msg["path"],
        msg["edits"],
        target=msg.get("target"),
        overwrite=msg["overwrite"],
        load=msg["load"],
        check=msg["check"],
    )


@callback
def async_setup_websocket_api(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (
        ws_entries,
        ws_subscribe,
        ws_connect,
        ws_list,
        ws_stat,
        ws_df,
        ws_mkdir,
        ws_move,
        ws_delete,
        ws_load_profile,
        ws_favorite,
        ws_read_status_screens,
        ws_download,
        ws_cancel,
        ws_clear_jobs,
        ws_wake,
        ws_mirror,
        ws_press,
        ws_screenshot,
        ws_command,
        ws_release,
        ws_profile_schema,
        ws_profile_read,
        ws_profile_save,
    ):
        websocket_api.async_register_command(hass, command)
