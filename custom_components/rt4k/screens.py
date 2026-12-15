"""The RT4K's status pages (STAT) and diagnostic console (DIAG), read off its screen.

No Home Assistant imports: the manager runs the reading, and the tests drive it
against the simulated RT4K.

What this rests on: RetroTINK's manual, as condensed from the ConsoleMods wiki
in retrotink-skill's notes, says STAT shows three status pages (video source,
audio, FPGA, HDMI transmitter and MCU; the HDMI input protocol analyzer; HDMI TX
and the sink's EDID) and DIAG a diagnostic console, and that Enable Debug OSD
can keep any of them on screen. Cruller's notes have the console drawn where
the menu is, as log lines like "[MCU] Welcome to the RT4K Pro". On a real RT4K,
STAT opens and closes the status screen and an arrow turns its pages, so the
reading tries Right, then Down, and STAT itself last, for firmware that steps
through the pages with it. How the pages are laid out is not recorded anywhere
this integration could check, so the reading takes them as they come: "Label:
value" rows, headings, and plain lines, whatever their width.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
import re
from typing import Any, Protocol

from .client import RT4KTimeout
from .osd import (
    Plane,
    _split_value,
    _text,
    is_space,
    looks_like_message_copy,
    tone,
)

STATUS_PAGES = 3
# The keys that may turn the status pages, in the order tried. A real RT4K opens
# and closes the screen with STAT and turns the pages with an arrow.
PAGE_KEYS = ("right", "down", "stat")
CLOSE_MENU_PRESSES = 6
SETTLE_SECONDS = 0.35

# "1/3", "Page 1 of 3", "Pg 2"; and a title that ends in one, "System Status (1/3)"
_PAGE_NUMBER = re.compile(
    r"^(?:(?:page|pg)\.?\s*)?(\d)\s*(?:/|of)\s*(\d)$|^(?:page|pg)\.?\s*(\d)$", re.I
)
_TITLE_NUMBER = re.compile(
    r"^(.*?\S)\s*\(?\s*(?:(?:page|pg)\.?\s*)?(\d)\s*(?:/|of)\s*(\d)\s*\)?$", re.I
)
_TAG_LINE = re.compile(r"^\[([^\[\]]{1,16})\]\s*(.*)$")
_LABEL_VALUE = re.compile(r"^([A-Za-z][^:\[\]]{0,27}?)\s*:\s*(\S.*)$")
_PAGE_WORDS: dict[int, tuple[str, ...]] = {
    1: ("video source", "audio input", "fpga", "pic32", "sdram", "uptime", "loop time"),
    2: ("protocol analyzer", "infoframe", "colorspace", "h timing", "v timing", "tmds"),
    3: ("hdmi tx", "edid", "hot plug", "hotplug", "scrambl", "clock ratio", "clock factor"),
}


class ScreenClient(Protocol):
    """The parts of RT4KClient the reading uses."""

    async def press(self, key: str) -> None: ...

    async def read_plane(self, which: str = "osd") -> tuple[dict[str, str], bytes] | None: ...

    async def query_version(self, *, first: float = ...) -> Any: ...


# ---------------------------------------------------------------- reading a page


def _content_width(plane: Plane) -> int:
    """The columns that show something: the plane's width, or more where a page runs past it."""
    widest = plane.width
    for y in range(plane.rows):
        for x in range(plane.stride - 1, widest - 1, -1):
            if plane.lit(y, x):
                widest = x + 1
                break
    return widest


def _rows(plane: Plane) -> list[tuple[int, list[tuple[int, int]]]]:
    """(y, cells) of every row, cut to the width that shows something."""
    width = _content_width(plane)
    return [(y, [plane.cell(y, x) for x in range(width)]) for y in range(plane.rows)]


def _main_tone(cells: list[tuple[int, int]]) -> str:
    tones = Counter(tone(colour) for code, colour in cells if not is_space(code))
    return tones.most_common(1)[0][0] if tones else "white"


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _indent(cells: list[tuple[int, int]]) -> int:
    return next((i for i, (code, _) in enumerate(cells) if not is_space(code)), len(cells))


