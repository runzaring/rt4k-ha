"""Screenshots: the RT4K's capture files, and the small copy Home Assistant shows.

From firmware 1.99.9 the RT4K saves a picture of its input (`snap 1`) or its
output (`snap 2`) to /screenshots on its SD card. It answers
`snap: <name> <width>x<height>` at once and then writes the file; a bare
`snap` answers `snap state <s> row <r> lost <l>`, and state 0 means it is done.

The file is an uncompressed PNG: 8-bit RGB, no interlace, and one IDAT chunk
whose zlib stream holds one stored block per row, each 1 + 3 * width bytes
with the row's filter byte 0. An HDR capture has a cICP chunk before the data.
So where any row lies follows from the header, and a small copy can be made
by reading every Nth row with ranged gets instead of the whole file (a 4K
capture is 25 MB). That account of the format comes from party-line's
protocol notes; every file's header and every row's block header are checked
here before they are used.

No Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import json
import re
import struct
import zlib

SCREENSHOT_FOLDER = "/screenshots"
SLOTS = {"input": 1, "output": 2}

# The copy shown in Home Assistant is about this wide
PREVIEW_WIDTH = 480
# How often to ask whether the RT4K has finished, and for how long
POLL_SECONDS = 2.0
MAX_CAPTURE_SECONDS = 900.0
# Enough of the file to hold the header up to the first row
HEADER_BYTES = 256
META_KEYWORD = b"rt4k"
# also read from copies kept before 0.8.0, when the integration was rt4k_hd15
_META_KEYWORDS = (META_KEYWORD, b"rt4k_hd15")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SNAP_RE = re.compile(r"^snap:\s+(.+?)\s+(\d{1,5})x(\d{1,5})\s*$")
_STATE_RE = re.compile(r"^snap state (\d+) row (\d+) lost (\d+)")
# The RT4K's own names, such as "snap 0.png"
_NAME_RE = re.compile(r"^(?![ .])[A-Za-z0-9 ._-]{1,60}\.png$")


class ScreenshotError(Exception):
    """A capture is not what it should be."""


# ---------------------------------------------------------------- replies


def parse_snap_reply(line: str) -> tuple[str, int, int] | None:
    """'snap: snap 0.png 3840x2160' -> ('snap 0.png', 3840, 2160); None for another line."""
    match = _SNAP_RE.match(line.strip())
    if match is None:
        return None
    name, width, height = match.group(1), int(match.group(2)), int(match.group(3))
    if not _NAME_RE.match(name) or not width or not height:
        return None
    return name, width, height


def parse_snap_state(line: str) -> tuple[int, int, int] | None:
    """'snap state 1 row 120 lost 0' -> (1, 120, 0); None for another line."""
    match = _STATE_RE.match(line.strip())
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def capture_path(name: str) -> str:
    """Where the RT4K saved a capture of this name."""
    if not _NAME_RE.match(name):
        raise ScreenshotError(f"Unexpected screenshot name {name!r}")
    return f"{SCREENSHOT_FOLDER}/{name}"


# ---------------------------------------------------------------- the capture file


@dataclass(frozen=True, slots=True)
class CaptureLayout:
    """Where the rows of a capture file lie."""

    width: int
    height: int
    first_row: int  # file offset of row 0's stored-block header
    size: int  # the file's length, as its header implies it
    cicp: bytes | None = None  # the cICP chunk's data of an HDR capture

    @property
    def hdr(self) -> bool:
        """Whether the capture is HDR (it has a cICP chunk)."""
        return self.cicp is not None

    @property
    def row_bytes(self) -> int:
        """One row: its filter byte and its pixels."""
        return 1 + 3 * self.width

    @property
    def block_bytes(self) -> int:
        """One row with its stored-block header."""
        return 5 + self.row_bytes

    def row_offset(self, row: int) -> int:
        """File offset of a row's stored-block header."""
        if not 0 <= row < self.height:
            raise ValueError(f"Row {row} is outside the picture")
        return self.first_row + row * self.block_bytes


def _chunk(data: bytes, pos: int) -> tuple[bytes, bytes, int]:
    """The chunk at pos: its type, its data and where the next one starts."""
    if pos + 8 > len(data):
        raise ScreenshotError("The capture's header is cut short")
    (length,) = struct.unpack_from(">I", data, pos)
    kind = data[pos + 4 : pos + 8]
    return kind, data[pos + 8 : pos + 8 + length], pos + 12 + length


