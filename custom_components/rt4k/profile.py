"""Read and write RetroTINK 4K profile files (.rt4).

The file format
---------------
A profile is a 128-byte header followed by the settings block the RT4K runs on
(the block that the serial `struct` command describes as `size=22876 ver=109`).

- Header byte 0x00: the ASCII text ``RT4K Profile``.
- Header bytes 0x20-0x21: CRC-16/XMODEM (polynomial 0x1021, start 0) of the
  body, little-endian. The RT4K refuses a profile whose CRC is wrong.
- Every other header byte is zero.

That layout was checked against all 1,112 profiles on RetroTINK's official
SD card image 1.9.6: every one is 23,004 bytes, has the same header apart from
the CRC, and has a correct CRC.

The settings
------------
Where each setting lives in the body comes from three maps in profile_maps/,
none of which this module invents:

1. ``cruller_rt4k_settings.json``: Cruller's settings map (GPL-3.0,
   github.com/margaale/Cruller), recorded by stepping every menu item on an
   RT4K Pro running firmware 1.92 and seeing which bytes changed. 172 settings.
2. ``webctl_overlay.json``: the Advanced CRT Effects page and Multi-frame Glow
   from firmware 1.99.x, taken from RetroTINK's WebCtl profile schema and
   checked on a 4K CE running 1.99.12 (via github.com/cajunpanda/retrotink-skill).
3. ``party_line_additions.json``: settings from party-line's catalog (MIT),
   measured with peek and poke on an RT4K Pro running 1.99.21 and 1.99.26,
   used only where the first two maps say nothing.

A setting is only edited through its own bytes; every byte that no map names
is copied through unchanged, so a saved file differs from the original only
where a value was changed.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import struct
from typing import Any

HEADER_SIZE = 128
MAGIC = b"RT4K Profile"
CRC_OFFSET = 0x20
BODY_SIZE = 22876
STRUCT_VERSION = 109
FILE_SIZE = HEADER_SIZE + BODY_SIZE

# The mask bitmap's path, relative to /mask on the SD card: a NUL-terminated
# string after Mask Enable (0x0c) and before Mask Strength (0x220). Found by
# retrotink-skill; every official profile has a valid path or nothing there.
MASK_PATH_OFFSET = 0x10
MASK_PATH_SIZE = 0x210
MASK_ID = "mask_file"

# The scaler's factors: worked out by the RT4K from other settings, so a list
# setting seen with them (Scaling Mode) is read and written without them.
_DERIVED = (0xCA8, 0xCC4)

_MAP_DIR = Path(__file__).parent / "profile_maps"

# Input mode numbers, as PIPe's RT4K Profiler and Cruller name them.
MODE_NAMES: dict[int, str] = {
    0: "No Signal", 1: "CP 480i", 2: "CP 240p", 3: "CP 576i", 4: "CP 288p", 5: "CP 480p",
    6: "CP 576p", 7: "CP 720p", 8: "CP 1080i", 9: "CP 1080p", 10: "DOS 400p70",
    11: "DOS 350p70", 12: "SVGA 800x600", 13: "XGA 1024x768", 14: "VESA 1280x960",
    15: "VESA 1280x1024", 16: "VESA 1600x1200", 17: "VGA 640x480", 18: "Unknown",
    19: "PC 1368x768", 69: "Custom input mode, no slot",
    96: "SDP 240p", 97: "SDP 480i", 98: "SDP 288p", 99: "SDP 576i",
    100: "HDMI custom", 101: "HDMI 480i", 102: "HDMI 240p", 103: "HDMI 480p",
    104: "HDMI 576i", 105: "HDMI 288p", 106: "HDMI 480i (SR)", 107: "HDMI 240p (SR)",
    108: "HDMI 576i (SR)", 109: "HDMI 288p (SR)", 110: "HDMI 576p", 111: "HDMI 720p",
    112: "HDMI 1080i", 113: "HDMI 1080p", 114: "HDMI 640x480", 115: "HDMI 800x600",
    116: "HDMI 1024x768", 117: "HDMI 1280x1024", 118: "HDMI GBI", 119: "HDMI 960i",
    120: "MiSTer 240p", 121: "MiSTer 480i", 122: "MiSTer 288p", 123: "MiSTer 576i",
    124: "MiSTer generic",
}
for _k in range(24):
    MODE_NAMES[70 + _k] = f"Custom input mode {_k + 1}"

_RATE_DIVISORS = (10, 8, 7, 6, 5, 4)
_RATE_GROUPS = ("240p", "480i", "288p", "576i")
RATE_SLOTS = 32

# Where each menu page goes, in the RT4K's own order.
GROUPS: list[tuple[str, str, str]] = [
    # (menu title in the maps, group shown, tab)
    ("Main Menu", "Input and output", "Main menu"),
    ("HDMI• Output", "HDMI output", "Main menu"),
    ("Profiles", "Profiles", "Main menu"),
    ("Scaling/Crop Setup", "Scaling and cropping", "Image"),
    ("Processing/Effects Setup", "Processing and effects", "Image"),
    ("Advanced CRT Effects Setup", "Advanced CRT effects", "Image"),
    ("Color Correction Setup", "Color correction", "Image"),
    ("Black Frame Insertion Setup", "Black frame insertion", "Image"),
    ("Deinterlacer/Film Mode Setup", "Deinterlacer and film mode", "Image"),
    ("HDMI• Receiver Setup", "HDMI receiver", "Acquisition"),
    ("RGB/Component ADC Setup", "RGB and component ADC", "Acquisition"),
    ("Sample Rate Detection", "Sample rate detection", "Acquisition"),
    ("TW9912 Decoder Setup", "Composite and S-Video decoder", "Acquisition"),
    ("Audio Input Setup", "Audio input", "Acquisition"),
    ("OSD/Firmware", "OSD and firmware", "System"),
]

SOURCES: dict[str, dict[str, str]] = {
    "cruller": {
        "name": "Cruller settings map",
        "detail": "Recorded by stepping each menu item on an RT4K Pro, firmware 1.92",
        "url": "https://github.com/margaale/Cruller",
        "license": "GPL-3.0",
    },
    "webctl": {
        "name": "RetroTINK WebCtl schema",
        "detail": "Firmware 1.99.12 schema, checked on a 4K CE",
        "url": "https://github.com/cajunpanda/retrotink-skill",
        "license": "GPL-3.0",
    },
    "party-line": {
        "name": "party-line catalog",
        "detail": "Measured with peek and poke on an RT4K Pro, firmware 1.99.21 and 1.99.26",
        "url": "https://github.com/JudoChinX/party-line",
        "license": "MIT",
    },
    "retrotink-skill": {
        "name": "retrotink-skill notes",
        "detail": "Mask file path; checked against the 1,112 official profiles",
        "url": "https://github.com/cajunpanda/retrotink-skill",
        "license": "GPL-3.0",
    },
}


class ProfileError(ValueError):
    """Not a usable RT4K profile, or a value that cannot be written."""


# ---------------------------------------------------------------- file level


def crc16_xmodem(data: bytes | bytearray | memoryview) -> int:
    """CRC-16/XMODEM: polynomial 0x1021, initial value 0, no reflection."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass
