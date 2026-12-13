"""The screenshot button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import RT4KError
from .coordinator import RT4KLiveCoordinator
from .entity import RT4KOnEntity
from .manager import RT4KConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the screenshot button of one RT4K."""
    async_add_entities([RT4KScreenshotButton(entry.runtime_data.coordinator)])


class RT4KScreenshotButton(RT4KOnEntity, ButtonEntity):
    """Takes a screenshot of the output, or of the input if the options say so.

    A press only starts it: the RT4K takes from a few seconds to about a minute
    and a half to save the picture, and the small copy takes a while longer to
    read. The Screenshot image shows it once it is ready. The Take screenshot
    action waits for it and returns where it is.
    """

    _attr_translation_key = "screenshot"

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        super().__init__(coordinator, "screenshot")

    async def async_press(self) -> None:
        """Start the screenshot (or leave the one being taken to finish)."""
        try:
            self._manager.async_start_screenshot()
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
