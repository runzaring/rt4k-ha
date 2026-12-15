"""A simulated RetroTINK 4K console for tests.

It answers the text commands and RTL1 transfers the way captures from real
units (firmware 1.87 to 1.99.26) show, holds an in-memory SD card, models the
HD-15 speed handshake (including the 5 s fall-back), standby, and can inject
faults: corrupted or dropped frames, lost ACKs, garbage on the line.

It also keeps an input, an output resolution and a loaded profile, which the
remote's buttons, `input <n>`, `output <n>` and `prof load` change, and loads
its start-up profile when woken, as a real unit does. Its on-screen menu
(fake_menu.py) follows the remote's buttons and is sent by `osd`, its messages
by `osd2`, and its font by `font`. `snap 1` and `snap 2` save a made-up
picture of the input or output to /screenshots (fake_capture.py), taking
snap_seconds, and `snap` reports how far it has gotten.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import hashlib
import random
import re
import time

from fake_capture import make_capture
from fake_menu import FakeMenu, build_font
import pkgstub  # noqa: F401
from rt4k.control import (  # noqa: E402
    BUTTON_MAP,
    INPUTS,
    OUTPUT_KEYS,
    REMOTE_KEYS,
    input_options,
    output_options,
    parse_button_map,
)
from rt4k.rtl1 import (  # noqa: E402
    MAGIC,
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

HD15_BAUDS = (9600, 19200, 38400, 57600, 115200, 500000, 1000000, 2000000)
SERIAL_MTIME = 1577836800
# Which bitstream each model installs (one per model in every firmware package)
BITSTREAM_PREFIX = {"RT4KPRO": "rt4k_", "RT4KCE": "rt4kce_", "RT6XPRO": "rt6x_", "RT6XCE": "rt6x_"}
# The model numbers `input` and `output` report (rt4k_pi's model map)
MODEL_NUMBERS = {"RT4KPRO": 0, "RT4KCE": 1, "RT6XPRO": 2, "RT6XCE": 3}


def _norm(path: str) -> str:
    parts = [p for p in path.strip().split("/") if p]
    return "/" + "/".join(parts)


class FakeRT4K:
    """The device end of the line."""

    def __init__(
        self,
        *,
        model: str = "RT4KPRO",
        firmware: str = "1.99.28",
        build: str = "b1999x",
        baud: int = 9600,
        files: dict[str, bytes] | None = None,
        revert_seconds: float = 5.0,
        frame_size: int = 2048,
        reply_to_empty_line: bool = True,
        put_timeout: float = 6.0,
        get_timeout: float = 4.0,
        supports_ranged_get: bool = True,
        supports_files: bool = True,
        sends_closing_line: bool = True,
        total_kib: int = 31_000_000,
        flash_seconds: float = 2.0,
        supports_fwup: bool = True,
        fwup_check_seconds: float = 0.0,
        fwup_check_note: str | None = None,
        fwup_go_silent: bool = False,
        supports_status: bool = True,
        input_number: int = 0,
        output_mode: int = 0,
        startup_profile: str | None = None,
        supports_osd: bool = True,
        supports_snap: bool = True,
        snap_sizes: dict[str, tuple[int, int]] | None = None,
        snap_seconds: float = 0.3,
        snap_hdr: bool = False,
    ) -> None:
        self.model = model
        self.firmware = firmware
        self.build = build
        self.baud = baud
        self.revert_seconds = revert_seconds
        self.frame_size = frame_size
        self.reply_to_empty_line = reply_to_empty_line
        self.put_timeout = put_timeout
        self.get_timeout = get_timeout
        self.supports_ranged_get = supports_ranged_get
        self.supports_files = supports_files
        self.sends_closing_line = sends_closing_line
        self.total_kib = total_kib
        self.flash_seconds = flash_seconds
        self.supports_fwup = supports_fwup
        # how a real unit can answer fwup: a line of its own first, a check that takes
        # seconds (it reads both files), and a restart that cuts off the go line
        self.fwup_check_seconds = fwup_check_seconds
        self.fwup_check_note = fwup_check_note
        self.fwup_go_silent = fwup_go_silent
        # firmware installs: the token handed out by fwup check, what was installed,
        # and faults (an install that fails and comes back on the old build)
        self.fwup_token: str | None = None
        self.fwup_version: str | None = None
        self.fail_install = False
        self.installs: list[str] = []
        self.asleep = False
        self.booting_until = 0.0
        self.loaded_profile: str | None = None
        # what the unit shows: `prof get`, `input` and `output` (firmware 1.99.x)
        self.supports_status = supports_status
        self.input_number = input_number
        self.output_mode = output_mode
        self.startup_profile = startup_profile
        self.pressed: list[str] = []
        # what DIAG's console lists: the unit's last operations, newest last
        self.started_at = time.monotonic()
        self.log: list[str] = [
            "[MCU] Powering Up",
            f"[MCU] Welcome to the {model[:4]} {'CE' if model.endswith('CE') else 'Pro'}",
            "[HDMI GEN] Pipeline Width: 4",
            "[HDMI RX] TMDS clock 27.000 MHz, locked",
            "[SD] Card mounted",
        ]
        # the on-screen menu, its messages and its font (osd, osd2, font)
        self.supports_osd = supports_osd
        self.menu = FakeMenu(self)
        self._font: bytes | None = None
        # screenshots: the picture sizes, how long one takes to save, and the one under way
        self.supports_snap = supports_snap
        self.snap_sizes = snap_sizes or {"input": (720, 480), "output": (1920, 1080)}
        self.snap_seconds = snap_seconds
        self.snap_hdr = snap_hdr
        self.snap_lost = 0  # rows to report lost, as a fault
        self.snaps_taken = 0
        self._snap: tuple[str, str, float] | None = None  # path, source, when it started
        self.files: dict[str, bytes] = {}
        self.mtimes: dict[str, int] = {}
        self.dirs: set[str] = {"/"}
        for path, data in (files or {}).items():
            self.add_file(path, data)
        self.commands: list[str] = []
        self.send: Callable[[bytes], None] = lambda data: None
        self._inbuf = bytearray()
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._pending_baud: tuple[int, int] | None = None
        self._revert_handle: asyncio.TimerHandle | None = None
        # fault injection, consumed as they fire
        self.corrupt_get_frames: set[int] = set()  # global data-frame counter values
        self.drop_get_frames: set[int] = set()
        self.drop_put_acks: set[int] = set()  # put frame counter values whose ACK is lost
        self.corrupt_put_acks: set[int] = set()
        self.ignore_next_commands = 0
        self.stall_get_after: int | None = None  # stop sending after N data frames, once
        self._get_frame_counter = 0
        self._put_frame_counter = 0
        self.stats: dict[str, int] = {"acks_received": 0, "naks_sent": 0, "aborts": 0}

    # -- filesystem helpers

    def add_file(self, path: str, data: bytes, mtime: int = 1787774028) -> None:
        path = _norm(path)
        parent = path.rsplit("/", 1)[0] or "/"
        self.add_dir(parent)
        self.files[path] = data
        self.mtimes[path] = mtime

    def add_dir(self, path: str) -> None:
        path = _norm(path)
        while True:
            self.dirs.add(path)
            self.mtimes.setdefault(path, 1759138228)
            if path == "/":
                break
            path = path.rsplit("/", 1)[0] or "/"

    def _children(self, folder: str) -> list[tuple[str, bool]]:
        folder = _norm(folder)
        prefix = folder.rstrip("/") + "/"
        names: dict[str, bool] = {}
        for d in sorted(self.dirs):
            if d != folder and d.startswith(prefix) and "/" not in d[len(prefix) :]:
                names[d[len(prefix) :]] = True
        for f in self.files:
            if f.startswith(prefix) and "/" not in f[len(prefix) :]:
                names[f[len(prefix) :]] = False
        return list(names.items())

    # -- wiring

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def receive(self, data: bytes) -> None:
        self._inbuf += data
        self._wake.set()

    def _out(self, text: str) -> None:
        self.send(f"[COM] {text}\n".encode())

    def _frame(self, nonce: int, ftype: int, seq: int, payload: bytes = b"") -> None:
        self.send(encode_frame(nonce, ftype, seq, payload))

    # -- main loop

    async def _run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while True:
                line = self._take_line()
                if line is None:
                    break
                await self._handle_line(line)

    def _take_line(self) -> str | None:
        for i, byte in enumerate(self._inbuf):
            if byte in (0x0D, 0x0A):
                raw = bytes(self._inbuf[:i])
                del self._inbuf[: i + 1]
                return raw.decode("utf-8", errors="replace")
        return None

    async def _read_frame(self, timeout: float) -> Frame | None:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            idx = self._inbuf.find(MAGIC)
            if idx > 0:
                del self._inbuf[:idx]
            if idx >= 0:
                try:
                    frame, used = try_decode(self._inbuf)
                except FrameNeedsMore:
                    frame, used = None, 0
                if used:
                    del self._inbuf[:used]
                    if frame is not None:
                        return frame
                    continue
            elif len(self._inbuf) > 1:
                del self._inbuf[:-1]
            remaining = end - loop.time()
            if remaining <= 0:
                return None
            self._wake.clear()
            try:
                async with asyncio.timeout(remaining):
                    await self._wake.wait()
            except TimeoutError:
                return None

    # -- commands

    async def _handle_line(self, line: str) -> None:
        text = line.strip()
        loop = asyncio.get_running_loop()
        if self.asleep:
            if text == "pwr on":
                self.commands.append(text)
                self._out("Power On Requested")
                self.asleep = False
                self.booting_until = loop.time() + 0.5
                self.baud_reset()
                # waking loads the start-up profile, not the one loaded before
                self.menu.open = False
                self.menu.screen = None
                self.note("[MCU] Powering Up")
                if self.startup_profile is not None:
                    self.profile_loaded(self.startup_profile)
            return
        if loop.time() < self.booting_until:
            return
        if self.ignore_next_commands and text:
            self.ignore_next_commands -= 1
            self.commands.append(f"(ignored) {text}")
            return
        if not text:
            if self.reply_to_empty_line:
                self._out("Bad Command: ")
            return
        self.commands.append(text)
        word, _, rest = text.partition(" ")
        handler = getattr(self, f"_cmd_{word}", None)
        file_words = {"ls", "stat", "mkdir", "rm", "mv", "df", "get", "put"}
        if word == "fwup" and not self.supports_fwup:
            handler = None
        if word in ("input", "output") and not self.supports_status:
            handler = None
        if text == "prof get" and not self.supports_status:
            handler = None
        if word in ("osd", "osd2", "font") and not self.supports_osd:
            handler = None
        if word == "snap" and not self.supports_snap:
            handler = None
        if handler is None or (word in file_words and not self.supports_files):
            self._out(f"Bad Command: {text}")
            return
        await handler(rest.strip())

    def baud_reset(self) -> None:
        self.baud = 9600
        self._pending_baud = None

    async def _cmd_ver(self, rest: str) -> None:
        self._out(f"{self.model}, FW Version: {self.firmware}")
        self._out(f"Build tag: {self.build}")

    async def _cmd_remote(self, rest: str) -> None:
        if rest not in REMOTE_KEYS:
            self._out(f"Bad Command: remote {rest}")
            return
        self._out(f"Serial Remote: {rest}")
        self.pressed.append(rest)
        self.note(f"[COM] Serial Remote: {rest}")
        if rest == "pwr":
            await asyncio.sleep(0.01)
            self.asleep = True
        elif rest.startswith("prof") and rest[4:].isdigit():
            data = self.files.get(BUTTON_MAP)
            path = parse_button_map(data).get(int(rest[4:])) if data else None
            if path is not None and path in self.files:
                self.profile_loaded(path)
        elif rest in OUTPUT_KEYS.values():
            mode = next(number for number, key in OUTPUT_KEYS.items() if key == rest)
            if mode in output_options(self.model):
                self.output_mode = mode
        elif rest in ("menu", "up", "down", "left", "right", "ok", "back", "stat", "diag"):
            self.menu.press(rest)

    def note(self, line: str) -> None:
        """Add a line to the console DIAG shows (it keeps the last 30)."""
        self.log = [*self.log, line][-30:]

    def profile_loaded(self, path: str) -> None:
        """Load a profile and say so on screen, as a real unit does."""
        self.loaded_profile = path
        name = path.rsplit("/", 1)[-1]
        self.note(f"[MCU] Profile Loaded: {name}")
        self.menu.show_message(["Profile Loaded", name[:-4] if name.endswith(".rt4") else name])

    def _model_number(self) -> int:
        return MODEL_NUMBERS.get(self.model, 0)

    def _input_line(self) -> str:
        name = INPUTS.get(self.input_number, "")
        chip = 2 if self.input_number == 0 else 1
        return f"input={self.input_number} {name} ic={chip} model={self._model_number()}"

    async def _cmd_input(self, rest: str) -> None:
        if rest:
            if not rest.isdigit():
                self._out("input err: need a number")
                return
            if int(rest) not in input_options(self.model):
                self._out(f"input err: no input {rest}")
                return
            self.input_number = int(rest)
        self._out(self._input_line())

    async def _cmd_output(self, rest: str) -> None:
        if rest:
            if not rest.isdigit():
                self._out("output err: need a number")
                return
            if int(rest) not in output_options(self.model):
                self._out(f"output err: no mode {rest}")
                return
            self.output_mode = int(rest)
        mode = self.output_mode
        self._out(f"output sel={mode} live={mode} model={self._model_number()}")

    async def _cmd_pwr(self, rest: str) -> None:
        self._out(f"Bad Command: pwr {rest}")

    async def _cmd_baud(self, rest: str) -> None:
        if not rest:
            self._out("baud %d (ladder: 115200 500000 1000000 2000000)" % self.baud)
            return
        if rest == "ok":
            if self._pending_baud is None:
                self._out("baud: nothing to confirm")
                return
            _, new = self._pending_baud
            self._pending_baud = None
            if self._revert_handle:
                self._revert_handle.cancel()
            self._out(f"baud confirmed {new}")
            return
        try:
            rate = int(rest)
        except ValueError:
            self._out(f"bad baud {rest} -- use 115200/500000/1000000/2000000")
            return
        if rate not in HD15_BAUDS:
            self._out(f"bad baud {rate} -- use 115200/500000/1000000/2000000")
            return
        old = self.baud
        self._out(f"baud switching to {rate} -- send 'baud ok' within 5000 ms")
        await asyncio.sleep(0.005)
        self.baud = rate
        self._pending_baud = (old, rate)
        loop = asyncio.get_running_loop()

        def revert() -> None:
            if self._pending_baud is not None:
                self.baud = self._pending_baud[0]
                self._pending_baud = None

        self._revert_handle = loop.call_later(self.revert_seconds, revert)

    async def _cmd_ls(self, rest: str) -> None:
        folder = _norm(rest or "/")
        if folder not in self.dirs:
            self._out("ls err=2 NOSUCH")
            return
        children = self._children(folder)
        for name, is_dir in children:
            full = _norm(f"{folder}/{name}")
            size = 0 if is_dir else len(self.files[full])
            self._out(
                f"ent t={'D' if is_dir else 'F'} sz={size} mt={self.mtimes.get(full, SERIAL_MTIME)} nm={name}"
            )
        self._out(f"ls end {len(children)}")

    async def _cmd_stat(self, rest: str) -> None:
        path = _norm(rest)
        if path in self.files:
            self._out(
                f"stat t=F sz={len(self.files[path])} mt={self.mtimes[path]} at=0x20 nm={path}"
            )
        elif path in self.dirs:
            self._out(f"stat t=D sz=0 mt={self.mtimes.get(path, 0)} at=0x10 nm={path}")
        else:
            self._out("stat err=2 NOSUCH")

    async def _cmd_mkdir(self, rest: str) -> None:
        path = _norm(rest)
        parent = path.rsplit("/", 1)[0] or "/"
        if path in self.dirs or path in self.files:
            self._out("mkdir err=64 EXIST")
        elif parent not in self.dirs:
            self._out("mkdir err=2 NOSUCH")
        else:
            self.dirs.add(path)
            self.mtimes[path] = SERIAL_MTIME
            self._out("mkdir ok")

    async def _cmd_rm(self, rest: str) -> None:
        path = _norm(rest)
        if path in self.files:
            del self.files[path]
            self._out("rm ok")
        elif path in self.dirs and path != "/":
            if self._children(path):
                self._out("rm err=70 NOTEMPTY")
            else:
                self.dirs.discard(path)
                self._out("rm ok")
        else:
            self._out("rm err=2 NOSUCH")

    async def _cmd_mv(self, rest: str) -> None:
        force = False
        if rest.startswith("-f "):
            force = True
            rest = rest[3:]
        if "|" not in rest:
            self._out("mv: usage 'mv <old>|<new>'")
            return
        old, new = (_norm(p) for p in rest.split("|", 1))
        new_parent = new.rsplit("/", 1)[0] or "/"
        if old not in self.files and old not in self.dirs:
            self._out("mv err=2 NOSUCH")
            return
        if new_parent not in self.dirs:
            self._out("mv err=2 NOSUCH")
            return
        if (new in self.files or new in self.dirs) and not force:
            self._out("mv err=64 EXIST")
            return
        if old in self.files:
            self.files[new] = self.files.pop(old)
            self.mtimes[new] = self.mtimes.pop(old, SERIAL_MTIME)
        else:
            prefix = old + "/"
            for d in sorted(self.dirs):
                if d == old or d.startswith(prefix):
                    self.dirs.discard(d)
                    self.dirs.add(new + d[len(old) :])
            for f in list(self.files):
                if f.startswith(prefix):
                    self.files[new + f[len(old) :]] = self.files.pop(f)
        self._out("mv ok")

    async def _cmd_df(self, rest: str) -> None:
        used = sum(len(v) for v in self.files.values()) // 1024
        self._out(f"df total={self.total_kib} KiB free={self.total_kib - used} KiB")

    async def _cmd_prof(self, rest: str) -> None:
        if rest.startswith("load "):
            rel = rest[5:].strip()
            path = _norm("/profile/" + rel)
            if path in self.files and path.endswith(".rt4"):
                self.profile_loaded(path)
                self._out("prof load ok")
            else:
                self._out("prof load fail")
        elif rest == "get":
            # as recorded: 'prof loaded=1 dir=/profile file=DV1/MENU.rt4'
            loaded = self.loaded_profile
            relative = loaded[len("/profile/") :] if loaded and loaded.startswith("/profile/") else ""
            self._out(f"prof loaded={1 if loaded else 0} dir=/profile file={relative}")
        else:
            self._out(f"Bad Command: prof {rest}")

    # -- firmware

    def _bitstream_for(self, version: str) -> str | None:
        """The .rbf this model would install for version, if it is on the card."""
        prefix = BITSTREAM_PREFIX.get(self.model, "rt4k_")
        stem = "/" + prefix + re.sub(r"[^0-9A-Za-z]", "", version) + "0"
        for path in sorted(self.files):
            if path.lower().startswith(stem.lower()) and path.lower().endswith(".rbf"):
                return path
        return None

    async def _cmd_fwup(self, rest: str) -> None:
        if rest == "check":
            if self.fwup_check_note:
                self._out(self.fwup_check_note)
            if self.fwup_check_seconds:
                await asyncio.sleep(self.fwup_check_seconds)
            updater = self.files.get("/rt4kup.bin")
            match = None
            if updater is not None:
                for run in re.finditer(rb"[\x20-\x7e]+", updater):
                    if re.fullmatch(rb"\d+(?:\.\d+){2,}[a-z]?", run.group()):
                        match = run.group().decode()
                        break
            if match is None:
                self._out("fwup fail: no valid /rt4kup.bin")
                return
            if self._bitstream_for(match) is None:
                self._out(f"fwup fail: no bitstream for {match} on the card")
                return
            self.fwup_version = match
            self.fwup_token = f"{random.getrandbits(32):08X}"
            self._out(f"fwup ok version={match} token={self.fwup_token}")
            return
        if rest.startswith("go "):
            token = rest[3:].strip()
            if self.fwup_token is None or token.upper() != self.fwup_token:
                self._out("fwup fail: bad token")
                return
            if not self.fwup_go_silent:
                self._out("fwup: flashing /rt4kup.bin, unit will reboot into the bootloader")
            await asyncio.sleep(0.01)
            # restarts into the bootloader: silent while it flashes, then back on at 9600
            loop = asyncio.get_running_loop()
            self.booting_until = loop.time() + self.flash_seconds
            self.baud_reset()
            if self.fwup_version is not None:
                self.installs.append(self.fwup_version)
                if not self.fail_install:
                    self.firmware = self.fwup_version
            self.fwup_token = None
            return
        self._out(f"Bad Command: fwup {rest}")

    # -- transfers

    async def _cmd_get(self, rest: str) -> None:
        tokens = rest.split(" ")
        acked = False
        offset = 0
        length = 0
        path_tokens: list[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok == "--":
                path_tokens = tokens[i + 1 :]
                break
            if tok == "-a":
                acked = True
            elif tok == "-n":
                pass
            elif tok in ("-o", "-l"):
                if not self.supports_ranged_get:
                    self._out("get: bad flags (use -a  -n  -o <off>  -l <len>)")
                    return
                i += 1
                value = int(tokens[i])
                if tok == "-o":
                    offset = value
                else:
                    length = value
            elif tok.startswith("-"):
                self._out("get: bad flags (use -a  -n  -o <off>  -l <len>)")
                return
            else:
                path_tokens = tokens[i:]
                break
            i += 1
        if not path_tokens:
            self._out("get: need a path")
            return
        path = _norm(" ".join(path_tokens))
        if path not in self.files:
            self._out(f"get err: cannot open {path}")
            return
        data = self.files[path]
        if offset > len(data):
            self._out(f"get err: offset past EOF (size={len(data)})")
            return
        end = len(data) if length == 0 else min(len(data), offset + length)
        chunk = data[offset:end]
        nonce = random.randint(1, 0xFFFE)
        self._out(f"get ready off={offset} len={len(chunk)} total={len(data)} nonce=0x{nonce:04X}")
        seq = 0
        sent_frames = 0
        for pos in range(0, len(chunk), self.frame_size):
            payload = chunk[pos : pos + self.frame_size]
            counter = self._get_frame_counter
            self._get_frame_counter += 1
            if self.stall_get_after is not None and sent_frames >= self.stall_get_after:
                self.stall_get_after = None
                frame = await self._read_frame(self.get_timeout)
                if frame is not None and frame.ftype == T_ABORT:
                    self.stats["aborts"] += 1
                    self._out("get aborted")
                else:
                    self._out("get timeout")
                return
            raw = encode_frame(nonce, T_DATA, seq, payload)
            if counter in self.corrupt_get_frames:
                self.corrupt_get_frames.discard(counter)
                raw = raw[:-1] + bytes([raw[-1] ^ 0xFF])
            if counter in self.drop_get_frames:
                self.drop_get_frames.discard(counter)
                raw = b""
            self.send(raw)
            sent_frames += 1
            if acked:
                verdict = await self._wait_ack(nonce, seq)
                if verdict == "abort":
                    self._out("get aborted")
                    return
                if verdict == "timeout":
                    self._out("get timeout")
                    return
            seq = (seq + 1) & 0xFF
        self._frame(nonce, T_RESPONSE, seq, hashlib.sha256(chunk).digest())
        if acked:
            verdict = await self._wait_ack(nonce, seq)
            if verdict != "ack":
                self._out("get aborted" if verdict == "abort" else "get timeout")
                return
        if self.sends_closing_line:
            self._out("get done")

    # -- screenshots

    def _snap_progress(self) -> tuple[int, int]:
        """The state and row of the capture under way, saving it once its time is up."""
        if self._snap is None:
            return 0, 0
        path, source, started = self._snap
        width, height = self.snap_sizes[source]
        elapsed = asyncio.get_running_loop().time() - started
        if elapsed < self.snap_seconds:
            return 1, min(height - 1, int(height * elapsed / max(self.snap_seconds, 1e-6)))
        self.add_file(
            path,
            make_capture(
                width, height, source=source, menu_open=self.menu.open, hdr=self.snap_hdr
            ),
        )
        self._snap = None
        return 0, 0

    async def _cmd_snap(self, rest: str) -> None:
        if not rest:
            state, row = self._snap_progress()
            self._out(f"snap state {state} row {row} lost {self.snap_lost}")
            return
        if rest not in ("1", "2"):
            self._out(f"Bad Command: snap {rest}")
            return
        if self._snap_progress()[0]:
            self._out("snap: busy")
            return
        source = "input" if rest == "1" else "output"
        name = f"snap {self.snaps_taken}.png"
        self.snaps_taken += 1
        self.add_dir("/screenshots")
        width, height = self.snap_sizes[source]
        self._snap = (f"/screenshots/{name}", source, asyncio.get_running_loop().time())
        self._out(f"snap: {name} {width}x{height}")

    # -- the on-screen menu

    async def _send_block(self, verb: str, ready: str, data: bytes, acked: bool) -> None:
        """One transfer of a few frames, as osd, osd2 and font send it."""
        nonce = random.randint(1, 0xFFFE)
        self._out(f"{ready} nonce=0x{nonce:04X}")
        seq = 0
        for pos in range(0, len(data), self.frame_size):
            self._frame(nonce, T_DATA, seq, data[pos : pos + self.frame_size])
            if acked and await self._wait_ack(nonce, seq) != "ack":
                self._out(f"{verb} aborted")
                return
            seq = (seq + 1) & 0xFF
        self._frame(nonce, T_RESPONSE, seq, hashlib.sha256(data).digest())
        if acked and await self._wait_ack(nonce, seq) != "ack":
            self._out(f"{verb} aborted")
            return
        # Cruller's notes: osd2 closes with "osd done" too
        if self.sends_closing_line:
            self._out("font done" if verb == "font" else "osd done")

    async def _cmd_osd(self, rest: str) -> None:
        if rest not in ("", "-a"):
            self._out(f"osd: bad flags ({rest})")
            return
        await self._send_block(
            "osd", "osd ready rows=32 stride=64 width=40 cells=2048", self.menu.menu_plane(),
            rest == "-a",
        )

    async def _cmd_osd2(self, rest: str) -> None:
        shown = self.menu.message_shown() is not None
        if rest == "state":
            self._out(f"osd2 on={int(shown)} osk=0 rows=4 cols=32 stride=64")
            return
        if rest not in ("", "-a"):
            self._out(f"osd2: bad flags ({rest})")
            return
        if not shown:
            self._out("osd2: nothing shown")
            return
        await self._send_block(
            "osd2", "osd2 ready on=1 osk=0 rows=4 cols=32 stride=64 cells=2048",
            self.menu.message_plane(), rest == "-a",
        )

    async def _cmd_font(self, rest: str) -> None:
        if self._font is None:
            self._font = build_font()
        await self._send_block(
            "font", "font ready size=4096 glyphs=256 w=8 h=16 layout=rows", self._font,
            rest == "-a",
        )

    async def _wait_ack(self, nonce: int, seq: int) -> str:
        while True:
            frame = await self._read_frame(self.get_timeout)
            if frame is None:
                return "timeout"
            if frame.ftype == T_ABORT:
                self.stats["aborts"] += 1
                return "abort"
            if frame.ftype == T_ACK and frame.crc_ok and frame.nonce == nonce and frame.seq == seq:
                self.stats["acks_received"] += 1
                return "ack"

    async def _cmd_put(self, rest: str) -> None:
        tokens = rest.split(" ")
        acked = False
        if tokens and tokens[0] == "-a":
            acked = True
            tokens = tokens[1:]
        if len(tokens) < 3:
            self._out("put: usage put [-a] <size> <sha256|-> <path>")
            return
        try:
            size = int(tokens[0])
        except ValueError:
            self._out("put: usage put [-a] <size> <sha256|-> <path>")
            return
        sha = tokens[1].lower()
        path = _norm(" ".join(tokens[2:]))
        nonce = random.randint(1, 0xFFFE)
        self._out(f"put ready nonce=0x{nonce:04X}")
        expected = 0
        buf = bytearray()
        while True:
            frame = await self._read_frame(self.put_timeout)
            if frame is None:
                self._frame(nonce, T_NAK, expected, bytes([6]))
                self._out("put timeout")
                return
            if frame.ftype == T_ABORT:
                self.stats["aborts"] += 1
                self._out("put aborted")
                return
            if not frame.crc_ok:
                self.stats["naks_sent"] += 1
                self._frame(nonce, T_NAK, frame.seq, bytes([1]))
                continue
            if frame.nonce != nonce:
                self._frame(nonce, T_NAK, frame.seq, bytes([2]))
                continue
            if frame.ftype != T_DATA:
                continue
            if frame.seq != expected:
                self.stats["naks_sent"] += 1
                self._frame(nonce, T_NAK, frame.seq, bytes([3]))
                continue
            counter = self._put_frame_counter
            self._put_frame_counter += 1
            if frame.payload:
                buf += frame.payload
            if acked:
                if counter in self.drop_put_acks:
                    self.drop_put_acks.discard(counter)
                elif counter in self.corrupt_put_acks:
                    self.corrupt_put_acks.discard(counter)
                    raw = encode_frame(nonce, T_ACK, frame.seq)
                    self.send(raw[:-1] + bytes([raw[-1] ^ 0x55]))
                else:
                    self._frame(nonce, T_ACK, frame.seq)
            expected = (expected + 1) & 0xFF
            if not frame.payload:
                break
        if len(buf) != size or (sha != "-" and hashlib.sha256(buf).hexdigest() != sha):
            self._out("put fail: size/sha mismatch")
            return
        parent = path.rsplit("/", 1)[0] or "/"
        if parent not in self.dirs:
            self._out("put err: rename failed")
            return
        self.files[path] = bytes(buf)
        self.mtimes[path] = SERIAL_MTIME
        self._out("put done")
