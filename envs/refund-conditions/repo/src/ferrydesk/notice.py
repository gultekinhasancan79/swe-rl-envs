"""The share of a fare that is refunded, by kind of ticket and notice."""

from __future__ import annotations

from datetime import timedelta

# Longest notice first; the percentage of the first row that applies counts.
ROWS = {
    "standard": (
        (timedelta(days=14), 100),
        (timedelta(hours=72), 75),
        (timedelta(hours=24), 50),
    ),
    "saver": (
        (timedelta(days=14), 50),
        (timedelta(hours=72), 25),
    ),
    "flexible": (
        (timedelta(hours=2), 100),
    ),
}


def percentage(kind: str, notice: timedelta) -> int:
    for least, percent in ROWS[kind]:
        if notice > least:
            return percent
    return 0
