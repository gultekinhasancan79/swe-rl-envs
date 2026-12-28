from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ferrydesk import Booking, refund

DEPARTURE = datetime(2026, 7, 18, 8, 30, tzinfo=timezone(timedelta(hours=2)))


@pytest.fixture
def cancel():
    """Refund for these tickets, cancelled the given time before departure."""

    def run(*tickets, by_company=False, **before):
        booking = Booking("KX4410", DEPARTURE, tuple(tickets))
        return refund(booking, DEPARTURE - timedelta(**before), by_company=by_company)

    return run
