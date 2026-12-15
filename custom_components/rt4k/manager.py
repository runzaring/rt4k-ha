"""Serial session, operations and transfer jobs for one RT4K."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
import hashlib
import io
import logging
import os
from pathlib import Path
import time
from typing import Any, TypeVar
import uuid
import zipfile

import aiohttp
from yarl import URL

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import STORAGE_DIR, Store
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util import dt as dt_util

from .client import (
    DEFAULT_BAUD,
    SUPPORTED_BAUDS,
    USB_BAUD,
    check_typed_command,
    DiskFree,
    Entry,
    Listing,
    RT4KClient,
    RT4KCommandError,
    RT4KConnectionError,
    RT4KError,
    RT4KExists,
    RT4KNoResponse,
    RT4KNotFound,
    RT4KProtocolError,
    RT4KTimeout,
    RT4KTransferError,
    RT4KUnsupported,
    VersionInfo,
    base_name,
    join_path,
    normalize_path,
    parent_path,
)
from .const import (
    CHANNEL_RELEASE,
    CONF_FIRMWARE_CHANNEL,
    CONF_IDLE_CLOSE,
    CONF_PROFILE_FOLDER,
    CONF_PROFILE_SOURCE,
    CONF_PROFILE_SUBFOLDERS,
    CONF_RESTORE_BAUD,
    CONF_SCREENSHOT_SOURCE,
    CONF_TRANSFER_BAUD,
    DEFAULT_FIRMWARE_CHANNEL,
    DEFAULT_IDLE_CLOSE,
    DEFAULT_PROFILE_FOLDER,
    DEFAULT_PROFILE_SOURCE,
    DEFAULT_PROFILE_SUBFOLDERS,
    DEFAULT_RESTORE_BAUD,
    DEFAULT_SCREENSHOT_SOURCE,
    DEFAULT_TRANSFER_BAUD,
    DOMAIN,
    KEEP_RESULTS_SECONDS,
    MAX_DOWNLOAD_BYTES,
    MAX_KEPT_JOBS,
    MAX_LISTED_PROFILES,
    MAX_PROFILE_DEPTH,
    MAX_UPLOAD_BYTES,
    MODEL_NAMES,
    PROFILE_LIST_SECONDS,
    SHOT_OUTPUT,
    SETUP_DOCS_URL,
    SHOT_SOURCES,
    SOURCE_BUTTONS,
)
from .component import RT4KComponent, is_usb_proxy, main_device_id
from .control import (
    BUTTON_MAP,
    ON,
    POWER_OFF,
    POWER_ON,
    PROFILE_ROOT,
    STANDBY,
    LiveState,
    button_choices,
    folder_choices,
    input_number,
    parse_button_map,
)
from . import favorites as fav
from .firmware import (
    MAX_PACKAGE_BYTES,
    FirmwareError,
    FirmwarePlan,
    FirmwareRelease,
    PackageFile,
    download_urls,
    plan_install,
    read_package,
    same_version,
)
from .link import SerialLink, redact
from .screenshot import (
    HEADER_BYTES,
    MAX_CAPTURE_SECONDS,
    POLL_SECONDS,
    SCREENSHOT_FOLDER,
    CaptureLayout,
    Preview,
    ScreenshotError,
    capture_path,
    capture_seconds,
    encode_png,
    fetch_order,
    fill_rows,
    parse_capture_header,
    pass_ends,
    preview_plan,
    row_pixels,
    shrink_row,
)
from .screens import read_screens
from .profile import (
    FILE_SIZE,
    ProfileError,
    SettingsMap,
    edit_profile,
    load_settings_map,
    profile_document,
)

_LOGGER = logging.getLogger(__name__)

T = TypeVar("T")

type RT4KConfigEntry = ConfigEntry[RT4KManager]

FINISHED = ("done", "error", "cancelled")

# Firmware install progress, in percent: download, then upload, then the RT4K's own install
FW_DOWNLOAD_SHARE = 5.0
FW_UPLOAD_END = 90.0
# The RT4K flashes for about 40 seconds; ask for its version only after this
FW_QUIET_SECONDS = 30.0
FW_WAKE_AFTER_SECONDS = 150.0
FW_GIVE_UP_SECONDS = 300.0
# How long the RT4K may take to answer after `pwr on`
POWER_ON_SECONDS = 30.0

# Opened profiles kept to save edits against: the editor holds a few at most.
# A screenshot's small copy is read a few seconds at a time, so button presses and
# the menu mirror get the port in between; a copy still being read is shown again
# after each pass and at least this often
SHOT_BATCH_SECONDS = 2.0
SHOT_PARTIAL_SECONDS = 20.0
MAX_OPEN_PROFILES = 8
MAX_PROFILE_BYTES = 64 * 1024
_DATA_SETTINGS_MAP = f"{DOMAIN}_settings_map"
# what Home Assistant keeps for each RT4K: its favorite profiles and the last status screens
STORE_VERSION = 1
STORE_SAVE_DELAY = 1.0


class RT4KProfileChanged(RT4KError):
    """The profile on the card is not the one the edits were made to."""


def _series(hass: HomeAssistant) -> tuple[int, int] | None:
    """This integration's major and minor version: the rt4k component must have the same."""
    try:
        version = async_get_loaded_integration(hass, DOMAIN).version
    except Exception:  # noqa: BLE001
        return None
    if version is None:
        return None
    parts = str(version).split(".")
    try:
        return int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return None


async def async_get_settings_map(hass: HomeAssistant) -> SettingsMap:
    """The settings map, read once and shared by every RT4K."""
    settings_map = hass.data.get(_DATA_SETTINGS_MAP)
    if settings_map is None:
        settings_map = await hass.async_add_executor_job(load_settings_map)
        hass.data[_DATA_SETTINGS_MAP] = settings_map
    return settings_map


@dataclass
class Job:
    """A long operation the panel can follow."""

    id: str
    kind: str
    path: str
    title: str
    state: str = "queued"
    done: int = 0
    total: int | None = None
    unit: str = "bytes"
    error: str | None = None
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    filename: str | None = None
    result: bytes | None = None
    saved: list[str] = field(default_factory=list)
    task: asyncio.Task[None] | None = None
    last_notify: float = 0.0
    detail: str | None = None
    cancellable: bool = True
    percent: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Serializable form, without the data."""
        return {
            "id": self.id,
            "kind": self.kind,
            "path": self.path,
            "title": self.title,
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "unit": self.unit,
            "error": self.error,
            "created": self.created,
            "started": self.started,
            "finished": self.finished,
            "filename": self.filename,
            "has_result": self.result is not None,
            "saved": len(self.saved),
            "detail": self.detail,
            "cancellable": self.cancellable,
            "percent": self.percent,
        }


def _make_zip(files: list[tuple[str, bytes | None, int]]) -> bytes:
    """Build a zip from (name, data or None for a folder, unix mtime)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data, mtime in files:
            stamp = time.gmtime(max(mtime, 315532800))[:6]
            info = zipfile.ZipInfo(name, date_time=stamp)
            if data is None:
                info.external_attr = 0o40755 << 16 | 0x10
                archive.writestr(info, b"")
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
    return buffer.getvalue()


def _prepare_local(folders: list[Path], files: list[Path], overwrite: bool) -> None:
    """Create folders and refuse to replace files unless allowed."""
    if not overwrite:
        for target in files:
            if target.exists():
                raise FileExistsError(f"{target} already exists")
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)


def _card_time_to_instant(mtime: int) -> float:
    """The RT4K reports the card's FAT wall-clock times as if they were UTC.

    Files it wrote itself read 2020-01-01 00:00 because it has no clock. Read the
    wall-clock time in Home Assistant's time zone so a copied file shows the same
    date and time a PC shows for it on the card.
    """
    wall = datetime.fromtimestamp(mtime, UTC).replace(tzinfo=dt_util.get_default_time_zone())
    return wall.timestamp()


def _write_local(target: Path, data: bytes, mtime: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".part")
    temp.write_bytes(data)
    os.replace(temp, target)
    if mtime > 0:
        stamp = _card_time_to_instant(mtime)
        os.utime(target, (stamp, stamp))


def _scan_local(source: Path) -> tuple[list[str], list[tuple[str, Path, int]]]:
    """Folders (parents first) and files under a local folder, as relative paths."""
    if source.is_file():
        return [], [("", source, source.stat().st_size)]
    if not source.is_dir():
        raise FileNotFoundError(f"{source} does not exist")
    folders: list[str] = []
    files: list[tuple[str, Path, int]] = []
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames.sort()
        here = Path(dirpath)
        relative = here.relative_to(source)
        folders.extend((relative / name).as_posix() for name in dirnames)
        for name in sorted(filenames):
            local = here / name
            if local.is_file():
                files.append(((relative / name).as_posix(), local, local.stat().st_size))
    return folders, files


def _read_local_file(path: Path) -> bytes:
    if path.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError(f"{path} is larger than 256 MB")
    return path.read_bytes()


