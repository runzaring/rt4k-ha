"""Pickers for the RT4K's profile and favorite profile.

Their options are names from the SD card, so they stay in Home Assistant; the
rt4k ESPHome component has the input and output resolution pickers. Choosing a
profile calls the component's load_profile action.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import favorites as fav
from .const import SOURCE_BUTTONS
from .control import profile_choices
from .entity import RT4KOnEntity
from .manager import RT4KConfigEntry, RT4KManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the profile and favorite pickers of one RT4K."""
    manager = entry.runtime_data
    async_add_entities([RT4KProfileSelect(manager), RT4KFavoriteSelect(manager)])


class _RT4KSelect(RT4KOnEntity, SelectEntity):
    """Options and choice worked out again whenever the live state changes."""

    def __init__(self, manager: RT4KManager, key: str) -> None:
        super().__init__(manager, key)
        self._attr_translation_key = key
        self._attr_options = []
        self._attr_current_option = None
        self._refresh()


class RT4KProfileSelect(_RT4KSelect):
    """Loads one of the remote's button profiles (or a folder's); shows the one loaded now."""

    def __init__(self, manager: RT4KManager) -> None:
        self._choices: dict[str, str] = {}
        super().__init__(manager, "profile")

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
        await self._act(self._manager.async_load_profile(path))


class RT4KFavoriteSelect(_RT4KSelect):
    """Loads one of the favorite profiles (starred in the panel); shows it while it is loaded.

    The options are the favorites in their order, each named by its path from
    /profile on without .rt4 ('Consoles/SNES 240p').
    """

    def __init__(self, manager: RT4KManager) -> None:
        self._choices: dict[str, str] = {}
        super().__init__(manager, "favorite")

    def _refresh(self) -> None:
        live = self.live
        current = live.profile.path if live is not None and live.profile is not None else None
        self._choices = fav.choices(self._manager.favorites)
        self._attr_options = list(self._choices)
        self._attr_current_option = next(
            (
                label
                for label, path in self._choices.items()
                if current and path.lower() == current.lower()
            ),
            None,
        )

    async def async_added_to_hass(self) -> None:
        """Follow changes to the favorites."""
        await super().async_added_to_hass()
        self.async_on_remove(self._manager.async_add_listener(self._on_manager_event))

    @callback
    def _on_manager_event(self, event: dict[str, Any]) -> None:
        if event.get("type") == "favorites":
            self._live_changed()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The path of the favorite that is loaded."""
        option = self._attr_current_option
        return {"path": self._choices.get(option) if option is not None else None}

    async def async_select_option(self, option: str) -> None:
        """Load the favorite."""
        path = self._choices.get(option)
        if path is None:
            raise ServiceValidationError(f"'{option}' is not one of the favorite profiles")
        await self._act(self._manager.async_load_profile(path))