class ProfileFile:
    """A parsed profile: header and body kept separately."""

    header: bytes
    body: bytearray

    @property
    def stored_crc(self) -> int:
        return self.header[CRC_OFFSET] | self.header[CRC_OFFSET + 1] << 8

    @property
    def crc_ok(self) -> bool:
        return self.stored_crc == crc16_xmodem(self.body)

    @property
    def size_ok(self) -> bool:
        return len(self.body) == BODY_SIZE

    def to_bytes(self) -> bytes:
        """The file again: the header as it came, with the body's CRC."""
        header = bytearray(self.header[:HEADER_SIZE])
        crc = crc16_xmodem(self.body)
        header[CRC_OFFSET] = crc & 0xFF
        header[CRC_OFFSET + 1] = crc >> 8
        return bytes(header) + bytes(self.body)


def parse_profile(data: bytes) -> ProfileFile:
    """Split a .rt4 file; raise ProfileError when it is not one."""
    if len(data) == 0:
        raise ProfileError(
            "The file is empty. Profile packs use empty .rt4 files as menu separators."
        )
    if len(data) <= HEADER_SIZE or not data.startswith(MAGIC):
        raise ProfileError("This is not a RetroTINK 4K profile (no 'RT4K Profile' header)")
    return ProfileFile(header=bytes(data[:HEADER_SIZE]), body=bytearray(data[HEADER_SIZE:]))


