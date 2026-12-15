"""Diagnostics for RetroTINK."""

from __future__ import annotations

from dataclasses import asdict
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DATA_FIRMWARE_INDEX
from .manager import RT4KConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RT4KConfigEntry
) -> dict[str, Any]:
    """Connection state, options, the rt4k component, recent jobs, the firmware page and the
    last status screens.

    The port URL is redacted; favorites are counted, not listed.
    """
    manager = entry.runtime_data
    index = hass.data.get(DATA_FIRMWARE_INDEX)
    firmware: dict[str, Any] | None = None
    if index is not None:
        firmware = {
            "page": index.url,
            "builds": len(index.releases),
            "newest": [
                {"version": r.version, "date": r.date, "url": r.url, "sha256": r.sha256}
                for r in index.releases[:3]
            ],
            "read_seconds_ago": (
                round(time.monotonic() - index.read_at) if index.read_at is not None else None
            ),
        }
    live = manager.live
    return {
        "options": dict(entry.options),
        "status": manager.status(),
        "live": (
            {**asdict(live), "profiles": len(live.profiles) if live.profiles is not None else None}
            if live is not None
            else None
        ),
        "rt4k_component": manager.component.diagnostics(),
        "jobs": [job.as_dict() for job in manager.jobs.values()],
        "firmware": firmware,
        "menu_mirror": manager.mirror.diagnostics(),
        "favorites": len(manager.favorites),
        "status_screens": manager.status_screens_diagnostics(),
    }
