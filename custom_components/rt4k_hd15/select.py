"""Pickers for the RT4K's profile, input and output resolution."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SOURCE_BUTTONS
from .control import (
    input_name,
    input_options,
    output_name,
    output_options,
    profile_choices,
)
from .coordinator import RT4KLiveCoordinator
from .entity import RT4KOnEntity
from .manager import RT4KConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the profile, input and output pickers of one RT4K."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            RT4KProfileSelect(coordinator),
            RT4KInputSelect(coordinator),
            RT4KOutputSelect(coordinator),
        ]
    )


class _RT4KSelect(RT4KOnEntity, SelectEntity):
    """Options and choice worked out again whenever the live state changes."""

    def __init__(self, coordinator: RT4KLiveCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._attr_options = []
        self._attr_current_option = None
        self._refresh()

    def _refresh(self) -> None:
        raise NotImplementedError

    @callback
    def _handle_coordinator_update(self) -> None:
        self._refresh()
        super()._handle_coordinator_update()


class RT4KProfileSelect(_RT4KSelect):
    """Loads one of the remote's button profiles (or a folder's); shows the one loaded now."""

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        self._choices: dict[str, str] = {}
        super().__init__(coordinator, "profile")

    def _refresh(self) -> None:
        live = self.live
        current = live.profile.path if live is not None and live.profile is not None else None
        self._choices = profile_choices(live.profiles if live is not None else None, current)
        self._attr_options = list(self._choices)
        self._attr_current_option = next(
            (
                label
                for label, path in self._choices.items()
                if current and path.lower() == current.lower()
            ),
            None,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Where the list comes from, and the loaded profile's path."""
        live = self.live
        source = self._manager.profile_source
        return {
            "source": (
                "remote number buttons"
                if source == SOURCE_BUTTONS
                else self._manager.profile_folder
            ),
            "path": live.profile.path if live is not None and live.profile is not None else None,
        }

    async def async_select_option(self, option: str) -> None:
        """Load the profile."""
        path = self._choices.get(option)
        if path is None:
            raise ServiceValidationError(f"'{option}' is not in the profile list")
        await self._act(self._manager.async_select_profile(path))


class RT4KInputSelect(_RT4KSelect):
    """The RT4K's video input."""

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        self._numbers: dict[str, int] = {}
        super().__init__(coordinator, "input")

    def _refresh(self) -> None:
        live = self.live
        state = live.input if live is not None else None
        options = input_options(self.model)
        if state is not None and state.number not in options:
            options[state.number] = state.name or input_name(state.number)
        self._numbers = {name: number for number, name in options.items()}
        self._attr_options = list(self._numbers)
        self._attr_current_option = options.get(state.number) if state is not None else None

    @property
    def available(self) -> bool:
        """Unavailable when the firmware cannot report the input."""
        live = self.live
        return super().available and live is not None and live.input is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The input's number, as the RT4K counts them."""
        live = self.live
        return {"number": live.input.number if live is not None and live.input else None}

    async def async_select_option(self, option: str) -> None:
        """Switch inputs."""
        number = self._numbers.get(option)
        if number is None:
            raise ServiceValidationError(f"'{option}' is not an input of this RetroTINK")
        await self._act(self._manager.async_select_input(number))


class RT4KOutputSelect(_RT4KSelect):
    """The RT4K's output resolution."""

    def __init__(self, coordinator: RT4KLiveCoordinator) -> None:
        self._numbers: dict[str, int] = {}
        super().__init__(coordinator, "output")

    def _refresh(self) -> None:
        live = self.live
        state = live.output if live is not None else None
        options = output_options(self.model)
        if state is not None and state.selected not in options:
            options[state.selected] = output_name(state.selected)
        self._numbers = {name: number for number, name in options.items()}
        self._attr_options = list(self._numbers)
        self._attr_current_option = options.get(state.selected) if state is not None else None

    @property
    def available(self) -> bool:
        """Unavailable when the firmware cannot report the output."""
        live = self.live
        return super().available and live is not None and live.output is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The output mode's number, as the RT4K counts them."""
        live = self.live
        return {"number": live.output.selected if live is not None and live.output else None}

    async def async_select_option(self, option: str) -> None:
        """Switch the output resolution."""
        number = self._numbers.get(option)
        if number is None:
            raise ServiceValidationError(
                f"'{option}' is not an output resolution of this RetroTINK"
            )
        await self._act(self._manager.async_select_output(number))
