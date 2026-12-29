"""Limits a session enforces."""

from __future__ import annotations

from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Limits:
    """All sizes are in bytes of payload, before escaping."""

    #: Largest payload of a single frame.
    max_frame: int = 1024
    #: Largest text of a single message.
    max_message: int = 16 * 1024
    #: Messages that may be open at the same time on one connection.
    max_open: int = 8
    #: Credit a device starts with.
    window: int = 256 * 1024

    def __post_init__(self) -> None:
        for field in fields(self):
            if getattr(self, field.name) <= 0:
                raise ValueError(f"{field.name} must be positive")
        # Up to half the window can be waiting to be announced, and open messages
        # can take max_open * max_message. A device that has less than both
        # together could end up waiting for credit that never comes.
        if self.window < 2 * self.max_open * self.max_message:
            raise ValueError("window must be at least 2 * max_open * max_message")