# ---------------------------------------------------------------- raw values


def _read_raw(body: bytes | bytearray, off: int, length: int, kind: str) -> float:
    chunk = bytes(body[off : off + length])
    if kind == "f32":
        return struct.unpack("<f", chunk)[0]
    return int.from_bytes(chunk, "little", signed=kind == "int")


def _write_raw(body: bytearray, off: int, length: int, kind: str, raw: float) -> None:
    if kind == "f32":
        body[off : off + 4] = struct.pack("<f", raw)
        return
    number = int(round(raw))
    if kind == "int":
        number = max(-(1 << (8 * length - 1)), min((1 << (8 * length - 1)) - 1, number))
    else:
        number = max(0, min((1 << (8 * length)) - 1, number))
    body[off : off + length] = number.to_bytes(length, "little", signed=kind == "int")


_NUMBER = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*[a-z%/]*(?:\s*\(.*\))?$", re.IGNORECASE)


def as_number(text: Any) -> float:
    """A value as the menu shows it, as a number ('+3', '1.5x', '+-100'); NaN if not one."""
    if isinstance(text, (int, float)):
        return float(text)
    clean = str(text).strip()
    if clean.startswith("+-"):
        clean = "-" + clean[2:]
    match = _NUMBER.match(clean)
    return float(match.group(1)) if match else math.nan


def _decimals(step: float | None) -> int:
    if step is None:
        return 0
    text = repr(float(step))
    if "e" in text:
        return 6
    frac = text.split(".")[1].rstrip("0")
    return len(frac)


def _to_precision(value: float, digits: int) -> float:
    return float(f"{value:.{digits}g}")


@dataclass(frozen=True)
class Fit:
    """raw = a * shown + b; raw is a little-endian int, uint or float32."""

    kind: str
    a: float
    b: float


def _fit_number(raw: dict[str, Any]) -> Fit | None:
    """Work out how a number is stored from the example values the map recorded."""
    if "fit" in raw:
        fit = raw["fit"]
        return Fit(fit["kind"], float(fit["a"]), float(fit["b"]))
    if raw.get("min") is None or not raw.get("bytes") or len(raw["bytes"]) != 1:
        return None
    length = raw["bytes"][0][1]
    points = []
    for shown, hexval in raw.get("values") or []:
        number = as_number(shown)
        if math.isnan(number) or not re.fullmatch(r"[0-9a-f]+", hexval) or len(hexval) != 2 * length:
            continue
        points.append((number, bytes.fromhex(hexval)))
    if len(points) < 2:
        return None
    low = min(points, key=lambda p: p[0])
    high = max(points, key=lambda p: p[0])
    if low[0] == high[0]:
        return None
    for kind in ("int", "uint", "f32") if length == 4 else ("int", "uint"):
        r1 = _read_raw(low[1], 0, length, kind)
        r2 = _read_raw(high[1], 0, length, kind)
        a = (r2 - r1) / (high[0] - low[0])
        if not a or not math.isfinite(a):
            continue
        b = r1 - a * low[0]
        if kind == "f32":
            # the RT4K's floats drift a little as it steps them
            a = _to_precision(a, 6)
            unit = raw["step"] * abs(a)
            b = round(b / unit) * unit
        ok = True
        for number, blob in points:
            stored = _read_raw(blob, 0, length, kind)
            tolerance = 1e-3 * max(1.0, abs(stored)) if kind == "f32" else 0.5
            if abs(a * number + b - stored) > tolerance:
                ok = False
                break
        if ok:
            return Fit(kind, a, b)
    return None


