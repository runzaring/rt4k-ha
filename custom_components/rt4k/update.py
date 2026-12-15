"""Firmware updates for the RT4K, from one of RetroTINK's firmware pages.

The integration's options pick the page: experimental builds (the default) or
release builds. The page is read on the update platform's own schedule (every
15 minutes, and when Settings > Updates checks for updates). Installing downloads the build,
checks it against the SHA-256 on the page, copies it to the RT4K's SD card over
the HD-15 serial link and runs the RT4K's own installer.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import aiohttp

from homeassistant.components.update import (
    RELEASE_NOTES_MESSAGE_DO_NOT_INTERRUPT,
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
    UpdateReleaseNotesMessage,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.start import async_at_started

from .client import RT4KError
from .const import CHANNEL_RELEASE, DATA_FIRMWARE_INDEX, DOMAIN
from .firmware import (
    MAX_PAGE_BYTES,
    MIN_INSTALL_VERSION,
    FirmwareError,
    FirmwareRelease,
    find_release,
    is_newer,
    latest_release,
    page_url,
    parse_firmware_page,
    release_notes,
    release_summary,
    version_tuple,
)
from .manager import FINISHED, Job, RT4KConfigEntry, RT4KManager

_LOGGER = logging.getLogger(__name__)

# Installs run for many minutes; checks must not wait behind them.
PARALLEL_UPDATES = 0

# Several RT4Ks, or a manual check right after a scheduled one, share one read.
MIN_READ_INTERVAL = 60.0
TITLES = {"experimental": "Experimental firmware", CHANNEL_RELEASE: "Release firmware"}


class FirmwareIndex:
    """One of RetroTINK's firmware pages, shared by every RT4K that follows it."""

    def __init__(self, hass: HomeAssistant, channel: str) -> None:
        self.hass = hass
        self.channel = channel
        self.url = page_url(channel)
        self.releases: list[FirmwareRelease] = []
        self.read_at: float | None = None
        self._etag: str | None = None
        self._modified: str | None = None
        self._lock = asyncio.Lock()

    @property
    def loaded(self) -> bool:
        """Whether the page has been read since Home Assistant started."""
        return bool(self.releases)

    async def async_refresh(self, *, max_age: float = MIN_READ_INTERVAL) -> None:
        """Read the page again unless it was read within max_age seconds."""
        async with self._lock:
            if (
                self.read_at is not None
                and self.releases
                and time.monotonic() - self.read_at < max_age
            ):
                return
            await self._read()

    async def _read(self) -> None:
        headers = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"}
        if self.releases:
            if self._etag:
                headers["If-None-Match"] = self._etag
            if self._modified:
                headers["If-Modified-Since"] = self._modified
        session = async_get_clientsession(self.hass)
        timeout = aiohttp.ClientTimeout(total=45, sock_connect=20, sock_read=30)
        try:
            async with session.get(self.url, headers=headers, timeout=timeout) as response:
                if response.status == 304 and self.releases:
                    self.read_at = time.monotonic()
                    return
                if response.status != 200:
                    raise FirmwareError(f"the page answered HTTP {response.status}")
                raw = bytearray()
                async for chunk in response.content.iter_chunked(64 * 1024):
                    raw += chunk
                    if len(raw) > MAX_PAGE_BYTES:
                        raise FirmwareError("the page is far larger than expected")
                text = bytes(raw).decode(response.charset or "utf-8", errors="replace")
                etag = response.headers.get("ETag")
                modified = response.headers.get("Last-Modified")
                base = str(response.url)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise FirmwareError(str(err) or type(err).__name__) from err
        releases = await self.hass.async_add_executor_job(parse_firmware_page, text, base)
        if not releases:
            raise FirmwareError(
                "no firmware builds were found on the page; its layout may have changed"
            )
        self.releases = releases
        self._etag = etag
        self._modified = modified
        self.read_at = time.monotonic()
        _LOGGER.debug(
            "Read %s: %d builds, newest %s", self.url, len(releases), releases[0].version
        )


def _index(hass: HomeAssistant, channel: str) -> FirmwareIndex:
    indexes: dict[str, FirmwareIndex] = hass.data.setdefault(DATA_FIRMWARE_INDEX, {})
    if (index := indexes.get(channel)) is None:
        index = indexes[channel] = FirmwareIndex(hass, channel)
    return index


