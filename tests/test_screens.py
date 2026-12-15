"""STAT's status pages and DIAG's console, read off the simulated RT4K's screen."""

from __future__ import annotations

from typing import Any

import pkgstub  # noqa: F401
from fake_rt4k import FakeRT4K
from rt4k.client import RT4KClient
from rt4k.osd import Plane
from rt4k.screens import page_key, parse_console, parse_status, read_screens
from sim_link import SimLink

FIELDS = {"rows": "32", "stride": "64", "width": "40", "cells": "2048"}


async def make(**kwargs: Any) -> tuple[RT4KClient, FakeRT4K]:
    fake = FakeRT4K(baud=115200, **kwargs)
    link = SimLink(fake, baudrate=fake.baud)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    return client, fake


async def no_wait(_seconds: float) -> None:
    return None


def plane_of(fake: FakeRT4K) -> Plane:
    return Plane.from_transfer(FIELDS, fake.menu.menu_plane())


async def test_reads_three_pages_and_the_console() -> None:
    client, fake = await make()
    try:
        steps: list[str] = []
        capture = await read_screens(client, progress=steps.append, settle=0.01)
    finally:
        await fake.stop()
    assert [(page.source, page.number) for page in capture.pages] == [
        ("stat", 1),
        ("stat", 2),
        ("stat", 3),
        ("diag", None),
    ]
    # STAT opens the status screen, Right turns its pages, STAT closes it
    assert capture.presses == ["stat", "right", "right", "stat", "diag", "diag"]
    assert capture.closed and not capture.notes
    assert fake.menu.screen is None and not fake.menu.open
    first = capture.pages[0].as_dict()
    assert first["title"] == "System Status"
    assert first["sections"][0]["heading"] == "Video Source"
    assert first["sections"][0]["rows"][0] == {"label": "Source", "value": "HDMI", "tone": "green"}
    third = capture.pages[2].as_dict()
    edid = next(s for s in third["sections"] if s["heading"] == "Sink EDID")
    assert edid["rows"][0]["text"] == "00 FF FF FF FF FF FF 00"
    console = capture.pages[3].as_dict()["sections"][0]["rows"]
    assert console[0] == {
        "text": "[MCU] Powering Up",
        "tone": "white",
        "tag": "MCU",
        "message": "Powering Up",
    }
    # the console lists what was just pressed
    assert any(row["text"] == "[COM] Serial Remote: diag" for row in console)
    assert steps[0] == "Closing the menu" and "Status page 3" in steps
    assert "Status page 4" not in steps and "Closing the status screen" in steps
    assert capture.pages[0].plane_dict()["rows"] == 32


async def test_closes_an_open_menu_first() -> None:
    client, fake = await make()
    try:
        fake.menu.press("menu")
        fake.menu.press("down")
        fake.menu.press("down")
        fake.menu.press("down")
        fake.menu.press("down")
        fake.menu.press("down")
        fake.menu.press("ok")  # Save Current Profile's dialog
        assert len(fake.menu.stack) == 2
        capture = await read_screens(client, settle=0.01)
    finally:
        await fake.stop()
    assert capture.presses[:2] == ["back", "back"]
    assert [page.number for page in capture.pages if page.source == "stat"] == [1, 2, 3]
    assert not fake.menu.open and fake.menu.screen is None


async def test_stat_that_opens_and_closes() -> None:
    client, fake = await make()
    fake.menu.stat_mode = "toggle"
    try:
        capture = await read_screens(client, settle=0.01)
    finally:
        await fake.stop()
    assert [(page.source, page.number) for page in capture.pages] == [("stat", 1), ("diag", None)]
    assert capture.presses == ["stat", "right", "down", "stat", "diag", "diag"]
    assert capture.closed
    assert capture.notes == [
        "Only 1 of the 3 status pages came up: Right, Down and STAT did not turn the page."
    ]
    assert fake.menu.screen is None


async def test_stat_that_steps_through_the_pages() -> None:
    client, fake = await make()
    fake.menu.stat_mode = "cycle"
    try:
        capture = await read_screens(client, settle=0.01)
    finally:
        await fake.stop()
    assert [page.number for page in capture.pages if page.source == "stat"] == [1, 2, 3]
    assert capture.presses == ["stat", "right", "down", "stat", "stat", "stat", "diag", "diag"]
    assert capture.closed and not capture.notes
    assert fake.menu.screen is None


async def test_pages_that_turn_with_down() -> None:
    client, fake = await make()
    fake.menu.page_keys = ("up", "down")
    try:
        capture = await read_screens(client, settle=0.01)
    finally:
        await fake.stop()
    assert [page.number for page in capture.pages if page.source == "stat"] == [1, 2, 3]
    assert capture.presses == ["stat", "right", "down", "down", "stat", "diag", "diag"]
    assert capture.closed and not capture.notes


class SlowScreen:
    """The client, except that the first look after an arrow still shows the page before."""

    def __init__(self, client: RT4KClient) -> None:
        self.client = client
        self.last: Any = None
        self.stale = False

    async def press(self, key: str) -> None:
        await self.client.press(key)
        self.stale = key == "right"

    async def read_plane(self, which: str = "osd") -> Any:
        if self.stale and self.last is not None:
            self.stale = False
            return self.last
        self.last = await self.client.read_plane(which)
        return self.last

    async def query_version(self, **kwargs: Any) -> Any:
        return await self.client.query_version(**kwargs)


async def test_waits_for_a_page_drawn_late() -> None:
    client, fake = await make()
    try:
        capture = await read_screens(SlowScreen(client), settle=0.01)
    finally:
        await fake.stop()
    assert [page.number for page in capture.pages if page.source == "stat"] == [1, 2, 3]
    assert capture.presses == ["stat", "right", "right", "stat", "diag", "diag"]
    assert capture.closed and not capture.notes


async def test_debug_osd_keeps_a_page_up() -> None:
    client, fake = await make()
    fake.menu.debug_osd = 2
    try:
        capture = await read_screens(client, settle=0.01)
    finally:
        await fake.stop()
    assert capture.presses == ["back"] * 6
    assert [(page.source, page.number) for page in capture.pages] == [("stat", 2)]
    assert not capture.closed and "Enable Debug OSD" in capture.notes[0]
    assert "stat" not in fake.pressed and "diag" not in fake.pressed


async def test_standby_answers_nothing() -> None:
    client, fake = await make()
    fake.asleep = True
    try:
        try:
            await read_screens(client, settle=0.01)
        except Exception as err:  # noqa: BLE001
            failure = err
        else:
            failure = None
    finally:
        await fake.stop()
    assert type(failure).__name__ == "RT4KNoResponse"


def test_pages_tell_apart_by_labels_not_values() -> None:
    fake = FakeRT4K()
    fake.menu.press("stat")
    first = parse_status(plane_of(fake))
    fake.started_at -= 3725  # an hour on: uptime, load and loop time change
    again = parse_status(plane_of(fake))
    assert first != again
    assert page_key(first) == page_key(again)
    fake.menu.press("stat")
    assert page_key(parse_status(plane_of(fake))) != page_key(first)


def test_console_with_a_title_and_long_lines() -> None:
    fake = FakeRT4K()
    fake.note("[HDMI TX] Sink 3840x2160p60, scrambling on, TMDS ratio 1/40")
    fake.menu.press("diag")
    parsed = parse_console(plane_of(fake))
    last = parsed["sections"][0]["rows"][-1]
    # the line runs past the menu's 40 columns: all of it is read
    assert last["message"].endswith("scrambling on, TMDS ratio 1/40")
    assert parsed["title"] is None
