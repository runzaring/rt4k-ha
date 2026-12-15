"""Client for the RetroTINK 4K serial console (text commands and RTL1 transfers).

The client talks to the RT4K through a ``Link`` (any byte pipe whose speed can
be changed) and is fed received bytes through ``data_received``. It has no Home
Assistant imports so it can be tested against a simulated RT4K.

One client serves one conversation at a time: callers must not run two
operations at once (the integration serializes them with a lock).

Protocol facts used here come from the public notes of party-line, Cruller,
rt4k_pi and tink-link, and from captures recorded on RT4K firmware 1.87 to
1.99.26 (see the project's serial reference).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import hashlib
import logging
import re
from typing import Any, Protocol

from .control import (
    InputState,
    OutputState,
    ProfileState,
    REMOTE_KEYS,
    is_refusal,
    parse_input,
    parse_output,
    parse_profile,
)
from .osd import parse_state_line
from .screenshot import SLOTS, parse_snap_reply, parse_snap_state
from .rtl1 import (
    MAGIC,
    MAX_PAYLOAD,
    NAK_BUSY,
    NAK_REASONS,
    NAK_SEQUENCE,
    NAK_STATE,
    OVERHEAD,
    T_ABORT,
    T_ACK,
    T_DATA,
    T_NAK,
    T_RESPONSE,
    Frame,
    FrameNeedsMore,
    encode_frame,
    try_decode,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_BAUD = 9600
# The RT4K's speed on USB, where it rests and refuses 9600
USB_BAUD = 2000000
# Speeds the RT4K accepts on the HD-15 port (DonutShop and Retro-Bridge use these)
SUPPORTED_BAUDS: tuple[int, ...] = (
    9600,
    19200,
    38400,
    57600,
    115200,
    500000,
    1000000,
    2000000,
)
MIN_FILE_FIRMWARE = (1, 75, 0)
MAX_COMMAND_LENGTH = 250
MAX_PATH_LENGTH = 160
MAX_LINE = 8192
# `fwup check` reads rt4kup.bin and the bitstream before it answers, which takes
# seconds (Cruller waits 15 s), and other lines can come first
FWUP_CHECK_SECONDS = 60.0
# `fwup go` answers just before the RT4K restarts, so its line can be cut short or lost
FWUP_GO_SECONDS = 15.0

ProgressCallback = Callable[[int, int | None], None]


class Link(Protocol):
    """What the client needs from the byte pipe to the RT4K."""

    @property
    def baudrate(self) -> int:
        """Current line speed."""

    def write(self, data: bytes) -> None:
        """Queue bytes for sending; must not block."""

    async def set_baudrate(self, baudrate: int) -> None:
        """Change the line speed; returns once the new speed is in effect."""


# ---------------------------------------------------------------- errors


class RT4KError(Exception):
    """Base error."""


class RT4KConnectionError(RT4KError):
    """The link to the RT4K is closed or failed."""


class RT4KNoResponse(RT4KError):
    """The RT4K did not answer (standby, off, wiring or speed)."""


class RT4KTimeout(RT4KError):
    """A reply started but did not finish in time."""


class RT4KProtocolError(RT4KError):
    """The RT4K answered something the client did not expect."""


class RT4KUnsupported(RT4KError):
    """The firmware does not know the command (needs 1.75.0 or later)."""


class RT4KCommandError(RT4KError):
    """The RT4K refused a command."""

    def __init__(self, message: str, *, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class RT4KNotFound(RT4KCommandError):
    """No such file or folder."""


class RT4KExists(RT4KCommandError):
    """The target already exists."""


class RT4KNotEmpty(RT4KCommandError):
    """The folder is not empty."""


class RT4KTransferError(RT4KError):
    """A binary transfer failed."""


class RT4KNothingShown(RT4KTransferError):
    """The RT4K has no message on screen to send (osd2)."""


class _WindowError(Exception):
    """A get window failed in a way worth retrying."""

    def __init__(self, message: str, *, aborted: bool) -> None:
        super().__init__(message)
        self.aborted = aborted


# ---------------------------------------------------------------- paths


def normalize_path(path: str) -> str:
    """Return a clean absolute SD-card path, '/' for the root."""
    if not isinstance(path, str):
        raise ValueError("Path must be text")
    if any(ch in path for ch in "\r\n\x00"):
        raise ValueError("Path contains a line break or NUL")
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError("'..' is not allowed in RT4K paths")
    clean = "/" + "/".join(parts)
    if len(clean.encode("utf-8")) > MAX_PATH_LENGTH:
        raise ValueError(f"Path is longer than {MAX_PATH_LENGTH} bytes")
    return clean


def join_path(folder: str, name: str) -> str:
    """Join a folder and a name."""
    if "/" in name or "\\" in name or name in ("", ".", ".."):
        raise ValueError(f"Invalid file name: {name!r}")
    return normalize_path(f"{normalize_path(folder)}/{name}")


def parent_path(path: str) -> str:
    """Folder that holds path."""
    path = normalize_path(path)
    if path == "/":
        return "/"
    return path.rsplit("/", 1)[0] or "/"


def base_name(path: str) -> str:
    """Last part of path."""
    path = normalize_path(path)
    return path.rsplit("/", 1)[1] if path != "/" else ""


def parse_version(text: str | None) -> tuple[int, ...]:
    """'1.99.21' -> (1, 99, 21); unknown parts become 0."""
    if not text:
        return ()
    nums = []
    for part in re.split(r"[.\-]", text.strip()):
        match = re.match(r"\d+", part)
        nums.append(int(match.group()) if match else 0)
    return tuple(nums)


# ---------------------------------------------------------------- models


@dataclass(frozen=True, slots=True)
class VersionInfo:
    """Answer to `ver`."""

    model: str
    firmware: str
    build: str | None

    @property
    def supports_files(self) -> bool:
        """Whether the file commands exist on this firmware."""
        version = parse_version(self.firmware)
        return bool(version) and version >= MIN_FILE_FIRMWARE

    def as_dict(self) -> dict[str, Any]:
        """Serializable form."""
        return {
            "model": self.model,
            "firmware": self.firmware,
            "build": self.build,
            "supports_files": self.supports_files,
        }


@dataclass(frozen=True, slots=True)
class Entry:
    """A file or folder on the SD card."""

    name: str
    is_dir: bool
    size: int
    mtime: int

    def as_dict(self) -> dict[str, Any]:
        """Serializable form."""
        return {
            "name": self.name,
            "type": "dir" if self.is_dir else "file",
            "size": self.size,
            "mtime": self.mtime,
        }


@dataclass(frozen=True, slots=True)
class Listing:
    """Answer to `ls`."""

    path: str
    entries: list[Entry]
    reported: int | None
    truncated: bool

    @property
    def complete(self) -> bool:
        """Whether every entry the RT4K counted arrived."""
        return not self.truncated and self.reported == len(self.entries)


@dataclass(frozen=True, slots=True)
class DiskFree:
    """Answer to `df`."""

    total_kib: int
    free_kib: int


# ---------------------------------------------------------------- parsing

_PREFIX_RE = re.compile(r"^\s*\[(?:COM|MCU)\]\s?")
_FIELD_RE = re.compile(r"(\w+)=(\S*)")
_ERR_RE = re.compile(r"err=(\d+)\s*(\S*)")
_DONE_RE = re.compile(r"^[a-z0-9]+ done$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TYPED_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_line(raw: bytes) -> str | None:
    """Strip the [COM] prefix and line ending; None for binary noise."""
    prefixed = _PREFIX_RE.match(raw.decode("latin-1")) is not None
    text = raw.decode("utf-8", errors="replace").strip("\r\n")
    match = _PREFIX_RE.match(text)
    if match:
        text = text[match.end() :]
    text = text.rstrip(" \t\r")
    if not prefixed and (_CONTROL_RE.search(text) or "�" in text):
        return None
    return text


def parse_fields(text: str) -> tuple[dict[str, str], str | None]:
    """Parse 'word k=v k=v nm=rest of line'."""
    name: str | None = None
    head = text
    idx = text.find(" nm=")
    if idx >= 0:
        head, name = text[:idx], text[idx + 4 :]
    return dict(_FIELD_RE.findall(head)), name


def parse_entry(line: str) -> Entry:
    """Parse an `ent ...` line from `ls`."""
    fields, name = parse_fields(line)
    if name is None or "t" not in fields:
        raise RT4KProtocolError(f"Unreadable listing line: {line!r}")
    return Entry(
        name=name,
        is_dir=fields["t"].upper().startswith("D"),
        size=int(fields.get("sz", "0") or 0),
        mtime=int(fields.get("mt", "0") or 0),
    )


def _is_bad_command(line: str, word: str | None = None) -> bool:
    if not line.startswith("Bad Command"):
        return False
    return word is None or word in line


# any other bracketed tags in front of a line, e.g. "[FW] fwup ok ..."
_TAG_RE = re.compile(r"^(?:\[[^\]\s]{1,16}\]\s*)+")
_FWUP_OK_RE = re.compile(r"^fwup\W*ok\b", re.IGNORECASE)
_FWUP_REFUSED_RE = re.compile(
    r"^fwup\b.*?\b(?:fail|failed|err|error|bad|invalid|refused|denied|mismatch|usage|cannot)\b",
    re.IGNORECASE,
)


def _untagged(line: str) -> str:
    return _TAG_RE.sub("", line).strip()


def _is_fwup_line(line: str) -> bool:
    return _untagged(line).startswith("fwup")


def _ends_fwup_check(line: str) -> bool:
    """The answer to `fwup check`: ok, or a refusal. Other fwup lines may come first."""
    text = _untagged(line)
    return bool(_FWUP_OK_RE.match(text) or _FWUP_REFUSED_RE.match(text))


_REASONS = {
    2: "not found",
    64: "something with that name already exists",
    70: "the folder is not empty",
}


def _raise_for_error_line(line: str, what: str, reasons: dict[int, str] | None = None) -> None:
    """Raise the error a '<verb> err=N LABEL' line stands for, worded for people."""
    match = _ERR_RE.search(line)
    code = int(match.group(1)) if match else None
    label = match.group(2) if match else ""
    if code is None:
        code = {"NOSUCH": 2, "EXIST": 64, "NOTEMPTY": 70}.get(label)
    reason = {**_REASONS, **(reasons or {})}.get(code) if code is not None else None
    message = f"{what}: {reason} ({line})" if reason else f"{what}: {line}"
    if code == 2:
        raise RT4KNotFound(message, code=code)
    if code == 64:
        raise RT4KExists(message, code=code)
    if code == 70:
        raise RT4KNotEmpty(message, code=code)
    raise RT4KCommandError(message, code=code)


# Commands a typed line may not start, and why: they would leave the serial
# session in a state only the integration's own code can get it out of.
_NOT_TYPED = {
    "get": "To copy files, use the Files tab or the download action",
    "put": "To copy files, use the Files tab or the upload action",
    "baud": "A speed change would cut Home Assistant off from the RT4K. "
    "Set the speed in the integration's options instead",
    "fwup": "Install firmware from Settings, Updates instead",
}


def check_typed_command(line: str) -> str:
    """A command line someone typed, as it will be sent; ValueError when it may not be."""
    text = line.strip() if isinstance(line, str) else ""
    if not text:
        raise ValueError("Type a command first")
    if _TYPED_RE.search(text):
        raise ValueError("A command is one line of text, without control characters")
    if len(text) > MAX_COMMAND_LENGTH:
        raise ValueError(f"A command can be at most {MAX_COMMAND_LENGTH} characters")
    words = text.split()
    reason = _NOT_TYPED.get(words[0].lower())
    if reason is not None:
        raise ValueError(f"'{words[0]}' can't be sent from here. {reason}.")
    if "-a" in words[1:]:
        raise ValueError(
            "'-a' can't be sent from here. It starts a file transfer, "
            "which only the integration itself can run."
        )
    return text


def wire_seconds(nbytes: int, baudrate: int) -> float:
    """Time nbytes take on the wire at 8N1."""
    return nbytes * 10 / max(baudrate, 1)


# ---------------------------------------------------------------- client


class RT4KClient:
    """Text console and RTL1 transfers over one link."""

    def __init__(self, link: Link, *, label: str = "rt4k") -> None:
        self._link = link
        self._label = label
        self._rx = bytearray()
        self._rx_event = asyncio.Event()
        self._lost: Exception | None = None
        self._closing_line_expected = True
        self._put_result: str | None = None
        self.version: VersionInfo | None = None
        self.bytes_in = 0
        self.bytes_out = 0

    # -- link side

    def data_received(self, data: bytes) -> None:
        """Bytes from the RT4K."""
        self._rx += data
        self.bytes_in += len(data)
        self._rx_event.set()

    def connection_lost(self, exc: Exception | None) -> None:
        """The link closed."""
        self._lost = exc or RT4KConnectionError("Serial link closed")
        self._rx_event.set()

    @property
    def baudrate(self) -> int:
        """Current line speed."""
        return self._link.baudrate

    @property
    def is_lost(self) -> bool:
        """Whether the link has gone."""
        return self._lost is not None

    def _check_open(self) -> None:
        if self._lost is not None:
            if isinstance(self._lost, RT4KError):
                raise self._lost
            raise RT4KConnectionError(str(self._lost)) from self._lost

    def _write(self, data: bytes) -> None:
        self._check_open()
        self._link.write(data)
        self.bytes_out += len(data)

    def discard_input(self) -> bytes:
        """Drop everything buffered."""
        stale = bytes(self._rx)
        self._rx.clear()
        return stale

    async def _wait_for_data(self, deadline: float) -> bool:
        """Wait for more bytes; False once the deadline passes."""
        self._check_open()
        loop = asyncio.get_running_loop()
        timeout = deadline - loop.time()
        if timeout <= 0:
            return False
        self._rx_event.clear()
        try:
            async with asyncio.timeout(timeout):
                await self._rx_event.wait()
        except TimeoutError:
            return False
        self._check_open()
        return True

    async def drain_input(self, *, quiet: float, limit: float) -> bytes:
        """Read and drop input until the line is quiet or limit passes."""
        loop = asyncio.get_running_loop()
        end = loop.time() + limit
        dropped = bytearray(self.discard_input())
        while loop.time() < end:
            if not await self._wait_for_data(min(end, loop.time() + quiet)):
                break
            dropped += self.discard_input()
        return bytes(dropped)

    def _pop_line(self) -> str | None:
        """Next complete text line, skipping noise. None if none buffered."""
        while True:
            idx = self._rx.find(b"\n")
            if idx < 0:
                if len(self._rx) > MAX_LINE:
                    _LOGGER.debug(
                        "%s: dropping %d bytes without a line end", self._label, len(self._rx)
                    )
                    self._rx.clear()
                return None
            raw = bytes(self._rx[:idx])
            del self._rx[: idx + 1]
            if raw.startswith(MAGIC) or b"\xa5\x5a" in raw[:4]:
                _LOGGER.debug("%s: skipping stray frame bytes in text", self._label)
                continue
            line = clean_line(raw)
            if line is None:
                _LOGGER.debug("%s: skipping noise %r", self._label, raw[:40])
                continue
            return line

    def _pop_item(self) -> Frame | str | None:
        """Next frame or text line during a transfer. None if incomplete."""
        buf = self._rx
        while True:
            magic = buf.find(MAGIC)
            newline = buf.find(b"\n")
            if magic >= 0 and (newline < 0 or magic < newline):
                if magic > 0:
                    noise = bytes(buf[:magic])
                    del buf[:magic]
                    if noise.strip(b"\r\n \x00\xff"):
                        _LOGGER.debug("%s: %d noise bytes before a frame", self._label, len(noise))
                try:
                    frame, used = try_decode(buf)
                except FrameNeedsMore:
                    return None
                del buf[:used]
                if frame is None:
                    continue  # false magic, resynchronize
                return frame
            if newline >= 0:
                raw = bytes(buf[:newline])
                del buf[: newline + 1]
                line = clean_line(raw)
                if line is None or line == "":
                    continue
                return line
            if len(buf) > MAX_LINE:
                buf.clear()
            return None

    async def _next_item(self, idle: float, deadline: float | None = None) -> Frame | str:
        """Wait for the next frame or line; RT4KTimeout after idle seconds of silence."""
        loop = asyncio.get_running_loop()
        while True:
            item = self._pop_item()
            if item is not None:
                return item
            limit = loop.time() + idle
            if deadline is not None:
                limit = min(limit, deadline)
            if not await self._wait_for_data(limit):
                raise RT4KTimeout("The RT4K stopped sending")

    async def _next_line(self, deadline: float) -> str:
        """Next text line before the deadline."""
        while True:
            line = self._pop_line()
            if line is not None:
                return line
            if not await self._wait_for_data(deadline):
                raise RT4KTimeout("No reply line in time")

    # -- text commands

    async def command(
        self,
        cmd: str,
        *,
        until: Callable[[str], bool] | None = None,
        first: float = 1.5,
        idle: float = 0.4,
        total: float = 20.0,
        flush: bool = False,
        strict: bool = False,
    ) -> list[str]:
        """Send one command and collect its reply lines.

        The reply ends at a line for which until() is true, at a Bad Command
        line that names the command, or after `idle` seconds of silence. With
        strict, ending by silence before until() matched raises RT4KTimeout.
        """
        if len(cmd) > MAX_COMMAND_LENGTH:
            raise ValueError("Command too long for the RT4K (255 characters)")
        stale = self.discard_input()
        if stale.strip():
            _LOGGER.debug("%s: dropped stale input %r", self._label, stale[:80])
        word = cmd.split(" ", 1)[0]
        self._write((b"\r" if flush else b"") + cmd.encode("utf-8") + b"\r")
        _LOGGER.debug("%s >> %s", self._label, cmd)
        loop = asyncio.get_running_loop()
        end = loop.time() + total
        wait = first
        lines: list[str] = []
        while True:
            line = self._pop_line()
            if line is None:
                limit = min(loop.time() + wait, end)
                if not await self._wait_for_data(limit):
                    break
                continue
            _LOGGER.debug("%s << %s", self._label, line)
            if not line:
                continue
            if _is_bad_command(line) and not _is_bad_command(line, word):
                continue  # refusal of noise or of an empty line
            if _DONE_RE.match(line) and not (until and until(line)):
                continue  # late closing line of an earlier transfer
            lines.append(line)
            if until is not None and until(line):
                return lines
            if _is_bad_command(line, word):
                return lines
            wait = idle
        if not lines:
            raise RT4KNoResponse(f"No reply to '{word}'")
        if strict and until is not None:
            raise RT4KTimeout(
                f"Reply to '{word}' did not finish (the last line was {lines[-1][:80]!r})"
            )
        return lines

    async def query_version(self, *, first: float = 1.5, flush: bool = False) -> VersionInfo:
        """Ask `ver`."""
        lines = await self.command(
            "ver",
            until=lambda line: line.startswith("Build tag"),
            first=first,
            idle=0.4,
            total=4.0,
            flush=flush,
        )
        model = firmware = build = None
        for line in lines:
            if "FW Version:" in line:
                model = line.split("FW Version:", 1)[0].strip(" ,") or "RT4K"
                firmware = line.split("FW Version:", 1)[1].strip()
            elif line.startswith("Build tag:"):
                build = line.split(":", 1)[1].strip()
        if firmware is None or model is None:
            raise RT4KProtocolError(f"Unexpected reply to ver: {lines!r}")
        self.version = VersionInfo(model=model, firmware=firmware, build=build)
        return self.version

    async def detect(self, rates: Sequence[int]) -> VersionInfo:
        """Find the speed the RT4K is at and read its version."""
        tried: list[int] = []
        for rate in dict.fromkeys([self._link.baudrate, *rates]):
            tried.append(rate)
            if rate != self._link.baudrate:
                await self._link.set_baudrate(rate)
                await asyncio.sleep(0.05)
            self._write(b"\r")
            await self.drain_input(quiet=0.12, limit=0.5)
            try:
                return await self.query_version(first=0.9)
            except (RT4KNoResponse, RT4KProtocolError, RT4KTimeout) as err:
                _LOGGER.debug("%s: no answer at %d baud (%s)", self._label, rate, err)
        raise RT4KNoResponse(
            "The RT4K did not answer at "
            + ", ".join(str(rate) for rate in tried)
            + " baud. It may be in standby or off, or the wiring may be wrong."
        )

    async def set_speed(self, target: int) -> bool:
        """Run the `baud` handshake. False if the RT4K refused or did not confirm."""
        current = self._link.baudrate
        if target == current:
            return True
        lines = await self.command(
            f"baud {target}",
            until=lambda line: line.startswith(("baud switching", "bad baud", "baud:")),
            first=1.5,
            idle=0.5,
            total=4.0,
        )
        reply = lines[-1]
        if not reply.startswith("baud switching"):
            _LOGGER.info("%s: RT4K refused %d baud: %s", self._label, target, reply)
            return False
        await self._link.set_baudrate(target)
        await asyncio.sleep(0.08)
        self.discard_input()
        try:
            lines = await self.command(
                "baud ok",
                until=lambda line: line.startswith("baud confirmed"),
                first=1.5,
                idle=0.5,
                total=3.0,
                flush=True,
            )
        except RT4KError:
            lines = []
        if lines and lines[-1].startswith("baud confirmed"):
            _LOGGER.debug("%s: now at %d baud", self._label, target)
            await asyncio.sleep(0.03)
            return True
        _LOGGER.warning(
            "%s: RT4K did not confirm %d baud, waiting for it to fall back to %d",
            self._label,
            target,
            current,
        )
        await self._link.set_baudrate(current)
        await asyncio.sleep(5.3)
        await self.drain_input(quiet=0.1, limit=0.5)
        return False

    async def wake(self) -> str:
        """Send `pwr on`. Returns 'booting', 'awake' or 'silent'."""
        self.discard_input()
        self._write(b"\r\rpwr on\r")
        loop = asyncio.get_running_loop()
        end = loop.time() + 2.0
        while True:
            try:
                line = await self._next_line(end)
            except RT4KTimeout:
                return "silent"
            if "Power On" in line:
                return "booting"
            if _is_bad_command(line, "pwr"):
                return "awake"

    async def list_dir(self, path: str) -> Listing:
        """`ls` one folder."""
        path = normalize_path(path)
        lines = await self.command(
            f"ls {path}",
            until=lambda line: line.startswith(("ls end", "ls err", "ls truncated")),
            first=3.0,
            idle=3.0,
            total=300.0,
            strict=True,
        )
        entries: list[Entry] = []
        reported: int | None = None
        truncated = False
        for line in lines:
            if line.startswith("ent "):
                entries.append(parse_entry(line))
            elif line.startswith("ls end"):
                match = re.search(r"\d+", line)
                reported = int(match.group()) if match else None
            elif line.startswith("ls err"):
                _raise_for_error_line(line, f"Cannot list {path}", {2: "no such folder"})
            elif line.startswith("ls truncated"):
                truncated = True
            elif _is_bad_command(line, "ls"):
                raise RT4KUnsupported("This firmware has no file commands (needs 1.75.0 or later)")
        return Listing(path=path, entries=entries, reported=reported, truncated=truncated)

    async def stat(self, path: str) -> Entry | None:
        """`stat`; None if the path does not exist."""
        path = normalize_path(path)
        if path == "/":
            return Entry(name="/", is_dir=True, size=0, mtime=0)
        lines = await self.command(
            f"stat {path}",
            until=lambda line: line.startswith("stat ") or line.startswith("stat:"),
            first=2.0,
            idle=0.5,
            total=6.0,
            strict=True,
        )
        line = lines[-1]
        if _is_bad_command(line, "stat"):
            raise RT4KUnsupported("This firmware has no file commands (needs 1.75.0 or later)")
        if line.startswith("stat err"):
            try:
                _raise_for_error_line(line, f"Cannot look up {path}")
            except RT4KNotFound:
                return None
        fields, name = parse_fields(line)
        if "t" not in fields:
            raise RT4KProtocolError(f"Unexpected reply to stat: {line!r}")
        return Entry(
            name=base_name(name) if name else base_name(path),
            is_dir=fields["t"].upper().startswith("D"),
            size=int(fields.get("sz", "0") or 0),
            mtime=int(fields.get("mt", "0") or 0),
        )

    async def _simple(
        self, cmd: str, verb: str, what: str, reasons: dict[int, str] | None = None
    ) -> None:
        lines = await self.command(
            cmd,
            until=lambda line: line.startswith((f"{verb} ok", f"{verb} err", f"{verb}:")),
            first=3.0,
            idle=1.0,
            total=20.0,
            strict=True,
        )
        line = lines[-1]
        if line.startswith(f"{verb} ok"):
            return
        if _is_bad_command(line, verb):
            raise RT4KUnsupported("This firmware has no file commands (needs 1.75.0 or later)")
        _raise_for_error_line(line, what, reasons)

    async def mkdir(self, path: str) -> None:
        """Create a folder."""
        path = normalize_path(path)
        await self._simple(
            f"mkdir {path}",
            "mkdir",
            f"Cannot create {path}",
            {2: "the folder it goes in does not exist"},
        )

    async def remove(self, path: str) -> None:
        """Delete a file or an empty folder."""
        path = normalize_path(path)
        if path == "/":
            raise ValueError("Refusing to delete the root folder")
        await self._simple(f"rm {path}", "rm", f"Cannot delete {path}")

    async def move(self, source: str, target: str, *, overwrite: bool = False) -> None:
        """Rename or move."""
        source = normalize_path(source)
        target = normalize_path(target)
        if "|" in source or "|" in target:
            raise ValueError("The RT4K cannot move paths that contain '|'")
        flag = "-f " if overwrite else ""
        await self._simple(
            f"mv {flag}{source}|{target}",
            "mv",
            f"Cannot move {source} to {target}",
            {2: "it, or the folder it goes to, does not exist", 64: f"{target} already exists"},
        )

    async def disk_free(self) -> DiskFree:
        """`df`."""
        lines = await self.command(
            "df",
            until=lambda line: line.startswith("df"),
            first=3.0,
            idle=0.5,
            total=8.0,
            strict=True,
        )
        line = lines[-1]
        if _is_bad_command(line, "df"):
            raise RT4KUnsupported("This firmware has no df command")
        total = re.search(r"total=(\d+)", line)
        free = re.search(r"free=(\d+)", line)
        if not total or not free:
            raise RT4KProtocolError(f"Unexpected reply to df: {line!r}")
        return DiskFree(total_kib=int(total.group(1)), free_kib=int(free.group(1)))

    async def load_profile(self, relative: str) -> None:
        """`prof load <path under /profile>`."""
        relative = normalize_path(relative).lstrip("/")
        if not relative:
            raise ValueError("No profile given")
        lines = await self.command(
            f"prof load {relative}",
            until=lambda line: line.startswith("prof load"),
            first=3.0,
            idle=1.0,
            total=15.0,
            strict=True,
        )
        line = lines[-1]
        if line.startswith("prof load ok"):
            return
        if _is_bad_command(line, "prof"):
            raise RT4KUnsupported("This firmware cannot load profiles over serial")
        raise RT4KCommandError(f"The RT4K did not load {relative}: {line}")

    # -- remote and status

    async def press(self, key: str) -> None:
        """`remote <key>`: one press of a remote button, answered `Serial Remote: <key>`.

        An RT4K in standby answers nothing (RT4KNoResponse).
        """
        if key not in REMOTE_KEYS:
            raise ValueError(f"'{key}' is not a RetroTINK remote button")
        lines = await self.command(
            f"remote {key}",
            until=lambda line: line.startswith("Serial Remote"),
            first=2.0,
            idle=0.5,
            total=4.0,
        )
        if any(line.startswith("Serial Remote") for line in lines):
            return
        if _is_bad_command(lines[-1], "remote"):
            raise RT4KUnsupported(f"The RT4K did not take the remote button '{key}'")
        _LOGGER.debug("%s: unexpected answer to remote %s: %r", self._label, key, lines)

    async def _query(self, cmd: str, prefix: str) -> list[str]:
        lines = await self.command(
            cmd,
            until=lambda line: line.startswith(prefix),
            first=2.0,
            idle=0.5,
            total=5.0,
        )
        if _is_bad_command(lines[-1], cmd.split(" ", 1)[0]):
            raise RT4KUnsupported(f"This firmware does not answer '{cmd}'")
        return lines

    async def profile_state(self) -> ProfileState:
        """`prof get`: the profile loaded now."""
        lines = await self._query("prof get", "prof loaded")
        for line in reversed(lines):
            state = parse_profile(line)
            if state is not None:
                return state
        raise RT4KProtocolError(f"Unexpected reply to prof get: {lines[-1]!r}")

    async def input_state(self) -> InputState:
        """A bare `input`: the active input, without changing it."""
        lines = await self._query("input", "input")
        for line in reversed(lines):
            state = parse_input(line)
            if state is not None:
                return state
        raise RT4KProtocolError(f"Unexpected reply to input: {lines[-1]!r}")

    async def output_state(self) -> OutputState:
        """A bare `output`: the output resolution selected now."""
        lines = await self._query("output", "output")
        for line in reversed(lines):
            state = parse_output(line)
            if state is not None:
                return state
        raise RT4KProtocolError(f"Unexpected reply to output: {lines[-1]!r}")

    async def _select(self, word: str, number: int) -> str:
        if not 0 <= number <= 255:
            raise ValueError(f"{word} {number} is out of range")
        lines = await self.command(
            f"{word} {number}",
            until=lambda line: line.startswith(word),
            first=3.0,
            idle=0.5,
            total=8.0,
        )
        line = lines[-1]
        if _is_bad_command(line, word):
            raise RT4KUnsupported(f"This firmware does not take '{word} <number>'")
        if line.startswith(word) and is_refusal(line):
            raise RT4KCommandError(f"The RT4K refused {word} {number}: {line}")
        return line

    async def select_input(self, number: int) -> InputState | None:
        """`input <n>`: switch to an input. Returns what the reply says, if it says."""
        return parse_input(await self._select("input", number))

    async def select_output(self, number: int) -> OutputState | None:
        """`output <n>`: switch the output resolution. Returns what the reply says, if it says."""
        return parse_output(await self._select("output", number))

    # -- firmware

    async def firmware_check(self, *, timeout: float = FWUP_CHECK_SECONDS) -> tuple[str, str]:
        """`fwup check`: the RT4K checks rt4kup.bin and its bitstream on the card.

        It reads both files before it answers, so the answer takes seconds, and other
        lines can come before it. Only its answer (ok or a refusal) ends the wait;
        silence does not.

        Returns the version it would install and the token `fwup go` needs.
        """
        try:
            lines = await self.command(
                "fwup check",
                until=_ends_fwup_check,
                first=timeout,
                idle=timeout,
                total=timeout,
            )
        except RT4KNoResponse as err:
            raise RT4KTimeout(
                f"The RT4K did not answer 'fwup check' within {timeout:.0f} seconds"
            ) from err
        line = lines[-1]
        if _is_bad_command(line, "fwup"):
            raise RT4KUnsupported("This firmware cannot install updates over serial")
        if not _ends_fwup_check(line):
            raise RT4KTimeout(
                "The RT4K did not finish checking the update files within "
                f"{timeout:.0f} seconds (the last thing it said was {line[:80]!r})"
            )
        text = _untagged(line)
        version = re.search(r"\bversion=(\S+)", text)
        token = re.search(r"\btoken=([0-9A-Fa-f]+)\b", text)
        if not _FWUP_OK_RE.match(text) or version is None or token is None:
            raise RT4KCommandError(f"The RT4K refused the update files: {text}")
        return version.group(1), token.group(1)

    async def firmware_go(self, token: str, *, timeout: float = FWUP_GO_SECONDS) -> str | None:
        """`fwup go <token>`: the RT4K restarts into its bootloader and installs.

        Returns its line when it says it is flashing, and None when there is no clear
        answer: it restarts straight after answering, so the line can be cut short or
        lost, and the caller should then wait for it to come back as if it installs.
        Raises only when the RT4K refuses, and then nothing has started.
        """
        if not re.fullmatch(r"[0-9A-Fa-f]{1,64}", token):
            raise ValueError("Unexpected update token")
        try:
            lines = await self.command(
                f"fwup go {token}",
                until=_is_fwup_line,
                first=timeout,
                idle=timeout,
                total=timeout,
            )
        except (RT4KNoResponse, RT4KTimeout):
            return None
        line = lines[-1]
        if _is_bad_command(line, "fwup"):
            raise RT4KUnsupported("This firmware cannot install updates over serial")
        text = _untagged(line)
        if not text.startswith("fwup"):
            return None
        if "flashing" in text.lower():
            return text
        if _FWUP_REFUSED_RE.match(text):
            raise RT4KCommandError(f"The RT4K did not start the install: {text}")
        return None

    # -- typed commands

    async def typed_command(self, line: str, *, wait: float = 2.0) -> list[str]:
        """Send a line someone typed and collect what the RT4K answers.

        The reply ends after half a second without a new line (wait seconds for the
        first one), or after 10 seconds in all. No answer at all gives an empty list.
        """
        text = check_typed_command(line)
        try:
            return await self.command(text, first=wait, idle=0.5, total=10.0)
        except RT4KNoResponse:
            return []

    # -- screenshots

    async def snap_state(self) -> tuple[int, int, int]:
        """`snap`: the capture's state (0 when idle), the row it is at, and rows lost."""
        lines = await self.command(
            "snap",
            until=lambda line: line.startswith("snap state"),
            first=2.0,
            idle=0.5,
            total=6.0,
        )
        for line in lines:
            if (state := parse_snap_state(line)) is not None:
                return state
        if _is_bad_command(lines[-1], "snap"):
            raise RT4KUnsupported("Screenshots need RT4K firmware 1.99.9 or later")
        raise RT4KProtocolError(f"Unexpected answer to snap: {lines[-1][:80]!r}")

    async def snap(self, source: str) -> tuple[str, int, int]:
        """`snap 1` (input) or `snap 2` (output): start a capture; its file name and size."""
        slot = SLOTS[source]
        lines = await self.command(
            f"snap {slot}",
            until=lambda line: line.startswith("snap"),
            first=3.0,
            idle=0.5,
            total=10.0,
        )
        for line in lines:
            if (reply := parse_snap_reply(line)) is not None:
                return reply
        line = lines[-1]
        if _is_bad_command(line, "snap"):
            raise RT4KUnsupported("Screenshots need RT4K firmware 1.99.9 or later")
        raise RT4KCommandError(f"The RT4K did not take the screenshot: {line[:120]}")

    async def read_range(
        self, path: str, offset: int, length: int, *, retries: int = 4
    ) -> tuple[bytes, int]:
        """Bytes offset to offset + length of a file, and the file's size.

        Read in acknowledged ranged windows, each tried up to `retries` times.
        Fewer bytes come back only when the file ends first.
        """
        path = normalize_path(path)
        if offset < 0 or length < 0:
            raise ValueError("Negative offset or length")
        out = bytearray()
        size = 0
        while len(out) < length:
            at = offset + len(out)
            want = min(self._window_size(), length - len(out))
            for attempt in range(1, retries + 1):
                try:
                    ready, chunk = await self._get_window(path, at, want, True, None)
                    break
                except _WindowError as err:
                    if attempt == retries:
                        raise RT4KTransferError(f"Reading {path} failed: {err}") from err
                    _LOGGER.warning(
                        "%s: window at %d of %s failed (%s), retrying", self._label, at, path, err
                    )
                    await asyncio.sleep(0.2 * attempt)
            try:
                size = int(ready.get("total", "0"))
            except ValueError as err:
                raise RT4KProtocolError(f"Unreadable get ready line: {ready!r}") from err
            if not chunk:
                break
            out += chunk
        return bytes(out), size

    # -- transfers

    def _window_size(self) -> int:
        """Bytes per ranged get: about ten seconds of line time."""
        size = (self._link.baudrate // 2048) * 2048
        return max(16384, min(262144, size))

    def _put_frame_size(self) -> int:
        baud = self._link.baudrate
        if baud <= 19200:
            return 512
        if baud <= 57600:
            return 1024
        return MAX_PAYLOAD

    async def _open_transfer(self, cmd: str, verb: str, *, timeout: float) -> dict[str, str]:
        """Send a transfer command and wait for its ready line."""
        if len(cmd) > MAX_COMMAND_LENGTH:
            raise ValueError("Path too long for the RT4K command line")
        stale = self.discard_input()
        if stale.strip():
            _LOGGER.debug("%s: dropped stale input %r", self._label, stale[:80])
        self._write(cmd.encode("utf-8") + b"\r")
        _LOGGER.debug("%s >> %s", self._label, cmd)
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            item = await self._next_item(idle=max(0.05, end - loop.time()), deadline=end)
            if isinstance(item, Frame):
                _LOGGER.debug("%s: stray frame before ready: %s", self._label, item.describe())
                continue
            _LOGGER.debug("%s << %s", self._label, item)
            if item.startswith(f"{verb} ready"):
                fields, _ = parse_fields(item)
                if "nonce" not in fields:
                    raise RT4KProtocolError(f"Ready line without a nonce: {item!r}")
                return fields
            if item.startswith(f"{verb} err") or item.startswith(f"{verb} fail"):
                if "cannot open" in item:
                    raise RT4KNotFound(item)
                raise RT4KTransferError(item)
            if item.startswith(f"{verb}:"):
                if "bad flags" in item:
                    raise RT4KUnsupported(item)
                if "nothing shown" in item:
                    raise RT4KNothingShown(item)
                raise RT4KTransferError(item)
            if _is_bad_command(item, verb):
                raise RT4KUnsupported(f"This firmware has no '{verb}' transfer command")
            if "nothing shown" in item:
                raise RT4KNothingShown(item)
            # anything else (late closing lines, unrelated output) is skipped

    async def _abort(self, nonce: int, next_seq: int, *verbs: str) -> None:
        """Abort a running transfer and wait for the RT4K to settle."""
        try:
            self._write(encode_frame(nonce, T_ABORT, next_seq))
        except RT4KError:
            return
        loop = asyncio.get_running_loop()
        end = loop.time() + 1.5
        while loop.time() < end:
            try:
                item = await self._next_item(idle=end - loop.time(), deadline=end)
            except RT4KTimeout:
                break
            except RT4KError:
                return
            if isinstance(item, str) and item.startswith(
                tuple(
                    f"{verb} {end}"
                    for verb in verbs
                    for end in ("aborted", "done", "timeout", "fail")
                )
            ):
                break
        try:
            await self.drain_input(quiet=0.15, limit=0.6)
        except RT4KError:
            pass

    async def _await_closing_line(self, *verbs: str) -> None:
        """Wait briefly for '<verb> done' after the last frame."""
        if not self._closing_line_expected:
            return
        loop = asyncio.get_running_loop()
        end = loop.time() + 1.5
        for _ in range(8):
            try:
                line = await self._next_line(end)
            except RT4KTimeout:
                self._closing_line_expected = False
                _LOGGER.debug(
                    "%s: no '%s done' line, not waiting for it again", self._label, verbs[0]
                )
                return
            if line.startswith(tuple(f"{verb} done" for verb in verbs)):
                return

    async def _get_window(
        self,
        path: str,
        offset: int,
        length: int,
        ranged: bool,
        progress: Callable[[int], None] | None,
    ) -> tuple[dict[str, str], bytes]:
        """Read one ranged window with acknowledged frames."""
        cmd = f"get -a -o {offset} -l {length} -- {path}" if ranged else f"get -a -- {path}"
        ready = await self._open_transfer(cmd, "get", timeout=6.0)
        try:
            nonce = int(ready["nonce"], 16)
            announced = int(ready.get("len", "-1"))
            announced_off = int(ready.get("off", "0"))
            int(ready.get("total", "0"))
        except ValueError as err:
            raise RT4KProtocolError(f"Unreadable get ready line: {ready!r}") from err
        if announced_off != offset:
            await self._abort(nonce, 0, "get")
            raise RT4KProtocolError(f"Asked for offset {offset}, got {announced_off}")
        expected_len = announced if announced >= 0 else length
        data = await self._receive_window(
            nonce, ("get",), announced=announced, expected_len=expected_len, progress=progress
        )
        return ready, data

    async def _receive_window(
        self,
        nonce: int,
        verbs: tuple[str, ...],
        *,
        announced: int,
        expected_len: int,
        limit: int | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> bytes:
        """Take one transfer's acknowledged frames and check them against its SHA-256.

        verbs: the command's word, then other words its closing line may carry.
        """
        loop = asyncio.get_running_loop()
        baud = self._link.baudrate
        deadline = loop.time() + 2.5 * wire_seconds(expected_len + 64 * OVERHEAD, baud) + 20
        idle = max(4.0, 3 * wire_seconds(MAX_PAYLOAD + OVERHEAD, baud))
        data = bytearray()
        digest = hashlib.sha256()
        expected = 0
        try:
            while True:
                try:
                    item = await self._next_item(idle=idle, deadline=deadline)
                except RT4KTimeout as err:
                    raise _WindowError("the RT4K stopped sending", aborted=False) from err
                if isinstance(item, str):
                    _LOGGER.debug("%s << %s", self._label, item)
                    ends = ("aborted", "timeout", "err", "fail")
                    if item.startswith(tuple(f"{v} {end}" for v in verbs for end in ends)):
                        raise _WindowError(f"the RT4K ended the transfer: {item}", aborted=True)
                    if item.startswith(tuple(f"{v} done" for v in verbs)):
                        raise _WindowError("the transfer ended without its checksum", aborted=True)
                    continue
                frame = item
                if not frame.crc_ok:
                    raise _WindowError("frame failed its CRC check", aborted=False)
                if frame.nonce != nonce:
                    raise _WindowError(
                        f"frame for another transfer ({frame.describe()})", aborted=False
                    )
                if frame.ftype == T_DATA:
                    if frame.seq == expected:
                        data += frame.payload
                        if announced >= 0 and len(data) > announced:
                            raise _WindowError("more data than announced", aborted=False)
                        if limit is not None and len(data) > limit:
                            raise _WindowError("more data than expected", aborted=False)
                        digest.update(frame.payload)
                        self._write(encode_frame(nonce, T_ACK, frame.seq))
                        expected = (expected + 1) & 0xFF
                        if progress is not None:
                            progress(len(data))
                    elif frame.seq == (expected - 1) & 0xFF:
                        self._write(encode_frame(nonce, T_ACK, frame.seq))
                    else:
                        raise _WindowError(
                            f"frame out of order ({frame.describe()})", aborted=False
                        )
                elif frame.ftype == T_RESPONSE:
                    if frame.seq != expected:
                        raise _WindowError("checksum frame out of order", aborted=False)
                    self._write(encode_frame(nonce, T_ACK, frame.seq))
                    await self._await_closing_line(*verbs)
                    if frame.payload[:32] != digest.digest():
                        raise _WindowError("SHA-256 mismatch", aborted=True)
                    break
                elif frame.ftype == T_NAK:
                    raise _WindowError(f"the RT4K sent {frame.describe()}", aborted=False)
                else:
                    raise _WindowError(f"unexpected {frame.describe()}", aborted=False)
        except _WindowError as err:
            if not err.aborted:
                await self._abort(nonce, expected, *verbs)
            raise
        except asyncio.CancelledError:
            await asyncio.shield(self._abort(nonce, expected, *verbs))
            raise
        if announced >= 0 and len(data) != announced:
            raise _WindowError(f"got {len(data)} of {announced} bytes", aborted=True)
        return bytes(data)

    # -- the on-screen menu

    async def read_block(
        self,
        cmd: str,
        verb: str,
        *,
        size_of: Callable[[dict[str, str]], int],
        closing: tuple[str, ...] = (),
        max_size: int = 16384,
    ) -> tuple[dict[str, str], bytes]:
        """A one-window transfer (osd, osd2, font): its ready line's fields and its bytes."""
        ready = await self._open_transfer(cmd, verb, timeout=3.0)
        try:
            nonce = int(ready["nonce"], 16)
        except ValueError as err:
            raise RT4KProtocolError(f"Unreadable {verb} ready line: {ready!r}") from err
        try:
            size = size_of(ready)
        except ValueError as err:
            await self._abort(nonce, 0, verb, *closing)
            raise RT4KProtocolError(f"Unreadable {verb} ready line: {ready!r}") from err
        if not 0 < size <= max_size:
            await self._abort(nonce, 0, verb, *closing)
            raise RT4KProtocolError(f"The {verb} transfer announces {size} bytes")
        try:
            data = await self._receive_window(
                nonce, (verb, *closing), announced=-1, expected_len=size, limit=size
            )
        except _WindowError as err:
            raise RT4KTransferError(f"Reading {verb} failed: {err}") from err
        if len(data) != size:
            raise RT4KTransferError(f"Reading {verb} gave {len(data)} bytes, not {size}")
        return ready, data

    async def read_plane(self, which: str = "osd") -> tuple[dict[str, str], bytes] | None:
        """`osd -a` (the menu) or `osd2 -a` (messages): the plane's fields and bytes.

        None when the RT4K says nothing is shown. Cruller's notes have osd2 close
        with `osd done`, so either closing line ends it.
        """
        if which not in ("osd", "osd2"):
            raise ValueError(f"No plane called {which!r}")
        try:
            return await self.read_block(
                f"{which} -a",
                which,
                size_of=lambda fields: 2 * int(fields.get("cells") or 2048),
                closing=("osd",) if which == "osd2" else (),
            )
        except RT4KNothingShown:
            return None

    async def osd2_state(self) -> dict[str, int]:
        """`osd2 state`: whether a message (or the on-screen keyboard) is on screen."""
        lines = await self._query("osd2 state", "osd2")
        for line in reversed(lines):
            state = parse_state_line(line)
            if state is not None:
                return state
        raise RT4KProtocolError(f"Unexpected reply to osd2 state: {lines[-1]!r}")

    async def read_font(self) -> tuple[dict[str, str], bytes]:
        """`font -a`: the 256 glyphs the RT4K draws its menu with."""
        return await self.read_block(
            "font -a",
            "font",
            size_of=lambda fields: int(fields.get("size") or 4096),
            closing=("osd",),
        )

    async def get_file(
        self,
        path: str,
        *,
        progress: ProgressCallback | None = None,
        max_size: int = 256 * 1024 * 1024,
        retries: int = 4,
    ) -> bytes:
        """Download a whole file in acknowledged, ranged windows."""
        path = normalize_path(path)
        out = bytearray()
        total: int | None = None
        ranged = True
        while total is None or len(out) < total:
            offset = len(out)
            want = self._window_size()
            if total is not None:
                want = min(want, total - offset)

            def on_progress(
                window_bytes: int, base: int = offset, known: int | None = total
            ) -> None:
                if progress is not None:
                    progress(base + window_bytes, known)

            for attempt in range(1, retries + 1):
                try:
                    ready, chunk = await self._get_window(path, offset, want, ranged, on_progress)
                    break
                except RT4KUnsupported:
                    if not ranged or offset:
                        raise
                    _LOGGER.info(
                        "%s: firmware has no ranged get, reading %s in one piece", self._label, path
                    )
                    ranged = False
                    ready, chunk = await self._get_window(path, offset, want, ranged, on_progress)
                    break
                except _WindowError as err:
                    if attempt == retries:
                        raise RT4KTransferError(f"Download of {path} failed: {err}") from err
                    _LOGGER.warning(
                        "%s: window at %d of %s failed (%s), retrying",
                        self._label,
                        offset,
                        path,
                        err,
                    )
                    await asyncio.sleep(0.2 * attempt)
            if total is None:
                total = int(ready.get("total", ready.get("len", "0")))
                if total > max_size:
                    raise RT4KTransferError(
                        f"{path} is {total} bytes, over the {max_size}-byte limit"
                    )
            out += chunk
            if progress is not None:
                progress(len(out), total)
            if not ranged or not chunk:
                break
        if total is not None and len(out) != total:
            raise RT4KTransferError(f"Download of {path} stopped at {len(out)} of {total} bytes")
        return bytes(out)

    async def _put_frame(self, nonce: int, seq: int, payload: bytes) -> None:
        """Send one data frame and wait for its acknowledgment."""
        frame = encode_frame(nonce, T_DATA, seq, payload)
        loop = asyncio.get_running_loop()
        resent_after_silence = False
        for attempt in range(6):
            self._write(frame)
            wait = wire_seconds(len(frame), self._link.baudrate) + 3.0
            end = loop.time() + wait
            resend = False
            while not resend:
                try:
                    item = await self._next_item(idle=wait, deadline=end)
                except RT4KTimeout:
                    resent_after_silence = True
                    resend = True
                    break
                if isinstance(item, str):
                    _LOGGER.debug("%s << %s", self._label, item)
                    if item.startswith("put done"):
                        if payload:
                            raise RT4KProtocolError("The RT4K finished the upload early")
                        self._put_result = item
                        return
                    if item.startswith(("put fail", "put err", "put timeout", "put aborted")):
                        raise RT4KTransferError(item)
                    continue
                if not item.crc_ok or item.nonce != nonce:
                    continue
                if item.ftype == T_ACK:
                    if item.seq == seq:
                        return
                    continue
                if item.ftype == T_NAK:
                    reason = item.nak_reason
                    _LOGGER.debug("%s: NAK for seq %d: %s", self._label, seq, item.describe())
                    if reason == NAK_SEQUENCE and resent_after_silence:
                        # The first copy arrived; only its ACK was lost.
                        return
                    if reason == NAK_STATE:
                        raise RT4KTransferError(
                            "The RT4K gave up on the upload (NAK: "
                            + NAK_REASONS.get(reason, str(reason))
                            + ")"
                        )
                    if reason == NAK_BUSY:
                        await asyncio.sleep(0.1)
                    resend = True
            _LOGGER.debug("%s: resending seq %d (attempt %d)", self._label, seq, attempt + 2)
        raise RT4KTransferError(f"No acknowledgment for upload frame {seq}")

    async def put_file(
        self,
        path: str,
        data: bytes,
        *,
        progress: ProgressCallback | None = None,
    ) -> None:
        """Upload a file (replacing any file at path) with acknowledged frames."""
        path = normalize_path(path)
        if path == "/":
            raise ValueError("No file name given")
        size = len(data)
        digest = hashlib.sha256(data).hexdigest()
        self._put_result = None
        ready = await self._open_transfer(f"put -a {size} {digest} {path}", "put", timeout=8.0)
        try:
            nonce = int(ready["nonce"], 16)
        except ValueError as err:
            raise RT4KProtocolError(f"Unreadable put ready line: {ready!r}") from err
        step = self._put_frame_size()
        seq = 0
        offset = 0
        try:
            while True:
                payload = data[offset : offset + step]
                await self._put_frame(nonce, seq, payload)
                if not payload:
                    break
                offset += len(payload)
                seq = (seq + 1) & 0xFF
                if progress is not None:
                    progress(offset, size)
        except asyncio.CancelledError:
            await asyncio.shield(self._abort(nonce, seq, "put"))
            raise
        if self._put_result is None:
            loop = asyncio.get_running_loop()
            end = loop.time() + 10.0 + size / 150_000
            while True:
                try:
                    line = await self._next_line(end)
                except RT4KTimeout as err:
                    raise RT4KTransferError(
                        f"The RT4K did not confirm the upload of {path}"
                    ) from err
                if line.startswith("put done"):
                    break
                if line.startswith(("put fail", "put err", "put timeout", "put aborted")):
                    raise RT4KTransferError(line)
        if progress is not None:
            progress(size, size)
