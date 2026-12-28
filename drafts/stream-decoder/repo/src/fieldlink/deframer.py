"""Turns the byte stream of a connection into frames.

The transport hands over whatever a read returned, so a read can end anywhere:
inside a frame, between an escape byte and the byte it belongs to, or after
several frames at once. The deframer keeps what is incomplete for the next one.
"""

from __future__ import annotations

import re
from binascii import crc_hqx

from .frames import (
    CHECKSUM,
    CRC_START,
    DELIMITER,
    ESCAPE_XOR,
    FLAG_END,
    HEADER,
    Frame,
    FrameType,
)

_SPECIAL = re.compile(rb"[\x7d\x7e]")
_OVERHEAD = HEADER.size + CHECKSUM.size


class Deframer:
    """Incremental decoder for delimited, escaped frames.

    At most ``max_frame`` bytes of a payload are kept. The rest of a longer one
    is counted in ``Frame.dropped`` and still covered by the checksum.
    """

    def __init__(self, max_frame: int) -> None:
        self._keep = HEADER.size + max_frame
        self._muted: set[int] = set()
        self._escaped = False
        self._start_frame()

    def _start_frame(self) -> None:
        self._body = bytearray()
        self._length = 0
        self._crc = CRC_START

    def feed(self, data: bytes) -> list[Frame]:
        """Take the next bytes and return the frames they complete.

        A damaged frame is reported in its place in the sequence, because the
        frames before it are still good.
        """
        data = bytes(data)
        frames: list[Frame] = []
        position = 0
        while position < len(data):
            if self._escaped:
                self._escaped = False
                if data[position] == DELIMITER:
                    self._start_frame()
                    frames.append(Frame(FrameType.DAMAGED))
                else:
                    self._take(bytes([data[position] ^ ESCAPE_XOR]))
                position += 1
                continue

            special = _SPECIAL.search(data, position)
            stop = special.start() if special else len(data)
            if stop > position:
                self._take(data[position:stop])
            if special is None:
                break
            position = stop + 1
            if data[stop] == DELIMITER:
                frame = self._finish()
                if frame is not None:
                    frames.append(frame)
            else:
                self._escaped = True
        return frames

    @property
    def buffered(self) -> int:
        """Payload bytes of the frame that is not complete yet."""
        return max(0, len(self._body) - HEADER.size)

    def mute(self, channel: int) -> None:
        """Drop what follows on ``channel``, up to the end of its message.

        Nothing of it is kept while it comes in.
        """
        self._muted.add(channel)

    def _take(self, piece: bytes) -> None:
        """Add unescaped bytes to the current frame."""
        self._crc = crc_hqx(piece, self._crc)
        self._length += len(piece)
        missing = HEADER.size - len(self._body)
        if missing > 0:
            self._body += piece[:missing]
            piece = piece[missing:]
        if self._channel() not in self._muted:
            self._body += piece[: self._keep - len(self._body)]

    def _channel(self) -> int | None:
        if len(self._body) < HEADER.size:
            return None
        return HEADER.unpack_from(self._body)[2]

    def _finish(self) -> Frame | None:
        """Close the current frame at a delimiter."""
        body, length, crc = bytes(self._body), self._length, self._crc
        self._start_frame()
        if length == 0:  # two delimiters in a row
            return None
        # The checksum of a frame including its own checksum is zero.
        if length < _OVERHEAD or crc != 0:
            return Frame(FrameType.DAMAGED)

        type_, flags, channel = HEADER.unpack_from(body)
        size = length - _OVERHEAD
        payload = body[HEADER.size : HEADER.size + size]
        frame = Frame(
            type=type_,
            channel=channel,
            payload=payload,
            end=type_ == FrameType.DATA and bool(flags & FLAG_END),
            dropped=size - len(payload),
        )
        if channel in self._muted:
            if frame.ends_message:
                self._muted.discard(channel)
            return None
        return frame