class RT4KManager:
    """Owns the serial session to one RT4K and runs operations on it one at a time."""

    def __init__(self, hass: HomeAssistant, entry: RT4KConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.url: str = entry.data[CONF_DEVICE]
        self._lock = asyncio.Lock()
        self._link: SerialLink | None = None
        self._client: RT4KClient | None = None
        self._idle_unsub: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self._last_baud = DEFAULT_BAUD
        self._closing = False
        self.state = "idle"
        self.detail = ""
        self.version: VersionInfo | None = None
        self.disk: DiskFree | None = None
        self.speed_note: str | None = None
        self.jobs: dict[str, Job] = {}
        self._profiles: dict[str, bytes] = {}
        # the rt4k ESPHome component, which owns power, keys, input, output and profile
        self.component = RT4KComponent(
            hass, self.url, self._component_changed, series=_series(hass)
        )
        self._via_for: str | None = None
        self._issue: str | None = None
        # what the entities show (from the component, or what the serial port found)
        self.live: LiveState | None = None
        self._live_listeners: list[Callable[[], None]] = []
        self.profile_paths: tuple[tuple[str, str], ...] | None = None
        self._button_map_seen: tuple[int, int] | None = None
        self._profiles_listed_at = 0.0
        self._list_retry_at = 0.0
        self._listed_for: tuple[str, str, bool] | None = None
        self._profile_list_dirty = False
        self._list_task: asyncio.Task[None] | None = None
        self._list_unsub: CALLBACK_TYPE | None = None
        self._list_timer_unsub: CALLBACK_TYPE | None = None
        self._unsupported: set[str] = set()
        self._speed_tried = False
        # the last screenshot's small copy, and the one being read, as far as it has come
        self.screenshot: Preview | None = None
        self.shot_partial: Preview | None = None
        self.shot_version = 0
        self._shot_reading = False
        # favorite profiles, and the last reading of the status pages and the console
        self.favorites: list[str] = []
        self.status_screens: dict[str, Any] | None = None
        self._screen_planes: list[dict[str, Any]] = []
        self._screens_task: asyncio.Task[dict[str, Any]] | None = None
        self.screens_step: str | None = None
        self._live_sent: dict[str, Any] | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, store_key(entry.entry_id))
        # the panel's copy of the RT4K's on-screen menu, read while someone looks at it
        from .mirror import RT4KMirror  # noqa: PLC0415

        self.mirror = RT4KMirror(self)

    # ------------------------------------------------------------ options

    @property
    def store(self) -> Store[dict[str, Any]]:
        """Where this RT4K's favorites and status screens are kept."""
        return self._store

    @property
    def usb(self) -> bool:
        """The serial proxy reaches the RT4K's USB port (the AUX-2), not its HD-15 pins."""
        return is_usb_proxy(self.hass, self.url)

    @property
    def home_baud(self) -> int:
        """The speed the RT4K rests at: 9600 on the HD-15 pins, 2,000,000 on USB."""
        return USB_BAUD if self.usb else DEFAULT_BAUD

    @property
    def transfer_baud(self) -> int:
        """Speed used while a session is open."""
        default = USB_BAUD if self.usb else DEFAULT_TRANSFER_BAUD
        return int(self.entry.options.get(CONF_TRANSFER_BAUD, default))

    @property
    def restore_baud(self) -> bool:
        """Whether to return the RT4K to its resting speed when the session closes."""
        return bool(self.entry.options.get(CONF_RESTORE_BAUD, DEFAULT_RESTORE_BAUD))

    @property
    def idle_close(self) -> float:
        """Seconds without activity before the port is released."""
        return float(self.entry.options.get(CONF_IDLE_CLOSE, DEFAULT_IDLE_CLOSE))

    @property
    def profile_source(self) -> str:
        """What the profile picker offers: the remote's number buttons, or a folder."""
        return str(self.entry.options.get(CONF_PROFILE_SOURCE, DEFAULT_PROFILE_SOURCE))

    def _list_key(self) -> tuple[str, str, bool]:
        return (self.profile_source, self.profile_folder, self.profile_subfolders)

    @property
    def profile_folder(self) -> str:
        """Folder whose profiles the profile picker offers."""
        folder = self.entry.options.get(CONF_PROFILE_FOLDER) or DEFAULT_PROFILE_FOLDER
        try:
            return normalize_path(str(folder))
        except ValueError:
            return DEFAULT_PROFILE_FOLDER

    @property
    def profile_subfolders(self) -> bool:
        """Whether the profile picker also offers the profiles in subfolders."""
        return bool(self.entry.options.get(CONF_PROFILE_SUBFOLDERS, DEFAULT_PROFILE_SUBFOLDERS))

    @property
    def firmware_channel(self) -> str:
        """Which of RetroTINK's firmware pages the update entity follows."""
        channel = self.entry.options.get(CONF_FIRMWARE_CHANNEL, DEFAULT_FIRMWARE_CHANNEL)
        return CHANNEL_RELEASE if channel == CHANNEL_RELEASE else DEFAULT_FIRMWARE_CHANNEL

    @property
    def screenshot_source(self) -> str:
        """What the screenshot button takes a picture of: the output or the input."""
        source = self.entry.options.get(CONF_SCREENSHOT_SOURCE, DEFAULT_SCREENSHOT_SOURCE)
        return source if source in SHOT_SOURCES else DEFAULT_SCREENSHOT_SOURCE

    @callback
    def notify_options(self) -> None:
        """Tell the entities that the options changed."""
        self._notify({"type": "options"})

    # ------------------------------------------------------------ listeners

    @callback
    def async_add_listener(self, listener: Callable[[dict[str, Any]], None]) -> CALLBACK_TYPE:
        """Follow state and job changes."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def _notify(self, event: dict[str, Any]) -> None:
        event["entry_id"] = self.entry.entry_id
        for listener in list(self._listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Error in RT4K listener")

    def status(self) -> dict[str, Any]:
        """Connection state for the panel."""
        return {
            "entry_id": self.entry.entry_id,
            "title": self.entry.title,
            "state": self.state,
            "detail": self.detail,
            "port": redact(self.url),
            "baud": self._link.baudrate if self._link is not None else None,
            "transfer_baud": self.transfer_baud,
            "speed_note": self.speed_note,
            "version": (
                {
                    **self.version.as_dict(),
                    "name": MODEL_NAMES.get(self.version.model, self.version.model),
                }
                if self.version
                else None
            ),
            "disk": (
                {"total_kib": self.disk.total_kib, "free_kib": self.disk.free_kib}
                if self.disk
                else None
            ),
        }

    def snapshot(self) -> dict[str, Any]:
        """Everything the panel shows."""
        return {
            **self.status(),
            "jobs": [job.as_dict() for job in self.jobs.values()],
            "screenshot": self.screenshot_info(),
            "screenshot_source": self.screenshot_source,
            "live": self.live_info(),
            "favorites": list(self.favorites),
            "status_screens": self.status_screens,
            "status_screens_step": self.screens_step,
        }

    def live_info(self) -> dict[str, Any] | None:
        """Power, and with the RT4K on, its profile's path, its input and its output, by name."""
        live = self.live
        if live is None:
            return None
        return {
            "power": live.power,
            "profile": live.profile.path if live.profile is not None else None,
            "input": live.input,
            "output": live.output,
        }

    @callback
    def _send_live(self) -> None:
        info = self.live_info()
        if info != self._live_sent:
            self._live_sent = info
            self._notify({"type": "live", "live": info})

    @callback
    def _set_state(self, state: str, detail: str = "") -> None:
        if state == self.state and detail == self.detail:
            return
        self.state = state
        self.detail = detail
        self._notify({"type": "status", "status": self.status()})

    # ------------------------------------------------------------ session

    @property
    def closing(self) -> bool:
        """The integration is unloading."""
        return self._closing

    async def async_run(
        self,
        op: Callable[[RT4KClient], Awaitable[T]],
        *,
        label: str,
        files: bool = True,
        full_scan: bool = False,
        speed: bool = True,
        quiet: bool = False,
        linger: bool = True,
    ) -> T:
        """Run op with an open, answering session; operations never overlap.

        With speed off, a new session stays at the speed the RT4K is at: a
        button press or a status question is a few bytes, not worth two speed
        changes. Quiet leaves the panel's status alone on an open session (the
        menu mirror's button presses, many a second). Without linger, a session
        this op opened is closed right after it instead of after the idle time,
        so the rt4k component gets the line back at once.
        """
        if self._closing:
            raise RT4KConnectionError("The integration is shutting down")
        async with self._lock:
            self._cancel_idle()
            was_open = self._client is not None and not self._client.is_lost
            quiet = quiet and was_open
            if not quiet:
                self._set_state("busy", label)
            try:
                client = await self._ensure_session(full_scan=full_scan, speed=speed)
                if files and self.version is not None and not self.version.supports_files:
                    raise RT4KUnsupported(
                        f"Firmware {self.version.firmware} has no file commands. "
                        "File access needs RT4K firmware 1.75.0 or later (experimental channel)."
                    )
                if not quiet:
                    self._set_state("busy", label)
                result = await op(client)
            except RT4KNoResponse as err:
                await self._close_session(restore=False)
                self._set_state("no_reply", str(err))
                self.publish_power(STANDBY)
                raise
            except RT4KConnectionError as err:
                await self._close_session(restore=False)
                self._set_state("error", str(err))
                raise
            except BaseException:
                if self._client is not None and self._client.is_lost:
                    await self._close_session(restore=False)
                    self._set_state("error", "The serial link closed")
                elif self.state == "busy":
                    self._set_state("ready" if self._client is not None else "idle")
                raise
            else:
                if not quiet or self.state != "ready":
                    self._set_state("ready")
                if not linger and not was_open and self._client is not None:
                    await self._close_session(restore=True)
                return result
            finally:
                if self._client is not None and not self._closing:
                    self._schedule_idle()

    async def async_mirror_read(self, op: Callable[[RT4KClient], Awaitable[T]]) -> T | None:
        """A look at the screen for the menu mirror; None while something else holds the port.

        It opens a session at the transfer speed when none is open, and leaves
        the panel's status alone otherwise.
        """
        if self._closing:
            raise RT4KConnectionError("The integration is shutting down")
        # a screenshot's copy is read a little at a time: take a turn between its reads
        if self._lock.locked() and not self._shot_reading:
            return None
        return await self.async_run(op, label="Reading the menu", files=False, quiet=True)

    async def _open_link(self) -> RT4KClient:
        await self._close_session(restore=False)
        self._set_state("connecting", "Opening the serial port")
        link = SerialLink(self.url)
        client = await link.open(self._last_baud)
        self._link, self._client = link, client
        self._speed_tried = False
        return client

    async def _ensure_session(self, *, full_scan: bool = False, speed: bool = True) -> RT4KClient:
        if self._client is not None and not self._client.is_lost:
            if speed and not self._speed_tried:
                await self._speed_up(self._client)
            return self._client
        client = await self._open_link()
        assert self._link is not None
        rates = list(dict.fromkeys([self._last_baud, self.home_baud, self.transfer_baud]))
        if full_scan:
            rates.extend(SUPPORTED_BAUDS)
        self._set_state("connecting", "Looking for the RT4K")
        try:
            self.version = await client.detect(rates)
        except RT4KError:
            self._last_baud = self.home_baud
            raise
        self._last_baud = self._link.baudrate
        self._async_update_device()
        self.publish_power(ON)
        if speed:
            await self._speed_up(client)
        return client

    async def _speed_up(self, client: RT4KClient) -> None:
        assert self._link is not None
        self._speed_tried = True
        target = self.transfer_baud
        if target == self._link.baudrate:
            self.speed_note = None
            return
        self._set_state("connecting", f"Switching to {target} baud")
        try:
            ok = await client.set_speed(target)
        except RT4KError as err:
            _LOGGER.debug("Speed change to %d failed: %s", target, err)
            ok = False
        if ok:
            self._last_baud = target
            self.speed_note = None
        else:
            self.speed_note = (
                f"The RT4K did not accept {target} baud; staying at {self._link.baudrate}."
            )
            _LOGGER.warning("%s", self.speed_note)

    async def _close_session(self, *, restore: bool) -> None:
        client, link = self._client, self._link
        self._client = None
        self._cancel_idle()
        if (
            client is not None
            and link is not None
            and restore
            and self.restore_baud
            and not client.is_lost
            and link.baudrate != self.home_baud
        ):
            home = self.home_baud
            try:
                if await client.set_speed(home):
                    self._last_baud = home
            except RT4KError as err:
                _LOGGER.debug("Could not return the RT4K to %d baud: %s", home, err)
        self._link = None
        if link is not None:
            await link.close()
        if self.state not in ("no_reply", "error"):
            self._set_state("idle")

    @callback
    def _schedule_idle(self) -> None:
        self._cancel_idle()
        self._idle_unsub = async_call_later(self.hass, self.idle_close, self._idle_fire)

    @callback
    def _cancel_idle(self) -> None:
        if self._idle_unsub is not None:
            self._idle_unsub()
            self._idle_unsub = None

    @callback
    def _idle_fire(self, _now: Any) -> None:
        self._idle_unsub = None
        self.entry.async_create_background_task(
            self.hass, self._idle_close(), "rt4k idle close"
        )

    async def _idle_close(self) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            if self._client is None:
                return
            _LOGGER.debug("Closing idle RT4K session")
            await self._close_session(restore=True)

    async def async_shutdown(self) -> None:
        """Stop jobs, restore the speed and release the port."""
        self._closing = True
        self.component.async_stop()
        await self.mirror.async_stop()
        for unsub in (self._list_unsub, self._list_timer_unsub):
            if unsub is not None:
                unsub()
        self._list_unsub = self._list_timer_unsub = None
        if self._list_task is not None and not self._list_task.done():
            self._list_task.cancel()
        tasks = [job.task for job in self.jobs.values() if job.task and not job.task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        self._cancel_idle()
        try:
            async with asyncio.timeout(15):
                async with self._lock:
                    await self._close_session(restore=True)
        except TimeoutError:
            _LOGGER.warning("Timed out releasing the RT4K serial port")

    async def async_reset(self) -> None:
        """Close the session so the next operation starts fresh."""
        async with self._lock:
            await self._close_session(restore=True)
        self._set_state("idle")

    # ------------------------------------------------------------ the rt4k component

    @callback
    def async_start(self) -> None:
        """Follow the rt4k component, and look at the profile list now and then."""
        if self._client is None:
            # the first session opens at the speed the RT4K rests at on this port
            self._last_baud = self.home_baud
        self.component.async_start()
        self._list_timer_unsub = async_track_time_interval(
            self.hass,
            self._list_tick,
            timedelta(seconds=PROFILE_LIST_SECONDS),
            name="rt4k profile list",
        )
        self._component_changed()

    @callback
    def _list_tick(self, _now: Any) -> None:
        if self.live is not None:
            self._maybe_list_profiles(self.live)

    @callback
    def _component_changed(self) -> None:
        """A state of the component's entities changed, or they appeared, went or moved."""
        if self._closing:
            return
        if self.component.usable:
            self._publish_live(self.component.live_state())
        elif self.live is not None and (
            self.live.profile is not None or self.live.input or self.live.output
        ):
            # what the component showed no longer counts; the serial port tells power
            self._publish_live(LiveState(power=self.live.power))
        else:
            self._notify_live()
        self._check_component()
        if self.component.device_id != self._via_for:
            self.async_setup_device()
        firmware = self.component.firmware
        if firmware is not None and firmware != self._device_firmware:
            self.async_setup_device()
            self._notify({"type": "status", "status": self.status()})

    @property
    def _device_firmware(self) -> str | None:
        device = dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, self.entry.entry_id), self.entry.entry_id
        )
        return device.sw_version if device is not None else None

    def installed_firmware(self) -> str | None:
        """The RT4K's firmware: the component's Firmware sensor, else what a session read."""
        firmware = self.component.firmware if self.component.usable else None
        if firmware is not None:
            return firmware
        return self.version.firmware if self.version is not None else None

    @callback
    def _check_component(self) -> None:
        """Raise, change or clear the repair issue about the ESP's rt4k component."""
        component = self.component
        if not component.installed:
            issue = "component_missing"
        elif component.mismatch == "old":
            issue = "component_old"
        elif component.mismatch == "new":
            issue = "component_new"
        else:
            issue = None
        if issue == self._issue:
            return
        self._issue = issue
        issue_id = f"component_{self.entry.entry_id}"
        if issue is None:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        series = component.series or (0, 0)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=issue,
            translation_placeholders={
                "title": self.entry.title,
                "version": component.version_text or "unknown",
                "series": f"{series[0]}.{series[1]}",
                "url": SETUP_DOCS_URL,
            },
            learn_more_url=SETUP_DOCS_URL,
        )

    @callback
    def _publish_live(self, state: LiveState) -> None:
        """Show a state: the component's, or the power the serial port found."""
        state = replace(state, profiles=self.profile_paths)
        changed = state != self.live
        power_changed = self.live is None or self.live.power != state.power
        self.live = state
        if changed:
            self._notify_live()
        if power_changed:
            self.mirror.power_changed(state)
        self._maybe_list_profiles(state)
        self._send_live()

    @callback
    def publish_power(self, power: str) -> None:
        """The serial port found the RT4K answering (on) or silent (standby).

        The component's Power switch tells power when the ESP has a usable
        component; without one, this is all the entities and the menu mirror know.
        """
        if self.component.usable:
            return
        if self.live is None or self.live.power != power:
            self._publish_live(LiveState(power=power))

    @callback
    def async_add_live_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Run listener whenever what the entities show may have changed."""
        self._live_listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._live_listeners:
                self._live_listeners.remove(listener)

        return remove

    @callback
    def _notify_live(self) -> None:
        for listener in list(self._live_listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Error updating a RetroTINK entity")

    # ------------------------------------------------------------ device registry

    @callback
    def async_setup_device(self) -> None:
        """Create or update the RT4K device, connected via the ESPHome device that carries it.

        Home Assistant gives each device to one config entry, so the entities of
        this integration are on a device of their own, shown as connected via the
        rt4k component's device (or the ESP itself, without the component).
        """
        dev_reg = dr.async_get(self.hass)
        kwargs: dict[str, Any] = {}
        if self.version is not None:
            kwargs["model"] = MODEL_NAMES.get(self.version.model, self.version.model)
        firmware = self.installed_firmware()
        if firmware is not None:
            kwargs["sw_version"] = firmware
        device = dev_reg.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers={(DOMAIN, self.entry.entry_id)},
            manufacturer="RetroTINK",
            name=self.entry.title,
            **kwargs,
        )
        self._via_for = self.component.device_id
        bridge = self._bridge_device_id(dev_reg)
        if bridge is not None and device.via_device_id != bridge:
            dev_reg.async_update_device(device.id, via_device_id=bridge)

    _async_update_device = async_setup_device

    def _bridge_device_id(self, dev_reg: dr.DeviceRegistry) -> str | None:
        """The rt4k component's device, else the ESP that carries the serial proxy."""
        device_id = self.component.device_id
        if device_id is not None and dev_reg.async_get(device_id) is not None:
            return device_id
        return main_device_id(self.hass, self.component.esphome_entry)

    # ------------------------------------------------------------ operations

    async def async_connect(self, *, full_scan: bool = True) -> dict[str, Any]:
        """Open (or reuse) the session and report what was found."""

        async def op(client: RT4KClient) -> None:
            if self.version is not None and self.version.supports_files:
                try:
                    self.disk = await client.disk_free()
                except RT4KError as err:
                    _LOGGER.debug("df failed: %s", err)

        await self.async_run(op, label="Connecting", files=False, full_scan=full_scan)
        return self.status()

    async def async_list(self, path: str) -> Listing:
        """List a folder (retried once when the RT4K drops lines)."""
        path = normalize_path(path)

        async def op(client: RT4KClient) -> Listing:
            listing = await client.list_dir(path)
            if not listing.complete and not listing.truncated:
                _LOGGER.debug(
                    "Listing of %s gave %d of %s entries, asking again",
                    path,
                    len(listing.entries),
                    listing.reported,
                )
                listing = await client.list_dir(path)
            return listing

        return await self.async_run(op, label=f"Listing {path}")

    async def async_stat(self, path: str) -> Entry | None:
        """Look up one path."""
        path = normalize_path(path)
        return await self.async_run(lambda client: client.stat(path), label=f"Checking {path}")

    async def async_disk_free(self) -> DiskFree:
        """SD card size and free space."""

        async def op(client: RT4KClient) -> DiskFree:
            self.disk = await client.disk_free()
            return self.disk

        result = await self.async_run(op, label="Reading free space")
        self._notify({"type": "status", "status": self.status()})
        return result

    async def async_mkdir(self, path: str) -> None:
        """Create a folder."""
        path = normalize_path(path)
        await self.async_run(lambda client: client.mkdir(path), label=f"Creating {path}")
        self._profiles_touched(path)

    async def async_move(self, source: str, target: str, *, overwrite: bool = False) -> None:
        """Rename or move a file or folder."""
        source = normalize_path(source)
        target = normalize_path(target)

        async def op(client: RT4KClient) -> str:
            existing = await client.stat(target)
            if existing is not None and existing.is_dir:
                # moving into a folder keeps the name, like mv
                final = join_path(target, base_name(source))
                await client.move(source, final, overwrite=overwrite)
                return final
            await client.move(source, target, overwrite=overwrite)
            return target

        final = await self.async_run(op, label=f"Moving {source}")
        self._profiles_touched(source, target)
        self._set_favorites(fav.after_move(self.favorites, source, final))

    async def async_remove(self, path: str) -> None:
        """Delete a file or an empty folder."""
        path = normalize_path(path)
        await self.async_run(lambda client: client.remove(path), label=f"Deleting {path}")
        self._profiles_touched(path)
        self._set_favorites(fav.after_delete(self.favorites, path))

    async def async_load_profile(self, path: str) -> str:
        """Load a profile; path is under /profile, absolute or relative."""
        relative = profile_relative(path)
        self._refuse_in_standby()

        async def in_session(client: RT4KClient) -> None:
            await client.load_profile(relative)

        async def via_component() -> None:
            await self.component.load_profile(relative)

        await self._control(f"Loading {relative}", in_session, via_component)
        return relative

    # ------------------------------------------------------------ profile settings

    def _remember_profile(self, path: str, data: bytes) -> None:
        self._profiles.pop(path, None)
        self._profiles[path] = data
        while len(self._profiles) > MAX_OPEN_PROFILES:
            self._profiles.pop(next(iter(self._profiles)))

    @staticmethod
    async def _fetch_profile(client: RT4KClient, path: str) -> bytes:
        entry = await client.stat(path)
        if entry is None:
            raise RT4KNotFound(f"{path} does not exist")
        if entry.is_dir:
            raise ValueError(f"{path} is a folder")
        if entry.size > MAX_PROFILE_BYTES:
            raise ProfileError(
                f"{path} is {entry.size} bytes; RT4K profiles are {FILE_SIZE} bytes"
            )
        return await client.get_file(path, max_size=MAX_PROFILE_BYTES)

    async def async_read_profile(self, path: str) -> dict[str, Any]:
        """Download a profile and decode its settings."""
        path = _profile_path(path)
        settings_map = await async_get_settings_map(self.hass)
        data = await self.async_run(
            lambda client: self._fetch_profile(client, path),
            label=f"Reading {base_name(path)}",
        )
        doc = profile_document(settings_map, data)
        self._remember_profile(path, data)
        return {"path": path, **doc}

    async def async_save_profile(
        self,
        path: str,
        edits: list[dict[str, Any]],
        *,
        target: str | None = None,
        overwrite: bool = False,
        load: bool = False,
        check: bool = True,
    ) -> dict[str, Any]:
        """Apply edits to a profile and write it to the card, then load it if asked.

        The edits apply to the file as it was when it was read. With check on, the
        file is read again first and the save stops if it changed meanwhile.
        """
        path = _profile_path(path)
        destination = _profile_path(target) if target else path
        settings_map = await async_get_settings_map(self.hass)
        relative = profile_relative(destination) if load else None
        result: dict[str, Any] = {"path": destination, "loaded": False}

        async def op(client: RT4KClient) -> bytes:
            original = self._profiles.get(path)
            if original is None:
                original = await self._fetch_profile(client, path)
            elif check:
                current = await self._fetch_profile(client, path)
                if current != original:
                    self._profiles.pop(path, None)
                    raise RT4KProfileChanged(
                        f"{path} changed on the RT4K after it was opened. "
                        "Open it again to see the current settings."
                    )
            data, changes = edit_profile(settings_map, original, edits)
            result["changes"] = changes
            if destination != path:
                existing = await client.stat(destination)
                if existing is not None:
                    if existing.is_dir:
                        raise RT4KExists(f"{destination} is a folder")
                    if not overwrite:
                        raise RT4KExists(f"{destination} already exists")
            if data != original or destination != path:
                await client.put_file(destination, data)
            if relative is not None:
                await client.load_profile(relative)
                result["loaded"] = True
            return data

        data = await self.async_run(op, label=f"Saving {base_name(destination)}")
        self._remember_profile(destination, data)
        self._profiles_touched(destination)
        _LOGGER.info("Saved %s: %s", destination, "; ".join(result["changes"]) or "no changes")
        return {**result, "document": {"path": destination, **profile_document(settings_map, data)}}

    async def async_probe_version(self) -> VersionInfo | None:
        """Ask the RT4K its firmware with `ver`, without changing the line speed.

        None when it does not answer (standby or off); the last known version
        then stays. While another operation holds the port, that operation keeps
        the version current, so the known one is returned without asking.
        """
        if self._closing:
            return None
        if self._lock.locked():
            return self.version
        async with self._lock:
            info: VersionInfo | None = None
            if self._client is not None and not self._client.is_lost:
                try:
                    info = await self._client.query_version(first=1.0)
                except RT4KError as err:
                    _LOGGER.debug("Version check got no answer: %s", err)
            else:
                try:
                    client = await self._open_link()
                    assert self._link is not None
                    info = await client.detect(
                        list(dict.fromkeys([self._last_baud, self.home_baud]))
                    )
                    self._last_baud = self._link.baudrate
                except RT4KError as err:
                    _LOGGER.debug("Version check got no answer: %s", err)
                finally:
                    await self._close_session(restore=False)
            if info is not None and info != self.version:
                self.version = info
                self._async_update_device()
                self._notify({"type": "status", "status": self.status()})
            return info

    # ------------------------------------------------------------ control

    async def _control(
        self,
        label: str,
        in_session: Callable[[RT4KClient], Awaitable[T]],
        via_component: Callable[[], Awaitable[T]] | None,
        *,
        quiet: bool = False,
    ) -> T:
        """A command for the RT4K: through the rt4k component, unless this integration holds the port.

        While a session of this integration is open (a transfer, a screenshot, the
        menu mirror), the component waits for it to end before it writes, so the
        command goes through that session instead. So it does when the ESP has no
        usable component.
        """
        if self._closing:
            raise RT4KConnectionError("The integration is shutting down")
        if via_component is not None and self.component.usable:
            async with self._lock:
                if self._client is None:
                    # nothing of this integration holds the port: the component has the line
                    return await via_component()
        return await self.async_run(
            in_session, label=label, files=False, speed=False, quiet=quiet
        )

    def _refuse_in_standby(self) -> None:
        """The component says the RT4K is in standby: say so instead of trying."""
        if (
            self.component.usable
            and self._client is None
            and self.live is not None
            and self.live.power == STANDBY
        ):
            raise RT4KNoResponse("The RT4K is in standby")

    async def async_power(self, on: bool) -> str:
        """Turn the RT4K on and wait until it answers, or put it in standby.

        Returns "awake" when it was on already, "woken" after turning it on, and
        "standby" after turning it off.
        """
        if self._closing:
            raise RT4KConnectionError("The integration is shutting down")
        if self.component.usable:
            async with self._lock:
                if self._client is None:
                    power = self.live.power if self.live is not None else None
                    if on and power == ON:
                        return "awake"
                    await self.component.set_power(on)
                    if not on:
                        return "standby"
                    via_component = True
                else:
                    via_component = False
            if via_component:
                await self._wait_for_power(ON, POWER_ON_SECONDS)
                return "woken"
        if on:
            return await self._wake_in_session()
        await self._standby_in_session()
        return "standby"

    async def async_check_power(self) -> str | None:
        """Ask over the serial port whether the RT4K answers: ON, STANDBY, or None while busy."""
        if self._closing or self._lock.locked():
            return None
        info = await self.async_probe_version()
        power = ON if info is not None else STANDBY
        self.publish_power(power)
        return power

    async def _wait_for_power(self, power: str, timeout: float) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while self.live is None or self.live.power != power:
            if loop.time() > end:
                raise RT4KNoResponse("The RT4K did not answer after it was turned on")
            await asyncio.sleep(0.25)

    async def _run_when_awake(self, op: Callable[[RT4KClient], Awaitable[T]], *, label: str) -> T:
        """Run op once the RT4K, just turned on, answers (it takes several seconds)."""
        loop = asyncio.get_running_loop()
        end = loop.time() + POWER_ON_SECONDS
        while True:
            try:
                return await self.async_run(op, label=label)
            except RT4KNoResponse:
                if loop.time() > end:
                    raise
                await asyncio.sleep(2.0)

    async def _wake_in_session(self) -> str:
        """`pwr on` through this integration's own session, then wait until it answers."""
        async with self._lock:
            self._cancel_idle()
            try:
                return await self._wake_locked()
            finally:
                if self._client is not None:
                    self._schedule_idle()

    async def _wake_locked(self) -> str:
        if self._client is not None and not self._client.is_lost:
            try:
                await self._client.query_version(first=1.0)
                self._set_state("ready")
                self.publish_power(ON)
                return "awake"
            except RT4KError:
                pass
        try:
            client = await self._open_link()
        except RT4KConnectionError as err:
            self._set_state("error", str(err))
            raise
        assert self._link is not None
        self._set_state("busy", "Waking the RT4K")
        answers = []
        for rate in dict.fromkeys([self.home_baud, self._last_baud, self.transfer_baud]):
            await self._link.set_baudrate(rate)
            answers.append(await client.wake())
            if answers[-1] != "silent":
                break
        loop = asyncio.get_running_loop()
        end = loop.time() + POWER_ON_SECONDS
        while loop.time() < end:
            try:
                self.version = await client.detect(
                    list(dict.fromkeys([self.home_baud, self._last_baud, self.transfer_baud]))
                )
                break
            except RT4KNoResponse:
                await asyncio.sleep(1.0)
        else:
            await self._close_session(restore=False)
            self._set_state("no_reply", "The RT4K did not answer after the wake command")
            raise RT4KNoResponse("The RT4K did not answer after the wake command")
        self._last_baud = self._link.baudrate
        self._async_update_device()
        self._set_state("ready")
        self.publish_power(ON)
        return "awake" if "awake" in answers else "woken"

    async def _standby_in_session(self) -> None:
        """The remote's power button through this integration's session, unless in standby."""

        async def op(client: RT4KClient) -> None:
            await client.press("pwr")

        try:
            await self.async_run(op, label="Turning the RT4K off", files=False, speed=False)
        except RT4KNoResponse:
            _LOGGER.debug("The RT4K was in standby already")
        else:
            # asleep it answers nothing, so the session cannot be put back to 9600
            async with self._lock:
                await self._close_session(restore=False)
        self.publish_power(STANDBY)

    async def async_press(self, key: str, *, quiet: bool = False) -> int | None:
        """One remote button; power_on and power_off turn the RT4K on and off.

        quiet: from the menu mirror, which looks at the screen right after.
        Returns the press's number for the menu mirror (None for power off).
        """
        if key == POWER_ON:
            await self.async_power(True)
            return self.mirror.poke()
        if key in (POWER_OFF, "pwr"):
            await self.async_power(False)
            return None
        self._refuse_in_standby()

        async def in_session(client: RT4KClient) -> None:
            await client.press(key)

        async def via_component() -> None:
            await self.component.press(key)

        await self._control(f"Pressing {key.upper()}", in_session, via_component, quiet=quiet)
        return self.mirror.poke()

    async def async_select_input(self, name: str) -> None:
        """Switch inputs: the component's Input select, or `input <n>` in the open session."""
        self._refuse_in_standby()
        number = input_number(name)

        async def in_session(client: RT4KClient) -> None:
            if number is None:
                raise ValueError(f"'{name}' is not an input of this RetroTINK")
            await client.select_input(number)

        async def via_component() -> None:
            await self.component.select_input(name)

        await self._control(f"Switching to {name}", in_session, via_component)

    # ------------------------------------------------------------ profile list

    @callback
    def _profiles_touched(self, *paths: str) -> None:
        """A change on the card that may add or remove profiles: list them again soon."""
        folder = (
            PROFILE_ROOT if self.profile_source == SOURCE_BUTTONS else self.profile_folder
        ).lower()
        for path in paths:
            low = path.lower()
            if low == folder or low.startswith(f"{folder}/") or folder.startswith(f"{low}/"):
                self.mark_profile_list_stale(delay=3.0)
                return

    @callback
    def mark_profile_list_stale(self, *, delay: float = 1.0) -> None:
        """Read the profile list again, a moment from now."""
        self._profile_list_dirty = True
        self._list_retry_at = 0.0
        if self.profile_paths is not None and self._listed_for != self._list_key():
            # another source now: the old list no longer applies
            self.profile_paths = None
            self._button_map_seen = None
        if self._closing:
            return
        if self._list_unsub is not None:
            self._list_unsub()

        @callback
        def fire(_now: Any) -> None:
            self._list_unsub = None
            if self.live is not None and self.live.power == ON:
                self._maybe_list_profiles(self.live)

        self._list_unsub = async_call_later(self.hass, delay, fire)

    @callback
    def _maybe_list_profiles(self, state: LiveState) -> None:
        if state.power != ON or self._closing or "files" in self._unsupported:
            return
        if self._list_task is not None and not self._list_task.done():
            return
        if time.monotonic() < self._list_retry_at:
            return
        stale = (
            self.profile_paths is None
            or self._profile_list_dirty
            or time.monotonic() - self._profiles_listed_at > PROFILE_LIST_SECONDS
        )
        if stale:
            self._list_task = self.entry.async_create_background_task(
                self.hass, self._list_profiles(), "rt4k profile list"
            )

    async def _list_profiles(self) -> None:
        key = self._list_key()
        source, folder, deep = key

        async def op(client: RT4KClient) -> tuple[tuple[str, str], ...]:
            if source == SOURCE_BUTTONS:
                return await self._read_buttons(client)
            if deep and not self._speed_tried:
                await self._speed_up(client)
            return folder_choices(await self._find_profiles(client, folder, deep), folder)

        self._profile_list_dirty = False
        try:
            # a background read: give the line back to the rt4k component right after
            entries = await self.async_run(
                op, label="Reading the profile list", speed=False, linger=False
            )
        except RT4KNotFound:
            _LOGGER.warning("The profile folder %s is not on the RT4K's SD card", folder)
            entries = ()
        except RT4KUnsupported as err:
            _LOGGER.info("No profile list: %s", err)
            self._unsupported.add("files")
            entries = ()
        except RT4KError as err:
            _LOGGER.debug("Could not list the profiles: %s", err)
            self._list_retry_at = time.monotonic() + 300
            return
        self._profiles_listed_at = time.monotonic()
        self._listed_for = key
        if entries != self.profile_paths:
            self.profile_paths = entries
            if self.live is not None:
                self._publish_live(self.live)

    async def _read_buttons(self, client: RT4KClient) -> tuple[tuple[str, str], ...]:
        """The profiles on the remote's number buttons, from /profile/prof.map.

        The file is read again only when its size or time changed.
        """
        entry = await client.stat(BUTTON_MAP)
        if entry is None or entry.is_dir:
            self._button_map_seen = None
            return ()
        seen = (entry.size, entry.mtime)
        if seen == self._button_map_seen and self.profile_paths is not None:
            return self.profile_paths
        if not self._speed_tried:
            await self._speed_up(client)
        data = await client.get_file(BUTTON_MAP, max_size=64 * 1024)
        self._button_map_seen = seen
        return button_choices(parse_button_map(data))

    @staticmethod
    async def _find_profiles(client: RT4KClient, folder: str, deep: bool) -> list[str]:
        """The .rt4 files in folder (and its subfolders, if deep), up to a limit."""
        found: list[str] = []
        queue: list[tuple[str, int]] = [(folder, 0)]
        while queue:
            current, depth = queue.pop(0)
            listing = await client.list_dir(current)
            for entry in listing.entries:
                full = join_path(current, entry.name)
                if entry.is_dir:
                    if deep and depth < MAX_PROFILE_DEPTH:
                        queue.append((full, depth + 1))
                elif entry.name.lower().endswith(".rt4"):
                    found.append(full)
                    if len(found) >= MAX_LISTED_PROFILES:
                        _LOGGER.info(
                            "The profile picker shows the first %d profiles in %s",
                            MAX_LISTED_PROFILES,
                            folder,
                        )
                        return found
        return found

    # ------------------------------------------------------------ kept in Home Assistant

    def _store_data(self) -> dict[str, Any]:
        return {
            "favorites": list(self.favorites),
            "status_screens": self.status_screens,
            "status_planes": self._screen_planes,
        }

    async def async_load_store(self) -> None:
        """The favorites and the last status screens, kept from before Home Assistant restarted."""
        try:
            data = await self._store.async_load() or {}
        except (HomeAssistantError, OSError, ValueError) as err:
            _LOGGER.warning("Cannot read the RetroTINK's favorites and status screens: %s", err)
            data = {}
        self.favorites = fav.cleaned(data.get("favorites"))
        screens = data.get("status_screens")
        self.status_screens = screens if isinstance(screens, dict) else None
        planes = data.get("status_planes")
        self._screen_planes = planes if isinstance(planes, list) else []

    @callback
    def _save_soon(self) -> None:
        self._store.async_delay_save(self._store_data, STORE_SAVE_DELAY)

    # ------------------------------------------------------------ favorites

    @callback
    def _set_favorites(self, paths: list[str]) -> None:
        if paths == self.favorites:
            return
        self.favorites = list(paths)
        self._save_soon()
        self._notify({"type": "favorites", "favorites": list(self.favorites)})

    @callback
    def async_set_favorite(
        self, path: str, favorite: bool = True, index: int | None = None
    ) -> list[str]:
        """Star or unstar a profile; with index, put it at that place in the list."""
        if favorite:
            paths = fav.add(self.favorites, path, index)
        else:
            paths = fav.remove(self.favorites, normalize_path(path))
        self._set_favorites(paths)
        return list(self.favorites)

    # ------------------------------------------------------------ status screens

    async def async_read_status_screens(self) -> dict[str, Any]:
        """Press STAT and DIAG and keep what they show; a second call joins the reading."""
        task = self._screens_task
        if task is None or task.done():
            task = self.entry.async_create_background_task(
                self.hass, self._read_status_screens(), "rt4k status screens"
            )
            # its failure reaches whoever waits; with nobody left waiting it is not an error
            task.add_done_callback(lambda done: done.cancelled() or done.exception())
            self._screens_task = task
        return await asyncio.shield(task)

    async def _read_status_screens(self) -> dict[str, Any]:
        @callback
        def progress(step: str) -> None:
            self.screens_step = step
            self._notify({"type": "status_screens", "reading": True, "step": step})

        progress("Connecting")
        try:
            capture = await self.async_run(
                lambda client: read_screens(client, progress=progress),
                label="Reading the status screens",
                files=False,
            )
        except RT4KNoResponse:
            self.screens_step = None
            self._notify(
                {"type": "status_screens", "reading": False, "error": "standby"}
            )
            self.publish_power(STANDBY)
            raise
        except BaseException as err:
            self.screens_step = None
            self._notify(
                {
                    "type": "status_screens",
                    "reading": False,
                    "error": str(err) or "The reading stopped",
                }
            )
            raise
        finally:
            # the screen changed under the menu mirror
            self.mirror.poke()
        info = {
            "taken": dt_util.utcnow().isoformat(),
            "firmware": self.version.firmware if self.version is not None else None,
            "pages": [page.as_dict() for page in capture.pages],
            "notes": capture.notes,
            "closed": capture.closed,
            "presses": capture.presses,
        }
        self.status_screens = info
        self._screen_planes = [page.plane_dict() for page in capture.pages]
        self.screens_step = None
        self._save_soon()
        self._notify({"type": "status_screens", "reading": False, "screens": info})
        return info

    def status_screens_diagnostics(self) -> dict[str, Any] | None:
        """The last reading with the planes as they came, for a diagnostics download."""
        if self.status_screens is None:
            return None
        return {**self.status_screens, "planes": self._screen_planes}

    # ------------------------------------------------------------ jobs

    def get_job(self, job_id: str) -> Job | None:
        """Find a job."""
        return self.jobs.get(job_id)

    @callback
    def _job_changed(self, job: Job, *, force: bool = True) -> None:
        now = time.monotonic()
        if not force and now - job.last_notify < 0.25:
            return
        job.last_notify = now
        self._notify({"type": "job", "job": job.as_dict()})

    @callback
    def _job_progress(self, job: Job, done: int, total: int | None) -> None:
        job.done = done
        if total is not None:
            job.total = total
        self._job_changed(job, force=total is not None and done >= total)

    @callback
    def _prune_jobs(self) -> None:
        now = time.time()
        finished = [j for j in self.jobs.values() if j.state in FINISHED]
        for job in finished:
            if job.result is not None and now - (job.finished or now) > KEEP_RESULTS_SECONDS:
                job.result = None
        excess = len(self.jobs) - MAX_KEPT_JOBS
        for job in finished:
            if excess <= 0:
                break
            del self.jobs[job.id]
            excess -= 1
            self._notify({"type": "job_removed", "job_id": job.id})

    @callback
    def async_clear_jobs(self) -> list[str]:
        """Forget finished jobs."""
        removed = [j.id for j in self.jobs.values() if j.state in FINISHED]
        for job_id in removed:
            del self.jobs[job_id]
            self._notify({"type": "job_removed", "job_id": job_id})
        return removed

    @callback
    def async_cancel_job(self, job_id: str) -> bool:
        """Cancel a queued or running job."""
        job = self.jobs.get(job_id)
        if job is None or job.task is None or job.task.done() or not job.cancellable:
            return False
        job.task.cancel()
        return True

    @callback
    def _start_job(
        self,
        kind: str,
        path: str,
        title: str,
        work: Callable[[Job], Awaitable[None]],
        *,
        unit: str = "bytes",
    ) -> Job:
        if self._closing:
            raise RT4KConnectionError("The integration is shutting down")
        self._prune_jobs()
        job = Job(id=uuid.uuid4().hex, kind=kind, path=path, title=title, unit=unit)
        self.jobs[job.id] = job

        async def runner() -> None:
            try:
                await work(job)
            except asyncio.CancelledError:
                job.state = "cancelled"
                job.error = "Canceled"
            except (RT4KError, FirmwareError, ValueError, OSError) as err:
                job.state = "error"
                job.error = str(err)
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception("RT4K job %s failed", job.title)
                job.state = "error"
                job.error = f"Unexpected error: {err}"
            else:
                job.state = "done"
            finally:
                job.finished = time.time()
                self._job_changed(job)

        job.task = self.entry.async_create_background_task(
            self.hass, runner(), f"rt4k {kind} {path}"
        )
        self._job_changed(job)
        return job

    @callback
    def _job_running(self, job: Job) -> None:
        job.state = "running"
        job.started = time.time()
        self._job_changed(job)

    async def _walk(self, client: RT4KClient, root: str) -> list[tuple[str, Entry]]:
        """Every file and folder under root, folders before their contents."""
        found: list[tuple[str, Entry]] = []
        pending = [root]
        while pending:
            folder = pending.pop(0)
            try:
                listing = await client.list_dir(folder)
            except RT4KNotFound:
                continue
            for entry in listing.entries:
                path = join_path(folder, entry.name)
                found.append((path, entry))
                if entry.is_dir:
                    pending.append(path)
        return found

    @callback
    def async_start_download(self, path: str) -> Job:
        """Download a file, or a folder as a zip, into memory for the panel or a service."""
        path = normalize_path(path)
        name = base_name(path) or "sdcard"

        async def work(job: Job) -> None:
            async def op(client: RT4KClient) -> None:
                self._job_running(job)
                entry = await client.stat(path)
                if entry is None:
                    raise RT4KNotFound(f"{path} does not exist")
                if not entry.is_dir:
                    if entry.size > MAX_DOWNLOAD_BYTES:
                        raise RT4KError(f"{path} is too large to download ({entry.size} bytes)")
                    job.total = entry.size
                    job.filename = name
                    job.result = await client.get_file(
                        path,
                        progress=lambda done, total: self._job_progress(job, done, total),
                        max_size=MAX_DOWNLOAD_BYTES,
                    )
                    return
                job.filename = f"{name}.zip"
                items = await self._walk(client, path)
                files = [(p, e) for p, e in items if not e.is_dir]
                job.total = sum(e.size for _, e in files)
                if job.total > MAX_DOWNLOAD_BYTES:
                    raise RT4KError(f"{path} holds {job.total} bytes, too much to zip")
                prefix = path.rstrip("/") + "/"
                collected: list[tuple[str, bytes | None, int]] = []
                base = 0
                for item_path, entry in items:
                    arcname = f"{name}/{item_path[len(prefix) :]}" if path != "/" else item_path[1:]
                    if entry.is_dir:
                        collected.append((arcname + "/", None, entry.mtime))
                        continue
                    data = await client.get_file(
                        item_path,
                        progress=lambda done, _t, b=base: self._job_progress(
                            job, b + done, job.total
                        ),
                        max_size=MAX_DOWNLOAD_BYTES,
                    )
                    collected.append((arcname, data, entry.mtime))
                    base += len(data)
                job.result = await self.hass.async_add_executor_job(_make_zip, collected)

            await self.async_run(op, label=f"Downloading {name}")

        return self._start_job("download", path, f"Download {name}", work)

    @callback
    def async_start_save(self, path: str, destination: str, *, overwrite: bool) -> Job:
        """Copy a file, or a folder with everything in it, into a local folder."""
        path = normalize_path(path)
        name = base_name(path) or "sdcard"
        root = Path(destination)

        async def work(job: Job) -> None:
            async def op(client: RT4KClient) -> None:
                self._job_running(job)
                entry = await client.stat(path)
                if entry is None:
                    raise RT4KNotFound(f"{path} does not exist")
                folders: list[Path]
                plan: list[tuple[str, Entry, Path]]
                if entry.is_dir:
                    base = root / name
                    prefix = path.rstrip("/") + "/"
                    items = await self._walk(client, path)
                    folders = [base] + [base / p[len(prefix) :] for p, e in items if e.is_dir]
                    plan = [(p, e, base / p[len(prefix) :]) for p, e in items if not e.is_dir]
                else:
                    folders = [root]
                    plan = [(path, entry, root / name)]
                job.total = sum(e.size for _, e, _ in plan)
                await self.hass.async_add_executor_job(
                    _prepare_local, folders, [local for _, _, local in plan], overwrite
                )
                done = 0
                for item_path, item, local in plan:
                    data = await client.get_file(
                        item_path,
                        progress=lambda d, _t, b=done: self._job_progress(job, b + d, job.total),
                        max_size=MAX_DOWNLOAD_BYTES,
                    )
                    await self.hass.async_add_executor_job(_write_local, local, data, item.mtime)
                    job.saved.append(str(local))
                    done += len(data)

            await self.async_run(op, label=f"Saving {name}")

        return self._start_job("save", path, f"Save {name} to {destination}", work)

    @callback
    def async_start_upload(self, path: str, data: bytes, *, overwrite: bool) -> Job:
        """Upload bytes to path."""
        path = normalize_path(path)
        name = base_name(path)
        if not name:
            raise ValueError("No file name given")

        async def work(job: Job) -> None:
            async def op(client: RT4KClient) -> None:
                self._job_running(job)
                folder = parent_path(path)
                holder = await client.stat(folder)
                if holder is None or not holder.is_dir:
                    raise RT4KNotFound(f"The folder {folder} does not exist")
                existing = await client.stat(path)
                if existing is not None:
                    if existing.is_dir:
                        raise RT4KExists(f"{path} is a folder")
                    if not overwrite:
                        raise RT4KExists(f"{path} already exists")
                job.total = len(data)
                await client.put_file(
                    path, data, progress=lambda done, total: self._job_progress(job, done, total)
                )
                job.saved.append(path)

            await self.async_run(op, label=f"Uploading {name}")
            self._profiles_touched(path)

        job = self._start_job("upload", path, f"Upload {name}", work)
        job.total = len(data)
        return job

    @callback
    def async_start_send(self, source: Path, target: str, *, overwrite: bool) -> Job:
        """Upload a local file to target, or a local folder (with everything in it) as target."""
        target = normalize_path(target)
        if target == "/":
            raise ValueError("Give the folder to create, not the root of the card")

        async def work(job: Job) -> None:
            folders, files = await self.hass.async_add_executor_job(_scan_local, source)
            single = len(files) == 1 and files[0][0] == ""

            def remote(relative: str) -> str:
                return target if relative == "" else normalize_path(f"{target}/{relative}")

            async def op(client: RT4KClient) -> None:
                self._job_running(job)
                job.total = sum(size for _, _, size in files)
                folder = parent_path(target)
                holder = await client.stat(folder)
                if holder is None or not holder.is_dir:
                    raise RT4KNotFound(f"The folder {folder} does not exist")
                # check everything before sending anything
                top = await client.stat(target)
                if not single and top is not None and not top.is_dir:
                    raise RT4KExists(f"{target} is a file")
                for relative, _local, _size in files:
                    existing = await client.stat(remote(relative))
                    if existing is None:
                        continue
                    if existing.is_dir:
                        raise RT4KExists(f"{remote(relative)} is a folder")
                    if not overwrite:
                        raise RT4KExists(f"{remote(relative)} already exists")
                if not single:
                    for relative in ["", *folders]:
                        path = remote(relative)
                        existing = await client.stat(path)
                        if existing is None:
                            await client.mkdir(path)
                        elif not existing.is_dir:
                            raise RT4KExists(f"{path} is a file")
                done = 0
                for relative, local, _size in files:
                    data = await self.hass.async_add_executor_job(_read_local_file, local)
                    path = remote(relative)
                    await client.put_file(
                        path,
                        data,
                        progress=lambda d, _t, b=done: self._job_progress(job, b + d, job.total),
                    )
                    job.saved.append(path)
                    done += len(data)

            await self.async_run(op, label=f"Uploading {source.name}")
            self._profiles_touched(target)

        return self._start_job("upload", target, f"Upload {source.name}", work)

    @callback
    def async_start_delete(self, path: str, *, recursive: bool) -> Job:
        """Delete a file or folder (with its contents when recursive)."""
        path = normalize_path(path)
        if path == "/":
            raise ValueError("Refusing to delete the whole SD card")
        name = base_name(path)

        async def work(job: Job) -> None:
            async def op(client: RT4KClient) -> None:
                self._job_running(job)
                entry = await client.stat(path)
                if entry is None:
                    raise RT4KNotFound(f"{path} does not exist")
                if not entry.is_dir or not recursive:
                    job.total = 1
                    await client.remove(path)
                    self._job_progress(job, 1, 1)
                    return
                items = await self._walk(client, path)
                files = [p for p, e in items if not e.is_dir]
                folders = sorted(
                    (p for p, e in items if e.is_dir), key=lambda p: p.count("/"), reverse=True
                )
                order = [*files, *folders, path]
                job.total = len(order)
                for index, item in enumerate(order, start=1):
                    await client.remove(item)
                    self._job_progress(job, index, job.total)

            await self.async_run(op, label=f"Deleting {name}")
            self._profiles_touched(path)
            self._set_favorites(fav.after_delete(self.favorites, path))

        return self._start_job("delete", path, f"Delete {name}", work, unit="items")

    # ------------------------------------------------------------ firmware

    @property
    def firmware_job(self) -> Job | None:
        """The firmware install that is running, if any."""
        for job in self.jobs.values():
            if job.kind == "firmware" and job.state not in FINISHED:
                return job
        return None

    @callback
    def _job_phase(self, job: Job, detail: str, percent: float | None = None) -> None:
        job.detail = detail
        if percent is not None:
            job.percent = percent
        self._job_changed(job)

    @callback
    def async_start_firmware(self, release: FirmwareRelease, *, reinstall: bool = False) -> Job:
        """Download a build, check it, put it on the card and run the RT4K's installer.

        The steps follow Cruller and retrotink-skill: the zip is checked against
        the SHA-256 on RetroTINK's page, only this model's bitstream goes with
        rt4kup.bin (last), the RT4K checks the files (`fwup check`) and must name
        the expected version before `fwup go` starts the install. The RT4K then
        restarts, flashes for about 40 seconds and comes back on; the install
        counts as done once it reports the new version. Unless reinstall is set,
        an RT4K that already runs the build is left alone.
        """
        if self.firmware_job is not None:
            raise RT4KError("A firmware install is already running")
        version = release.version

        async def work(job: Job) -> None:
            self._job_running(job)
            self._job_phase(job, "Downloading the firmware from RetroTINK", 0.0)
            data = await self._download_firmware(release, job)
            files = await self.hass.async_add_executor_job(read_package, data)
            del data
            self._job_phase(job, "Waiting for the serial port", FW_DOWNLOAD_SHARE)
            started = False

            async def op(client: RT4KClient) -> None:
                nonlocal started
                started = True
                await self._install_firmware(client, release, files, job, reinstall=reinstall)

            try:
                await self.async_run(op, label=f"Installing firmware {version}")
            except RT4KNoResponse:
                if started:
                    raise
                # in standby: turn it on, as an install from the menu would need
                self._job_phase(job, "Turning the RT4K on")
                await self.async_power(True)
                await self._run_when_awake(op, label=f"Installing firmware {version}")
            job.percent = 100.0
            if job.detail is None or not job.detail.endswith("already installed"):
                job.detail = f"Installed {version}"

        job = self._start_job("firmware", "/rt4kup.bin", f"Install firmware {version}", work)
        job.percent = 0.0
        return job

    async def _download_firmware(self, release: FirmwareRelease, job: Job) -> bytes:
        """The build's zip, from the page's link or GitHub, checked against the page's SHA-256."""
        session = async_get_clientsession(self.hass)
        problems: list[str] = []
        for url in download_urls(release):
            host = URL(url).host or url
            try:
                data = await self._fetch_package(session, url, job)
            except (aiohttp.ClientError, TimeoutError, FirmwareError) as err:
                _LOGGER.debug("Download of %s failed: %r", url, err)
                problems.append(f"{host}: {err or type(err).__name__}")
                continue
            digest = await self.hass.async_add_executor_job(_sha256, data)
            if digest != release.sha256:
                _LOGGER.warning(
                    "The firmware from %s does not match the SHA-256 on RetroTINK's page", host
                )
                problems.append(f"{host}: the file does not match the SHA-256 on RetroTINK's page")
                continue
            _LOGGER.debug(
                "Downloaded firmware %s from %s (%d bytes)", release.version, host, len(data)
            )
            return data
        raise FirmwareError(
            f"Could not download firmware {release.version}. " + "; ".join(problems)
        )

    async def _fetch_package(
        self, session: aiohttp.ClientSession, url: str, job: Job
    ) -> bytes:
        timeout = aiohttp.ClientTimeout(total=900, sock_connect=30, sock_read=60)
        async with session.get(url, timeout=timeout) as response:
            if response.status != 200:
                raise FirmwareError(f"HTTP {response.status}")
            size = response.content_length
            if size is not None and size > MAX_PACKAGE_BYTES:
                raise FirmwareError(
                    f"the file is {size} bytes, more than a firmware package can be"
                )
            data = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                data += chunk
                if len(data) > MAX_PACKAGE_BYTES:
                    raise FirmwareError("the file is larger than a firmware package can be")
                if size:
                    job.percent = FW_DOWNLOAD_SHARE * min(1.0, len(data) / size)
                    self._job_changed(job, force=False)
            return bytes(data)

    async def _install_firmware(
        self,
        client: RT4KClient,
        release: FirmwareRelease,
        files: list[PackageFile],
        job: Job,
        *,
        reinstall: bool = False,
    ) -> None:
        """Upload, check and start the install; then wait for the RT4K to come back."""
        info = await client.query_version()
        self.version = info
        self._async_update_device()
        if not reinstall and same_version(info.firmware, release.version):
            _LOGGER.info("The RT4K already runs firmware %s; nothing to install", info.firmware)
            job.detail = f"{info.firmware} is already installed"
            return
        if client.baudrate != self.transfer_baud and self.speed_note is None:
            # a session left at 9600 (just after a restart) would make the copy crawl
            await self._speed_up(client)
            self._set_state("busy", f"Installing firmware {release.version}")
        plan = await self.hass.async_add_executor_job(plan_install, files, info.model)
        job.total = plan.total
        job.done = 0
        if plan.skipped:
            _LOGGER.debug("Not sending other models' bitstreams: %s", ", ".join(plan.skipped))
        if await self._staged_on_card(client, plan):
            # an earlier attempt copied this build already (put only keeps a file once its
            # SHA-256 matched); the RT4K's own check decides whether it can be installed
            self._job_phase(
                job, "The RT4K is checking the files already on its card", FW_UPLOAD_END
            )
            try:
                offered, token = await client.firmware_check()
            except RT4KUnsupported as err:
                raise RT4KUnsupported(
                    f"{err}. The {release.version} files are on the SD card, so you can "
                    "install them from the RT4K's own firmware update menu"
                ) from err
            except RT4KCommandError as err:
                # it refused them: copy them again. A timeout is raised as it is, since a
                # new copy would not make the RT4K answer.
                _LOGGER.info(
                    "The RT4K did not accept the files on its card (%s); copying them again", err
                )
            else:
                if self._offer_matches(offered, release, plan):
                    _LOGGER.info(
                        "Firmware %s is already on the SD card; not copying it again", offered
                    )
                    job.done = job.total
                    await self._start_install(client, job, release, offered, token)
                    return
                _LOGGER.info(
                    "The card holds firmware %s, not %s; copying the files",
                    offered,
                    release.version,
                )
            self._job_phase(job, "Preparing the copy", FW_DOWNLOAD_SHARE)
        try:
            disk = await client.disk_free()
        except RT4KUnsupported:
            disk = None
        if disk is not None:
            self.disk = disk
            # put writes a temporary file before it replaces the old one
            needed = plan.total + max(item.size for item in plan.files) + 1024 * 1024
            if disk.free_kib * 1024 < needed:
                raise FirmwareError(
                    f"The SD card has {disk.free_kib // 1024} MB free; the update needs about "
                    f"{-(-needed // (1024 * 1024))} MB"
                )
        for folder in plan.folders:
            try:
                await client.mkdir(folder)
            except RT4KExists:
                pass

        upload_share = FW_UPLOAD_END - FW_DOWNLOAD_SHARE
        job.started = time.time()  # the panel's copy rate counts from here
        sent = 0
        count = len(plan.files)
        for index, item in enumerate(plan.files, start=1):
            self._job_phase(job, f"Copying {item.name} to the RT4K ({index} of {count})")

            def progress(done: int, _total: int | None, base: int = sent) -> None:
                job.done = base + done
                job.percent = FW_DOWNLOAD_SHARE + upload_share * job.done / max(plan.total, 1)
                self._job_changed(job, force=False)

            await client.put_file(item.card_path, item.data, progress=progress)
            entry = await client.stat(item.card_path)
            if entry is None or entry.is_dir or entry.size != item.size:
                raise RT4KTransferError(
                    f"{item.name} is not on the SD card at its full size after the upload"
                )
            sent += item.size
            job.done = sent
        self._job_phase(job, "The RT4K is checking the files", FW_UPLOAD_END)
        try:
            offered, token = await client.firmware_check()
        except RT4KUnsupported as err:
            # older firmware has no serial installer; the copied files still work from its menu
            raise RT4KUnsupported(
                f"{err}. The {release.version} files are now on the SD card, so you can "
                "install them from the RT4K's own firmware update menu"
            ) from err
        if not self._offer_matches(offered, release, plan):
            raise FirmwareError(
                f"The RT4K would install {offered} from the card, not {release.version}, so it "
                "was not started. The files stay on the card."
            )
        await self._start_install(client, job, release, offered, token)

    async def _staged_on_card(self, client: RT4KClient, plan: FirmwarePlan) -> bool:
        """Whether every file of the plan is on the card already, at its full size."""
        for item in plan.files:
            try:
                entry = await client.stat(item.card_path)
            except RT4KUnsupported:
                return False
            if entry is None or entry.is_dir or entry.size != item.size:
                return False
        return True

    @staticmethod
    def _offer_matches(offered: str, release: FirmwareRelease, plan: FirmwarePlan) -> bool:
        """Whether what `fwup check` would install is the build that was picked."""
        return same_version(offered, release.version) or bool(
            plan.staged_version and same_version(offered, plan.staged_version)
        )

    async def _start_install(
        self, client: RT4KClient, job: Job, release: FirmwareRelease, offered: str, token: str
    ) -> None:
        """`fwup go`, then wait for the RT4K to come back on the new build."""
        job.cancellable = False
        self._job_phase(
            job,
            f"Installing {offered}: the RT4K restarts and flashes for about 40 seconds. "
            "Do not power it off.",
            FW_UPLOAD_END + 1,
        )
        _LOGGER.info("Starting the RT4K's install of firmware %s", offered)
        reply = await client.firmware_go(token)
        if reply is None:
            # it may have restarted before its answer got out: find out by waiting
            _LOGGER.warning(
                "No clear answer from the RT4K to the install command; waiting for it as if "
                "it installs"
            )
        # it restarts now, and its port comes back at the resting speed
        await self._close_session(restore=False)
        self._last_baud = self.home_baud
        self._set_state("busy", f"Installing firmware {offered}: do not power off the RT4K")
        await self._await_firmware(job, offered, release.version)

    async def _await_firmware(self, job: Job, offered: str, expected: str) -> None:
        """Wait for the RT4K to come back from its install and report the new version."""
        loop = asyncio.get_running_loop()
        start = loop.time()

        def advance() -> None:
            elapsed = loop.time() - start
            job.percent = min(99.0, FW_UPLOAD_END + 1 + (99 - FW_UPLOAD_END - 1) * elapsed / 75)
            self._job_changed(job)

        while loop.time() - start < FW_QUIET_SECONDS:
            await asyncio.sleep(5)
            advance()
        woken = False
        while True:
            info: VersionInfo | None = None
            try:
                if self._client is None or self._client.is_lost:
                    client = await self._open_link()
                    self._set_state(
                        "busy", f"Installing firmware {offered}: do not power off the RT4K"
                    )
                else:
                    client = self._client
                info = await client.query_version(first=2.0, flush=True)
            except (RT4KNoResponse, RT4KProtocolError, RT4KTimeout):
                info = None
            except RT4KConnectionError as err:
                _LOGGER.debug("Serial port not ready while the RT4K installs: %s", err)
                await self._close_session(restore=False)
            if info is not None:
                self.version = info
                self._async_update_device()
                if same_version(info.firmware, offered) or same_version(info.firmware, expected):
                    _LOGGER.info("The RT4K now runs firmware %s", info.firmware)
                    job.detail = f"Installed {info.firmware}"
                    # back to the transfer speed, as any new session would be
                    if self._client is not None and not self._client.is_lost:
                        await self._speed_up(self._client)
                    return
                raise FirmwareError(
                    f"The RT4K runs firmware {info.firmware}, not {offered}: the install did not "
                    "happen or did not succeed (a red LED blink means it failed). The files are "
                    "still on the card, so you can try again or install from the RT4K's menu."
                )
            elapsed = loop.time() - start
            if elapsed > FW_WAKE_AFTER_SECONDS and not woken and self._client is not None:
                # it should come back on by itself; if it went to standby, turn it on
                woken = True
                try:
                    await self._client.wake()
                except RT4KError:
                    pass
            if elapsed > FW_GIVE_UP_SECONDS:
                raise RT4KNoResponse(
                    "The RT4K has not answered since the install started. Look at its LED: "
                    "pink or blue means it is still installing, a red blink means the install "
                    "failed."
                )
            advance()
            await asyncio.sleep(5)


    # ------------------------------------------------------------ typed commands

    async def async_typed_command(self, line: str) -> list[str]:
        """Send a command line someone typed; the lines the RT4K answers.

        Through the rt4k component's command action, or the open session while
        this integration holds the port.
        """
        text = check_typed_command(line)

        async def in_session(client: RT4KClient) -> list[str]:
            return await client.typed_command(text)

        async def via_component() -> list[str]:
            return await self.component.command(text)

        reply = await self._control("Sending a command", in_session, via_component)
        # whatever it was may have changed the menu
        self.mirror.poke()
        return reply

    # ------------------------------------------------------------ screenshots

    @property
    def screenshot_job(self) -> Job | None:
        """The screenshot being taken, if any."""
        for job in self.jobs.values():
            if job.kind == "screenshot" and job.state not in FINISHED:
                return job
        return None

    def _shot_file(self) -> Path:
        return screenshot_file(self.hass, self.entry.entry_id)

    async def async_load_screenshot(self) -> None:
        """The last screenshot's copy, kept from before Home Assistant restarted."""
        path = self._shot_file()

        def load() -> Preview | None:
            try:
                return Preview.from_png(path.read_bytes())
            except FileNotFoundError:
                return None

        try:
            self.screenshot = await self.hass.async_add_executor_job(load)
        except OSError as err:
            _LOGGER.warning("Cannot read the last screenshot from %s: %s", path, err)

    async def _save_screenshot(self, preview: Preview) -> None:
        path = self._shot_file()

        def save() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_bytes(preview.png)
            temp.replace(path)

        try:
            await self.hass.async_add_executor_job(save)
        except OSError as err:
            _LOGGER.warning("Cannot keep the screenshot in %s: %s", path, err)

    def screenshot_info(self) -> dict[str, Any] | None:
        """What the panel shows: the copy being read, else the last one."""
        shot = self.shot_partial or self.screenshot
        if shot is None:
            return None
        return {**shot.meta(), "partial": shot.partial, "version": self.shot_version}

    @callback
    def _publish_shot(self, partial: Preview | None, final: Preview | None = None) -> None:
        self.shot_partial = partial
        if final is not None:
            self.screenshot = final
        self.shot_version += 1
        self._notify(
            {"type": "screenshot", "screenshot": self.screenshot_info(), "final": final is not None}
        )

    @callback
    def async_start_screenshot(self, source: str | None = None) -> Job:
        """Have the RT4K save a picture of its output or input, then read a small copy.

        The picture stays on the RT4K's card at full size (/screenshots). The copy,
        about 480 pixels wide, is made from every Nth row and shown in Home
        Assistant; it is read every 8th row first and fills in, and is shown after
        each pass. Another screenshot of the same source joins the one running.
        """
        source = source or self.screenshot_source
        if source not in SHOT_SOURCES:
            raise ValueError(f"A screenshot is of the {' or the '.join(SHOT_SOURCES)}")
        what = "output" if source == SHOT_OUTPUT else "input"
        title = f"Screenshot of the {what}"
        running = self.screenshot_job
        if running is not None:
            if running.title == title:
                return running
            raise RT4KError("A screenshot is being taken already; wait for it to finish")
        estimate = {"capture": 30.0, "read": 30.0}

        def percent(captured: float, read: float) -> float:
            total = estimate["capture"] + estimate["read"]
            done = captured * estimate["capture"] + read * estimate["read"]
            return round(min(99.0, 100.0 * done / total), 1)

        async def work(job: Job) -> None:
            self._job_running(job)
            try:
                path, layout, baud = await self.async_run(
                    lambda client: self._capture(job, client, source, estimate, percent),
                    label="Taking a screenshot",
                )
                await self._read_preview(job, source, path, layout, baud, estimate, percent)
            except BaseException:
                if self.shot_partial is not None:
                    self._publish_shot(None)
                raise
            job.percent = 100.0
            job.detail = f"Saved on the RT4K as {path}"

        job = self._start_job("screenshot", SCREENSHOT_FOLDER, title, work)
        job.percent = 0.0
        return job

    async def _capture(
        self,
        job: Job,
        client: RT4KClient,
        source: str,
        estimate: dict[str, float],
        percent: Callable[[float, float], float],
    ) -> tuple[str, CaptureLayout, int]:
        """Have the RT4K save the picture, wait until it has, and read the file's header."""
        loop = asyncio.get_running_loop()
        self._job_phase(job, "Asking the RT4K for the picture", 0.0)
        state, _row, _lost = await client.snap_state()
        waited = loop.time()
        while state != 0:
            # one taken from the RT4K's own menu, or by another tool, finishes first
            self._job_phase(job, "Waiting for an earlier screenshot to be saved")
            if loop.time() - waited > MAX_CAPTURE_SECONDS:
                raise RT4KTimeout("The RT4K is still saving an earlier screenshot")
            await asyncio.sleep(POLL_SECONDS)
            state, _row, _lost = await client.snap_state()
        name, width, height = await client.snap(source)
        path = capture_path(name)
        job.path = path
        baud = client.baudrate
        estimate["capture"] = capture_seconds(width, height)
        plan = preview_plan(width, height)
        estimate["read"] = (
            plan.height * (6 + 3 * width) * 10 / max(baud, 1) / 0.8 + 0.15 * plan.height
        )
        saving = f"The RT4K is saving the picture ({width} × {height})"
        self._job_phase(job, saving, percent(0.0, 0.0))
        started = loop.time()
        while True:
            await asyncio.sleep(POLL_SECONDS)
            state, row, lost = await client.snap_state()
            if lost:
                raise RT4KTransferError(
                    f"The RT4K lost {lost} rows while saving the picture. Try again."
                )
            if state == 0:
                break
            if loop.time() - started > MAX_CAPTURE_SECONDS:
                raise RT4KTimeout("The RT4K did not finish saving the picture in 15 minutes")
            captured = min(1.0, max(row / height, (loop.time() - started) / estimate["capture"]))
            self._job_phase(job, saving, percent(min(0.99, captured), 0.0))
        head, size = await client.read_range(path, 0, HEADER_BYTES)
        try:
            layout = parse_capture_header(head)
        except ScreenshotError as err:
            raise RT4KProtocolError(f"{path}: {err}") from err
        if (layout.width, layout.height) != (width, height):
            raise RT4KProtocolError(
                f"{path} is {layout.width} × {layout.height}, not the {width} × {height} "
                "the RT4K announced"
            )
        if size and size != layout.size:
            raise RT4KProtocolError(
                f"{path} is {size} bytes, but its header makes it {layout.size} bytes"
            )
        return path, layout, baud

    async def _read_preview(
        self,
        job: Job,
        source: str,
        path: str,
        layout: CaptureLayout,
        baud: int,
        estimate: dict[str, float],
        percent: Callable[[float, float], float],
    ) -> None:
        """Read every Nth row of the capture and make the small copy, showing it as it fills."""
        loop = asyncio.get_running_loop()
        plan = preview_plan(layout.width, layout.height)
        order = fetch_order(plan.height)
        ends = pass_ends(plan.height)
        rows: dict[int, bytes] = {}
        job.total = len(order) * layout.block_bytes
        job.done = 0
        taken = dt_util.utcnow().replace(microsecond=0).isoformat()

        def preview(png: bytes, *, partial: bool) -> Preview:
            return Preview(
                png=png,
                source=source,
                path=path,
                width=layout.width,
                height=layout.height,
                preview_width=plan.width,
                preview_height=plan.height,
                hdr=layout.hdr,
                taken=taken,
                partial=partial,
            )

        def encode(filled: list[bytes], meta: dict[str, object] | None) -> bytes:
            return encode_png(plan.width, plan.height, filled, cicp=layout.cicp, meta=meta)

        index = 0
        reading_since = loop.time()
        shown_at = loop.time()
        self._job_phase(job, "Reading a small copy", percent(1.0, 0.0))

        async def batch(client: RT4KClient) -> None:
            nonlocal index
            started = loop.time()
            while index < len(order):
                row = order[index]
                source_row = plan.source_row(row)
                block, _size = await client.read_range(
                    path, layout.row_offset(source_row), layout.block_bytes
                )
                try:
                    pixels = row_pixels(block, layout, source_row)
                except ScreenshotError as err:
                    raise RT4KProtocolError(f"{path}: {err}") from err
                rows[row] = shrink_row(pixels, layout.width, plan.step)
                index += 1
                job.done = index * layout.block_bytes
                elapsed = loop.time() - reading_since
                left = elapsed / index * (len(order) - index)
                detail = "Reading a small copy"
                if index >= 8 and left >= 5:
                    when = f"{round(left / 60)} min" if left > 90 else f"{round(left)} s"
                    detail = f"{detail} · {when} left"
                job.detail = detail
                job.percent = percent(1.0, index / len(order))
                self._job_changed(job, force=False)
                if index in ends or loop.time() - started > SHOT_BATCH_SECONDS:
                    return

        self._shot_reading = True
        try:
            while index < len(order):
                await self.async_run(batch, label="Reading the screenshot", quiet=True)
                if index < len(order) and (
                    index in ends or loop.time() - shown_at > SHOT_PARTIAL_SECONDS
                ):
                    shown_at = loop.time()
                    filled = fill_rows(rows, plan.height, plan.width)
                    png = await self.hass.async_add_executor_job(encode, filled, None)
                    self._publish_shot(preview(png, partial=True))
                # a button press or a look at the menu waiting for the port goes next
                await asyncio.sleep(0)
        finally:
            self._shot_reading = False
        filled = fill_rows(rows, plan.height, plan.width)
        final = preview(b"", partial=False)
        png = await self.hass.async_add_executor_job(encode, filled, final.meta())
        final = replace(final, png=png)
        await self._save_screenshot(final)
        self._publish_shot(None, final)