def parse_capture_header(head: bytes) -> CaptureLayout:
    """Read where the rows lie from the first bytes of a capture."""
    if not head.startswith(PNG_SIGNATURE):
        raise ScreenshotError("The capture is not a PNG file")
    kind, ihdr, pos = _chunk(head, len(PNG_SIGNATURE))
    if kind != b"IHDR" or len(ihdr) != 13 or pos > len(head):
        raise ScreenshotError("The capture has no PNG header")
    stored_crc = struct.unpack_from(">I", head, pos - 4)[0]
    if zlib.crc32(b"IHDR" + ihdr) != stored_crc:
        raise ScreenshotError("The capture's PNG header is damaged")
    width, height, depth, colour, method, filtering, interlace = struct.unpack(">IIBBBBB", ihdr)
    if (depth, colour, method, filtering, interlace) != (8, 2, 0, 0, 0) or not width or not height:
        raise ScreenshotError("The capture is not 8-bit RGB without interlace")
    if 1 + 3 * width > 0xFFFF:
        raise ScreenshotError("The capture is wider than this layout allows")
    cicp: bytes | None = None
    while True:
        kind, data, after = _chunk(head, pos)
        if kind == b"IDAT":
            break
        if kind == b"IEND" or after > len(head):
            raise ScreenshotError("The capture's picture data was not found where expected")
        if kind == b"cICP":
            cicp = data
        pos = after
    length = struct.unpack_from(">I", head, pos)[0]
    first_row = pos + 8 + 2
    if first_row > len(head):
        raise ScreenshotError("The capture's header is cut short")
    cmf, flg = head[pos + 8], head[pos + 9]
    if cmf & 0x0F != 8 or (cmf << 8 | flg) % 31:
        raise ScreenshotError("The capture's picture data is not a zlib stream")
    block_bytes = 5 + 1 + 3 * width
    if length != 2 + height * block_bytes + 4:
        raise ScreenshotError("The capture's picture data is not stored row by row")
    size = first_row + height * block_bytes + 4 + 4 + 12
    return CaptureLayout(width, height, first_row, size, cicp)


def row_pixels(block: bytes, layout: CaptureLayout, row: int) -> bytes:
    """A row's pixels, after checking its stored-block header and filter byte."""
    if len(block) != layout.block_bytes:
        raise ScreenshotError(f"Row {row} came back {len(block)} bytes long")
    final = 1 if row == layout.height - 1 else 0
    length, check = struct.unpack_from("<HH", block, 1)
    if block[0] != final or length != layout.row_bytes or check != length ^ 0xFFFF:
        raise ScreenshotError(f"Row {row} is not where the header puts it")
    if block[5] != 0:
        raise ScreenshotError(f"Row {row} uses a PNG filter the RT4K does not write")
    return block[6:]


# ---------------------------------------------------------------- the small copy


