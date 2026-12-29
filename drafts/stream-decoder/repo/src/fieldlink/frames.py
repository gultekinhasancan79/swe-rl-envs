"""Frames, the units everything on the link is made of.

On the wire a frame is::

    7E | type (1) | flags (1) | channel (2) | payload (0..n) | checksum (2) | 7E

Numbers are big-endian. Between the delimiters the bytes 7E and 7D are escaped:
they are sent as 7D followed by the byte xor 20. The checksum is CRC-16/CCITT
with an initial value of FFFF over everything from the type to the end of the
payload, before escaping.
"""

from __future__ import annotations

import struct
from binascii import crc_hqx
from dataclasses import dataclass
from enum import IntEnum

DELIMITER = 0x7E
ESCAPE = 0x7D
ESCAPE_XOR = 0x20

HEADER = struct.Struct(">BBH")
CHECKSUM = struct.Struct(">H")
CREDIT = struct.Struct(">I")
CRC_START = 0xFFFF

FLAG_END = 0x01


class FrameType(IntEnum):
    #: Never sent. Stands in for a frame that did not survive the trip.
    DAMAGED = -1

    OPEN = 1
    DATA = 2
    ABORT = 3
    PING = 4

    CREDIT = 5
    REJECT = 6
    PONG = 7
    CLOSE = 8


@dataclass(frozen=True)
class Frame:
    """One decoded frame.

    ``type`` stays a plain number, since a device can send types we do not know.
    ``dropped`` counts the payload bytes that arrived but were not kept.
    """

    type: int
    channel: int = 0
    payload: bytes = b""
    end: bool = False
    dropped: int = 0

    @property
    def size(self) -> int:
        """Payload bytes the device sent, kept or not."""
        return len(self.payload) + self.dropped

    @property
    def ends_message(self) -> bool:
        """Whether this is the last frame of the message on its channel."""
        return self.end or self.type == FrameType.ABORT


def escape(body: bytes) -> bytes:
    """Escape ``body`` so that it can go between two delimiters."""
    # The escape byte first, or it would escape the escapes.
    for byte in (ESCAPE, DELIMITER):
        body = body.replace(bytes([byte]), bytes([ESCAPE, byte ^ ESCAPE_XOR]))
    return body


def encode_frame(
    type: int, channel: int = 0, payload: bytes = b"", *, end: bool = False
) -> bytes:
    """Return the frame as it goes over the wire, delimiters included."""
    body = HEADER.pack(type, FLAG_END if end else 0, channel) + payload
    body += CHECKSUM.pack(crc_hqx(body, CRC_START))
    delimiter = bytes([DELIMITER])
    return delimiter + escape(body) + delimiter


def encode_credit(amount: int) -> bytes:
    return encode_frame(FrameType.CREDIT, payload=CREDIT.pack(amount))


def describe(frame: Frame) -> str:
    """Short form for logs and for ``fieldlink replay``."""
    try:
        name = FrameType(frame.type).name
    except ValueError:
        name = f"type {frame.type}"
    if frame.type == FrameType.CREDIT:
        return f"{name} {CREDIT.unpack(frame.payload)[0]}"
    text = frame.payload.decode("utf-8", "backslashreplace")
    where = f" #{frame.channel}" if frame.channel else ""
    return f"{name}{where} {text}".rstrip()