# ---------------------------------------------------------------- the map


@dataclass
class Setting:
    """One setting of the map."""

    id: str
    key: str
    menu: str
    group: str
    tab: str
    label: str
    heading: str | None
    section: str | None
    byte_ranges: list[tuple[int, int]]
    source: str
    type: str  # "list", "number", "text" or "raw"
    options: list[tuple[str, str]] = field(default_factory=list)
    parts: list[int] = field(default_factory=list)
    match: list[int] = field(default_factory=list)
    fit: Fit | None = None
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    unit: str | None = None
    zero_means: str | None = None
    per: str | None = None  # None, "mode" or "port"
    count: int = 1
    stride: int = 0
    srd: int | None = None
    when_raw: dict[str, Any] | None = None
    when: dict[str, Any] | None = None
    note: str | None = None
    asks: str | None = None
    readonly: bool = False
    hidden: bool = False
    raw: dict[str, Any] = field(default_factory=dict)

    def ranges_at(self, element: int = 0, slot: int = -1) -> list[tuple[int, int]]:
        """This setting's bytes for an input mode or audio port (element), or a detected rate (slot)."""
        by_rate = self.srd is not None and slot >= 0
        if not by_rate and (self.per is None or not element):
            return list(self.byte_ranges)
        first_off, first_len = self.byte_ranges[0]
        first = (self.srd + slot * self.stride if by_rate else first_off + element * self.stride, first_len)
        return [first, *self.byte_ranges[1:]]

    def describe(self) -> dict[str, Any]:
        """What the panel needs to show and edit it."""
        out: dict[str, Any] = {
            "id": self.id,
            "key": self.key,
            "group": self.group,
            "label": self.label,
            "heading": self.heading,
            "section": self.section,
            "type": self.type,
            "source": self.source,
            "per": self.per,
            "per_rate": self.srd is not None,
            "readonly": self.readonly or self.type == "raw",
            "offset": self.byte_ranges[0][0] if self.byte_ranges else None,
        }
        if self.type == "list":
            out["options"] = [label for label, _ in self.options]
        if self.type == "number":
            out.update(min=self.minimum, max=self.maximum, step=self.step, decimals=_decimals(self.step))
        if self.type == "text":
            out["max_length"] = MASK_PATH_SIZE - 1
        for name in ("unit", "zero_means", "note", "asks", "when"):
            value = getattr(self, name)
            if value:
                out[name] = value
        return out


def _menu_of(path: str) -> str:
    parts = [p.strip() for p in path.split("›")]
    if len(parts) == 1:
        return "Main Menu"
    return parts[-1]


def _key_of(menu: str, section: str | None, label: str) -> str:
    menu = menu.replace("•", "").removesuffix(" Setup")
    return " › ".join(p for p in (menu, section, label) if p)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower().replace("•", "")).strip("_")


