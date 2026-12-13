"""Byte link to the RT4K over a serialx port.

The port is normally an ESPHome serial proxy, which Home Assistant names with an
``esphome-hass://`` URL, but any serialx URL works (``socket://host:port`` for a
raw TCP bridge, or a local serial device).
"""

from __future__ import annotations

import asyncio
import logging

import serialx

from .client import RT4KClient, RT4KConnectionError

_LOGGER = logging.getLogger(__name__)


class _Protocol(asyncio.Protocol):
    def __init__(self, link: SerialLink) -> None:
        self._link = link

    def data_received(self, data: bytes) -> None:
        client = self._link.client
        if client is not None:
            client.data_received(data)

    def connection_lost(self, exc: Exception | None) -> None:
        self._link.closed = True
        client = self._link.client
        if client is not None:
            client.connection_lost(exc)


class SerialLink:
    """serialx transport wrapped in the client's Link protocol."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.client: RT4KClient | None = None
        self.closed = False
        self._transport: serialx.BaseSerialTransport | None = None
        self._baud = 9600

    async def open(self, baudrate: int) -> RT4KClient:
        """Open the port and return a client bound to it."""
        loop = asyncio.get_running_loop()
        self.client = RT4KClient(self, label="rt4k")
        self._baud = baudrate
        try:
            transport, _ = await serialx.create_serial_connection(
                loop, lambda: _Protocol(self), self.url, baudrate=baudrate
            )
        except Exception as err:
            self.client = None
            raise RT4KConnectionError(f"Cannot open {redact(self.url)}: {err}") from err
        self._transport = transport
        self.closed = False
        return self.client

    @property
    def baudrate(self) -> int:
        """Current line speed."""
        return self._baud

    def write(self, data: bytes) -> None:
        """Send bytes."""
        if self._transport is None or self.closed:
            raise RT4KConnectionError("Serial port is closed")
        self._transport.write(data)

    async def set_baudrate(self, baudrate: int) -> None:
        """Change speed; for a serial proxy this waits for the device's answer."""
        if self._transport is None:
            raise RT4KConnectionError("Serial port is closed")
        try:
            await self._transport.reconfigure_port(baudrate=baudrate)
        except Exception as err:
            raise RT4KConnectionError(f"Could not set {baudrate} baud: {err}") from err
        self._baud = baudrate

    async def close(self) -> None:
        """Close the port."""
        transport, self._transport = self._transport, None
        if transport is None:
            return
        try:
            await transport.flush()
        except Exception:  # noqa: BLE001
            pass
        transport.close()
        try:
            async with asyncio.timeout(5):
                await transport.wait_closed()
        except (TimeoutError, Exception) as err:  # noqa: BLE001
            _LOGGER.debug("Closing %s: %s", redact(self.url), err)
        self.closed = True


def redact(url: str) -> str:
    """Hide credentials that a URL may carry (noise_psk, key, password)."""
    try:
        return serialx.redact_uri(url)
    except Exception:  # noqa: BLE001
        return url.split("?", 1)[0]
