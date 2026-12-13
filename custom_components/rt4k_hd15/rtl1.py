"""RTL1, the binary framing the RetroTINK 4K uses for file transfers.

A frame is little-endian:

    A5 5A | nonce u16 | length u16 | type u8 | seq u8 | payload | CRC-16 u16

The CRC is CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) over everything
after the magic and before the CRC, which is ``binascii.crc_hqx(data, 0xFFFF)``.

This module has no Home Assistant imports so it can be tested on its own.
"""

from __future__ import annotations

import binascii
from dataclasses import dataclass
import struct

MAGIC = b"\xa5\x5a"
MAX_PAYLOAD = 2048
_HEADER = struct.Struct("<HHBB")  # nonce, length, type, seq
_CRC = struct.Struct("<H")
HEADER_SIZE = 2 + _HEADER.size  # magic + header
OVERHEAD = HEADER_SIZE + _CRC.size

T_COMMAND = 1
T_RESPONSE = 2
T_DATA = 3
T_ACK = 4
T_NAK = 5
T_ABORT = 6
T_PING = 7
VALID_TYPES = frozenset(range(1, 8))

NAK_REASONS = {
    1: "CRC error",
    2: "wrong nonce",
    3: "wrong sequence number",
    4: "bad length",
    5: "busy",
    6: "wrong state",
}
NAK_CRC = 1
NAK_NONCE = 2
NAK_SEQUENCE = 3
NAK_LENGTH = 4
NAK_BUSY = 5
NAK_STATE = 6


def crc16(data: bytes | bytearray | memoryview) -> int:
    """CRC-16/CCITT-FALSE."""
    return binascii.crc_hqx(data, 0xFFFF)


def encode_frame(nonce: int, ftype: int, seq: int, payload: bytes = b"") -> bytes:
    """Build one frame."""
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"RTL1 payload too long: {len(payload)} bytes")
    body = _HEADER.pack(nonce & 0xFFFF, len(payload), ftype, seq & 0xFF) + payload
    return MAGIC + body + _CRC.pack(crc16(body))


@dataclass(frozen=True, slots=True)
class Frame:
    """One decoded frame."""

    nonce: int
    ftype: int
    seq: int
    payload: bytes
    crc_ok: bool

    @property
    def nak_reason(self) -> int | None:
        """Reason byte of a NAK frame."""
        if self.ftype != T_NAK or not self.payload:
            return None
        return self.payload[0]

    def describe(self) -> str:
        """Short text for logs."""
        names = {
            T_COMMAND: "COMMAND",
            T_RESPONSE: "RESPONSE",
            T_DATA: "DATA",
            T_ACK: "ACK",
            T_NAK: "NAK",
            T_ABORT: "ABORT",
            T_PING: "PING",
        }
        text = (
            f"{names.get(self.ftype, self.ftype)} nonce=0x{self.nonce:04X} "
            f"seq={self.seq} len={len(self.payload)}"
        )
        if self.ftype == T_NAK:
            reason = self.nak_reason
            text += f" reason={reason} ({NAK_REASONS.get(reason or 0, 'unknown')})"
        if not self.crc_ok:
            text += " BAD-CRC"
        return text


class FrameNeedsMore(Exception):
    """Not enough bytes buffered to finish the frame at the start of the buffer."""


def try_decode(buf: bytearray) -> tuple[Frame | None, int]:
    """Decode the frame that starts at buf[0], which must be the magic.

    Returns (frame, bytes_consumed). (None, 1) means the magic was a false
    start and one byte should be skipped. Raises FrameNeedsMore when the
    frame is not complete yet.
    """
    if len(buf) < HEADER_SIZE:
        raise FrameNeedsMore
    nonce, length, ftype, seq = _HEADER.unpack_from(buf, 2)
    if length > MAX_PAYLOAD or ftype not in VALID_TYPES:
        return None, 1
    total = HEADER_SIZE + length + _CRC.size
    if len(buf) < total:
        raise FrameNeedsMore
    body = bytes(buf[2 : HEADER_SIZE + length])
    (crc,) = _CRC.unpack_from(buf, HEADER_SIZE + length)
    frame = Frame(
        nonce=nonce,
        ftype=ftype,
        seq=seq,
        payload=body[_HEADER.size :],
        crc_ok=crc16(body) == crc,
    )
    return frame, total
