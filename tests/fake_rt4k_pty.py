"""Serve the simulated RT4K on a pseudo-terminal, for trying the integration
without the console.

    python tests/fake_rt4k_pty.py --link /tmp/rt4k-tty

Point the integration (or any serial program) at /tmp/rt4k-tty. Replies are
paced at the simulated console's line speed, and bytes are garbled while the
two ends of the line are at different speeds, as on the real HD-15 wire, so
the speed handshake is exercised for real. The remote's buttons drive a
simulated on-screen menu (tests/fake_menu.py), which the panel's Remote tab
reads with osd -a. Linux only.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
from pathlib import Path
import random
import sys
import termios
import tty

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_rt4k import SERIAL_MTIME, FakeRT4K  # noqa: E402
import pkgstub  # noqa: E402,F401
from rt4k_hd15.profile import (  # noqa: E402
    BODY_SIZE,
    CRC_OFFSET,
    HEADER_SIZE,
    MAGIC,
    crc16_xmodem,
    edit_profile,
    load_settings_map,
)
from sim_link import _garble  # noqa: E402

_LOGGER = logging.getLogger("fake_rt4k_pty")

_SPEEDS = {
    getattr(termios, f"B{rate}"): rate
    for rate in (
        1200,
        2400,
        4800,
        9600,
        19200,
        38400,
        57600,
        115200,
        230400,
        460800,
        500000,
        576000,
        921600,
        1000000,
        1152000,
        1500000,
        2000000,
    )
    if hasattr(termios, f"B{rate}")
}


def demo_profile(edits: list[tuple[str, object, dict[str, int]]]) -> bytes:
    """A valid .rt4 file: empty settings with a few set, as (setting, value, where)."""
    header = bytearray(HEADER_SIZE)
    header[: len(MAGIC)] = MAGIC
    body = bytes(BODY_SIZE)
    crc = crc16_xmodem(body)
    header[CRC_OFFSET], header[CRC_OFFSET + 1] = crc & 0xFF, crc >> 8
    settings_map = load_settings_map()
    wanted = [
        {"id": settings_map.find(name).id, "value": value, **where} for name, value, where in edits
    ]
    data, _ = edit_profile(settings_map, bytes(header) + body, wanted)
    return data


DEMO_LOOK = [
    ("Processing/Effects › Scanline › Function", "Gaussian", {}),
    ("Processing/Effects › Scanline › Strength", 45, {}),
    ("Advanced CRT Effects › Tube › Tube Shape", "Cylindrical", {}),
    ("Advanced CRT Effects › Bezel & Glass › Bezel Style", "On", {}),
    ("Main Menu › Input Source", "SCART/RGBS", {}),
    ("Scaling/Crop › Top Trim", 8, {"element": 2}),
    ("Scaling/Crop › Bottom Trim", 8, {"element": 2}),
    ("Scaling/Crop › Scaling Mode", "Auto Fill Int", {"element": 2}),
    ("Processing/Effects › Hori. Kernel", "Lanczos3", {"element": 2}),
    ("Processing/Effects › Vert. Kernel", "Nearest Neighbor", {"element": 2}),
    ("Processing/Effects › Hori. Kernel", "Cubic", {"element": 1}),
]


def button_map(buttons: dict[int, str]) -> bytes:
    """A prof.map: 13 slots of 1040 bytes, slot N-1 the path under /profile of button N."""
    data = bytearray(13 * 1040)
    for number, relative in buttons.items():
        raw = relative.encode()
        data[(number - 1) * 1040 : (number - 1) * 1040 + len(raw)] = raw
    return bytes(data)


SAMPLE_BUTTONS = {
    1: "Consoles/SNES 240p.rt4",
    2: "Consoles/Genesis 240p.rt4",
    3: "Consoles/PS1 480i.rt4",
    4: "Consoles/N64 (Smooth).rt4",
    12: "DV1/MENU.rt4",
}


def sample_card(seed: int = 4) -> dict[str, tuple[bytes, int]]:
    """An SD card laid out like a real one (names and sizes from captures)."""
    rng = random.Random(seed)

    def blob(size: int) -> bytes:
        return rng.randbytes(size)

    card: dict[str, tuple[bytes, int]] = {}
    for folder in ("csc", "image", "inputmodes", "mask", "modelines"):
        card[f"/{folder}/readme.txt"] = (f"{folder} files go here\n".encode(), 1759138228)
    card["/profile/DV1/MENU.rt4"] = (demo_profile([]), 1787774028)
    for index, name in enumerate(
        ("SNES 240p.rt4", "Genesis 240p.rt4", "PS1 480i.rt4", "N64 (Smooth).rt4")
    ):
        card[f"/profile/Consoles/{name}"] = (demo_profile(DEMO_LOOK), 1787774028 - index * 86400)
    card["/profile/_autoload.txt"] = (b"profile=Consoles/SNES 240p.rt4\n", 1787000000)
    card["/profile/prof.map"] = (button_map(SAMPLE_BUTTONS), 1787100000)
    card["/profile custom instructions & Info/Custom EDID Instructions.html"] = (
        b"<html><body>EDID notes</body></html>\n" * 40,
        1759138234,
    )
    card["/screenshots/snap 0.png"] = (blob(137766), SERIAL_MTIME)
    card["/screenshots/snap 1.png"] = (blob(98304), SERIAL_MTIME)
    card["/rt4k_199210.rbf"] = (blob(513237), SERIAL_MTIME)
    card["/rt4kup.bin"] = (blob(93697), SERIAL_MTIME)
    card["/z_keep_cur_input"] = (b"1", SERIAL_MTIME)
    return card


class PtyLine:
    """The wire between a pseudo-terminal and the simulated console."""

    def __init__(self, device: FakeRT4K, link: Path, *, pace: bool, strict: bool) -> None:
        self.device = device
        self.link = link
        self.pace = pace
        self.strict = strict
        self.master_fd, self.slave_fd = os.openpty()
        tty.setraw(self.slave_fd)
        os.set_blocking(self.master_fd, False)
        self.slave_name = os.ttyname(self.slave_fd)
        self._out: asyncio.Queue[tuple[bytes, int]] = asyncio.Queue()
        self._writer: asyncio.Task[None] | None = None
        # The console sends each reply at the speed it has when it sends it
        device.send = lambda data: self._out.put_nowait((data, device.baud))

    def host_baud(self) -> int | None:
        """The speed the program on the other end set, or None if unknown."""
        try:
            attrs = termios.tcgetattr(self.slave_fd)
        except termios.error:
            return None
        rate = _SPEEDS.get(attrs[5])
        if rate is not None:
            return rate
        with contextlib.suppress(Exception):
            import ctypes  # noqa: PLC0415
            import fcntl  # noqa: PLC0415

            from serialx.platforms.serial_linux import TERMIOS2_ABI  # noqa: PLC0415

            buffer = bytearray(ctypes.sizeof(TERMIOS2_ABI.struct))
            fcntl.ioctl(self.slave_fd, TERMIOS2_ABI.tcgets2, buffer)
            return int(TERMIOS2_ABI.struct.from_buffer(buffer).c_ospeed)
        return None

    def _matched(self, device_baud: int) -> bool:
        if not self.strict:
            return True
        host = self.host_baud()
        return host is None or host == device_baud

    def start(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self.link.unlink()
        self.link.symlink_to(self.slave_name)
        loop = asyncio.get_running_loop()
        loop.add_reader(self.master_fd, self._readable)
        self._writer = loop.create_task(self._write_loop())
        self.device.start()

    async def stop(self) -> None:
        asyncio.get_running_loop().remove_reader(self.master_fd)
        if self._writer:
            self._writer.cancel()
        await self.device.stop()
        with contextlib.suppress(FileNotFoundError):
            self.link.unlink()
        os.close(self.master_fd)
        os.close(self.slave_fd)

    def _readable(self) -> None:
        try:
            data = os.read(self.master_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            return
        if not data:
            return
        if not self._matched(self.device.baud):
            _LOGGER.debug("garbled %d bytes from host (speed mismatch)", len(data))
            data = _garble(data)
        self.device.receive(data)

    async def _write_loop(self) -> None:
        while True:
            data, baud = await self._out.get()
            for start in range(0, len(data), 256):
                piece = data[start : start + 256]
                if not self._matched(baud):
                    _LOGGER.debug("garbled %d bytes to host (speed mismatch)", len(piece))
                    piece = _garble(piece)
                view = memoryview(piece)
                while view:
                    try:
                        sent = os.write(self.master_fd, view)
                    except BlockingIOError:
                        await asyncio.sleep(0.005)
                        continue
                    view = view[sent:]
                if self.pace:
                    await asyncio.sleep(len(piece) * 10 / baud)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--link", default="/tmp/rt4k-tty", help="symlink to create")
    parser.add_argument("--no-pace", action="store_true", help="send as fast as possible")
    parser.add_argument("--lenient", action="store_true", help="ignore speed mismatches")
    parser.add_argument("--firmware", default="1.99.28")
    parser.add_argument("--asleep", action="store_true", help="start in standby")
    parser.add_argument("--baud", type=int, default=9600, help="speed the console starts at")
    parser.add_argument("--model", default="RT4KPRO", help="what ver reports, e.g. RT4KCE")
    parser.add_argument(
        "--flash-seconds",
        type=float,
        default=40.0,
        help="how long a firmware install keeps it silent",
    )
    parser.add_argument(
        "--no-fwup", action="store_true", help="act like firmware without the serial installer"
    )
    parser.add_argument(
        "--fwup-check-seconds",
        type=float,
        default=0.0,
        help="how long fwup check takes to answer (a real unit reads both files first)",
    )
    parser.add_argument(
        "--fwup-check-note", help="a line fwup check prints before its answer"
    )
    parser.add_argument(
        "--fwup-go-silent",
        action="store_true",
        help="restart on fwup go without answering, as if the line was lost",
    )
    parser.add_argument(
        "--card",
        type=Path,
        help="serve this folder as the SD card instead of the sample card, e.g. a copy of yours",
    )
    parser.add_argument(
        "--startup-profile",
        default="/profile/Consoles/SNES 240p.rt4",
        help="the profile it loads when woken (and starts with)",
    )
    parser.add_argument("--input", type=int, default=0, help="input number it starts on")
    parser.add_argument("--output", type=int, default=0, help="output mode it starts on")
    parser.add_argument(
        "--no-status", action="store_true", help="no prof get, input or output (older firmware)"
    )
    parser.add_argument(
        "--no-osd", action="store_true", help="no osd, osd2 or font commands (older firmware)"
    )
    parser.add_argument(
        "--snap-seconds",
        type=float,
        default=6.0,
        help="how long a screenshot takes to save (a real 4K output takes about 97 s)",
    )
    parser.add_argument("--snap-output", default="1920x1080", help="output picture size, WxH")
    parser.add_argument("--snap-input", default="720x480", help="input picture size, WxH")
    parser.add_argument("--snap-hdr", action="store_true", help="save HDR pictures (cICP)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    def size(text: str) -> tuple[int, int]:
        width, height = text.lower().split("x")
        return int(width), int(height)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(message)s",
    )
    device = FakeRT4K(
        firmware=args.firmware,
        baud=args.baud,
        model=args.model,
        flash_seconds=args.flash_seconds,
        supports_fwup=not args.no_fwup,
        fwup_check_seconds=args.fwup_check_seconds,
        fwup_check_note=args.fwup_check_note,
        fwup_go_silent=args.fwup_go_silent,
        supports_status=not args.no_status,
        supports_osd=not args.no_osd,
        input_number=args.input,
        output_mode=args.output,
        startup_profile=args.startup_profile or None,
        snap_seconds=args.snap_seconds,
        snap_sizes={"output": size(args.snap_output), "input": size(args.snap_input)},
        snap_hdr=args.snap_hdr,
    )
    if args.card:
        for local in sorted(args.card.rglob("*")):
            if local.is_file():
                remote = "/" + local.relative_to(args.card).as_posix()
                device.add_file(remote, local.read_bytes(), int(local.stat().st_mtime))
    else:
        for path, (data, mtime) in sample_card().items():
            device.add_file(path, data, mtime)
    device.asleep = args.asleep
    if device.startup_profile in device.files:
        device.loaded_profile = device.startup_profile
    line = PtyLine(device, Path(args.link), pace=not args.no_pace, strict=not args.lenient)
    line.start()
    _LOGGER.info("simulated RT4K on %s (%s)", args.link, line.slave_name)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    import signal  # noqa: PLC0415

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()
    await line.stop()


if __name__ == "__main__":
    asyncio.run(main())