@dataclass(frozen=True, slots=True)
class PreviewPlan:
    """Which rows of a capture make its small copy."""

    step: int  # every step-th row, and runs of step pixels averaged
    width: int
    height: int
    source_height: int

    def source_row(self, row: int) -> int:
        """The capture's row that makes a row of the copy (the middle of its band)."""
        return min(self.source_height - 1, row * self.step + self.step // 2)


def preview_plan(width: int, height: int, target: int = PREVIEW_WIDTH) -> PreviewPlan:
    """A copy about `target` pixels wide, keeping the capture's shape."""
    step = max(1, round(width / max(1, target)))
    return PreviewPlan(
        step=step,
        width=max(1, width // step),
        height=max(1, (height + step - 1) // step),
        source_height=height,
    )


def fetch_order(count: int) -> list[int]:
    """Rows in the order to read them: every 8th first, then filling in.

    A picture of the whole screen is there early and gets sharper, as an
    interlaced image loads.
    """
    order: list[int] = []
    for start, stride in ((0, 8), (4, 8), (2, 4), (1, 2)):
        order.extend(range(start, count, stride))
    return order


def pass_ends(count: int) -> set[int]:
    """How many rows have been read when each pass of fetch_order ends."""
    ends: set[int] = set()
    done = 0
    for start, stride in ((0, 8), (4, 8), (2, 4), (1, 2)):
        done += len(range(start, count, stride))
        ends.add(done)
    return ends


def shrink_row(pixels: bytes, width: int, step: int) -> bytes:
    """Average runs of `step` pixels of an RGB row."""
    if step <= 1:
        return bytes(pixels[: width * 3])
    out_width = max(1, width // step)
    out = bytearray(out_width * 3)
    half = step // 2
    for colour in range(3):
        channel = pixels[colour : width * 3 : 3]
        for index in range(out_width):
            run = channel[index * step : (index + 1) * step]
            out[index * 3 + colour] = (sum(run) + half) // len(run) if run else 0
    return bytes(out)


def fill_rows(rows: Mapping[int, bytes], count: int, width: int) -> list[bytes]:
    """Every row of a copy still being read: a missing row repeats the nearest one above."""
    blank = bytes(width * 3)
    first = next((rows[index] for index in range(count) if index in rows), blank)
    out: list[bytes] = []
    last = first
    for index in range(count):
        last = rows.get(index, last)
        out.append(last)
    return out


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode_png(
    width: int,
    height: int,
    rows: Iterable[bytes],
    *,
    cicp: bytes | None = None,
    meta: Mapping[str, object] | None = None,
) -> bytes:
    """An ordinary compressed 8-bit RGB PNG.

    An HDR capture's cICP chunk is kept, so a browser that knows it shows the
    colors as the RT4K sent them. `meta` goes in a tEXt chunk as JSON.
    """
    raw = bytearray()
    for row in rows:
        if len(row) != width * 3:
            raise ValueError("Row of the wrong length")
        raw += b"\x00"
        raw += row
    if len(raw) != height * (1 + width * 3):
        raise ValueError("Wrong number of rows")
    parts = [
        PNG_SIGNATURE,
        _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)),
    ]
    if cicp is not None:
        parts.append(_png_chunk(b"cICP", cicp))
    if meta:
        text = json.dumps(dict(meta), ensure_ascii=True, separators=(",", ":"))
        parts.append(_png_chunk(b"tEXt", META_KEYWORD + b"\x00" + text.encode("ascii")))
    parts.append(_png_chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
    parts.append(_png_chunk(b"IEND", b""))
    return b"".join(parts)


def read_png_meta(png: bytes) -> dict[str, object] | None:
    """The JSON that encode_png put in the copy, if it is there."""
    if not png.startswith(PNG_SIGNATURE):
        return None
    pos = len(PNG_SIGNATURE)
    try:
        while pos < len(png):
            kind, data, pos = _chunk(png, pos)
            keyword, _, text = data.partition(b"\x00")
            if kind == b"tEXt" and keyword in _META_KEYWORDS:
                value = json.loads(text.decode("ascii"))
                return value if isinstance(value, dict) else None
            if kind in (b"IDAT", b"IEND"):
                return None
    except (ScreenshotError, ValueError, UnicodeDecodeError):
        return None
    return None


# ---------------------------------------------------------------- what is shown


@dataclass(frozen=True, slots=True)
class Preview:
    """The small copy of a screenshot, and what it is of."""

    png: bytes
    source: str  # "output" or "input"
    path: str  # the full-size capture on the RT4K's card
    width: int  # the capture's size
    height: int
    preview_width: int
    preview_height: int
    hdr: bool
    taken: str  # when the RT4K finished saving it, ISO 8601 in UTC
    partial: bool = False  # still being read

    def meta(self) -> dict[str, object]:
        """What the copy is of, without the picture."""
        return {
            "source": self.source,
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "preview_width": self.preview_width,
            "preview_height": self.preview_height,
            "hdr": self.hdr,
            "taken": self.taken,
        }

    @classmethod
    def from_png(cls, png: bytes) -> Preview | None:
        """A copy saved earlier, read back with what encode_png recorded in it."""
        meta = read_png_meta(png)
        if meta is None:
            return None
        try:
            return cls(
                png=png,
                source=str(meta["source"]),
                path=str(meta["path"]),
                width=int(meta["width"]),  # type: ignore[call-overload]
                height=int(meta["height"]),  # type: ignore[call-overload]
                preview_width=int(meta["preview_width"]),  # type: ignore[call-overload]
                preview_height=int(meta["preview_height"]),  # type: ignore[call-overload]
                hdr=bool(meta.get("hdr")),
                taken=str(meta["taken"]),
            )
        except (KeyError, TypeError, ValueError):
            return None


def capture_seconds(width: int, height: int) -> float:
    """About how long the RT4K takes to save a capture: 97 s for 3840 x 2160 (party-line)."""
    return max(4.0, 97.0 * width * height / (3840 * 2160))