class SettingsMap:
    """All mapped settings, with their codecs."""

    def __init__(self, raw_settings: Iterable[tuple[str, dict[str, Any]]]) -> None:
        group_of = {menu: (group, tab) for menu, group, tab in GROUPS}
        self.settings: list[Setting] = []
        taken: set[int] = set()
        keys: set[str] = set()
        rows = list(raw_settings)
        fits = [_fit_number(raw) for _, raw in rows]
        for index, (source, raw) in enumerate(rows):
            ranges = [(int(o), int(n)) for o, n in raw.get("bytes") or []]
            if not ranges:
                continue
            own = {o + k for o, n in ranges for k in range(n)}
            if source != "cruller" and own & taken:
                continue  # a later map never replaces what an earlier one says
            menu = _menu_of(raw["path"])
            group, tab = group_of.get(menu, (menu.replace("•", "").replace(" Setup", ""), "Other"))
            section = raw.get("section")
            key = _key_of(menu, section, raw["label"])
            if key in keys:
                key = _key_of(menu, raw.get("heading"), raw["label"])
            if key in keys:
                key = f"{key} @{ranges[0][0]}"
            keys.add(key)
            setting = Setting(
                id=_slug(key),
                key=key,
                menu=menu,
                group=group,
                tab=tab,
                label=raw["label"],
                heading=raw.get("heading"),
                section=section,
                byte_ranges=ranges,
                source=source,
                type="raw",
                unit=raw.get("unit"),
                zero_means=raw.get("zero_means"),
                note=raw.get("note"),
                asks=raw.get("asks"),
                readonly=bool(raw.get("readonly")),
                hidden=bool(raw.get("hidden")),
                when_raw=raw.get("when"),
                raw=raw,
            )
            each = raw.get("each")
            if each:
                setting.per = each["by"]
                setting.count = int(each["count"])
                setting.stride = int(each["stride"])
                setting.srd = each.get("srd")
            self._codec(setting, raw, index, rows, fits)
            self.settings.append(setting)
            taken |= own
        self.settings.append(
            Setting(
                id=MASK_ID,
                key="Processing/Effects › Mask › File",
                menu="Processing/Effects Setup",
                group=group_of["Processing/Effects Setup"][0],
                tab="Image",
                label="Mask file",
                heading="Mask",
                section="Mask",
                byte_ranges=[(MASK_PATH_OFFSET, MASK_PATH_SIZE)],
                source="retrotink-skill",
                type="text",
                note="Path of the mask bitmap under /mask on the SD card; empty for none",
            )
        )
        self.by_id = {s.id: s for s in self.settings}
        self.by_key = {s.key.lower(): s for s in self.settings}
        self._link_when()
        order = {menu: i for i, (menu, _, _) in enumerate(GROUPS)}
        self.groups: list[dict[str, Any]] = []
        seen: dict[str, dict[str, Any]] = {}
        for setting in sorted(
            (s for s in self.settings if not s.hidden),
            key=lambda s: order.get(s.menu, len(order)),
        ):
            group = seen.get(setting.group)
            if group is None:
                group = {"id": _slug(setting.group), "title": setting.group, "tab": setting.tab, "settings": []}
                seen[setting.group] = group
                self.groups.append(group)
            group["settings"].append(setting.id)
        # the mask file sits with the other mask settings
        effects = seen[group_of["Processing/Effects Setup"][0]]["settings"]
        effects.remove(MASK_ID)
        enable = next(
            (i for i, sid in enumerate(effects) if self.by_id[sid].heading == "Mask"), len(effects) - 1
        )
        effects.insert(enable + 1, MASK_ID)

    @staticmethod
    def _codec(
        setting: Setting,
        raw: dict[str, Any],
        index: int,
        rows: list[tuple[str, dict[str, Any]]],
        fits: list[Fit | None],
    ) -> None:
        fit = fits[index]
        if fit is None and raw.get("min") is not None and len(setting.byte_ranges) == 1:
            # a number with no examples of its own borrows the fit of one with the same
            # range and size in the same bytes, or on the same page
            def like(other: dict[str, Any]) -> bool:
                return (
                    other.get("min") == raw.get("min")
                    and other.get("max") == raw.get("max")
                    and other.get("step") == raw.get("step")
                    and other.get("bytes")
                    and other["bytes"][0][1] == raw["bytes"][0][1]
                )

            for how in (
                lambda o: o["bytes"][0][0] == raw["bytes"][0][0],
                lambda o: o["path"] == raw["path"] and o.get("section") == raw.get("section"),
            ):
                for k, (_, other) in enumerate(rows):
                    if fits[k] is not None and like(other) and how(other):
                        fit = fits[k]
                        break
                if fit is not None:
                    break
        if fit is not None:
            setting.type = "number"
            setting.fit = fit
            setting.minimum = raw.get("min")
            setting.maximum = raw.get("max")
            setting.step = raw.get("step")
            return
        values = raw.get("values") or []
        if values:
            setting.type = "list"
            setting.options = [(str(label), str(hexval)) for label, hexval in values]
            every = list(range(len(setting.byte_ranges)))
            own = [
                k
                for k, (off, length) in enumerate(setting.byte_ranges)
                if not (off < _DERIVED[1] and off + length > _DERIVED[0])
            ]
            setting.parts = own or every
            setting.match = list(raw.get("match") or setting.parts)

    def _link_when(self) -> None:
        for setting in self.settings:
            cond = setting.when_raw
            if not cond:
                continue
            path_menu = _menu_of(cond["path"]) if cond.get("path") else setting.menu
            target = next(
                (
                    s
                    for s in self.settings
                    if s.menu == path_menu
                    and s.label == cond["label"]
                    and (s.section or "") == (cond.get("section") or "")
                ),
                None,
            )
            if target is None:
                continue
            hide = cond.get("hide")
            setting.when = {
                "id": target.id,
                "label": target.label,
                "is": list(cond.get("is") or []),
                "hide": hide if isinstance(hide, (bool, list)) else False,
            }

    # ------------------------------------------------------------ values

    def find(self, name: str) -> Setting:
        """A setting by id, by key ('Scaling/Crop Setup › Top Trim') or by a unique label."""
        if name in self.by_id:
            return self.by_id[name]
        lower = name.strip().lower()
        if lower in self.by_key:
            return self.by_key[lower]
        hits = [s for s in self.settings if s.label.lower() == lower]
        if not hits:
            hits = [s for s in self.settings if lower in s.key.lower()]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise ProfileError(f"No setting is called {name!r}")
        raise ProfileError(
            f"{name!r} matches {len(hits)} settings: " + "; ".join(s.key for s in hits[:8])
        )

    def decode(self, setting: Setting, body: bytes | bytearray, element: int = 0, slot: int = -1) -> tuple[Any, str]:
        """The value held for a setting: (value, hex). Value is None when the map does not know the bytes."""
        ranges = setting.ranges_at(element, slot)
        hexes = [bytes(body[o : o + n]).hex() for o, n in ranges]
        joined = "|".join(hexes)
        if setting.type == "text":
            chunk = bytes(body[MASK_PATH_OFFSET : MASK_PATH_OFFSET + MASK_PATH_SIZE])
            end = chunk.find(b"\0")
            text = chunk[: end if end >= 0 else len(chunk)].decode("utf-8", errors="replace")
            return text, ""
        if setting.type == "number" and setting.fit:
            off, length = ranges[0]
            stored = _read_raw(body, off, length, setting.fit.kind)
            if setting.zero_means and stored == 0:
                return None, joined
            value = (stored - setting.fit.b) / setting.fit.a
            digits = _decimals(setting.step)
            value = round(value, digits)
            if digits == 0:
                value = int(value)
            return value, joined
        if setting.type == "list":
            mine = "|".join(hexes[k] for k in setting.match)
            for label, hexval in setting.options:
                parts = hexval.split("|")
                if "|".join(parts[k] for k in setting.match if k < len(parts)) == mine:
                    return label, joined
            return None, joined
        return None, joined

    def encode(
        self, setting: Setting, body: bytearray, value: Any, element: int = 0, slot: int = -1
    ) -> None:
        """Write a value into body; raise ProfileError when it cannot be written."""
        if setting.readonly or setting.type == "raw":
            raise ProfileError(f"{setting.key} is not decoded, so it cannot be changed")
        if setting.per is not None and not 0 <= element < setting.count:
            raise ProfileError(f"{setting.key}: there is no {setting.per} {element}")
        if slot >= 0 and (setting.srd is None or slot >= RATE_SLOTS):
            raise ProfileError(f"{setting.key} is not kept per detected rate")
        ranges = setting.ranges_at(element, slot)
        if setting.type == "text":
            text = "" if value is None else str(value).replace("\\", "/").strip()
            data = text.encode("utf-8")
            if len(data) >= MASK_PATH_SIZE:
                raise ProfileError("The mask path is too long")
            if "\0" in text:
                raise ProfileError("The mask path cannot hold a NUL character")
            body[MASK_PATH_OFFSET : MASK_PATH_OFFSET + MASK_PATH_SIZE] = data.ljust(MASK_PATH_SIZE, b"\0")
            return
        if setting.type == "number":
            fit = setting.fit
            assert fit is not None
            off, length = ranges[0]
            if setting.zero_means and (value is None or str(value).strip() == ""):
                body[off : off + length] = bytes(length)
                return
            number = as_number(value)
            if math.isnan(number):
                raise ProfileError(f"{setting.key}: {value!r} is not a number")
            # The map's range is what the menu reached on the firmware it was recorded on;
            # official profiles hold values past it, so only what the bytes can store is enforced.
            if fit.kind == "f32" and setting.step and setting.minimum is not None:
                steps = round((number - setting.minimum) / setting.step)
                number = round(setting.minimum + steps * setting.step, _decimals(setting.step))
            stored = fit.a * number + fit.b
            if fit.kind != "f32":
                stored = round(stored)
                low, high = (
                    (-(1 << (8 * length - 1)), (1 << (8 * length - 1)) - 1)
                    if fit.kind == "int"
                    else (0, (1 << (8 * length)) - 1)
                )
                if not low <= stored <= high:
                    raise ProfileError(f"{setting.key}: {value} cannot be stored in this setting")
                if setting.zero_means and stored == 0:
                    raise ProfileError(f"{setting.key}: {value} is kept as '{setting.zero_means}'")
            elif not math.isfinite(stored):
                raise ProfileError(f"{setting.key}: {value} is not a usable number")
            _write_raw(body, off, length, fit.kind, stored)
            return
        if setting.type == "list":
            for label, hexval in setting.options:
                if label == value:
                    parts = hexval.split("|")
                    for k in setting.parts:
                        off, length = ranges[k]
                        blob = bytes.fromhex(parts[k])[:length]
                        body[off : off + len(blob)] = blob
                    return
            raise ProfileError(
                f"{setting.key}: {value!r} is not one of " + ", ".join(l for l, _ in setting.options)
            )
        raise ProfileError(f"{setting.key} cannot be changed")

    def modes_used(self, body: bytes | bytearray) -> list[int]:
        """Input modes the profile has any per-mode setting for (non-zero bytes)."""
        found: set[int] = set()
        for setting in self.settings:
            if setting.per != "mode":
                continue
            for mode in range(setting.count):
                if mode in found:
                    continue
                off, length = setting.ranges_at(mode)[0]
                if any(body[off : off + length]):
                    found.add(mode)
        return sorted(found)

    def slots_used(self, body: bytes | bytearray) -> list[int]:
        """Detected-rate slots the profile has settings for."""
        found: set[int] = set()
        for setting in self.settings:
            if setting.srd is None:
                continue
            for slot in range(RATE_SLOTS):
                off, length = setting.ranges_at(0, slot)[0]
                if any(body[off : off + length]):
                    found.add(slot)
        return sorted(found)

    # ------------------------------------------------------------ documents

    def schema(self) -> dict[str, Any]:
        """The parts of the map the panel needs once."""
        return {
            "settings": [s.describe() for s in self.settings if not s.hidden],
            "groups": self.groups,
            "mode_names": {str(k): v for k, v in sorted(MODE_NAMES.items())},
            "rate_names": [rate_name(k) for k in range(RATE_SLOTS)],
            "sources": SOURCES,
        }

    def values(self, body: bytes | bytearray) -> dict[str, Any]:
        """Every value in a body, in the shape the panel reads."""
        out: dict[str, Any] = {}
        rates: dict[str, Any] = {}
        for setting in self.settings:
            if setting.hidden:
                continue
            if setting.per is None:
                out[setting.id] = list(self.decode(setting, body))
            else:
                out[setting.id] = [list(self.decode(setting, body, k)) for k in range(setting.count)]
            if setting.srd is not None:
                rates[setting.id] = [list(self.decode(setting, body, 0, k)) for k in range(RATE_SLOTS)]
        return {"values": out, "rate_values": rates}

    def apply_edits(self, body: bytearray, edits: Iterable[dict[str, Any]]) -> list[str]:
        """Apply edits ({id, value, element?, slot?}); return what changed, for logs."""
        done = []
        for edit in edits:
            setting = self.find(str(edit["id"]))
            element = int(edit.get("element") or 0)
            slot = int(edit["slot"]) if edit.get("slot") is not None else -1
            self.encode(setting, body, edit.get("value"), element, slot)
            where = ""
            if setting.per == "mode":
                where = f" [{mode_name(element)}]"
            elif setting.per == "port":
                where = f" [audio port {element}]"
            if slot >= 0:
                where += f" [{rate_name(slot)}]"
            done.append(f"{setting.key}{where} = {edit.get('value')}")
        return done


