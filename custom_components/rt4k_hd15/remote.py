"""The RT4K as a remote: power on and off, and any button of its IR remote."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    DEFAULT_NUM_REPEATS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .control import ON, REMOTE_KEYS, STANDBY, resolve_key
from .coordinator import RT4KLiveCoordinator
from .entity import RT4KEntity
from .manager import RT4KConfigEntry

# One `remote` command at a time; a burst of many is the RT4K's remote held down
MAX_PRESSES = 100


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the remote entity of one RT4K."""
    async_add_entities([RT4KRemote(entry.runtime_data.coordinator)])


class RT4KRemote(RT4KEntity, RemoteEntity):
    """On while the RT4K answers; off in standby. send_command presses its remote's buttons."""

    _attr_name = None
    _attr_translation_key = "rt4k"
    _unrecorded_attributes = frozenset({"buttons"})

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        super().__init__(coordinator, "remote")

    @property
    def available(self) -> bool:
        """Available once the serial port has answered whether the RT4K is on."""
        live = self.live
        return super().available and live is not None and live.power in (ON, STANDBY)

    @property
    def is_on(self) -> bool | None:
        """On when the RT4K answers, off in standby."""
        live = self.live
        if live is None or live.power is None:
            return None
        return live.power == ON

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The buttons send_command takes."""
        return {"buttons": list(REMOTE_KEYS)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """`pwr on`, then wait for the RT4K to answer (it takes about 8 seconds)."""
        await self._act(self._manager.async_power_on())

    async def async_turn_off(self, **kwargs: Any) -> None:
        """The remote's power button, unless the RT4K is in standby already."""
        await self._act(self._manager.async_power_off())

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press buttons in order, num_repeats times, delay_secs apart."""
        try:
            keys = [resolve_key(item) for item in command]
        except ValueError as err:
            raise ServiceValidationError(
                f"{err}. The buttons are: {', '.join(REMOTE_KEYS)}, power_on and power_off"
            ) from err
        if not keys:
            return
        repeats = max(1, int(kwargs.get(ATTR_NUM_REPEATS, DEFAULT_NUM_REPEATS)))
        delay = max(0.0, float(kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)))
        presses = keys * repeats
        if len(presses) > MAX_PRESSES:
            raise ServiceValidationError(
                f"That is {len(presses)} presses; send at most {MAX_PRESSES} at a time"
            )
        for index, key in enumerate(presses):
            if index and delay:
                await asyncio.sleep(delay)
            await self._act(self._manager.async_press(key))
