"""The RT4K as a media player: on or in standby, its input, and the profile it has loaded.

Thin, over the rt4k ESPHome component. What it shows comes from the
component's Power, Input, Output resolution and Loaded profile entities: on
while the RT4K answers and off in standby; the input as the source; the loaded
profile as the title; "HDMI to 4K60" (input to output) as the channel line;
and the last screenshot as the picture. Turning it on and off is the Power
switch, picking a source is the Input select, and its media browser lists the
favorite profiles and the profile picker's list: playing one loads it.
"""

from __future__ import annotations

import hashlib
from typing import Any

from homeassistant.components.media_player import (
    BrowseError,
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import favorites as fav
from .control import ON, input_options, profile_label
from .entity import RT4KEntity
from .manager import RT4KConfigEntry, RT4KManager

ROOT = "rt4k"
FAVORITES = "favorites"
PROFILES = "profiles"
PROFILE_TYPE = MediaType.CHANNEL


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the media player of one RT4K."""
    async_add_entities([RT4KMediaPlayer(entry.runtime_data)])


class RT4KMediaPlayer(RT4KEntity, MediaPlayerEntity):
    """What the RT4K is doing, in Home Assistant's media player terms."""

    _attr_name = None
    _attr_translation_key = "rt4k"
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_media_content_type = PROFILE_TYPE
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.BROWSE_MEDIA
        | MediaPlayerEntityFeature.PLAY_MEDIA
    )

    def __init__(self, manager: RT4KManager) -> None:
        super().__init__(manager, "media_player")

    async def async_added_to_hass(self) -> None:
        """Follow new screenshots, which are its picture."""
        await super().async_added_to_hass()
        self.async_on_remove(self._manager.async_add_listener(self._on_manager_event))

    @callback
    def _on_manager_event(self, event: dict[str, Any]) -> None:
        if event.get("type") == "screenshot" and event.get("final"):
            self.async_write_ha_state()

    # ------------------------------------------------------------ state

    @property
    def state(self) -> MediaPlayerState | None:
        """On while the RT4K answers, off in standby."""
        live = self.live
        if live is None or live.power is None:
            return None
        return MediaPlayerState.ON if live.power == ON else MediaPlayerState.OFF

    @property
    def source_list(self) -> list[str]:
        """The inputs the component's Input select offers."""
        options = self._manager.component.input_options()
        if options:
            return options
        version = self._manager.version
        return list(input_options(version.model if version is not None else None).values())

    @property
    def source(self) -> str | None:
        """The input in use."""
        live = self.live
        return live.input if live is not None else None

    @property
    def media_title(self) -> str | None:
        """The loaded profile's name."""
        live = self.live
        return live.profile.name if live is not None and live.profile is not None else None

    @property
    def media_content_id(self) -> str | None:
        """The loaded profile's path on the SD card."""
        live = self.live
        return live.profile.path if live is not None and live.profile is not None else None

    @property
    def media_channel(self) -> str | None:
        """Input to output, as 'HDMI to 4K60'."""
        live = self.live
        if live is None or live.power != ON:
            return None
        known = [part for part in (live.input, live.output) if part]
        return " to ".join(known) if known else None

    @property
    def media_image_hash(self) -> str | None:
        """Changes with each new screenshot."""
        shot = self._manager.screenshot
        if shot is None:
            return None
        return hashlib.sha256(f"{shot.taken}|{shot.path}".encode()).hexdigest()[:16]

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        """The last screenshot's small copy."""
        shot = self._manager.screenshot
        if shot is None:
            return None, None
        return shot.png, "image/png"

    # ------------------------------------------------------------ actions

    async def async_turn_on(self) -> None:
        """Turn the component's Power switch on, then wait until the RT4K answers."""
        await self._act(self._manager.async_power(True))

    async def async_turn_off(self) -> None:
        """Turn the component's Power switch off (standby)."""
        await self._act(self._manager.async_power(False))

    async def async_select_source(self, source: str) -> None:
        """Switch inputs with the component's Input select."""
        if source not in self.source_list:
            raise ServiceValidationError(f"'{source}' is not an input of this RetroTINK")
        await self._act(self._manager.async_select_input(source))

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Load a profile: its path on the SD card ('/profile/SNES.rt4' or 'SNES.rt4')."""
        if media_id in (ROOT, FAVORITES, PROFILES):
            raise ServiceValidationError("Pick a profile to load, not a folder")
        try:
            path = fav.favorite_path(media_id)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self._act(self._manager.async_load_profile(path))

    # ------------------------------------------------------------ media browser

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Favorites and the profile picker's list, each profile one to play (load)."""
        if media_content_id in (None, "", ROOT):
            return BrowseMedia(
                media_class=MediaClass.DIRECTORY,
                media_content_id=ROOT,
                media_content_type=ROOT,
                title=self._manager.entry.title,
                can_play=False,
                can_expand=True,
                children=[self._folder(FAVORITES, "Favorites"), self._folder(PROFILES, "Profiles")],
                children_media_class=MediaClass.DIRECTORY,
            )
        if media_content_id == FAVORITES:
            items = [(profile_label(path), path) for path in self._manager.favorites]
            return self._folder(FAVORITES, "Favorites", items)
        if media_content_id == PROFILES:
            live = self.live
            listed = self._manager.profile_paths or (live.profiles if live is not None else None)
            return self._folder(PROFILES, "Profiles", list(listed or ()))
        raise BrowseError(f"Nothing to browse at {media_content_id}")

    @staticmethod
    def _folder(
        content_id: str, title: str, items: list[tuple[str, str]] | None = None
    ) -> BrowseMedia:
        children = None
        if items is not None:
            children = [
                BrowseMedia(
                    media_class=MediaClass.CHANNEL,
                    media_content_id=path,
                    media_content_type=PROFILE_TYPE,
                    title=label,
                    can_play=True,
                    can_expand=False,
                )
                for label, path in items
            ]
        return BrowseMedia(
            media_class=MediaClass.DIRECTORY,
            media_content_id=content_id,
            media_content_type=content_id,
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=MediaClass.CHANNEL,
        )
