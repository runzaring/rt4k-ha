"""Tests for the RT4K protocol client against the simulated RT4K."""

from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path

import pytest

import pkgstub  # noqa: F401
from fake_rt4k import FakeRT4K
from rt4k_hd15.client import (
    RT4KClient,
    RT4KCommandError,
    RT4KExists,
    RT4KNoResponse,
    RT4KNotEmpty,
    RT4KNotFound,
    RT4KTransferError,
    RT4KUnsupported,
    normalize_path,
    parse_entry,
)
from rt4k_hd15.rtl1 import T_DATA, T_RESPONSE, Frame, encode_frame, try_decode
from sim_link import SimLink


PROFILE = os.urandom(23004)
BIG = os.urandom(300_000)


async def make(**kwargs) -> tuple[RT4KClient, FakeRT4K, SimLink]:
    host_baud = kwargs.pop("host_baud", 9600)
    link_kwargs = kwargs.pop("link", {})
    fake = FakeRT4K(
        files={
            "/profile/DV1/MENU.rt4": PROFILE,
            "/profile/SVS/S1_SNES.rt4": b"snes profile",
            "/rt4kup.bin": b"\x01" * 5000,
            "/screenshots/snap 0.png": BIG,
            "/empty.txt": b"",
        },
        **kwargs,
    )
    fake.add_dir("/profile custom instructions & Info")
    link = SimLink(fake, baudrate=host_baud, **link_kwargs)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    return client, fake, link


# ---------------------------------------------------------------- framing


def test_frame_roundtrip() -> None:
    raw = encode_frame(0x5B16, T_DATA, 7, b"hello")
    frame, used = try_decode(bytearray(raw))
    assert used == len(raw)
    assert frame == Frame(nonce=0x5B16, ftype=T_DATA, seq=7, payload=b"hello", crc_ok=True)


PARTY_LINE_FIXTURES = Path("/tmp/rt4k/repos/JudoChinX_party-line/tests/fixtures")


@pytest.mark.skipif(not PARTY_LINE_FIXTURES.exists(), reason="party-line captures not present")
async def test_real_get_capture_decodes() -> None:
    """A capture of `get -a` from a real RT4K (party-line, firmware 1.99.21)."""
    data = (PARTY_LINE_FIXTURES / "get-profile.raw").read_bytes()

    class NullLink:
        baudrate = 1000000

        def write(self, data: bytes) -> None:
            pass

        async def set_baudrate(self, baudrate: int) -> None:
            pass

    client = RT4KClient(NullLink())
    client.data_received(data)
    items = []
    while (item := client._pop_item()) is not None:
        items.append(item)
    lines = [i for i in items if isinstance(i, str)]
    frames = [i for i in items if isinstance(i, Frame)]
    assert lines[0].startswith("baud switching to 1000000")
    ready = next(line for line in lines if line.startswith("get ready"))
    assert "total=23004" in ready
    assert all(f.crc_ok for f in frames)
    payload = b"".join(f.payload for f in frames if f.ftype == T_DATA)
    assert len(payload) == 23004
    response = [f for f in frames if f.ftype == T_RESPONSE][0]
    assert response.payload == hashlib.sha256(payload).digest()
    assert "get done" in lines


@pytest.mark.skipif(not PARTY_LINE_FIXTURES.exists(), reason="party-line captures not present")
async def test_real_ls_capture_parses() -> None:
    data = (PARTY_LINE_FIXTURES / "ls-root.raw").read_bytes()

    class NullLink:
        baudrate = 1000000

        def write(self, data: bytes) -> None:
            pass

        async def set_baudrate(self, baudrate: int) -> None:
            pass

    client = RT4KClient(NullLink())
    client.data_received(data)
    entries = []
    end = None
    while (line := client._pop_line()) is not None:
        if line.startswith("ent "):
            entries.append(parse_entry(line))
        elif line.startswith("ls end"):
            end = int(line.split()[-1])
    assert end == len(entries) == 53
    names = {e.name for e in entries}
    assert "profile custom instructions & Info" in names
    assert "Custom EDID Instructions.html" in names
    assert any(e.is_dir and e.name == "profile" for e in entries)


