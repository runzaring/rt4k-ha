"""The menu mirror: what the panel gets while it follows the RT4K's screen."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pkgstub  # noqa: F401
from fake_rt4k import FakeRT4K
from rt4k.client import RT4KClient, RT4KNoResponse
from rt4k.control import ON, STANDBY, LiveState
from rt4k.mirror import RT4KMirror
from sim_link import SimLink


class StubManager:
    """The parts of RT4KManager the mirror uses, around one simulated RT4K."""

    def __init__(self, client: RT4KClient) -> None:
        self.client = client
        self.hass = None
        self.entry = SimpleNamespace(async_create_background_task=self._task)
        self.closing = False
        self.live: LiveState | None = None
        self.version = SimpleNamespace(firmware="1.99.28")
        self.state = "ready"
        self.detail = ""
        self.lock = asyncio.Lock()
        self.powers: list[str] = []
        self.reads = 0
        self.checks = 0
        # the rt4k ESPHome component; without one, the serial port tells power
        self.component = SimpleNamespace(usable=False)

    @staticmethod
    def _task(hass: Any, coro: Any, name: str) -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(coro, name=name)

    async def async_mirror_read(self, op: Any) -> Any:
        if self.lock.locked():
            return None
        async with self.lock:
            self.reads += 1
            return await op(self.client)

    async def async_check_power(self) -> str | None:
        if self.lock.locked():
            return None
        async with self.lock:
            self.checks += 1
            try:
                await self.client.query_version(first=0.5)
            except RT4KNoResponse:
                power = STANDBY
            else:
                power = ON
        self.publish_power(power)
        return power

    def publish_power(self, power: str) -> None:
        if self.component.usable:
            return
        if self.live is None or self.live.power != power:
            self.powers.append(power)
            self.live = LiveState(power=power)


async def make(**kwargs: Any) -> tuple[RT4KMirror, StubManager, FakeRT4K]:
    fake = FakeRT4K(baud=115200, **kwargs)
    link = SimLink(fake, baudrate=fake.baud)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    manager = StubManager(client)
    return RT4KMirror(manager), manager, fake  # type: ignore[arg-type]


class Watcher:
    def __init__(self, mirror: RT4KMirror) -> None:
        self.events: list[dict[str, Any]] = []
        self.unwatch = mirror.watch(self.events.append)

    async def screen(self, test: Any, timeout: float = 8.0, since: int = 0) -> dict[str, Any]:
        """The first screen sent (from event number since on) for which test is true."""
        async with asyncio.timeout(timeout):
            while True:
                for event in self.events[since:]:
                    if event["type"] == "screen" and test(event):
                        return event
                await asyncio.sleep(0.02)


async def test_follows_the_menu() -> None:
    mirror, manager, fake = await make()
    try:
        watcher = Watcher(mirror)
        # the current screen comes at once, before anything is read
        assert watcher.events[0] == {"type": "screen", "power": None, "menu": None}
        closed = await watcher.screen(lambda e: e["power"] == ON)
        assert closed["menu"] is None and closed["note"] is None
        assert closed["planes"]["menu"]["width"] == 40
        fonts = [event for event in watcher.events if event["type"] == "font"]
        assert len(fonts) == 1 and fonts[0]["font"]["glyphs"] == 256

        fake.menu.press("menu")
        mirror.poke()
        opened = await watcher.screen(lambda e: e.get("menu") is not None)
        assert opened["menu"]["title"] == "RetroTINK-4K Pro Main Menu"
        assert opened["menu"]["rows"][opened["menu"]["selected"]]["label"] == "Input Source"

        fake.menu.press("down")
        mirror.poke()
        moved = await watcher.screen(
            lambda e: e.get("menu") is not None
            and e["menu"]["rows"][e["menu"]["selected"]]["label"].startswith("HDMI")
        )
        assert moved["at"] >= opened["at"]

        # a press that changed nothing still gets its answer, the same screen
        # again; after that, looks that find nothing new send nothing
        count = len(watcher.events)
        pressed = mirror.poke()
        answer = await watcher.screen(lambda e: e.get("answers", 0) >= pressed, since=count)
        assert answer["menu"] == moved["menu"]
        assert moved["answers"] < pressed
        count = len(watcher.events)
        reads = manager.reads
        while manager.reads < reads + 2:
            await asyncio.sleep(0.05)
        assert len(watcher.events) == count

        # a second panel gets the font and the screen as they are
        second: list[dict[str, Any]] = []
        unwatch_second = mirror.watch(second.append)
        assert [event["type"] for event in second] == ["font", "screen"]
        assert second[1]["menu"]["title"] == "RetroTINK-4K Pro Main Menu"
        unwatch_second()

        watcher.unwatch()
        await asyncio.sleep(0.2)
        assert not mirror.watched
        reads = manager.reads
        await asyncio.sleep(1.5)
        assert manager.reads == reads  # nobody looks: nothing is read
    finally:
        await mirror.async_stop()
        await fake.stop()


async def test_message_after_a_button() -> None:
    mirror, _manager, fake = await make()
    try:
        watcher = Watcher(mirror)
        await watcher.screen(lambda e: e["power"] == ON)
        fake.profile_loaded("/profile/Consoles/SNES 240p.rt4")
        mirror.poke()
        shown = await watcher.screen(lambda e: e.get("message") is not None)
        assert shown["message"]["text"][0] == "Profile Loaded"
        assert shown["message"]["tone"] == "green"
        assert shown["planes"]["message"]["width"] == 32
    finally:
        watcher.unwatch()
        await mirror.async_stop()
        await fake.stop()


async def test_busy_then_back() -> None:
    mirror, manager, fake = await make()
    try:
        fake.menu.press("menu")
        watcher = Watcher(mirror)
        await watcher.screen(lambda e: e.get("menu") is not None)
        # a transfer holds the port
        await manager.lock.acquire()
        manager.state, manager.detail = "busy", "Uploading x.rt4"
        mirror.poke()
        busy = await watcher.screen(lambda e: e.get("note") == "busy")
        assert busy["detail"] == "Uploading x.rt4"
        assert busy["menu"] is not None  # the last screen stays, marked as waiting
        since = len(watcher.events)
        manager.state, manager.detail = "ready", ""
        manager.lock.release()
        back = await watcher.screen(lambda e: e.get("note") is None, since=since)
        assert back["menu"]["title"] == "RetroTINK-4K Pro Main Menu"
    finally:
        watcher.unwatch()
        await mirror.async_stop()
        await fake.stop()


async def test_firmware_without_osd() -> None:
    mirror, _manager, fake = await make(supports_osd=False)
    try:
        watcher = Watcher(mirror)
        unsupported = await watcher.screen(lambda e: e.get("note") == "unsupported")
        assert unsupported["menu"] is None
        assert not [event for event in watcher.events if event["type"] == "font"]
    finally:
        watcher.unwatch()
        await mirror.async_stop()
        await fake.stop()


async def test_standby() -> None:
    """Without the rt4k component, the mirror asks the serial port whether it woke."""
    mirror, manager, fake = await make()
    try:
        fake.asleep = True
        watcher = Watcher(mirror)
        asleep = await watcher.screen(lambda e: e["power"] == STANDBY, timeout=15.0)
        assert asleep["menu"] is None
        assert manager.powers == [STANDBY]
        # someone turned it on with the remote: the next check finds it
        fake.asleep = False
        awake = await watcher.screen(lambda e: e["power"] == ON, timeout=15.0)
        assert awake["note"] is None
        assert manager.checks >= 1
        assert manager.powers == [STANDBY, ON]
    finally:
        watcher.unwatch()
        await mirror.async_stop()
        await fake.stop()


async def test_standby_with_component() -> None:
    """With the rt4k component, its Power switch says when to look again: no serial checks."""
    mirror, manager, fake = await make()
    try:
        manager.component.usable = True
        manager.live = LiveState(power=STANDBY)
        fake.asleep = True
        watcher = Watcher(mirror)
        asleep = await watcher.screen(lambda e: e["power"] == STANDBY, timeout=5.0)
        assert asleep["menu"] is None
        await asyncio.sleep(1.0)
        assert manager.reads == 0
        assert manager.checks == 0
        # the component's Power switch turned on
        fake.asleep = False
        manager.live = LiveState(power=ON)
        mirror.power_changed(manager.live)
        awake = await watcher.screen(lambda e: e["power"] == ON)
        assert awake["note"] is None
        assert manager.reads >= 1
        assert manager.checks == 0
    finally:
        watcher.unwatch()
        await mirror.async_stop()
        await fake.stop()
