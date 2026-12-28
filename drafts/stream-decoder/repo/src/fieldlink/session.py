"""One connection to a device, from the gateway's point of view."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable

from .deframer import Deframer
from .errors import MessageRejected, ProtocolError
from .frames import Frame, FrameType, encode_credit, encode_frame
from .limits import Limits
from .messages import Assembler, Message
from .router import Router
from .window import Window

log = logging.getLogger(__name__)


class Session:
    """Feeds what a device sends to a router and answers the device.

    ``send`` is called with the bytes of one frame at a time. The session does
    no I/O of its own: the transport calls :meth:`receive` with whatever a read
    returned.
    """

    def __init__(
        self,
        router: Router,
        send: Callable[[bytes], None],
        limits: Limits | None = None,
    ) -> None:
        self.limits = limits or Limits()
        self.closed = False
        self._router = router
        self._send = send
        self._deframer = Deframer(self.limits.max_frame)
        self._assembler = Assembler(self.limits, router.knows)
        self._window = Window(self.limits.window)
        self._holding = False
        self._waiting: deque[Message] = deque()

    def receive(self, data: bytes) -> None:
        """Process the bytes of one read."""
        if self.closed:
            return
        for frame in self._deframer.feed(data):
            try:
                self._handle(frame)
            except MessageRejected as rejection:
                self._reject(frame, rejection)
            except ProtocolError as error:
                self._close(error)
                return

    def hold(self) -> None:
        """Stop calling handlers. Complete messages wait until :meth:`resume`."""
        self._holding = True

    def resume(self) -> None:
        """Handle the messages that are waiting, then go on as usual."""
        self._holding = False
        while self._waiting and not self._holding:
            self._finish(self._waiting.popleft())

    @property
    def waiting(self) -> int:
        """Complete messages that no handler has seen yet."""
        return len(self._waiting)

    @property
    def buffered(self) -> int:
        """Payload bytes held for this connection. The memory watchdog reads it."""
        waiting = sum(message.size for message in self._waiting)
        return self._deframer.buffered + self._assembler.buffered + waiting

    def _handle(self, frame: Frame) -> None:
        if frame.type == FrameType.DATA:
            self._window.charge(frame.size)
            message = self._assembler.data(frame)
            if message is not None:
                self._deliver(message)
        elif frame.type == FrameType.OPEN:
            self._assembler.open(frame)
        elif frame.type == FrameType.ABORT:
            self._give_back(self._assembler.abort(frame))
        elif frame.type == FrameType.PING and not frame.dropped:
            self._reply(encode_frame(FrameType.PONG, payload=frame.payload))
        elif frame.type == FrameType.DAMAGED:
            raise ProtocolError("damaged", "checksum does not match")
        else:
            raise ProtocolError("bad-frame", f"type {frame.type}, {frame.size} bytes")

    def _deliver(self, message: Message) -> None:
        if self._holding or self._waiting:
            self._waiting.append(message)
        else:
            self._finish(message)

    def _finish(self, message: Message) -> None:
        self._router.dispatch(message)
        self._give_back(message.size)

    def _reject(self, frame: Frame, rejection: MessageRejected) -> None:
        log.info("message on channel %d rejected: %s", frame.channel, rejection)
        self._reply(
            encode_frame(FrameType.REJECT, frame.channel, rejection.code.encode())
        )
        self._give_back(rejection.size)
        if not frame.ends_message:
            # Nobody is going to look at the rest, so do not buffer it.
            self._deframer.mute(frame.channel)

    def _close(self, error: ProtocolError) -> None:
        log.warning("closing connection: %s", error)
        self._reply(encode_frame(FrameType.CLOSE, payload=error.code.encode()))
        self.closed = True

    def _give_back(self, size: int) -> None:
        credit = self._window.give_back(size)
        if credit:
            self._reply(encode_credit(credit))

    def _reply(self, data: bytes) -> None:
        if not self.closed:
            self._send(data)
