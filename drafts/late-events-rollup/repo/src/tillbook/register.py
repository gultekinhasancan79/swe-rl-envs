"""The latest version of every sale that can still change."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from .records import Record
from .tradingday import TradingDays


class Register:
    """Sales by id.

    Voided sales stay in here as well. Tills repeat themselves when the line is
    bad, and a repeated first version must not bring a cancelled sale back.
    """

    def __init__(self, days: TradingDays) -> None:
        self._days = days
        self._latest: dict[str, Record] = {}

    def __len__(self) -> int:
        return len(self._latest)

    def __iter__(self) -> Iterator[Record]:
        return iter(self._latest.values())

    def latest(self, sale_id: str) -> Record | None:
        return self._latest.get(sale_id)

    def file(self, record: Record) -> None:
        self._latest[record.sale_id] = record

    def amounts(self, day: date) -> list[int]:
        """The amounts of all sales of ``day`` that have not been voided."""
        return [
            record.amount
            for record in self
            if not record.is_void and self._days.day_of(record.at) == day
        ]

    def forget_before(self, day: date) -> None:
        """Drop the sales of all days before ``day``."""
        self._latest = {
            sale_id: record
            for sale_id, record in self._latest.items()
            if self._days.day_of(record.at) >= day
        }
