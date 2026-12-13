"""Base for the entities that follow the RT4K's live state."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import RT4KError, RT4KNoResponse
from .const import DOMAIN
from .control import ON, LiveState
from .coordinator import RT4KLiveCoordinator

T = TypeVar("T")

STANDBY_MESSAGE = "The RetroTINK is in standby. Turn it on first."


class RT4KEntity(CoordinatorEntity[RT4KLiveCoordinator]):
    """An entity of one RT4K, fed by its live coordinator."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RT4KLiveCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._manager = coordinator.manager
        entry_id = self._manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def live(self) -> LiveState | None:
        """The last state polled or learned from an action."""
        return self.coordinator.data

    @property
    def model(self) -> str | None:
        """The RT4K's model as `ver` names it (RT4KPRO, RT4KCE...)."""
        version = self._manager.version
        return version.model if version is not None else None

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
        """Available while the RT4K is on and answering."""
        live = self.live
        return super().available and live is not None and live.power == ON
