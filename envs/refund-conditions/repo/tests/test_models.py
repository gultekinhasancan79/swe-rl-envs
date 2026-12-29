from __future__ import annotations

from datetime import datetime

import pytest

from ferrydesk import Booking, Ticket


def test_unknown_kind_of_ticket_is_refused():
    with pytest.raises(ValueError, match="unknown kind"):
        Ticket("Ada Holm", "business", fare=100)


def test_negative_amounts_are_refused():
    with pytest.raises(ValueError, match="negative"):
        Ticket("Ada Holm", "standard", fare=100, dues=-1)


def test_departure_needs_a_time_zone():
    with pytest.raises(ValueError, match="time zone"):
        Booking("KX4410", datetime(2026, 7, 18, 8, 30), (Ticket("Ada Holm", "saver", 100),))