def mode_name(mode: int) -> str:
    name = MODE_NAMES.get(mode)
    return f"Mode {mode}: {name}" if name else f"Mode {mode}"


def rate_name(slot: int) -> str:
    divisor = slot & 7
    if divisor >= len(_RATE_DIVISORS):
        return f"Slot {slot}"
    return f"{_RATE_GROUPS[slot >> 3]} 1/{_RATE_DIVISORS[divisor]}"


def _load_json(name: str) -> dict[str, Any]:
    return json.loads((_MAP_DIR / name).read_text(encoding="utf-8"))


def load_settings_map() -> SettingsMap:
    """Read the maps (blocking: call from an executor). A map file that is missing is skipped."""
    rows: list[tuple[str, dict[str, Any]]] = []
    if (_MAP_DIR / "cruller_rt4k_settings.json").exists():
        cruller = _load_json("cruller_rt4k_settings.json")
        maps = sorted(
            cruller["maps"],
            key=lambda m: tuple(int(x) for x in re.findall(r"\d+", m["firmware"])),
            reverse=True,
        )
        base = maps[0]
        if int(base.get("size", BODY_SIZE)) != BODY_SIZE or int(base.get("ver", STRUCT_VERSION)) != STRUCT_VERSION:
            raise ProfileError("The bundled settings map is for a different settings layout")
        rows += [("cruller", s) for s in base["settings"]]
    for name, source in (("webctl_overlay.json", "webctl"), ("party_line_additions.json", "party-line")):
        if (_MAP_DIR / name).exists():
            rows += [(source, s) for s in _load_json(name)["settings"]]
    return SettingsMap(rows)


