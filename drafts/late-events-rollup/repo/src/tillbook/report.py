"""Statements as text."""

from __future__ import annotations

from collections.abc import Iterable
import json

from .audit import Balance
from .pages import Statement

COLUMNS = ("day", "hours", "sales", "takings", "largest", "late", "corrections", "net")


def json_line(statement: Statement) -> str:
    return json.dumps(statement.as_dict(), separators=(",", ":"))


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def table(statements: Iterable[Statement]) -> str:
    rows = [COLUMNS]
    for statement in statements:
        rows.append((
            statement.day.isoformat(),
            f"{statement.hours:g}",
            str(statement.sales),
            money(statement.takings),
            money(statement.largest),
            str(statement.late),
            money(statement.corrections),
            money(statement.net),
        ))
    widths = [max(len(row[n]) for row in rows) for n in range(len(COLUMNS))]
    return "\n".join(
        "  ".join(cell.rjust(width) for cell, width in zip(row, widths)) for row in rows
    )


def balance_line(result: Balance) -> str:
    verdict = "ok" if result.difference == 0 else f"off by {money(result.difference)}"
    return (
        f"{result.shop}: journal {money(result.journal)}, "
        f"book {money(result.book)}, {verdict}"
    )