def test_normalize_path() -> None:
    assert normalize_path("profile//DV1/") == "/profile/DV1"
    assert normalize_path("/") == "/"
    assert normalize_path("") == "/"
    with pytest.raises(ValueError):
        normalize_path("/a/../b")
    with pytest.raises(ValueError):
        normalize_path("/a\rb")


# ---------------------------------------------------------------- text commands


async def test_detect_and_version() -> None:
    client, fake, _ = await make()
    info = await client.detect([9600])
    assert info.model == "RT4KPRO"
    assert info.firmware == "1.99.28"
    assert info.supports_files
    await fake.stop()


async def test_detect_finds_other_speed() -> None:
    client, fake, link = await make(baud=115200)
    info = await client.detect([9600, 115200, 1000000])
    assert info.firmware == "1.99.28"
    assert link.baudrate == 115200
    await fake.stop()


async def test_detect_no_answer_in_standby() -> None:
    client, fake, _ = await make()
    fake.asleep = True
    with pytest.raises(RT4KNoResponse):
        await client.detect([9600, 115200])
    await fake.stop()


async def test_speed_handshake_up_and_down() -> None:
    client, fake, link = await make()
    await client.detect([9600])
    assert await client.set_speed(1000000)
    assert link.baudrate == fake.baud == 1000000
    listing = await client.list_dir("/profile")
    assert {e.name for e in listing.entries} == {"DV1", "SVS"}
    assert await client.set_speed(9600)
    assert link.baudrate == fake.baud == 9600
    assert (await client.query_version()).firmware == "1.99.28"
    await fake.stop()


async def test_speed_refused() -> None:
    client, fake, link = await make()
    await client.detect([9600])
    assert not await client.set_speed(250000)
    assert link.baudrate == 9600
    await client.query_version()
    await fake.stop()


async def test_speed_not_confirmed_falls_back() -> None:
    client, fake, link = await make(revert_seconds=0.3)

    original = fake._cmd_baud

    async def deaf_baud(rest: str) -> None:
        if rest == "ok":
            return  # never confirms
        await original(rest)

    fake._cmd_baud = deaf_baud
    await client.detect([9600])
    assert not await client.set_speed(115200)
    assert link.baudrate == 9600
    assert fake.baud == 9600
    await client.query_version()
    await fake.stop()


async def test_listing_and_errors() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    root = await client.list_dir("/")
    assert root.complete
    names = {e.name: e for e in root.entries}
    assert names["profile"].is_dir
    assert names["rt4kup.bin"].size == 5000
    assert "profile custom instructions & Info" in names
    with pytest.raises(RT4KNotFound):
        await client.list_dir("/nope")
    entry = await client.stat("/screenshots/snap 0.png")
    assert entry is not None and entry.size == len(BIG) and entry.name == "snap 0.png"
    assert await client.stat("/missing") is None
    assert (await client.stat("/profile")).is_dir
    await fake.stop()


async def test_file_management() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    await client.mkdir("/backup")
    with pytest.raises(RT4KExists):
        await client.mkdir("/backup")
    await client.move("/rt4kup.bin", "/backup/rt4kup.bin")
    assert "/backup/rt4kup.bin" in fake.files
    with pytest.raises(RT4KNotEmpty):
        await client.remove("/backup")
    await client.remove("/backup/rt4kup.bin")
    await client.remove("/backup")
    with pytest.raises(RT4KNotFound):
        await client.remove("/backup")
    fake.add_file("/a.txt", b"a")
    fake.add_file("/b.txt", b"b")
    with pytest.raises(RT4KExists):
        await client.move("/a.txt", "/b.txt")
    await client.move("/a.txt", "/b.txt", overwrite=True)
    assert fake.files["/b.txt"] == b"a"
    df = await client.disk_free()
    assert df.total_kib == 31_000_000
    await client.load_profile("SVS/S1_SNES.rt4")
    assert fake.loaded_profile == "/profile/SVS/S1_SNES.rt4"
    with pytest.raises(RT4KCommandError):
        await client.load_profile("nope.rt4")
    await fake.stop()


