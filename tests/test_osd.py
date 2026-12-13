"""The on-screen menu: reading the planes and the font, and making rows of them."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path

import pytest

import pkgstub  # noqa: F401
from fake_menu import BLACK, BOX, BRANCH, END, GREEN, GREY, LIGHT, WHITE
from fake_rt4k import FakeRT4K
from rt4k_hd15.client import RT4KClient, RT4KUnsupported
from rt4k_hd15.osd import (
    PRIVATE_BASE,
    Plane,
    char_of,
    font_dict,
    looks_like_message_copy,
    parse_menu,
    parse_message,
    parse_state_line,
    tone,
)
from rt4k_hd15.rtl1 import Frame
from sim_link import SimLink

PARTY_LINE_FIXTURES = Path("/tmp/rt4k/repos/JudoChinX_party-line/tests/fixtures")
MENU_FIELDS = {"rows": "32", "stride": "64", "width": "40", "cells": "2048"}
MESSAGE_FIELDS = {"rows": "4", "cols": "32", "stride": "64", "cells": "2048"}


def menu_of(unit: FakeRT4K) -> dict | None:
    return parse_menu(Plane.from_transfer(MENU_FIELDS, unit.menu.menu_plane()))


def press(unit: FakeRT4K, *keys: str) -> None:
    for key in keys:
        unit.menu.press(key)


def plane_from_rows(rows: list[list[tuple[str | int, int]]]) -> Plane:
    """A menu plane from rows of (text or code, color) pieces, bottom-anchored."""
    codes = bytearray(2048)
    colours = bytearray(2048)
    first = 32 - len(rows)
    for i, pieces in enumerate(rows):
        x = 0
        for piece, colour in pieces:
            items = [piece] if isinstance(piece, int) else [ord(c) for c in piece]
            for code in items:
                codes[(first + i) * 64 + x] = code
                colours[(first + i) * 64 + x] = colour
                x += 1
    return Plane.from_transfer(MENU_FIELDS, bytes(codes + colours))


# ---------------------------------------------------------------- pieces


def test_tones() -> None:
    assert tone(0x0C) == "green"  # the color of the recorded "Profile Loaded"
    assert tone(0x08) == "green"
    assert tone(0x3F) == "white"
    assert tone(0x2A) == "grey"
    assert tone(0x00) == "black"
    assert tone(0x30) == "red"
    assert tone(0x03) == "blue"
    assert tone(0x0F) == "cyan"
    assert tone(0x3C) == "yellow"
    assert tone(0x33) == "magenta"
    assert tone(0x34) == "red"  # red 3, green 1
    assert tone(0x7C) == "yellow"  # the background bits don't count


def test_characters() -> None:
    assert char_of(ord("A")) == "A"
    assert char_of(0) == " "
    assert char_of(0xAE) == chr(PRIVATE_BASE + 0xAE)
    assert char_of(0x05) == chr(PRIVATE_BASE + 0x05)


def test_state_line() -> None:
    # recorded from an RT4K Pro on 1.99.21 (party-line's text08-osd2)
    state = parse_state_line("osd2 on=0 osk=0 rows=4 cols=32 stride=64")
    assert state == {"on": 0, "osk": 0, "rows": 4, "cols": 32, "stride": 64}
    assert parse_state_line("osd2 ready on=1 osk=0 rows=4") is None
    assert parse_state_line("input=0 HDMI") is None


def test_plane_checks() -> None:
    with pytest.raises(ValueError):
        Plane.from_transfer(MENU_FIELDS, bytes(100))
    with pytest.raises(ValueError):
        Plane.from_transfer({"rows": "32", "stride": "10", "width": "40"}, bytes(4096))
    plane = Plane.from_transfer(MENU_FIELDS, bytes(4096))
    assert plane.extent() is None
    assert parse_menu(plane) is None
    raw = plane.as_dict()
    assert raw["rows"] == 32 and len(base64.b64decode(raw["data"])) == 4096


def test_font_checks() -> None:
    font = font_dict({"size": "4096", "glyphs": "256", "w": "8", "h": "16"}, bytes(4096))
    assert font["width"] == 8 and len(base64.b64decode(font["data"])) == 4096
    with pytest.raises(ValueError):
        font_dict({"w": "8", "h": "8"}, bytes(2048))


# ---------------------------------------------------------------- the simulated menus


def test_closed_menu_is_no_menu() -> None:
    unit = FakeRT4K()
    assert menu_of(unit) is None
    unit.profile_loaded("/profile/DV1/MENU.rt4")
    # the copy of the message left in the menu plane is not a menu
    plane = Plane.from_transfer(MENU_FIELDS, unit.menu.menu_plane())
    assert looks_like_message_copy(plane)
    assert parse_menu(plane) is None


def test_main_menu() -> None:
    unit = FakeRT4K(input_number=12, output_mode=2)
    unit.loaded_profile = "/profile/Consoles/SNES 240p.rt4"
    press(unit, "menu")
    menu = menu_of(unit)
    assert menu is not None
    assert menu["title"] == "RetroTINK-4K Pro Main Menu"
    assert menu["footer"] == ["Profile: SNES 240p", "v1.99.28, Mode: No Signal"]
    rows = menu["rows"]
    first = rows[0]
    assert first["kind"] == "item" and first["selected"]
    assert (first["label"], first["value"], first["value_tone"]) == (
        "Input Source",
        "SCART RGBS",
        "green",
    )
    assert menu["selected"] == 0
    assert rows[1]["label"] == f"HDMI{chr(PRIVATE_BASE + 0xAE)} Output"
    assert rows[1]["value"] == "1080p60"
    kinds = [row["kind"] for row in rows]
    assert kinds.count("gap") == 4
    group = next(row for row in rows if row.get("label") == "Scaling Controls")
    assert group["kind"] == "heading"
    members = rows[rows.index(group) + 1 : rows.index(group) + 4]
    assert [row["label"] for row in members] == ["Aspect Ratio", "Scaling Mode", "Vertical Pan"]
    assert all(row["child"] and row["kind"] == "item" for row in members)
    assert members[2]["disabled"] and members[2]["value"] == "N/A"
    help_row = rows[-1]
    assert help_row["kind"] == "text"
    assert help_row["label"] == (
        "Press Enter to choose your input source - the port your console is plugged into."
    )
    assert ("Enter", "cyan") in [(span["text"].strip(), span["tone"]) for span in help_row["spans"]]


def test_selection_follows_the_remote() -> None:
    unit = FakeRT4K()
    press(unit, "menu", "down", "down", "down", "down", "down")
    menu = menu_of(unit)
    assert menu is not None
    selected = menu["rows"][menu["selected"]]
    # a group's own row can be chosen; it opens the group's page
    assert selected["label"] == "Scaling Controls" and selected["kind"] == "heading"
    press(unit, "ok")
    menu = menu_of(unit)
    assert menu is not None and menu["title"] == "Scaling/Crop Setup"


def test_scaling_page() -> None:
    unit = FakeRT4K()
    press(unit, "menu", "down", "down", "down", "down", "down", "ok", "right")
    menu = menu_of(unit)
    assert menu is not None
    rows = {row.get("label"): row for row in menu["rows"]}
    headings = [row["label"] for row in menu["rows"] if row["kind"] == "heading"]
    assert headings == ["Input Crop", "Auto Crop", "Scaler", "Masking Color"]
    assert rows["Top Trim"]["selected"] and rows["Top Trim"]["value"] == "+6"
    assert rows["Vert. Pre-Scale"]["value_tone"] == "red"
    assert rows["Vertical Only"]["action"] and rows["Vertical Only"]["value"] == "<Start>"
    assert rows["Aspect Correction"]["disabled"]
    assert rows["Blue"]["value_tone"] == "blue"
    assert all(row["child"] for row in menu["rows"] if row["kind"] == "item")


def test_dialog() -> None:
    unit = FakeRT4K()
    press(unit, "menu", "down", "down", "down", "down", "ok")
    menu = menu_of(unit)
    assert menu is not None and menu["title"] == "Save Current Profile"
    buttons = menu["rows"][-1]
    assert buttons["kind"] == "buttons"
    assert buttons["buttons"] == [
        {"text": "Cancel", "selected": True},
        {"text": "Save", "selected": False},
    ]
    press(unit, "right", "ok")
    message = parse_message(Plane.from_transfer(MESSAGE_FIELDS, unit.menu.message_plane()))
    assert message is not None
    assert message["text"] == ["Profile Saved"] and message["tone"] == "green"


def test_monochrome_selected_row() -> None:
    """A selected row drawn in one color still splits into label and value."""
    plane = plane_from_rows(
        [
            [("Settings", WHITE)],
            [],
            [(" ", LIGHT), (BOX, LIGHT), ("  Top Trim:          +5" + " " * 15, LIGHT | BLACK)],
            [(" ", 0), (BOX, WHITE), (" ", 0), ("Mode:", WHITE), ("     ", 0), ("Fit", GREEN)],
            [],
            [("Profile: x" + " " * 30, LIGHT)],
        ]
    )
    menu = parse_menu(plane)
    assert menu is not None
    assert menu["title"] == "Settings"
    assert menu["footer"] == ["Profile: x"]
    first = menu["rows"][0]
    assert first["selected"] and (first["label"], first["value"]) == ("Top Trim", "+5")
    assert menu["rows"][1]["value"] == "Fit"


def test_tree_markers_need_not_be_known() -> None:
    """Groups are found by markers changing, whatever codes the font uses."""
    plane = plane_from_rows(
        [
            [("Page", WHITE)],
            [],
            [(" ", 0), (7, WHITE), (" Group", WHITE)],
            [(" ", 0), (9, WHITE), (" One:", WHITE), ("   ", 0), ("1", GREEN)],
            [(" ", 0), (10, WHITE), (" Two:", WHITE), ("   ", 0), ("2", GREY)],
            [(" ", 0), (7, WHITE), (" Alone", WHITE)],
        ]
    )
    menu = parse_menu(plane)
    assert menu is not None
    kinds = [(row["kind"], row.get("child", False)) for row in menu["rows"]]
    assert kinds == [("heading", False), ("item", True), ("item", True), ("item", False)]
    assert menu["rows"][2]["disabled"]


def test_message_plane_copy_and_compare() -> None:
    unit = FakeRT4K()
    unit.profile_loaded("/profile/Consoles/SNES 240p.rt4")
    message = Plane.from_transfer(MESSAGE_FIELDS, unit.menu.message_plane())
    menu_plane = Plane.from_transfer(MENU_FIELDS, unit.menu.menu_plane())
    assert menu_plane.same_content(message)
    parsed = parse_message(message)
    assert parsed is not None and parsed["text"] == ["Profile Loaded", "SNES 240p"]
    assert parse_message(Plane.from_transfer(MESSAGE_FIELDS, bytes(4096))) is None


# ---------------------------------------------------------------- over the line


async def make(**kwargs) -> tuple[RT4KClient, FakeRT4K]:
    fake = FakeRT4K(**kwargs)
    link = SimLink(fake, baudrate=fake.baud)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    return client, fake


async def test_read_planes_and_font() -> None:
    client, fake = await make(baud=115200)
    try:
        fake.menu.press("menu")
        fields, data = await client.read_plane("osd")
        assert fields["rows"] == "32" and len(data) == 4096
        menu = parse_menu(Plane.from_transfer(fields, data))
        assert menu is not None and menu["title"].endswith("Main Menu")
        assert (await client.osd2_state())["on"] == 0
        assert await client.read_plane("osd2") is None
        fake.profile_loaded("/profile/x.rt4")
        assert (await client.osd2_state())["on"] == 1
        result = await client.read_plane("osd2")
        assert result is not None
        message = parse_message(Plane.from_transfer(*result))
        assert message is not None and message["text"][0] == "Profile Loaded"
        fields, font = await client.read_font()
        assert font_dict(fields, font)["glyphs"] == 256
        # the line is still in step: a plain command after three transfers
        assert (await client.query_version()).firmware == "1.99.28"
        assert fake.stats["acks_received"] >= 9
    finally:
        await fake.stop()


async def test_firmware_without_osd() -> None:
    client, fake = await make(baud=115200, supports_osd=False)
    try:
        with pytest.raises(RT4KUnsupported):
            await client.read_plane("osd")
        with pytest.raises(RT4KUnsupported):
            await client.osd2_state()
    finally:
        await fake.stop()


@pytest.mark.skipif(not PARTY_LINE_FIXTURES.exists(), reason="party-line captures not present")
async def test_real_osd_capture() -> None:
    """`osd -a` recorded from an RT4K Pro on 1.99.21 (party-line): read and made into rows."""
    raw = (PARTY_LINE_FIXTURES / "osd-acked-1M.raw").read_bytes()
    reply = raw[raw.index(b"[COM] osd ready") :]

    class ReplayLink:
        baudrate = 1000000

        def __init__(self) -> None:
            self.client: RT4KClient | None = None
            self.sent = False
            self.acks: list[Frame] = []

        def write(self, data: bytes) -> None:
            if not self.sent and data.startswith(b"osd -a"):
                self.sent = True
                asyncio.get_running_loop().call_soon(self.client.data_received, reply)

        async def set_baudrate(self, baudrate: int) -> None:
            pass

    link = ReplayLink()
    client = RT4KClient(link)
    link.client = client
    fields, data = await client.read_plane("osd")
    assert fields["nonce"] == "0xBFAD" and fields["width"] == "40"
    plane = Plane.from_transfer(fields, data)
    # the menu was closed: what the plane holds is the copy of "Profile Loaded"
    assert parse_menu(plane) is None
    message = parse_message(plane)
    assert message is not None
    assert message["text"] == ["Profile Loaded", "MENU"] and message["tone"] == "green"


def test_fake_markers() -> None:
    """The simulated font's codes are the ones fake_menu draws with."""
    assert {BOX, BRANCH, END} <= set(range(0x80, 0x84))
