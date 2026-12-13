"""The last screenshot, as an image entity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .manager import RT4KConfigEntry, RT4KManager
from .screenshot import Preview


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the screenshot image of one RT4K."""
    async_add_entities([RT4KScreenshotImage(hass, entry.runtime_data)])


class RT4KScreenshotImage(ImageEntity):
    """The small copy of the last screenshot; the full picture stays on the RT4K's card.

    It is kept across restarts. Its state is when the screenshot was taken.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "screenshot"
    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, manager: RT4KManager) -> None:
        super().__init__(hass)
        self._manager = manager
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_screenshot"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})
        self._show(manager.screenshot)

    def _show(self, shot: Preview | None) -> None:
        self._attr_image_last_updated = dt_util.parse_datetime(shot.taken) if shot else None
        attributes: dict[str, Any] = {}
        if shot is not None:
            attributes = {
                "source": shot.source,
                "path": shot.path,
                "width": shot.width,
                "height": shot.height,
                "hdr": shot.hdr,
            }
        self._attr_extra_state_attributes = attributes

    async def async_added_to_hass(self) -> None:
        """Follow new screenshots."""
        await super().async_added_to_hass()
        self.async_on_remove(self._manager.async_add_listener(self._on_manager_event))

    @callback
    def _on_manager_event(self, event: dict[str, Any]) -> None:
        if event.get("type") == "screenshot" and event.get("final"):
            self._show(self._manager.screenshot)
            self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """The PNG."""
        shot = self._manager.screenshot
        return shot.png if shot is not None else None