async def test_old_firmware_has_no_file_commands() -> None:
    client, fake, _ = await make(firmware="1.9.6", supports_files=False)
    info = await client.detect([9600])
    assert not info.supports_files
    with pytest.raises(RT4KUnsupported):
        await client.list_dir("/")
    await fake.stop()


async def test_empty_line_replies_are_ignored() -> None:
    client, fake, _ = await make(reply_to_empty_line=True)
    await client.detect([9600])
    fake.send(b"[COM] Bad Command: \n")
    assert (await client.query_version()).firmware == "1.99.28"
    await fake.stop()


async def test_wake_from_standby() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    await client.command("remote pwr", until=lambda line: "Serial Remote" in line)
    await asyncio.sleep(0.05)
    assert fake.asleep
    assert await client.wake() == "booting"
    await asyncio.sleep(0.6)
    assert (await client.query_version()).firmware == "1.99.28"
    assert await client.wake() == "awake"
    await fake.stop()


# ---------------------------------------------------------------- remote and status


async def test_remote_buttons() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    await client.press("menu")
    await client.press("down")
    assert fake.pressed == ["menu", "down"]
    with pytest.raises(ValueError):
        await client.press("rm /")
    assert fake.pressed == ["menu", "down"]
    await fake.stop()


async def test_remote_in_standby_gets_no_answer() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    await client.press("pwr")
    await asyncio.sleep(0.05)
    assert fake.asleep
    with pytest.raises(RT4KNoResponse):
        await client.press("menu")
    await fake.stop()


async def test_profile_state() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    state = await client.profile_state()
    assert not state.loaded and state.path is None
    await client.load_profile("SVS/S1_SNES.rt4")
    state = await client.profile_state()
    assert state.loaded and state.path == "/profile/SVS/S1_SNES.rt4" and state.name == "S1_SNES"
    await fake.stop()


async def test_profile_buttons_and_startup_profile() -> None:
    """prof3 loads button 3's profile from prof.map; waking loads the start-up profile."""
    client, fake, _ = await make(startup_profile="/profile/DV1/MENU.rt4")
    slots = bytearray(13 * 1040)
    slots[2 * 1040 : 2 * 1040 + 15] = b"SVS/S1_SNES.rt4"
    fake.add_file("/profile/prof.map", bytes(slots))
    await client.detect([9600])
    await client.press("prof3")
    assert (await client.profile_state()).path == "/profile/SVS/S1_SNES.rt4"
    await client.press("pwr")
    await asyncio.sleep(0.05)
    assert await client.wake() == "booting"
    await asyncio.sleep(0.6)
    assert (await client.profile_state()).path == "/profile/DV1/MENU.rt4"
    await fake.stop()


async def test_input_and_output() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    current = await client.input_state()
    assert (current.number, current.name, current.model) == (0, "HDMI", 0)
    chosen = await client.select_input(12)
    assert chosen is not None and chosen.number == 12 and chosen.name == "SCART RGBS"
    assert (await client.input_state()).number == 12
    with pytest.raises(RT4KCommandError):
        await client.select_input(1)
    assert (await client.output_state()).selected == 0
    picked = await client.select_output(2)
    assert picked is not None and picked.selected == 2
    with pytest.raises(RT4KCommandError):
        await client.select_output(10)
    await client.press("res480p")
    assert (await client.output_state()).selected == 13
    assert fake.input_number == 12 and fake.output_mode == 13
    await fake.stop()


async def test_input_options_follow_the_model() -> None:
    client, fake, _ = await make(model="RT6XCE")
    await client.detect([9600])
    with pytest.raises(RT4KCommandError):
        await client.select_input(0)  # the 6X CE has no HDMI input
    assert (await client.select_input(3)).number == 3
    assert (await client.input_state()).model == 3
    await fake.stop()


async def test_firmware_without_status_commands() -> None:
    client, fake, _ = await make(supports_status=False)
    await client.detect([9600])
    for query in (client.profile_state, client.input_state, client.output_state):
        with pytest.raises(RT4KUnsupported):
            await query()
    with pytest.raises(RT4KUnsupported):
        await client.select_input(12)
    await fake.stop()


# ---------------------------------------------------------------- downloads


