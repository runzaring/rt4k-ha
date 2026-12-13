"""Screenshot files as the RT4K writes them, for the simulated RT4K and the tests.

An uncompressed PNG: 8-bit RGB, one IDAT chunk holding a zlib stream of stored
blocks, one block per row with the row's filter byte 0, and a cICP chunk
before the data when the picture is HDR (see screenshot.py).

The pictures are made up here: color bars with a ring for the output, and a
checkerboard under a sky for the input, so a test or a person can tell them
apart and see the small copy come out the right way round.
"""

from __future__ import annotations

from collections.abc import Iterable
import math
import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"
HDR_CICP = bytes([9, 16, 0, 1])
BARS = [
    (192, 192, 192),
    (192, 192, 0),
    (0, 192, 192),
    (0, 192, 0),
    (192, 0, 192),
    (192, 0, 0),
    (0, 0, 192),
]


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def stored_png(
    width: int, height: int, rows: Iterable[bytes], *, cicp: bytes | None = None
) -> bytes:
    """A PNG laid out as the RT4K's captures are."""
    row_bytes = 1 + 3 * width
    blocks = bytearray()
    adler = 1
    count = 0
    for row in rows:
        if len(row) != 3 * width:
            raise ValueError("row of the wrong length")
        data = b"\x00" + row
        final = 1 if count == height - 1 else 0
        blocks += bytes([final]) + struct.pack("<HH", row_bytes, row_bytes ^ 0xFFFF) + data
        adler = zlib.adler32(data, adler)
        count += 1
    if count != height:
        raise ValueError("wrong number of rows")
    idat = b"\x78\x01" + bytes(blocks) + struct.pack(">I", adler)
    parts = [SIGNATURE, _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))]
    if cicp is not None:
        parts.append(_chunk(b"cICP", cicp))
    parts.append(_chunk(b"IDAT", idat))
    parts.append(_chunk(b"IEND", b""))
    return b"".join(parts)


def _segments(width: int, spans: list[tuple[int, int, tuple[int, int, int]]]) -> bytes:
    """A row from (start, end, color) spans, later spans drawn over earlier ones."""
    row = bytearray(3 * width)
    for start, end, colour in spans:
        start, end = max(0, start), min(width, end)
        if end > start:
            row[3 * start : 3 * end] = bytes(colour) * (end - start)
    return bytes(row)


def _output_rows(width: int, height: int, menu_open: bool) -> Iterable[bytes]:
    bar_w = width / len(BARS)
    bars = [(round(i * bar_w), round((i + 1) * bar_w), colour) for i, colour in enumerate(BARS)]
    reverse_colours = [BARS[6], (0, 0, 0), BARS[4], (0, 0, 0), BARS[2], (0, 0, 0), BARS[0]]
    reverse = [(round(i * bar_w), round((i + 1) * bar_w), c) for i, c in enumerate(reverse_colours)]
    ramp = bytearray(3 * width)
    for x in range(width):
        level = x * 255 // max(1, width - 1)
        ramp[3 * x : 3 * x + 3] = bytes((level, level, level))
    ramp_row = bytes(ramp)
    cx, cy = width / 2, height * 0.38
    outer, inner = height * 0.3, height * 0.26
    menu = (round(width * 0.08), round(width * 0.42), round(height * 0.12), round(height * 0.78))
    cache: dict[int, bytes] = {}
    for y in range(height):
        band = 0 if y < height * 0.67 else 1 if y < height * 0.75 else 2
        if band == 2:
            base = ramp_row
            spans: list[tuple[int, int, tuple[int, int, int]]] = []
        else:
            if band not in cache:
                cache[band] = _segments(width, bars if band == 0 else reverse)
            base = cache[band]
            spans = []
        dy = abs(y - cy)
        if dy < outer:
            half_out = math.sqrt(outer * outer - dy * dy)
            half_in = math.sqrt(inner * inner - dy * dy) if dy < inner else 0.0
            left = (round(cx - half_out), round(cx - half_in), (255, 255, 255))
            right = (round(cx + half_in), round(cx + half_out), (255, 255, 255))
            spans += [left, right] if half_in else [(left[0], right[1], (255, 255, 255))]
        if menu_open and menu[2] <= y < menu[3]:
            spans.append((menu[0], menu[1], (24, 28, 36)))
            if (y - menu[2]) % max(8, height // 14) < max(2, height // 60):
                spans.append((menu[0] + width // 40, menu[1] - width // 40, (200, 200, 200)))
        if not spans:
            yield base
            continue
        row = bytearray(base)
        for start, end, colour in spans:
            start, end = max(0, start), min(width, end)
            if end > start:
                row[3 * start : 3 * end] = bytes(colour) * (end - start)
        yield bytes(row)


def _input_rows(width: int, height: int) -> Iterable[bytes]:
    horizon = int(height * 0.45)
    square = max(4, width // 16)
    for y in range(height):
        if y < horizon:
            shade = y * 160 // max(1, horizon)
            yield bytes((40 + shade // 3, 90 + shade // 2, 200)) * width
            continue
        odd = ((y - horizon) // square) % 2
        spans = [
            (x, x + square, (230, 200, 80) if ((x // square) % 2) ^ odd else (60, 140, 60))
            for x in range(0, width, square)
        ]
        yield _segments(width, spans)


def make_capture(
    width: int, height: int, *, source: str = "output", menu_open: bool = False, hdr: bool = False
) -> bytes:
    """A whole capture file, as `snap 1` (input) or `snap 2` (output) saves it."""
    rows = (
        _input_rows(width, height) if source == "input" else _output_rows(width, height, menu_open)
    )
    return stored_png(width, height, rows, cicp=HDR_CICP if hdr else None)
