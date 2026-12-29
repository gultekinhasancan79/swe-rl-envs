"""Bookings and the tickets in them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

KINDS = ("standard", "saver", "flexible")


@dataclass(frozen=True)
class Ticket:
    """One passenger or vehicle on one sailing. Amounts are whole cents."""

    name: str
    kind: str
    fare: int
    dues: int = 0

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind of ticket: {self.kind!r}")
        if self.fare < 0 or self.dues < 0:
            raise ValueError("amounts must not be negative")


@dataclass(frozen=True)
class Booking:
    reference: str
    departure: datetime
    tickets: tuple[Ticket, ...]

    def __post_init__(self) -> None:
        if self.departure.tzinfo is None:
            raise ValueError("departure needs a time zone")
        if not self.tickets:
            raise ValueError("a booking has at least one ticket")