def _label_value(cells: list[tuple[int, int]]) -> tuple[str, str, str] | None:
    """'Label: value' (or 'Label   value' in two colors): label, value and the value's color."""
    split = _split_value(cells)
    if split is not None:
        label, value, value_tone = split
        return _squeeze(label), _squeeze(value), value_tone
    text = _text(cells)
    stripped = text.strip()
    if _TAG_LINE.match(stripped):
        return None
    match = _LABEL_VALUE.match(stripped)
    if match is None:
        return None
    start = text.index(match.group(2), text.index(":"))
    return _squeeze(match.group(1)), _squeeze(match.group(2)), _main_tone(cells[start:])


def _page_number(text: str) -> int | None:
    match = _PAGE_NUMBER.match(text.strip())
    if match is None:
        return None
    number = match.group(1) or match.group(3)
    return int(number) if number else None


def parse_status(plane: Plane) -> dict[str, Any]:
    """A status page: its title, its sections of "Label: value" rows, and its lines.

    {"title": "HDMI TX Info", "page": 3, "sections": [{"heading": "Sink EDID",
    "rows": [{"label": "Hot Plug", "value": "Detected", "tone": "green"},
    {"text": "00 FF FF FF FF FF FF 00", "tone": "white"}]}], "lines": [...]}
    """
    rows = [(y, cells) for y, cells in _rows(plane) if _text(cells).strip()]
    title: str | None = None
    page: int | None = None
    lines = [_text(cells).rstrip() for _, cells in rows]
    if rows:
        _, cells = rows[0]
        text = _squeeze(_text(cells))
        split = _label_value(cells)
        if split is not None and _page_number(split[1]) is not None:
            title, page = split[0], _page_number(split[1])
            rows = rows[1:]
        elif split is None and not _TAG_LINE.match(text):
            match = _TITLE_NUMBER.match(text)
            if match is not None and int(match.group(3)) > 1:
                title, page = match.group(1), int(match.group(2))
            else:
                title = text
            rows = rows[1:]

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] = {"heading": None, "rows": []}
    previous_y: int | None = None
    parsed = [(y, cells, _label_value(cells)) for y, cells in rows]
    for index, (y, cells, split) in enumerate(parsed):
        gap = previous_y is not None and y > previous_y + 1
        previous_y = y
        text = _squeeze(_text(cells))
        if split is not None:
            label, value, value_tone = split
            if gap and current["rows"] and current["heading"] is None:
                sections.append(current)
                current = {"heading": None, "rows": []}
            current["rows"].append({"label": label, "value": value, "tone": value_tone})
            continue
        # a heading: ends in a colon, or the rows right under it are values or indented
        following = parsed[index + 1] if index + 1 < len(parsed) else None
        heads = text.endswith(":") or (
            following is not None
            and following[0] == y + 1
            and (following[2] is not None or _indent(following[1]) > _indent(cells))
        )
        if heads and not _TAG_LINE.match(text):
            if current["rows"] or current["heading"] is not None:
                sections.append(current)
            current = {"heading": text.rstrip(":").strip(), "rows": []}
            continue
        if gap and current["rows"]:
            sections.append(current)
            current = {"heading": None, "rows": []}
        current["rows"].append({"text": text, "tone": _main_tone(cells)})
    if current["rows"] or current["heading"] is not None:
        sections.append(current)
    return {"title": title, "page": page, "sections": sections, "lines": lines}


def parse_console(plane: Plane) -> dict[str, Any]:
    """The diagnostic console: its log lines, top to bottom, with their [TAG] apart."""
    rows = [cells for _, cells in _rows(plane) if _text(cells).strip()]
    title: str | None = None
    lines = [_text(cells).rstrip() for cells in rows]
    if rows and not _TAG_LINE.match(_text(rows[0]).strip()) and len(rows) > 1:
        title = _squeeze(_text(rows[0]))
        rows = rows[1:]
    entries: list[dict[str, Any]] = []
    for cells in rows:
        text = _text(cells).strip()
        match = _TAG_LINE.match(text)
        entry: dict[str, Any] = {"text": text, "tone": _main_tone(cells)}
        if match is not None:
            entry["tag"] = match.group(1).strip()
            entry["message"] = match.group(2).strip()
        entries.append(entry)
    return {
        "title": title,
        "page": None,
        "sections": [{"heading": None, "rows": entries}],
        "lines": lines,
    }


