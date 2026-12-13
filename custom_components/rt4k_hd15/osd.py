"""The RT4K's on-screen menu, made into rows the panel can show (no Home Assistant imports).

What comes over serial:

- `osd -a` answers `osd ready rows=32 stride=64 width=40 cells=2048 nonce=...`,
  then 2048 character codes and 2048 color bytes in acknowledged frames, then
  `osd done`. Row y, column x is cell y * stride + x, and only the first
  `width` columns are shown. (Recorded from an RT4K Pro on firmware 1.99.21 by
  party-line.)
- `osd2 state` answers `osd2 on=0 osk=0 rows=4 cols=32 stride=64` (recorded the
  same way): whether the message plane, drawn at the top right of the picture,
  shows anything, and whether that is the on-screen keyboard. `osd2 -a` sends
  that plane like `osd -a` does.
- `font -a` sends the 256 glyphs the RT4K draws with, 8 x 16 pixels, as 16 rows
  of 256 bytes (byte gy * 256 + code), the lowest bit the leftmost pixel.

A color byte holds the text color in bits 5-4 (red), 3-2 (green) and 1-0
(blue), two bits each, and the background in bits 7-6: 0 none, 1 light (the
selected row and the footer), 2 green, 3 red.

The osd2 transfer, the font's layout and the background modes come from
Cruller's notes and code, which drive a real RT4K; they were not recorded here.
How a menu reads comes from Cruller's notes and from screenshots of real menus
(firmware 1.96.0 and 1.99.14): a title; rows with a marker glyph, a box for an
entry or a group and tree branches for a group's members; "Label:  value"
with the value in a color of its own (gray when it can't be changed); help
text; and a footer on a light background with the profile and the firmware.
The selected row has a light background all across. With no menu open, the
RT4K leaves a copy of its last message at the top left of the menu plane,
which the TV doesn't show.
"""

from __future__ import annotations

import base64
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
import re
from typing import Any

FONT_GLYPHS = 256
FONT_WIDTH = 8
FONT_HEIGHT = 16
FONT_BYTES = FONT_GLYPHS * FONT_HEIGHT

# A character outside printable ASCII is drawn from the RT4K's own font. It
# travels as a private-use character, U+E000 plus its code, and the panel draws
# it from the font.
PRIVATE_BASE = 0xE000

BG_NONE = 0
BG_LIGHT = 1
BG_GREEN = 2
BG_RED = 3

# The message plane's size; a copy of a message sits at the menu plane's top left
MESSAGE_ROWS = 4
MESSAGE_COLS = 32

_FOOTER = re.compile(r"^(Profile:|v\d+\.\d+)")
_BUTTON = re.compile(r"\[([^\[\]]+)\]")
_ONLY_BUTTONS = re.compile(r"^\s*(\[[^\[\]]+\]\s*)+$")
_COLON_VALUE = re.compile(r"^(.*?\S):\s{2,}(\S.*)$")
_ACTION_VALUE = re.compile(r"^(.*\S):\s+(<[^<>]+>)$")
_COLUMN_VALUE = re.compile(r"^(.*?\S)\s{3,}(\S.*)$")
_ACTION = re.compile(r"^<([^<>]+)>$")


def char_of(code: int) -> str:
    """The character for a code: ASCII as itself, others as private-use characters."""
    if code in (0, 32):
        return " "
    if 32 < code < 127:
        return chr(code)
    return chr(PRIVATE_BASE + code)


def is_special(code: int) -> bool:
    """A glyph of the RT4K's own (a box, a tree branch, the registered sign...)."""
    return code != 0 and not 32 <= code < 127


def is_space(code: int) -> bool:
    return code in (0, 32)


def tone(colour: int) -> str:
    """A text color by name: white, grey, black, red, green, blue, yellow, cyan or magenta."""
    r, g, b = (colour >> 4) & 3, (colour >> 2) & 3, colour & 3
    low = min(r, g, b)
    rr, gg, bb = r - low, g - low, b - low
    if not (rr or gg or bb):
        return ("black", "grey", "grey", "white")[r]
    present = [(name, level) for name, level in (("red", rr), ("green", gg), ("blue", bb)) if level]
    if len(present) == 1:
        return present[0][0]
    (first, a), (second, b2) = present
    if max(a, b2) >= 3 * min(a, b2):
        return first if a > b2 else second
    return {
        frozenset({"red", "green"}): "yellow",
        frozenset({"green", "blue"}): "cyan",
        frozenset({"red", "blue"}): "magenta",
    }[frozenset({first, second})]


