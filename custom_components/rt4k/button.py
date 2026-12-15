"""The screenshot button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import RT4KError
from .control import ON
from .entity import RT4KEntity
from .manager import RT4KConfigEntry, RT4KManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the screenshot button of one RT4K."""
    async_add_entities([RT4KScreenshotButton(entry.runtime_data)])


class RT4KScreenshotButton(RT4KEntity, ButtonEntity):
    """Takes a screenshot of the output, or of the input if the options say so.

    A press only starts it: the RT4K takes from a few seconds to about a minute
    and a half to save the picture, and the small copy takes a while longer to
    read. The Screenshot image shows it once it is ready. The Take screenshot
    action waits for it and returns where it is.
    """

    _attr_translation_key = "screenshot"

    def __init__(self, manager: RT4KManager) -> None:
        super().__init__(manager, "screenshot")

    @property
    def available(self) -> bool:
        """Unavailable while the component says the RT4K is in standby.

        The picture comes over the serial proxy, so the button works without the
        component too.
        """
        if not self._manager.component.usable:
            return True
        live = self.live
        return live is not None and live.power == ON

    async def async_press(self) -> None:
        """Start the screenshot (or leave the one being taken to finish)."""
        try:
            self._manager.async_start_screenshot()
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