def stat_page_number(parsed: dict[str, Any]) -> int | None:
    """Which of the three status pages this is: the number it shows, else what it is about."""
    page = parsed.get("page")
    if isinstance(page, int) and 1 <= page <= STATUS_PAGES:
        return page
    text = " ".join(parsed.get("lines") or ()).lower()
    scores = {number: sum(word in text for word in words) for number, words in _PAGE_WORDS.items()}
    best = max(scores, key=lambda number: scores[number])
    return best if scores[best] else None


def page_key(parsed: dict[str, Any]) -> tuple[str, ...]:
    """What tells pages apart: title, headings and labels, not the values that keep changing."""
    parts = [parsed.get("title") or ""]
    for section in parsed.get("sections") or ():
        parts.append(f"# {section.get('heading') or ''}")
        for row in section.get("rows") or ():
            if "label" in row:
                parts.append(row["label"])
            else:
                words = str(row.get("text", "")).split()
                parts.append(" ".join("#" if any(c.isdigit() for c in w) else w for w in words))
    return tuple(parts)


# ---------------------------------------------------------------- pressing and looking


@dataclass
class ScreenPage:
    """One screen as read: which button showed it, the plane and what it says."""

    source: str  # "stat" or "diag"
    plane: Plane
    parsed: dict[str, Any]
    number: int | None = None  # 1 to 3 for a status page

    def as_dict(self) -> dict[str, Any]:
        """For the panel."""
        return {"source": self.source, "number": self.number, **self.parsed}

    def plane_dict(self) -> dict[str, Any]:
        """For diagnostics: the plane as it came."""
        return {"source": self.source, "number": self.number, **self.plane.as_dict()}


@dataclass
class ScreenCapture:
    """The status pages and the console, as read in one go."""

    pages: list[ScreenPage] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    presses: list[str] = field(default_factory=list)
    closed: bool = True


def _blank(plane: Plane | None) -> bool:
    """Nothing on screen: no plane, a blank one, or only the copy of the last message."""
    return plane is None or plane.extent() is None or looks_like_message_copy(plane)


def _number_pages(pages: list[ScreenPage]) -> None:
    used: set[int] = set()
    for page in pages:
        number = stat_page_number(page.parsed)
        if number is not None and number not in used:
            page.number = number
            used.add(number)
    for page in pages:
        if page.number is None:
            page.number = next(n for n in range(1, len(pages) + STATUS_PAGES + 1) if n not in used)
            used.add(page.number)
    pages.sort(key=lambda page: page.number or 0)


