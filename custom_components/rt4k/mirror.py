"""The menu mirror: the RT4K's on-screen menu, read while someone has it open in the panel.

The RT4K says nothing when its screen changes, so the mirror asks: right after a
button pressed in the panel, then often while buttons are being pressed, and
every second or so otherwise. Each look is `osd -a` (about 4 KB, 0.4 s at
115200 baud). `osd2 state` asks about messages after a button press, while a
message is up and every few looks otherwise, and `osd2 -a` reads a message that
is up. The font is read once per firmware. Nothing is read while no panel shows
the menu, and a transfer or install always goes first: the mirror waits for it.

Every press gets an answer: the first screen read after it is sent even when
nothing changed, with the press's number in `answers`, so the panel can tell
a press that changed nothing from one whose screen is still coming.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import time
from typing import TYPE_CHECKING, Any

from .client import (
    RT4KClient,
    RT4KConnectionError,
    RT4KError,
    RT4KNoResponse,
    RT4KTimeout,
    RT4KTransferError,
    RT4KUnsupported,
)
from .control import ON, STANDBY, LiveState
from .osd import Plane, font_dict, looks_like_message_copy, parse_menu, parse_message

if TYPE_CHECKING:
    from .manager import RT4KManager

_LOGGER = logging.getLogger(__name__)

# How often to look, in seconds
NAVIGATING_SECONDS = 2.5  # after a button press, look again right away for this long
NAVIGATING_GAP = 0.05
IDLE_GAP = 1.0
BUSY_GAP = 2.0
HELD_GAP = 0.2
STANDBY_GAP = 5.0
ERROR_GAP = 3.0
UNSUPPORTED_GAP = 60.0
MESSAGE_EVERY = 3  # with no button pressed and no message up, ask every few looks
PRESS_SETTLE = 0.06  # let the RT4K draw before looking


class RT4KMirror:
    """Keeps the panel's copy of the RT4K's screen while a panel shows it."""

    def __init__(self, manager: RT4KManager) -> None:
        self.manager = manager
        self._watchers: dict[int, Callable[[dict[str, Any]], None]] = {}
        self._next_id = 0
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._pressed_at = 0.0
        self._looks = 0
        self._font: dict[str, Any] | None = None
        self._font_for: str | None = None
        self._message_plane: Plane | None = None
        self._screen: dict[str, Any] = {"type": "screen", "power": None, "menu": None}
        self._last_key: tuple[Any, ...] | None = None
        self._presses = 0
        self._answered = 0

    # ------------------------------------------------------------ watchers

    @property
    def watched(self) -> bool:
        return bool(self._watchers)

    def watch(self, callback: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Follow the screen; the current one and the font come at once."""
        self._next_id += 1
        token = self._next_id
        self._watchers[token] = callback
        if self._font is None:
            self._font_for = None  # the last try failed: try again for this panel
        else:
            callback({"type": "font", "font": self._font})
        callback(self._screen)
        self._start()

        def unwatch() -> None:
            self._watchers.pop(token, None)
            if not self._watchers:
                self._wake.set()

        return unwatch

    def _send(self, event: dict[str, Any]) -> None:
        for callback in list(self._watchers.values()):
            try:
                callback(event)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Error sending the RT4K's screen")

    def _start(self) -> None:
        if self._task is None or self._task.done():
            self._wake.clear()
            self._task = self.manager.entry.async_create_background_task(
                self.manager.hass, self._run(), "rt4k menu mirror"
            )

    async def async_stop(self) -> None:
        """Stop looking (the integration is unloading)."""
        self._watchers.clear()
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def poke(self) -> int:
        """Look again now: a button was pressed. Returns the press's number.

        The first screen read after it carries that number in `answers`.
        """
        self._presses += 1
        self._pressed_at = time.monotonic()
        self._wake.set()
        return self._presses

    # ------------------------------------------------------------ looking

    async def _run(self) -> None:
        while self._watchers and not self.manager.closing:
            try:
                gap = await self._look()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                _LOGGER.exception("The menu mirror failed")
                gap = ERROR_GAP
            if not self._watchers:
                break
            self._wake.clear()
            try:
                async with asyncio.timeout(gap):
                    await self._wake.wait()
            except TimeoutError:
                pass
            if time.monotonic() - self._pressed_at < PRESS_SETTLE:
                await asyncio.sleep(PRESS_SETTLE)

    def _navigating(self) -> bool:
        return time.monotonic() - self._pressed_at < NAVIGATING_SECONDS

    async def _look(self) -> float:
        manager = self.manager
        live = manager.live
        if live is not None and live.power == STANDBY:
            if manager.component.usable:
                # the rt4k component's Power switch says when it is on again
                self._publish(power=STANDBY)
                return STANDBY_GAP
            # asleep it answers nothing: check now and then whether it woke
            try:
                power = await manager.async_check_power()
            except RT4KError as err:
                self._publish(note="error", detail=str(err))
                return STANDBY_GAP
            if power is None:
                return BUSY_GAP
            if power != ON:
                self._publish(power=STANDBY)
                return STANDBY_GAP
        asked = self._presses  # a look that starts now shows every press so far
        try:
            result = await manager.async_mirror_read(self._read)
        except RT4KUnsupported as err:
            self._publish(note="unsupported", detail=str(err))
            return UNSUPPORTED_GAP
        except RT4KNoResponse:
            manager.publish_power(STANDBY)
            self._publish(power=STANDBY)
            return STANDBY_GAP
        except RT4KConnectionError as err:
            self._publish(note="error", detail=str(err))
            return ERROR_GAP
        except (RT4KError, ValueError) as err:
            _LOGGER.debug("Reading the RT4K's menu failed: %s", err)
            self._publish(note="error", detail=str(err))
            return ERROR_GAP
        if result is None:
            # something else has the port: a transfer or install shows as busy,
            # a button press or a poll is over in a moment
            if manager.state == "busy":
                self._publish(note="busy", detail=manager.detail)
                return BUSY_GAP
            return HELD_GAP
        menu, message, keyboard = result
        self._publish_planes(menu, message, keyboard, asked)
        return NAVIGATING_GAP if self._navigating() else IDLE_GAP

    async def _read(self, client: RT4KClient) -> tuple[Plane, Plane | None, bool]:
        """One look: the font if it isn't known yet, the menu, and any message."""
        version = self.manager.version.firmware if self.manager.version else None
        if self._font_for != version:
            self._font_for = version
            self._font = None
            try:
                fields, data = await client.read_font()
                self._font = font_dict(fields, data)
            except (RT4KUnsupported, RT4KTransferError, RT4KTimeout, ValueError) as err:
                _LOGGER.info(
                    "The RT4K did not send its font (%s); special characters show plain", err
                )
            if self._font is not None:
                self._send({"type": "font", "font": self._font})
        try:
            reply = await client.read_plane("osd")
        except RT4KTimeout:
            # no ready line: asleep, or the RT4K missed the question
            await client.query_version(first=1.0)
            reply = await client.read_plane("osd")
        menu = Plane.from_transfer(*reply) if reply is not None else Plane.from_transfer(
            {"rows": "32", "stride": "64", "width": "40", "cells": "2048"}, bytes(4096)
        )
        self._looks += 1
        # a button often brings a message ("Profile Loaded"), a little after it
        ask_message = (
            self._navigating()
            or self._message_plane is not None
            or looks_like_message_copy(menu)
            or self._looks % MESSAGE_EVERY == 0
        )
        if not ask_message:
            return menu, self._message_plane, False
        keyboard = False
        message: Plane | None = None
        try:
            state = await client.osd2_state()
            keyboard = bool(state.get("osk"))
            if state.get("on"):
                reply = await client.read_plane("osd2")
                if reply is not None:
                    message = Plane.from_transfer(*reply)
        except RT4KUnsupported:
            message = None
        self._message_plane = message
        return menu, message, keyboard

    # ------------------------------------------------------------ what the panel gets

    def _publish_planes(
        self, menu: Plane, message: Plane | None, keyboard: bool, asked: int = 0
    ) -> None:
        key = (
            menu.codes,
            menu.colours,
            message.codes if message else None,
            message.colours if message else None,
            keyboard,
        )
        screen = self._screen
        answer = asked > self._answered  # the first look since a press: always sent
        if (
            key == self._last_key
            and screen.get("power") == ON
            and not screen.get("note")
            and not answer
        ):
            return
        self._last_key = key
        self._answered = max(self._answered, asked)
        parsed_message = parse_message(message, keyboard=keyboard) if message is not None else None
        self._screen = {
            "type": "screen",
            "power": ON,
            "menu": parse_menu(menu, message),
            "message": parsed_message,
            "planes": {
                "menu": menu.as_dict(),
                "message": message.as_dict() if message is not None else None,
            },
            "font": self._font is not None,
            "note": None,
            "answers": self._answered,
            "at": time.time(),
        }
        self._send(self._screen)

    def _publish(
        self, *, power: str | None = None, note: str | None = None, detail: str = ""
    ) -> None:
        """A change of state without a new screen: standby, busy, an error."""
        screen = dict(self._screen)
        if power is not None:
            screen["power"] = power
            if power != ON:
                screen["menu"] = None
                screen["message"] = None
                screen["planes"] = None
                self._last_key = None
        screen["note"] = note
        screen["detail"] = detail
        if screen == self._screen:
            return
        self._screen = screen
        self._send(screen)

    def diagnostics(self) -> dict[str, Any]:
        """What the mirror knows, without the screen's text."""
        screen = self._screen
        menu = screen.get("menu")
        return {
            "panels_following": len(self._watchers),
            "font": self._font is not None,
            "font_for_firmware": self._font_for,
            "power": screen.get("power"),
            "note": screen.get("note"),
            "detail": screen.get("detail") or None,
            "menu_open": menu is not None,
            "menu_rows": len(menu["rows"]) if menu else None,
            "message": screen.get("message") is not None,
            "looks": self._looks,
        }

    def power_changed(self, state: LiveState) -> None:
        """The entities learned the power state: show it, and look again."""
        if state.power == STANDBY and self._screen.get("power") != STANDBY:
            self._publish(power=STANDBY)
        if self._watchers:
            self._wake.set()
