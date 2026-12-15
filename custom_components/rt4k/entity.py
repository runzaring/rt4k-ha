"""Base for the entities built on the rt4k ESPHome component's state."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .client import RT4KError, RT4KNoResponse
from .const import DOMAIN
from .control import ON, STANDBY, LiveState
from .manager import RT4KManager

T = TypeVar("T")

STANDBY_MESSAGE = "The RetroTINK is in standby. Turn it on first."


class RT4KEntity(Entity):
    """An entity of one RT4K that follows what the rt4k component shows.

    The component's Power, Input, Output resolution and Loaded profile entities
    are the source; this one changes whenever they do.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: RT4KManager, key: str) -> None:
        self._manager = manager
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    async def async_added_to_hass(self) -> None:
        """Follow the component's state."""
        await super().async_added_to_hass()
        self.async_on_remove(self._manager.async_add_live_listener(self._live_changed))
        self._refresh()

    def _live_changed(self) -> None:
        """Work out what to show again, then show it."""
        self._refresh()
        if self.hass is not None and self.entity_id is not None:
            self.async_write_ha_state()

    def _refresh(self) -> None:
        """Work out options and choices from the live state (selects)."""

    @property
    def live(self) -> LiveState | None:
        """Power, profile, input and output, as the component shows them."""
        return self._manager.live

    @property
    def available(self) -> bool:
        """Available while the ESP's rt4k component is usable and says whether the RT4K is on."""
        live = self.live
        return (
            self._manager.component.usable
            and live is not None
            and live.power in (ON, STANDBY)
        )

    async def _act(self, action: Awaitable[T]) -> T:
        """Run an action, turning the RT4K's errors into ones Home Assistant shows."""
        try:
            return await action
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except RT4KNoResponse as err:
            raise HomeAssistantError(STANDBY_MESSAGE) from err
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err


class RT4KOnEntity(RT4KEntity):
    """Shows something only an RT4K that is on can tell: unavailable in standby."""

    @property
    def available(self) -> bool:
        """Available while the RT4K is on."""
        live = self.live
        return super().available and live is not None and live.power == ON
