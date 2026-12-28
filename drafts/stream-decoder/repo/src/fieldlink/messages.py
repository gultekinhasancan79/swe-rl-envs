"""Puts messages back together from the frames of their channel."""

from __future__ import annotations

import codecs
from collections.abc import Callable
from dataclasses import dataclass, field

from .errors import MessageRejected, ProtocolError
from .frames import Frame
from .limits import Limits

_Utf8Decoder = codecs.getincrementaldecoder("utf-8")


@dataclass(frozen=True)
class Message:
    """A complete message, as handlers get it."""

    channel: int
    topic: str
    text: str
    #: DATA payload bytes it arrived in.
    size: int


@dataclass
class _Partial:
    topic: str
    size: int = 0
    pieces: list[str] = field(default_factory=list)
    # One per message: DATA frames can split a character, and frames of other
    # channels can come in between.
    decoder: codecs.IncrementalDecoder = field(default_factory=_Utf8Decoder)


class Assembler:
    """Collects the messages that are open on one connection.

    ``knows_topic`` tells whether somebody handles a topic. Problems with a
    single message raise :class:`MessageRejected`, violations of the protocol
    raise :class:`ProtocolError`.
    """

    def __init__(self, limits: Limits, knows_topic: Callable[[str], bool]) -> None:
        self._limits = limits
        self._knows_topic = knows_topic
        self._open: dict[int, _Partial] = {}
        self._rejected: set[int] = set()

    @property
    def buffered(self) -> int:
        """Payload bytes of the messages that are open."""
        return sum(partial.size for partial in self._open.values())

    def open(self, frame: Frame) -> None:
        """Start a message."""
        if frame.channel in self._open:
            raise ProtocolError(
                "channel-in-use", f"OPEN on channel {frame.channel} during a message"
            )
        self._rejected.discard(frame.channel)

        if frame.dropped:
            raise self._reject(frame, "frame-too-big", f"OPEN with {frame.size} bytes")
        topic = frame.payload.decode("utf-8", "backslashreplace")
        if not self._knows_topic(topic):
            raise self._reject(frame, "unknown-topic", topic)
        if len(self._open) >= self._limits.max_open:
            raise self._reject(frame, "busy", f"{len(self._open)} messages open")
        self._open[frame.channel] = _Partial(topic)

    def data(self, frame: Frame) -> Message | None:
        """Add a piece of text. Returns the message if this was the last one."""
        if frame.channel in self._rejected:
            if frame.end:
                self._rejected.discard(frame.channel)
            return None
        partial = self._open.get(frame.channel)
        if partial is None:
            raise ProtocolError(
                "no-message", f"DATA on channel {frame.channel} without a message"
            )

        partial.size += frame.size
        if frame.dropped:
            raise self._reject(frame, "frame-too-big", f"DATA with {frame.size} bytes")
        if partial.size > self._limits.max_message:
            raise self._reject(
                frame, "message-too-big", f"{partial.size} bytes and counting"
            )
        try:
            piece = partial.decoder.decode(frame.payload, final=frame.end)
        except UnicodeDecodeError as error:
            raise self._reject(frame, "bad-text", error.reason) from None
        partial.pieces.append(piece)
        if not frame.end:
            return None

        del self._open[frame.channel]
        return Message(
            channel=frame.channel,
            topic=partial.topic,
            text="".join(partial.pieces),
            size=partial.size,
        )

    def abort(self, frame: Frame) -> int:
        """Forget a message its sender gave up on. Returns its size so far."""
        if frame.channel in self._rejected:
            self._rejected.discard(frame.channel)
            return 0
        partial = self._open.pop(frame.channel, None)
        if partial is None:
            raise ProtocolError(
                "no-message", f"ABORT on channel {frame.channel} without a message"
            )
        return partial.size

    def _reject(self, frame: Frame, code: str, detail: str) -> MessageRejected:
        partial = self._open.pop(frame.channel, None)
        if not frame.ends_message:
            self._rejected.add(frame.channel)
        return MessageRejected(code, detail, size=partial.size if partial else 0)