def _page_name(channel: str) -> str:
    return "release" if channel == CHANNEL_RELEASE else "experimental"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RT4KConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the firmware update entity of one RT4K."""
    manager = entry.runtime_data
    async_add_entities([RT4KFirmwareUpdate(manager, _index(hass, manager.firmware_channel))])


class RT4KFirmwareUpdate(UpdateEntity):
    """The RT4K's firmware against the newest build on the page it follows."""

    _attr_has_entity_name = True
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
        | UpdateEntityFeature.SPECIFIC_VERSION
    )

    def __init__(self, manager: RT4KManager, index: FirmwareIndex) -> None:
        self._manager = manager
        self._index = index
        self._attr_title = TITLES.get(index.channel, TITLES["experimental"])
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_firmware"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})
        self._attr_release_url = index.url
        self._restored_installed: str | None = None
        self._restored_latest: str | None = None
        self._page_ok = True
        self._job_id: str | None = None
        # the newest build the installed version was last confirmed against, and
        # when a check last went unanswered (the RT4K in standby)
        self._checked_for: str | None = None
        self._unanswered_at: float | None = None

    # ------------------------------------------------------------ Home Assistant

    @property
    def available(self) -> bool:
        """Available once the page has been read, or last session's versions are known."""
        return self._index.loaded or self._restored_latest is not None

    async def async_added_to_hass(self) -> None:
        """Restore the versions last seen, follow the RT4K, and read the page once started."""
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None:
            self._restored_installed = state.attributes.get("installed_version")
            self._restored_latest = state.attributes.get("latest_version")
        self.async_on_remove(self._manager.async_add_listener(self._on_manager_event))
        self.async_on_remove(self._manager.async_add_live_listener(self._sync))
        self._sync()

        @callback
        def started(_hass: HomeAssistant) -> None:
            self._manager.entry.async_create_background_task(
                self.hass,
                self.async_update_ha_state(force_refresh=True),
                f"{DOMAIN} first firmware check",
            )

        self.async_on_remove(async_at_started(self.hass, started))

    async def async_update(self) -> None:
        """Read RetroTINK's firmware page (shared by every RT4K, at most once a minute)."""
        try:
            await self._index.async_refresh()
        except FirmwareError as err:
            if self._page_ok:
                _LOGGER.warning("Cannot read RetroTINK's firmware page %s: %s", self._index.url, err)
                self._page_ok = False
        else:
            if not self._page_ok:
                _LOGGER.info("RetroTINK's firmware page can be read again")
                self._page_ok = True
        await self._confirm_installed()
        self._sync(write=False)

    async def _confirm_installed(self) -> None:
        """Ask the RT4K its version once after start and whenever a new build appears.

        The RT4K is not polled otherwise: its firmware only changes by an install,
        and every session with it (the panel, actions, installs) reads it anyway.
        A check that goes unanswered (standby) is tried again after an hour.
        """
        newest = latest_release(self._index.releases)
        if newest is None or newest.version == self._checked_for:
            return
        if self._manager.component.usable and self._manager.component.firmware is not None:
            # the component's Firmware sensor is current: no need to ask over serial
            return
        if self._unanswered_at is not None and time.monotonic() - self._unanswered_at < 3600:
            return
        if self._manager.firmware_job is not None:
            return
        info = await self._manager.async_probe_version()
        if info is None:
            self._unanswered_at = time.monotonic()
            return
        self._unanswered_at = None
        self._checked_for = newest.version

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Compare number by number, as the RT4K's builds are numbered (1.99.28 > 1.9.6)."""
        return is_newer(latest_version, installed_version)

    @property
    def release_notes_messages(self) -> tuple[UpdateReleaseNotesMessage, ...]:
        """Home Assistant's own warning not to interrupt the install."""
        return (RELEASE_NOTES_MESSAGE_DO_NOT_INTERRUPT,)

    async def async_release_notes(self) -> str | None:
        """Every changelog between the installed build and the newest one."""
        if not self._index.loaded:
            try:
                await self._index.async_refresh(max_age=0)
            except FirmwareError as err:
                raise HomeAssistantError(f"Cannot read RetroTINK's firmware page: {err}") from err
        return release_notes(
            self._index.releases,
            self.installed_version,
            self.latest_version,
            page_url=self._index.url,
        )

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """Download the build, copy it to the RT4K and run its installer."""
        if not self._index.loaded:
            try:
                await self._index.async_refresh(max_age=0)
            except FirmwareError as err:
                raise HomeAssistantError(f"Cannot read RetroTINK's firmware page: {err}") from err
        releases = self._index.releases
        release = find_release(releases, version) if version else latest_release(releases)
        if release is None:
            raise HomeAssistantError(
                f"Firmware {version} is not on RetroTINK's "
                f"{_page_name(self._index.channel)} firmware page"
            )
        if version_tuple(release.version) < MIN_INSTALL_VERSION:
            oldest = ".".join(str(part) for part in MIN_INSTALL_VERSION)
            raise HomeAssistantError(
                f"Firmware {release.version} is older than {oldest}, the oldest build known to "
                "install updates over serial; install it from the RT4K's menu instead"
            )
        try:
            job = self._manager.async_start_firmware(release, reinstall=version is not None)
        except RT4KError as err:
            raise HomeAssistantError(str(err)) from err
        self._job_id = job.id
        self._show_job(job)
        assert job.task is not None
        # the install goes on if this call is canceled; the RT4K must not be left halfway
        await asyncio.shield(job.task)
        if job.state == "error":
            raise HomeAssistantError(f"Firmware {release.version} was not installed: {job.error}")
        if job.state == "cancelled":
            raise HomeAssistantError(f"The install of firmware {release.version} was canceled")
        self._sync(write=False)

    # ------------------------------------------------------------ state

    def _installed(self) -> str | None:
        installed = self._manager.installed_firmware()
        if installed is not None:
            return installed
        if self._restored_installed:
            return self._restored_installed
        registry = dr.async_get(self.hass)
        entry_id = self._manager.entry.entry_id
        if hasattr(registry, "async_get_device_by_identifier"):  # Home Assistant 2026.12+
            device = registry.async_get_device_by_identifier((DOMAIN, entry_id), entry_id)
        else:
            device = registry.async_get_device(identifiers={(DOMAIN, entry_id)})
        return device.sw_version if device is not None else None

    @callback
    def _sync(self, *, write: bool = True) -> None:
        """Bring the attributes in line with the page and the RT4K."""
        newest = latest_release(self._index.releases)
        before = (
            self._attr_installed_version,
            self._attr_latest_version,
            self._attr_release_summary,
            self._attr_release_url,
        )
        self._attr_installed_version = self._installed()
        if newest is not None:
            self._attr_latest_version = newest.version
            self._attr_release_summary = release_summary(newest)
            self._attr_release_url = (
                f"{self._index.url}#{newest.anchor}" if newest.anchor else self._index.url
            )
        else:
            self._attr_latest_version = self._restored_latest
        job = self._manager.firmware_job
        if job is not None:
            self._show_job(job, write=False)
        if write and before != (
            self._attr_installed_version,
            self._attr_latest_version,
            self._attr_release_summary,
            self._attr_release_url,
        ):
            self.async_write_ha_state()

    @callback
    def _show_job(self, job: Job, *, write: bool = True) -> None:
        running = job.state not in FINISHED
        percent = None if job.percent is None else int(job.percent)
        changed = self._attr_in_progress != running or self._attr_update_percentage != percent
        self._attr_in_progress = running
        self._attr_update_percentage = percent if running else None
        if write and changed:
            self.async_write_ha_state()

    @callback
    def _follow_channel(self) -> None:
        """After the options change: follow the other page, and read it now."""
        channel = self._manager.firmware_channel
        if channel == self._index.channel:
            return
        self._index = _index(self.hass, channel)
        self._attr_title = TITLES.get(channel, TITLES["experimental"])
        self._attr_release_summary = None
        self._attr_release_url = self._index.url
        # what was last seen belongs to the other page
        self._restored_latest = None
        self._checked_for = None
        self._unanswered_at = None
        self._page_ok = True
        self._sync(write=False)
        self.async_write_ha_state()
        self._manager.entry.async_create_background_task(
            self.hass,
            self.async_update_ha_state(force_refresh=True),
            f"{DOMAIN} firmware check after a channel change",
        )

    @callback
    def _on_manager_event(self, event: dict[str, Any]) -> None:
        if self.hass is None or self.entity_id is None:
            return
        if event.get("type") == "options":
            self._follow_channel()
        elif event.get("type") == "status":
            self._sync()
        elif event.get("type") == "job":
            data = event.get("job", {})
            if data.get("kind") != "firmware":
                return
            job = self._manager.get_job(data.get("id", ""))
            if job is not None:
                self._show_job(job)