@pytest.mark.parametrize("baud", [9600, 115200, 2000000])
async def test_get_profile(baud: int) -> None:
    client, fake, _ = await make(baud=baud, host_baud=baud)
    await client.detect([baud])
    progress: list[tuple[int, int | None]] = []
    data = await client.get_file(
        "/profile/DV1/MENU.rt4", progress=lambda d, t: progress.append((d, t))
    )
    assert data == PROFILE
    assert progress[-1] == (len(PROFILE), len(PROFILE))
    await fake.stop()


async def test_get_multi_window() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200)
    await client.detect([115200])
    data = await client.get_file("/screenshots/snap 0.png")
    assert data == BIG
    gets = [c for c in fake.commands if c.startswith("get ")]
    assert len(gets) == 3  # 114688-byte windows
    await fake.stop()


async def test_get_empty_file() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    assert await client.get_file("/empty.txt") == b""
    await fake.stop()


async def test_get_missing() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    with pytest.raises(RT4KNotFound):
        await client.get_file("/nope.bin")
    await fake.stop()


async def test_get_recovers_from_corrupt_frame() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200)
    await client.detect([115200])
    fake.corrupt_get_frames = {3}
    data = await client.get_file("/profile/DV1/MENU.rt4")
    assert data == PROFILE
    assert fake.stats["aborts"] == 1
    await client.query_version()  # line is usable afterward
    await fake.stop()


async def test_get_recovers_from_dropped_frame() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200, get_timeout=6.0)
    await client.detect([115200])
    fake.stall_get_after = 2
    data = await client.get_file("/profile/DV1/MENU.rt4")
    assert data == PROFILE
    await fake.stop()


async def test_get_without_closing_line() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200, sends_closing_line=False)
    await client.detect([115200])
    assert await client.get_file("/screenshots/snap 0.png") == BIG
    await fake.stop()


async def test_get_falls_back_without_ranges() -> None:
    client, fake, _ = await make(supports_ranged_get=False, baud=115200, host_baud=115200)
    await client.detect([115200])
    assert await client.get_file("/screenshots/snap 0.png") == BIG
    await fake.stop()


async def test_get_cancel_aborts_cleanly() -> None:
    client, fake, _ = await make(link={"latency": 0.004})
    await client.detect([9600])
    task = asyncio.create_task(client.get_file("/screenshots/snap 0.png"))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake.stats["aborts"] == 1
    assert (await client.query_version()).firmware == "1.99.28"
    await fake.stop()


# ---------------------------------------------------------------- uploads


@pytest.mark.parametrize("baud", [9600, 57600, 1000000])
async def test_put_roundtrip(baud: int) -> None:
    client, fake, _ = await make(baud=baud, host_baud=baud)
    await client.detect([baud])
    payload = os.urandom(70_001)
    progress: list[int] = []
    await client.put_file("/profile/new one.rt4", payload, progress=lambda d, t: progress.append(d))
    assert fake.files["/profile/new one.rt4"] == payload
    assert progress[-1] == len(payload)
    assert await client.get_file("/profile/new one.rt4") == payload
    await fake.stop()


async def test_put_empty_file() -> None:
    client, fake, _ = await make()
    await client.detect([9600])
    await client.put_file("/zero.txt", b"")
    assert fake.files["/zero.txt"] == b""
    await fake.stop()


async def test_put_survives_lost_and_corrupt_acks() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200)
    await client.detect([115200])
    fake.drop_put_acks = {2}
    fake.corrupt_put_acks = {5}
    payload = os.urandom(20_000)
    await client.put_file("/x.bin", payload)
    assert fake.files["/x.bin"] == payload
    await fake.stop()


async def test_put_into_missing_folder_fails() -> None:
    client, fake, _ = await make(baud=115200, host_baud=115200)
    await client.detect([115200])
    with pytest.raises(RT4KTransferError):
        await client.put_file("/no/such/folder.bin", b"abc")
    await fake.stop()


async def test_put_cancel_aborts() -> None:
    client, fake, _ = await make(link={"latency": 0.004})
    await client.detect([9600])
    task = asyncio.create_task(client.put_file("/big.bin", os.urandom(50_000)))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake.stats["aborts"] == 1
    assert "/big.bin" not in fake.files
    assert (await client.query_version()).firmware == "1.99.28"
    await fake.stop()
