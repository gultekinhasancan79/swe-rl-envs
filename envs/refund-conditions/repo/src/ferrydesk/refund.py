"""The refund for a cancelled booking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ferrydesk.models import Booking, Ticket
from ferrydesk.notice import percentage

ADMINISTRATION_CHARGE = 1200


@dataclass(frozen=True)
class TicketRefund:
    """What comes back for one ticket, before the administration charge."""

    name: str
    fare: int
    dues: int


@dataclass(frozen=True)
class Refund:
    reference: str
    tickets: tuple[TicketRefund, ...]
    charge: int

    @property
    def fares(self) -> int:
        return sum(ticket.fare for ticket in self.tickets)

    @property
    def dues(self) -> int:
        return sum(ticket.dues for ticket in self.tickets)

    @property
    def total(self) -> int:
        return self.fares + self.dues - self.charge


def refund(booking: Booking, cancelled_at: datetime, *, by_company: bool = False) -> Refund:
    """Work out the refund for a booking cancelled at ``cancelled_at``.

    ``by_company`` is for sailings that the company itself has cancelled.
    """
    if cancelled_at.tzinfo is None:
        raise ValueError("cancelled_at needs a time zone")
    if by_company:
        full = tuple(TicketRefund(t.name, t.fare, t.dues) for t in booking.tickets)
        return Refund(booking.reference, full, charge=0)

    # In UTC: two times in the same zone are otherwise subtracted as the clock shows
    # them, which is an hour off when the clocks change in between.
    notice = booking.departure.astimezone(UTC) - cancelled_at.astimezone(UTC)
    if notice <= timedelta(0):
        nothing = tuple(TicketRefund(t.name, 0, 0) for t in booking.tickets)
        return Refund(booking.reference, nothing, charge=0)

    tickets = tuple(_refund_ticket(ticket, notice) for ticket in booking.tickets)
    return Refund(booking.reference, tickets, _charge(booking, tickets))


def _refund_ticket(ticket: Ticket, notice: timedelta) -> TicketRefund:
    percent = percentage(ticket.kind, notice)
    if percent == 0:
        return TicketRefund(ticket.name, 0, 0)
    return TicketRefund(ticket.name, round(ticket.fare * percent / 100), ticket.dues)


def _charge(booking: Booking, tickets: tuple[TicketRefund, ...]) -> int:
    if all(ticket.kind == "flexible" for ticket in booking.tickets):
        return 0
    charge = ADMINISTRATION_CHARGE * len(tickets)
    return min(charge, sum(ticket.fare for ticket in tickets))