def profile_document(settings_map: SettingsMap, data: bytes) -> dict[str, Any]:
    """Everything the panel shows about one profile file."""
    profile = parse_profile(data)
    body = profile.body
    doc: dict[str, Any] = {
        "size": len(data),
        "body_size": len(body),
        "expected_body_size": BODY_SIZE,
        "struct_version": STRUCT_VERSION,
        "crc_ok": profile.crc_ok,
        "crc": f"{profile.stored_crc:04x}",
        "editable": profile.size_ok,
    }
    saved_on = settings_map.by_key.get("profiles › saved on device")
    if saved_on is not None and profile.size_ok:
        off, length = saved_on.byte_ranges[0]
        doc["saved_on_device"] = bytes(body[off : off + length]).hex()
    if not profile.size_ok:
        return doc
    doc["modes_used"] = settings_map.modes_used(body)
    doc["slots_used"] = settings_map.slots_used(body)
    doc.update(settings_map.values(body))
    return doc


def edit_profile(settings_map: SettingsMap, data: bytes, edits: list[dict[str, Any]]) -> tuple[bytes, list[str]]:
    """Apply edits to a profile file and return the new file with a fresh CRC."""
    profile = parse_profile(data)
    if not profile.size_ok:
        raise ProfileError(
            f"The settings block is {len(profile.body)} bytes; this editor knows the "
            f"{BODY_SIZE}-byte layout (settings version {STRUCT_VERSION}) only"
        )
    changes = settings_map.apply_edits(profile.body, edits)
    return profile.to_bytes(), changes
