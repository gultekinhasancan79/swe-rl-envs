"""Trading days: which local day an instant falls on, and how long that day is.

A trading day runs from midnight to midnight on the clock in the shop. Twice a
year that is not 24 hours, and in some zones the clock change is at midnight,
so every length is worked out from the two ends in UTC.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ONE_DAY = timedelta(days=1)


class TradingDays:
    """The calendar of one shop."""

    def __init__(self, zone: str) -> None:
        self._zone = ZoneInfo(zone)

    def day_of(self, instant: datetime) -> date:
        return instant.astimezone(self._zone).date()

    def start_of(self, day: date) -> datetime:
        return datetime.combine(day, time.min, tzinfo=self._zone).astimezone(UTC)

    def hours_in(self, day: date) -> float:
        return (self.start_of(day + ONE_DAY) - self.start_of(day)) / timedelta(hours=1)


def each_day(first: date, last: date) -> Iterator[date]:
    """All days from ``first`` to ``last``, both included."""
    while first <= last:
        yield first
        first += ONE_DAY
