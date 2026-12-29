"""Exceptions raised while decoding what a device sends.

Both kinds carry a short ``code``. It goes over the wire in the REJECT or CLOSE
frame and firmware matches on it, so codes are part of the protocol.
"""

from __future__ import annotations


class LinkError(Exception):
    """Base class: something a device sent could not be accepted."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class ProtocolError(LinkError):
    """The connection cannot go on. The session answers with CLOSE."""


class MessageRejected(LinkError):
    """One message is refused. The session answers with REJECT.

    ``size`` is the number of DATA payload bytes received for the message so
    far, including the frame that led to the rejection.
    """

    def __init__(self, code: str, detail: str = "", *, size: int = 0) -> None:
        super().__init__(code, detail)
        self.size = size