def store_key(entry_id: str) -> str:
    """The storage key of an RT4K's favorites and status screens."""
    return f"{DOMAIN}.{entry_id}"


async def async_remove_store(hass: HomeAssistant, entry_id: str) -> None:
    """Forget an RT4K's favorites and status screens."""
    await Store[dict[str, Any]](hass, STORE_VERSION, store_key(entry_id)).async_remove()


def screenshot_file(hass: HomeAssistant, entry_id: str) -> Path:
    """Where an RT4K's last screenshot is kept across restarts."""
    return Path(hass.config.path(STORAGE_DIR, DOMAIN, f"{entry_id}.png"))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _profile_path(path: str) -> str:
    """An absolute .rt4 path anywhere on the card."""
    clean = normalize_path(path)
    if not clean.lower().endswith(".rt4"):
        raise ValueError("A profile file name ends in .rt4")
    return clean


def profile_relative(path: str) -> str:
    """Turn '/profile/DV1/MENU.rt4' or 'DV1/MENU.rt4' into 'DV1/MENU.rt4'."""
    raw = path.strip()
    if raw.startswith("/"):
        clean = normalize_path(raw)
        if not clean.lower().startswith("/profile/"):
            raise ValueError("Profiles must be inside the /profile folder")
        relative = clean[len("/profile/") :]
    else:
        relative = normalize_path(raw).lstrip("/")
    if not relative.lower().endswith(".rt4"):
        raise ValueError("A profile file name ends in .rt4")
    return relative
