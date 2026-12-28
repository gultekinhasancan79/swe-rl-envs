"""The text that tells a passenger how a refund was worked out."""

from __future__ import annotations

from ferrydesk.refund import Refund

WIDTH = 40


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def _line(label: str, cents: int) -> str:
    amount = money(cents)
    return f"{label:<{WIDTH - len(amount)}}{amount}"


def statement(refund: Refund) -> str:
    lines = [f"Refund for booking {refund.reference}", ""]
    for ticket in refund.tickets:
        lines.append(_line(f"{ticket.name}, fare", ticket.fare))
        if ticket.dues:
            lines.append(_line(f"{ticket.name}, harbour dues", ticket.dues))
    if refund.charge:
        lines.append(_line("Administration charge", -refund.charge))
    lines += ["-" * WIDTH, _line("Total", refund.total)]
    return "\n".join(lines) + "\n"
