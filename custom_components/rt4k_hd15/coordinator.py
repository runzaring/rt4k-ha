"""Polls the RT4K's power, profile, input and output for the entities."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import RT4KError
from .const import DOMAIN
from .control import LiveState

if TYPE_CHECKING:
    from .manager import RT4KConfigEntry, RT4KManager

_LOGGER = logging.getLogger(__name__)


class RT4KLiveCoordinator(DataUpdateCoordinator[LiveState]):
    """Asks the RT4K what it shows every few seconds (30 by default).

    A poll that cannot open the serial port makes the entities unavailable; an
    RT4K that does not answer is in standby. Actions (a button, a profile, an
    input) hand their result over at once instead of waiting for the next poll.
    """

    def __init__(self, hass: HomeAssistant, entry: RT4KConfigEntry, manager: RT4KManager) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=manager.poll_interval),
            always_update=False,
        )
        self.manager = manager
        manager.on_live = self._pushed

    async def _async_update_data(self) -> LiveState:
        try:
            return await self.manager.async_poll_live()
        except RT4KError as err:
            raise UpdateFailed(str(err)) from err

    @callback
    def _pushed(self, state: LiveState) -> None:
        self.async_set_updated_data(state)

    @callback
    def apply_options(self) -> None:
        """Use a new poll interval from the options."""
        self.update_interval = timedelta(seconds=self.manager.poll_interval)
