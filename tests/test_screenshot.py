"""Tests for screenshots and typed commands, against the simulated RT4K."""

from __future__ import annotations

import asyncio
import struct
import zlib

import pytest

import pkgstub  # noqa: F401
from fake_capture import HDR_CICP, make_capture
from fake_rt4k import FakeRT4K
from rt4k.client import (
    RT4KClient,
    RT4KCommandError,
    RT4KUnsupported,
    check_typed_command,
)
from rt4k.firmware import (
    DEFAULT_RELEASE_PAGE_URL,
    FIRMWARE_PAGE_URL,
    RELEASE_PAGE_URL,
    page_url,
)
from rt4k.screenshot import (
    HEADER_BYTES,
    Preview,
    ScreenshotError,
    capture_path,
    encode_png,
    fetch_order,
    fill_rows,
    parse_capture_header,
    parse_snap_reply,
    parse_snap_state,
    pass_ends,
    preview_plan,
    _png_chunk,
    read_png_meta,
    row_pixels,
    shrink_row,
)
from sim_link import SimLink


async def make(**kwargs) -> tuple[RT4KClient, FakeRT4K, SimLink]:
    fake = FakeRT4K(**kwargs)
    link = SimLink(fake, baudrate=9600)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    return client, fake, link


def decode_png(png: bytes) -> tuple[int, int, list[bytes], dict[bytes, bytes]]:
    """Width, height, rows and the other chunks of an 8-bit RGB PNG with filter 0."""
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    chunks: dict[bytes, bytes] = {}
    idat = b""
    while pos < len(png):
        (length,) = struct.unpack_from(">I", png, pos)
        kind = png[pos + 4 : pos + 8]
        data = png[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack_from(">I", png, pos + 8 + length)
        assert zlib.crc32(kind + data) == crc
        if kind == b"IDAT":
            idat += data
        else:
            chunks[kind] = data
        pos += 12 + length
    width, height = struct.unpack(">II", chunks[b"IHDR"][:8])
    raw = zlib.decompress(idat)
    stride = 1 + 3 * width
    assert len(raw) == stride * height
    rows = []
    for y in range(height):
        assert raw[y * stride] == 0
        rows.append(raw[y * stride + 1 : (y + 1) * stride])
    return width, height, rows, chunks


# ---------------------------------------------------------------- replies


def test_snap_replies() -> None:
    assert parse_snap_reply("snap: snap 0.png 3840x2160") == ("snap 0.png", 3840, 2160)
    assert parse_snap_reply("snap: shot_1.png 1920x1080 ") == ("shot_1.png", 1920, 1080)
    assert parse_snap_reply("snap: busy") is None
    assert parse_snap_reply("snap: ../x.png 10x10") is None
    assert parse_snap_reply("snap: .hidden.png 10x10") is None
    assert parse_snap_reply("snap: snap 0.png 0x10") is None
    assert parse_snap_state("snap state 1 row 120 lost 0") == (1, 120, 0)
    assert parse_snap_state("snap state 0 row 0 lost 3") == (0, 0, 3)
    assert parse_snap_state("Bad Command: snap") is None
    assert capture_path("snap 0.png") == "/screenshots/snap 0.png"
    with pytest.raises(ScreenshotError):
        capture_path("a/b.png")


# ---------------------------------------------------------------- the capture file


@pytest.mark.parametrize("hdr", [False, True])
def test_capture_layout(hdr: bool) -> None:
    data = make_capture(64, 36, hdr=hdr)
    layout = parse_capture_header(data[:HEADER_BYTES])
    assert (layout.width, layout.height) == (64, 36)
    assert layout.size == len(data)
    assert layout.hdr is hdr
    assert layout.cicp == (HDR_CICP if hdr else None)
    # every row's block is where the header puts it, and decodes to the PNG's own rows
    _w, _h, rows, _chunks = decode_png(data)
    for y in (0, 1, 17, 35):
        start = layout.row_offset(y)
        assert row_pixels(data[start : start + layout.block_bytes], layout, y) == rows[y]
    # a block read one byte off, and a row passed off as the last one, are caught
    start = layout.row_offset(3) + 1
    with pytest.raises(ScreenshotError):
        row_pixels(data[start : start + layout.block_bytes], layout, 3)
    start = layout.row_offset(34)
    with pytest.raises(ScreenshotError):
        row_pixels(data[start : start + layout.block_bytes], layout, 35)
    with pytest.raises(ValueError):
        layout.row_offset(36)


def test_real_sizes() -> None:
    """The sizes party-line measured on real captures."""
    head = make_capture(16, 16)[:HEADER_BYTES]
    # rebuild the header for the real sizes without making 25 MB of pixels
    for width, height, hdr, size in (
        (1920, 1080, False, 6_227_343),
        (3840, 2160, True, 24_896_239),
    ):
        ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        chunk = (
            struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
        )
        cicp = b""
        if hdr:
            cicp = (
                struct.pack(">I", 4)
                + b"cICP"
                + HDR_CICP
                + struct.pack(">I", zlib.crc32(b"cICP" + HDR_CICP))
            )
        idat_len = 2 + height * (6 + 3 * width) + 4
        built = head[:8] + chunk + cicp + struct.pack(">I", idat_len) + b"IDAT\x78\x01"
        assert parse_capture_header(built).size == size


def test_damaged_headers() -> None:
    data = bytearray(make_capture(32, 18))
    with pytest.raises(ScreenshotError):
        parse_capture_header(b"GIF89a" + bytes(data[6:HEADER_BYTES]))
    broken = bytearray(data[:HEADER_BYTES])
    broken[20] ^= 0xFF  # inside IHDR: its CRC no longer matches
    with pytest.raises(ScreenshotError):
        parse_capture_header(bytes(broken))
    with pytest.raises(ScreenshotError):
        parse_capture_header(bytes(data[:30]))
    # a compressed (ordinary) PNG has no rows at fixed places
    ordinary = encode_png(32, 18, [bytes(96)] * 18)
    with pytest.raises(ScreenshotError):
        parse_capture_header(ordinary[:HEADER_BYTES])


# ---------------------------------------------------------------- the small copy


def test_preview_plans() -> None:
    plan = preview_plan(3840, 2160)
    assert (plan.step, plan.width, plan.height) == (8, 480, 270)
    assert plan.source_row(0) == 4
    assert plan.source_row(269) == 2156
    assert (preview_plan(1920, 1080).step, preview_plan(1920, 1080).width) == (4, 480)
    plan = preview_plan(720, 480)
    assert (plan.step, plan.width, plan.height) == (2, 360, 240)
    plan = preview_plan(640, 480)
    assert (plan.step, plan.width, plan.height) == (1, 640, 480)
    assert preview_plan(1280, 721).height == 241


def test_fetch_order() -> None:
    for count in (1, 2, 7, 8, 9, 270, 241):
        order = fetch_order(count)
        assert sorted(order) == list(range(count))
        assert order[0] == 0
        assert max(pass_ends(count)) == count
    order = fetch_order(270)
    assert order[:4] == [0, 8, 16, 24]
    assert len([r for r in order[: min(pass_ends(270))]]) == len(range(0, 270, 8))


def test_shrink_and_fill() -> None:
    row = bytes([0, 0, 0, 10, 20, 30, 100, 100, 100, 101, 101, 101, 7, 7, 7])
    assert shrink_row(row, 5, 2) == bytes([5, 10, 15, 101, 101, 101])
    assert shrink_row(row, 5, 1) == row
    filled = fill_rows({0: b"a" * 3, 2: b"c" * 3}, 4, 1)
    assert filled == [b"aaa", b"aaa", b"ccc", b"ccc"]
    assert fill_rows({3: b"d" * 3}, 4, 1) == [b"ddd"] * 4


def test_encode_and_meta() -> None:
    rows = [bytes([x, y, 0] * 1) * 4 for x, y in ((1, 2), (3, 4))]
    meta = {
        "source": "output",
        "path": "/screenshots/snap 1.png",
        "width": 8,
        "height": 4,
        "preview_width": 4,
        "preview_height": 2,
        "hdr": True,
        "taken": "2026-12-13T05:00:00+00:00",
    }
    png = encode_png(4, 2, rows, cicp=HDR_CICP, meta=meta)
    width, height, decoded, chunks = decode_png(png)
    assert (width, height) == (4, 2)
    assert decoded == rows
    assert chunks[b"cICP"] == HDR_CICP
    assert read_png_meta(png) == meta
    shot = Preview.from_png(png)
    assert shot is not None and shot.meta() == meta and not shot.partial
    assert read_png_meta(encode_png(4, 2, rows)) is None
    assert Preview.from_png(b"not a png") is None
    # a copy kept before 0.8.0, when the integration's name was rt4k_hd15
    start = png.index(b"tEXtrt4k\x00") - 4
    length = int.from_bytes(png[start : start + 4], "big")
    text = png[start + 8 : start + 8 + length]
    old = _png_chunk(b"tEXt", b"rt4k_hd15" + text[len(b"rt4k") :])
    assert read_png_meta(png[:start] + old + png[start + 12 + length :]) == meta
    with pytest.raises(ValueError):
        encode_png(4, 3, rows)


# ---------------------------------------------------------------- against the simulated RT4K


async def test_screenshot_end_to_end() -> None:
    client, fake, _link = await make(
        snap_sizes={"output": (96, 54), "input": (40, 30)}, snap_seconds=0.2
    )
    try:
        assert await client.snap_state() == (0, 0, 0)
        name, width, height = await client.snap("output")
        assert (name, width, height) == ("snap 0.png", 96, 54)
        state, _row, _lost = await client.snap_state()
        assert state == 1
        while (await client.snap_state())[0]:
            await asyncio.sleep(0.05)
        path = capture_path(name)
        assert path in fake.files
        head, size = await client.read_range(path, 0, HEADER_BYTES)
        layout = parse_capture_header(head)
        assert size == layout.size == len(fake.files[path])
        # the small copy, read row by row in fetch order, as the integration does
        plan = preview_plan(width, height, target=24)
        rows = {}
        for row in fetch_order(plan.height):
            source_row = plan.source_row(row)
            block, _ = await client.read_range(
                path, layout.row_offset(source_row), layout.block_bytes
            )
            rows[row] = shrink_row(row_pixels(block, layout, source_row), width, plan.step)
        png = encode_png(plan.width, plan.height, fill_rows(rows, plan.height, plan.width))
        _w, _h, small, _chunks = decode_png(png)
        _fw, _fh, full, _ = decode_png(fake.files[path])
        assert small == [
            shrink_row(full[plan.source_row(y)], width, plan.step) for y in range(plan.height)
        ]
        # the input is another picture
        name, width, height = await client.snap("input")
        assert (name, width, height) == ("snap 1.png", 40, 30)
    finally:
        await fake.stop()


async def test_snap_refused() -> None:
    client, fake, _link = await make(supports_snap=False)
    try:
        with pytest.raises(RT4KUnsupported):
            await client.snap_state()
        with pytest.raises(RT4KUnsupported):
            await client.snap("output")
    finally:
        await fake.stop()


async def test_snap_busy() -> None:
    client, fake, _link = await make(snap_seconds=5.0)
    try:
        await client.snap("output")
        with pytest.raises(RT4KCommandError):
            await client.snap("input")
    finally:
        await fake.stop()


# ---------------------------------------------------------------- typed commands


def test_typed_command_checks() -> None:
    assert check_typed_command("  ver ") == "ver"
    assert check_typed_command("remote menu") == "remote menu"
    for line in ("", "   ", "get /x", "PUT /x", "baud 115200", "fwup go 12", "osd -a", "ver\nver"):
        with pytest.raises(ValueError):
            check_typed_command(line)
    with pytest.raises(ValueError):
        check_typed_command("x" * 300)


async def test_typed_commands() -> None:
    client, fake, _link = await make()
    try:
        reply = await client.typed_command("ver")
        assert reply[0].startswith("RT4KPRO, FW Version:")
        assert reply[1].startswith("Build tag")
        assert await client.typed_command("nonsense 1") == ["Bad Command: nonsense 1"]
        assert "remote menu" not in fake.commands
        await client.typed_command("remote menu")
        assert fake.menu.open
        fake.asleep = True
        assert await client.typed_command("ver", wait=0.3) == []
    finally:
        await fake.stop()


# ---------------------------------------------------------------- firmware pages


def test_firmware_pages() -> None:
    assert page_url("experimental") == FIRMWARE_PAGE_URL
    assert page_url("anything else") == FIRMWARE_PAGE_URL
    assert page_url("release") == RELEASE_PAGE_URL
    assert DEFAULT_RELEASE_PAGE_URL == "https://retrotink-llc.github.io/firmware/4k.html"
