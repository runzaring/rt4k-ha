"""Services for scripts and automations."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er

from .client import RT4KError, join_path, normalize_path
from .const import DOMAIN, SHOT_SOURCES
from .manager import Job, RT4KManager, async_get_settings_map
from .profile import ProfileError, mode_name
from .websocket_api import get_manager

ATTR_ENTRY = "config_entry_id"
ATTR_PATH = "path"
ATTR_SOURCE = "source"
ATTR_TARGET = "target"
ATTR_DESTINATION = "destination"
ATTR_OVERWRITE = "overwrite"
ATTR_RECURSIVE = "recursive"

_BASE = {vol.Optional(ATTR_ENTRY): cv.string}

LIST_SCHEMA = vol.Schema({**_BASE, vol.Optional(ATTR_PATH, default="/"): cv.string})
DOWNLOAD_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_DESTINATION, default="/media/rt4k"): cv.string,
        vol.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
    }
)
UPLOAD_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_SOURCE): cv.string,
        vol.Required(ATTR_TARGET): cv.string,
        vol.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
    }
)
DELETE_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_RECURSIVE, default=False): cv.boolean,
    }
)
MOVE_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_SOURCE): cv.string,
        vol.Required(ATTR_TARGET): cv.string,
        vol.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
    }
)
PATH_SCHEMA = vol.Schema({**_BASE, vol.Required(ATTR_PATH): cv.string})
ATTR_SETTINGS = "settings"
ATTR_INPUT_MODE = "input_mode"
ATTR_AUDIO_PORT = "audio_port"
ATTR_LOAD = "load"
GET_PROFILE_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_SETTINGS): vol.All(cv.ensure_list, [cv.string]),
    }
)
SET_PROFILE_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_PATH): cv.string,
        vol.Required(ATTR_SETTINGS): vol.Schema({cv.string: vol.Any(str, int, float, None)}),
        vol.Optional(ATTR_INPUT_MODE): vol.All(vol.Coerce(int), vol.Range(min=0, max=127)),
        vol.Optional(ATTR_AUDIO_PORT): vol.All(vol.Coerce(int), vol.Range(min=0, max=7)),
        vol.Optional(ATTR_TARGET): cv.string,
        vol.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
        vol.Optional(ATTR_LOAD, default=False): cv.boolean,
    }
)
ENTRY_SCHEMA = vol.Schema(_BASE)
ATTR_COMMAND = "command"
SCREENSHOT_SCHEMA = vol.Schema({**_BASE, vol.Optional(ATTR_SOURCE): vol.In(SHOT_SOURCES)})
COMMAND_SCHEMA = vol.Schema({**_BASE, vol.Required(ATTR_COMMAND): cv.string})


def _manager(hass: HomeAssistant, call: ServiceCall) -> RT4KManager:
    try:
        return get_manager(hass, call.data.get(ATTR_ENTRY))
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err


async def _finish(job: Job) -> Job:
    """Wait for a job; raise if it did not succeed."""
    assert job.task is not None
    await job.task
    if job.state != "done":
        raise HomeAssistantError(f"{job.title} failed: {job.error}")
    return job


def _allowed(hass: HomeAssistant, path: str) -> Path:
    local = Path(path)
    if not local.is_absolute():
        local = Path(hass.config.path(path))
    if not hass.config.is_allowed_path(str(local)):
        raise ServiceValidationError(
            f"{local} is not an allowed path; add it to allowlist_external_dirs in "
            "configuration.yaml (/media and /config/www are allowed by default)"
        )
    return local


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the services once for the domain."""

    async def list_files(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        try:
            listing = await manager.async_list(call.data[ATTR_PATH])
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        return {
            "path": listing.path,
            "complete": listing.complete,
            "entries": [entry.as_dict() for entry in listing.entries],
        }

    async def download(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        destination = _allowed(hass, call.data[ATTR_DESTINATION])
        try:
            job = manager.async_start_save(
                call.data[ATTR_PATH], str(destination), overwrite=call.data[ATTR_OVERWRITE]
            )
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        job = await _finish(job)
        return {"saved": job.saved, "bytes": job.done}

    async def upload(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        source = _allowed(hass, call.data[ATTR_SOURCE])
        if not await hass.async_add_executor_job(source.exists):
            raise ServiceValidationError(f"{source} does not exist")
        target_raw = call.data[ATTR_TARGET]
        try:
            # like cp: a target ending in / or naming a folder receives the source by name
            target = normalize_path(target_raw)
            if target_raw.endswith("/") or target == "/":
                target = join_path(target, source.name)
            else:
                existing = await manager.async_stat(target)
                if existing is not None and existing.is_dir:
                    target = join_path(target, source.name)
            job = manager.async_start_send(source, target, overwrite=call.data[ATTR_OVERWRITE])
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        job = await _finish(job)
        return {"path": target, "files": job.saved, "bytes": job.done}

    async def delete(call: ServiceCall) -> None:
        manager = _manager(hass, call)
        try:
            job = manager.async_start_delete(
                call.data[ATTR_PATH], recursive=call.data[ATTR_RECURSIVE]
            )
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        await _finish(job)

    async def move(call: ServiceCall) -> None:
        manager = _manager(hass, call)
        try:
            await manager.async_move(
                call.data[ATTR_SOURCE], call.data[ATTR_TARGET], overwrite=call.data[ATTR_OVERWRITE]
            )
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

    async def create_folder(call: ServiceCall) -> None:
        manager = _manager(hass, call)
        try:
            await manager.async_mkdir(call.data[ATTR_PATH])
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

    async def load_profile(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        try:
            relative = await manager.async_load_profile(call.data[ATTR_PATH])
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        return {"profile": relative}

    async def get_profile_settings(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        settings_map = await async_get_settings_map(hass)
        try:
            doc = await manager.async_read_profile(call.data[ATTR_PATH])
            wanted = [settings_map.find(name) for name in call.data.get(ATTR_SETTINGS, [])]
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        if not doc.get("editable"):
            raise HomeAssistantError(
                f"{doc['path']} has a {doc['body_size']}-byte settings block, not the "
                f"{doc['expected_body_size']}-byte layout this integration knows"
            )
        modes = doc["modes_used"]
        out: dict[str, object] = {}
        for setting in wanted or [s for s in settings_map.settings if not s.hidden]:
            value = doc["values"][setting.id]

            def shown(pair: list, setting=setting) -> object:
                # null means the bytes hold a value no map names; say which
                if pair[0] is None and setting.zero_means:
                    return setting.zero_means
                if pair[0] is None and setting.type != "text":
                    return f"unknown (0x{pair[1].split('|')[0]})"
                return pair[0]

            if setting.per == "mode":
                out[setting.key] = {mode_name(m): shown(value[m]) for m in modes}
            elif setting.per == "port":
                out[setting.key] = {f"Audio port {k}": shown(v) for k, v in enumerate(value)}
            else:
                out[setting.key] = shown(value)
        return {
            "path": doc["path"],
            "crc_ok": doc["crc_ok"],
            "input_modes": {str(m): mode_name(m) for m in modes},
            "settings": out,
        }

    async def set_profile_settings(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        settings_map = await async_get_settings_map(hass)
        edits = []
        try:
            for name, value in call.data[ATTR_SETTINGS].items():
                setting = settings_map.find(name)
                edit: dict[str, object] = {"id": setting.id, "value": value}
                if setting.per == "mode":
                    if ATTR_INPUT_MODE not in call.data:
                        raise ServiceValidationError(
                            f"{setting.key} is kept per input mode: give input_mode"
                        )
                    edit["element"] = call.data[ATTR_INPUT_MODE]
                elif setting.per == "port":
                    if ATTR_AUDIO_PORT not in call.data:
                        raise ServiceValidationError(
                            f"{setting.key} is kept per audio input: give audio_port"
                        )
                    edit["element"] = call.data[ATTR_AUDIO_PORT]
                edits.append(edit)
            result = await manager.async_save_profile(
                call.data[ATTR_PATH],
                edits,
                target=call.data.get(ATTR_TARGET),
                overwrite=call.data[ATTR_OVERWRITE],
                load=call.data[ATTR_LOAD],
                check=False,
            )
        except ProfileError as err:
            raise ServiceValidationError(str(err)) from err
        except (RT4KError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        return {"path": result["path"], "changes": result["changes"], "loaded": result["loaded"]}

    async def wake(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        try:
            result = await manager.async_wake()
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
        return {"result": result}

    async def take_screenshot(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        try:
            job = manager.async_start_screenshot(call.data.get(ATTR_SOURCE))
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
        await _finish(job)
        shot = manager.screenshot
        if shot is None:
            raise HomeAssistantError("The screenshot was taken but its copy is missing")
        entity_id = er.async_get(hass).async_get_entity_id(
            "image", DOMAIN, f"{manager.entry.entry_id}_screenshot"
        )
        return {
            "path": shot.path,
            "source": shot.source,
            "width": shot.width,
            "height": shot.height,
            "hdr": shot.hdr,
            "taken": shot.taken,
            "image_entity_id": entity_id,
        }

    async def send_serial_command(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass, call)
        try:
            reply = await manager.async_typed_command(call.data[ATTR_COMMAND])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
        return {"command": call.data[ATTR_COMMAND].strip(), "reply": reply}

    hass.services.async_register(
        DOMAIN,
        "list_files",
        list_files,
        schema=LIST_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "download",
        download,
        schema=DOWNLOAD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, "upload", upload, schema=UPLOAD_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, "delete", delete, schema=DELETE_SCHEMA)
    hass.services.async_register(DOMAIN, "move", move, schema=MOVE_SCHEMA)
    hass.services.async_register(DOMAIN, "create_folder", create_folder, schema=PATH_SCHEMA)
    hass.services.async_register(
        DOMAIN,
        "load_profile",
        load_profile,
        schema=PATH_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "get_profile_settings",
        get_profile_settings,
        schema=GET_PROFILE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "set_profile_settings",
        set_profile_settings,
        schema=SET_PROFILE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, "wake", wake, schema=ENTRY_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(
        DOMAIN,
        "take_screenshot",
        take_screenshot,
        schema=SCREENSHOT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "send_serial_command",
        send_serial_command,
        schema=COMMAND_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