async def read_screens(
    client: ScreenClient,
    *,
    progress: Callable[[str], None] | None = None,
    settle: float = SETTLE_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> ScreenCapture:
    """Press STAT until its pages come round or close, then DIAG, reading the screen each time.

    A menu that is open is closed with Back first. At the end the screen is as
    it was: STAT and DIAG closed again.
    """
    capture = ScreenCapture()

    def say(step: str) -> None:
        if progress is not None:
            progress(step)

    async def look(wait: bool = True) -> Plane | None:
        if wait:
            await sleep(settle)
        reply = await client.read_plane("osd")
        return Plane.from_transfer(*reply) if reply is not None else None

    async def press(key: str) -> Plane | None:
        await client.press(key)
        capture.presses.append(key)
        return await look()

    def gone(shown: Plane | None, opened: Plane) -> bool:
        return _blank(shown) and (shown is None or not shown.same_content(opened))

    async def close(shown: Plane | None, keys: tuple[str, ...], opened: Plane) -> Plane | None:
        for key in keys:
            if gone(shown, opened):
                return None
            shown = await press(key)
        return None if gone(shown, opened) else shown

    say("Closing the menu")
    try:
        shown = await look(wait=False)
    except RT4KTimeout:
        # no ready line: asleep (RT4KNoResponse from here), or the question got lost
        await client.query_version(first=1.0)
        shown = await look(wait=False)
    for _ in range(CLOSE_MENU_PRESSES):
        if _blank(shown):
            break
        shown = await press("back")
    if not _blank(shown):
        assert shown is not None
        # Enable Debug OSD keeps a status page or the console up, whatever Back does
        console = parse_console(shown)
        tagged = sum(1 for row in console["sections"][0]["rows"] if "tag" in row)
        if tagged * 2 >= max(1, len(console["sections"][0]["rows"])):
            capture.pages.append(ScreenPage("diag", shown, console))
        else:
            page = ScreenPage("stat", shown, parse_status(shown))
            _number_pages([page])
            capture.pages.append(page)
        capture.notes.append(
            "Something stayed on the RT4K's screen after Back, so STAT and DIAG were not "
            "pressed. This is what it showed. Enable Debug OSD (OSD/Firmware menu) keeps a "
            "status page or the console on screen."
        )
        capture.closed = False
        return capture

    before = shown
    say("Status page 1")
    shown = await press("stat")
    stat_pages: list[ScreenPage] = []
    if _blank(shown):
        capture.notes.append("STAT showed nothing.")
    else:
        assert shown is not None
        opened = shown
        keys: list[tuple[str, ...]] = []

        def take(plane: Plane | None) -> bool:
            """Keep a status page not seen yet; False for a blank screen or a page seen before."""
            if plane is None or _blank(plane):
                return False
            parsed = parse_status(plane)
            key = page_key(parsed)
            if key in keys:
                return False
            keys.append(key)
            stat_pages.append(ScreenPage("stat", plane, parsed))
            return True

        async def turn(key: str) -> tuple[Plane | None, bool]:
            """Press key: what shows then, and whether it is a page not seen yet.

            When nothing seems to have changed, look once more, in case the RT4K had
            not drawn the next page yet.
            """
            shown = await press(key)
            if take(shown):
                return shown, True
            shown = await look()
            return shown, take(shown)

        take(shown)
        turner: str | None = None
        for candidate in PAGE_KEYS:
            say(f"Status page {len(keys) + 1}")
            shown, new = await turn(candidate)
            if new:
                turner = candidate
                break
            if _blank(shown):
                # this key closed the screen; STAT is the last to try, so leave it closed
                if candidate == PAGE_KEYS[-1]:
                    break
                shown = await press("stat")
                if _blank(shown):
                    break
        if turner is not None:
            while len(keys) < STATUS_PAGES:
                say(f"Status page {len(keys) + 1}")
                shown, new = await turn(turner)
                if not new:
                    break
        if _blank(shown):
            shown = None
        else:
            say("Closing the status screen")
            shown = await close(shown, ("stat", "back", "back", "stat", "stat"), opened)
        _number_pages(stat_pages)
        capture.pages.extend(stat_pages)
        if len(stat_pages) < STATUS_PAGES:
            capture.notes.append(
                f"Only {len(stat_pages)} of the {STATUS_PAGES} status pages came up"
                + (
                    "."
                    if turner is not None
                    else ": Right, Down and STAT did not turn the page."
                )
            )
        if shown is not None:
            capture.notes.append(
                "The status screen did not close. Press STAT or Back on the RT4K's remote."
            )
            capture.closed = False
            return capture
        before = None

    say("Diagnostic console")
    shown = await press("diag")
    showing = shown is not None and (
        not _blank(shown) or (before is not None and not shown.same_content(before))
    )
    if not showing:
        capture.notes.append("DIAG showed nothing.")
        return capture
    assert shown is not None
    capture.pages.append(ScreenPage("diag", shown, parse_console(shown)))
    say("Closing the console")
    left = await close(shown, ("diag", "back", "back"), shown)
    if left is not None:
        capture.notes.append(
            "The diagnostic console did not close. Press DIAG or Back on the RT4K's remote."
        )
        capture.closed = False
    return capture