def background(colour: int) -> int:
    return (colour >> 6) & 3


@dataclass(frozen=True)
class Plane:
    """One OSD plane as it came over serial."""

    rows: int
    width: int
    stride: int
    codes: bytes
    colours: bytes

    @classmethod
    def from_transfer(cls, fields: dict[str, str], data: bytes) -> Plane:
        """A plane from its ready line's fields and its bytes."""
        try:
            rows = int(fields.get("rows", "0"))
            width = int(fields.get("width") or fields.get("cols") or "0")
            stride = int(fields.get("stride") or width)
            cells = int(fields.get("cells") or len(data) // 2)
        except ValueError as err:
            raise ValueError(f"Unreadable plane description: {fields}") from err
        if rows <= 0 or cells <= 0 or not 0 < width <= stride:
            raise ValueError(f"Unusable plane description: {fields}")
        if len(data) < 2 * cells:
            raise ValueError(f"The plane has {len(data)} bytes, not {2 * cells}")
        rows = min(rows, cells // stride)
        return cls(rows, width, stride, bytes(data[:cells]), bytes(data[cells : 2 * cells]))

    def cell(self, y: int, x: int) -> tuple[int, int]:
        i = y * self.stride + x
        return self.codes[i], self.colours[i]

    def lit(self, y: int, x: int) -> bool:
        """The cell shows something: a character, or a background."""
        code, colour = self.cell(y, x)
        return not is_space(code) or background(colour) != BG_NONE

    def row_lit(self, y: int) -> bool:
        return any(self.lit(y, x) for x in range(self.width))

    def extent(self) -> tuple[int, int] | None:
        """The last row and column that show something, or None for a blank plane."""
        last_y = last_x = -1
        for y in range(self.rows):
            for x in range(self.width):
                if self.lit(y, x):
                    last_y = y
                    last_x = max(last_x, x)
        return None if last_y < 0 else (last_y, last_x)

    def same_content(self, other: Plane) -> bool:
        """Every cell of this plane shows what the same cell of the other shows."""
        for y in range(self.rows):
            for x in range(self.width):
                mine = self.cell(y, x) if self.lit(y, x) else None
                inside = y < other.rows and x < other.width
                theirs = other.cell(y, x) if inside and other.lit(y, x) else None
                if mine != theirs:
                    return False
        return True

    def as_dict(self) -> dict[str, Any]:
        """The plane for the panel's TV view."""
        return {
            "rows": self.rows,
            "width": self.width,
            "stride": self.stride,
            "data": base64.b64encode(self.codes + self.colours).decode("ascii"),
        }


@dataclass
class Span:
    """A run of characters in one color."""

    text: str
    tone: str
    light: bool = False

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"text": self.text, "tone": self.tone}
        if self.light:
            out["light"] = True
        return out


@dataclass
class Row:
    """One row of a menu, as the panel lays it out.

    kind: title, heading (a group's name), item, text, buttons (a dialog's), gap.
    action: the value is something to start ("<Start>"), not a setting.
    """

    kind: str
    y: int = -1
    label: str = ""
    value: str | None = None
    value_tone: str | None = None
    selected: bool = False
    child: bool = False
    disabled: bool = False
    action: bool = False
    marker: int | None = None
    spans: list[Span] = field(default_factory=list)
    buttons: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.y >= 0:
            out["y"] = self.y
        if self.label:
            out["label"] = self.label
        if self.value is not None:
            out["value"] = self.value
            out["value_tone"] = self.value_tone
        for name in ("selected", "child", "disabled", "action"):
            if getattr(self, name):
                out[name] = True
        if self.spans and self.kind in ("text", "title"):
            out["spans"] = [span.as_dict() for span in self.spans]
        if self.buttons:
            out["buttons"] = self.buttons
        return out


def _cells(plane: Plane, y: int) -> list[tuple[int, int]]:
    return [plane.cell(y, x) for x in range(plane.width)]


def _text(cells: Iterable[tuple[int, int]]) -> str:
    return "".join(char_of(code) for code, _ in cells)


def spans_of(cells: list[tuple[int, int]]) -> list[Span]:
    """Runs of one color; spaces join the run they are in, the background splits."""
    spans: list[Span] = []
    for code, colour in cells:
        char = char_of(code)
        light = background(colour) == BG_LIGHT
        same_run = spans and spans[-1].light == light
        if same_run and (is_space(code) or spans[-1].tone == tone(colour)):
            spans[-1].text += char
            continue
        spans.append(Span(char, "white" if is_space(code) else tone(colour), light))
    # a run of spaces alone takes the color of what follows it
    merged: list[Span] = []
    for span in spans:
        if merged and not merged[-1].text.strip() and merged[-1].light == span.light:
            span = Span(merged.pop().text + span.text, span.tone, span.light)
        merged.append(span)
    while merged and not merged[-1].text.strip():
        merged.pop()
    if merged:
        merged[-1].text = merged[-1].text.rstrip()
        merged[0].text = merged[0].text.lstrip()
    return [span for span in merged if span.text]


def _split_value(content: list[tuple[int, int]]) -> tuple[str, str, str] | None:
    """Label, value and the value's color, where the row is 'Label:  value'."""
    text = _text(content)
    first = next((i for i, (code, _) in enumerate(content) if not is_space(code)), None)
    if first is None:
        return None
    label_tone = tone(content[first][1])
    last_ink = first
    for i in range(first + 1, len(content)):
        code, colour = content[i]
        if is_space(code):
            continue
        if tone(colour) != label_tone and i - last_ink > 1:
            label = text[:i].strip()
            gap = i - last_ink - 1
            if label.endswith(":") or gap >= 2:
                value = text[i:].strip()
                value_tone = Counter(
                    tone(colour) for code, colour in content[i:] if not is_space(code)
                ).most_common(1)[0][0]
                return label.rstrip(":").strip(), value, value_tone
            break
        last_ink = i
    stripped = text.strip()
    for pattern in (_COLON_VALUE, _ACTION_VALUE, _COLUMN_VALUE):
        match = pattern.match(stripped)
        if match:
            start = text.index(match.group(2), text.index(match.group(1)) + len(match.group(1)))
            tones = [tone(colour) for code, colour in content[start:] if not is_space(code)]
            value_tone = Counter(tones).most_common(1)[0][0] if tones else label_tone
            return match.group(1).rstrip(":").strip(), match.group(2).strip(), value_tone
    return None


def _marker(cells: list[tuple[int, int]]) -> tuple[int | None, int]:
    """The row's marker glyph (the last one, when there are more) and where its text starts."""
    marker: int | None = None
    i = 0
    n = len(cells)
    while True:
        while i < n and is_space(cells[i][0]):
            i += 1
        if i < n and is_special(cells[i][0]) and (i + 1 == n or is_space(cells[i + 1][0])):
            marker = cells[i][0]
            i += 1
            continue
        return marker, i


def _selected(cells: list[tuple[int, int]]) -> bool:
    return bool(cells) and all(background(colour) == BG_LIGHT for _, colour in cells)


def looks_like_message_copy(plane: Plane) -> bool:
    """What the RT4K leaves in the menu plane with the menu closed: its last message, top left."""
    extent = plane.extent()
    if extent is None:
        return False
    last_y, last_x = extent
    if last_y >= MESSAGE_ROWS or last_x >= MESSAGE_COLS:
        return False
    return not any(_FOOTER.match(_text(_cells(plane, y)).strip()) for y in range(last_y + 1))


def parse_menu(plane: Plane, message: Plane | None = None) -> dict[str, Any] | None:
    """The menu on screen, or None when no menu is open.

    message: the message plane, when it was read: a menu plane that shows
    nothing else is not a menu.
    """
    lit = [y for y in range(plane.rows) if plane.row_lit(y)]
    if not lit:
        return None
    if looks_like_message_copy(plane) or (message is not None and plane.same_content(message)):
        return None
    top, bottom = lit[0], lit[-1]
    rows = list(range(top, bottom + 1))

    footer: list[str] = []
    while rows:
        y = rows[-1]
        text = _text(_cells(plane, y)).strip()
        if text and _FOOTER.match(text):
            footer.insert(0, text)
            rows.pop()
        elif not text and footer:
            rows.pop()
        else:
            break
    while rows and not plane.row_lit(rows[-1]):
        rows.pop()

    out: list[Row] = []
    for y in rows:
        cells = _cells(plane, y)
        if not plane.row_lit(y):
            if out and out[-1].kind != "gap":
                out.append(Row("gap", y))
            continue
        marker, start = _marker(cells)
        content = cells[start:]
        selected = _selected(cells)
        text = _text(content).strip()
        spans = spans_of(content)
        split = _split_value(content)
        if marker is None and _ONLY_BUTTONS.match(text):
            buttons = []
            for match in _BUTTON.finditer(_text(content)):
                inside = content[match.start() : match.end()]
                buttons.append(
                    {"text": match.group(1).strip(), "selected": _selected(inside)}
                )
            out.append(Row("buttons", y, label=text, buttons=buttons, selected=selected))
            continue
        if marker is not None or split is not None:
            row = Row("item", y, label=text, marker=marker, selected=selected, spans=spans)
            if split is not None:
                row.label, row.value, row.value_tone = split
                row.disabled = row.value_tone == "grey"
                row.action = bool(_ACTION.match(row.value))
            elif spans and all(span.tone == "grey" for span in spans):
                row.disabled = True
            out.append(row)
            continue
        out.append(Row("text", y, label=text, selected=selected, spans=spans))

    while out and out[-1].kind == "gap":
        out.pop()
    if out and out[0].kind == "text" and not out[0].selected:
        out[0].kind = "title"

    # A marked row whose next row has another marker heads a group: the rows
    # after it with other markers (the tree's branches) are its members
    for i, row in enumerate(out):
        if row.kind != "item" or row.marker is None or row.child:
            continue
        j = i + 1
        if j < len(out) and out[j].marker is not None and out[j].marker != row.marker:
            row.kind = "heading"
            if row.value is None:
                row.label = row.label.removesuffix(":").rstrip()  # "Masking Color:"
            while j < len(out) and out[j].marker is not None and out[j].marker != row.marker:
                out[j].child = True
                j += 1

    # Help text wrapped over several rows reads as one paragraph
    merged: list[Row] = []
    for row in out:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and row.kind == "text"
            and prev.kind == "text"
            and not row.selected
            and not prev.selected
            and row.y == prev.y + 1
            and row.label[:1].islower()
        ):
            prev.label = f"{prev.label} {row.label}"
            joint = Span(" ", prev.spans[-1].tone if prev.spans else "white")
            prev.spans = [*prev.spans, joint, *row.spans]
            prev.y = row.y
            continue
        merged.append(row)

    title = merged.pop(0).label if merged and merged[0].kind == "title" else None
    while merged and merged[0].kind == "gap":
        merged.pop(0)
    selected_index = next((i for i, row in enumerate(merged) if row.selected), None)
    return {
        "title": title,
        "rows": [row.as_dict() for row in merged],
        "selected": selected_index,
        "footer": footer,
    }


