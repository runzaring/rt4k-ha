"""The profile the RT4K has loaded."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RT4KLiveCoordinator
from .entity import RT4KOnEntity
from .manager import RT4KConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the loaded-profile sensor of one RT4K."""
    async_add_entities([RT4KProfileSensor(entry.runtime_data.coordinator)])


class RT4KProfileSensor(RT4KOnEntity, SensorEntity):
    """The loaded profile's name (its file name without .rt4); its path as an attribute."""

    _attr_translation_key = "loaded_profile"

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        super().__init__(coordinator, "loaded_profile")

    @property
    def available(self) -> bool:
        """Unavailable in standby, and when the firmware cannot report its profile."""
        live = self.live
        return super().available and live is not None and live.profile is not None

    @property
    def native_value(self) -> str | None:
        """The profile's name."""
        live = self.live
        if live is None or live.profile is None:
            return None
        return live.profile.name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Where the profile is on the SD card."""
        live = self.live
        profile = live.profile if live is not None else None
        return {"path": profile.path if profile is not None else None}
