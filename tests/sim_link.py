"""A simulated serial line between the client and FakeRT4K.

Bytes take a little latency, arrive in pieces of at most 256 bytes (as the
ESPHome serial proxy forwards them), and are garbled while the two ends are at
different speeds.
"""

from __future__ import annotations

import asyncio

from fake_rt4k import FakeRT4K


def _garble(data: bytes) -> bytes:
    return bytes(((b ^ 0x5A) + 0x31) & 0xFF for b in data if b % 3)


class SimLink:
    """Host end of the line; implements the client's Link protocol."""

    def __init__(
        self,
        device: FakeRT4K,
        *,
        baudrate: int = 9600,
        latency: float = 0.001,
        chunk: int = 256,
        configure_delay: float = 0.002,
    ) -> None:
        self.device = device
        self._baud = baudrate
        self.latency = latency
        self.chunk = chunk
        self.configure_delay = configure_delay
        self.client = None
        self.written = bytearray()
        self.baud_changes: list[int] = []
        device.send = self._from_device

    def attach(self, client) -> None:
        self.client = client

    @property
    def baudrate(self) -> int:
        return self._baud

    def write(self, data: bytes) -> None:
        self.written += data
        sent_at = self._baud
        loop = asyncio.get_running_loop()
        loop.call_later(self.latency, self._deliver_to_device, bytes(data), sent_at)

    def _deliver_to_device(self, data: bytes, sent_at: int) -> None:
        if sent_at != self.device.baud:
            data = _garble(data)
        self.device.receive(data)

    def _from_device(self, data: bytes) -> None:
        sent_at = self.device.baud
        loop = asyncio.get_running_loop()
        for start in range(0, len(data), self.chunk):
            piece = data[start : start + self.chunk]
            loop.call_later(self.latency, self._deliver_to_client, piece, sent_at)

    def _deliver_to_client(self, data: bytes, sent_at: int) -> None:
        if sent_at != self._baud:
            data = _garble(data)
        if self.client is not None and data:
            self.client.data_received(data)

    async def set_baudrate(self, baudrate: int) -> None:
        await asyncio.sleep(self.configure_delay)
        self._baud = baudrate
        self.baud_changes.append(baudrate)