def parse_message(plane: Plane, *, keyboard: bool = False) -> dict[str, Any] | None:
    """The message plane: its lines and their main color, or None when it is blank."""
    lines: list[list[dict[str, Any]]] = []
    tones: Counter[str] = Counter()
    for y in range(plane.rows):
        if not plane.row_lit(y):
            continue
        cells = _cells(plane, y)
        spans = spans_of(cells)
        if not spans:
            continue
        lines.append([span.as_dict() for span in spans])
        for code, colour in cells:
            if not is_space(code):
                tones[tone(colour)] += 1
    if not lines:
        return None
    main = next((name for name, _ in tones.most_common() if name not in ("white", "black")), None)
    return {
        "lines": lines,
        "text": [" ".join(span["text"] for span in line) for line in lines],
        "tone": main or "white",
        "keyboard": keyboard,
    }


def font_dict(fields: dict[str, str], data: bytes) -> dict[str, Any]:
    """The RT4K's font for the panel, after checking its size."""
    width = int(fields.get("w") or FONT_WIDTH)
    height = int(fields.get("h") or FONT_HEIGHT)
    glyphs = int(fields.get("glyphs") or FONT_GLYPHS)
    if (width, height, glyphs) != (FONT_WIDTH, FONT_HEIGHT, FONT_GLYPHS) or len(data) != FONT_BYTES:
        raise ValueError(
            f"Unexpected font: {glyphs} glyphs of {width}x{height}, {len(data)} bytes"
        )
    return {
        "width": width,
        "height": height,
        "glyphs": glyphs,
        "layout": fields.get("layout"),
        "data": base64.b64encode(data).decode("ascii"),
    }


def parse_state_line(line: str) -> dict[str, int] | None:
    """`osd2 on=0 osk=0 rows=4 cols=32 stride=64` as numbers; None for another line."""
    tokens = line.split()
    if len(tokens) < 2 or tokens[0] != "osd2" or not tokens[1].startswith("on="):
        return None
    fields: dict[str, int] = {}
    for token in tokens[1:]:
        key, sep, value = token.partition("=")
        if sep and value.lstrip("-").isdigit():
            fields[key] = int(value)
    return fields if "on" in fields else None
