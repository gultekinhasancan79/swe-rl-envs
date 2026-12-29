"""Local days, clock changes included."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from tillbook.tradingday import TradingDays


@pytest.mark.parametrize(
    ("zone", "day", "hours"),
    [
        ("Europe/Berlin", date(2025, 3, 29), 24),
        ("Europe/Berlin", date(2025, 3, 30), 23),
        ("America/New_York", date(2025, 11, 2), 25),
    ],
)
def test_length_of_a_day(zone, day, hours):
    assert TradingDays(zone).hours_in(day) == hours


def test_the_day_is_the_one_on_the_clock_in_the_shop():
    instant = datetime.fromisoformat("2025-06-10T22:30:00Z")

    assert TradingDays("Europe/Berlin").day_of(instant) == date(2025, 6, 11)
    assert TradingDays("America/New_York").day_of(instant) == date(2025, 6, 10)


def test_a_day_can_start_at_one_in_the_morning():
    # Chile changes the clocks at midnight.
    days = TradingDays("America/Santiago")

    assert days.start_of(date(2025, 9, 7)) == datetime.fromisoformat("2025-09-07T04:00:00Z")
    assert days.hours_in(date(2025, 9, 7)) == 23
