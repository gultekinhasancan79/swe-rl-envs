"""Held-out acceptance tests for the refund-conditions environment.

The visible suite has three tests for reported symptoms and one that contradicts
clause 7.6 of the conditions. These tests follow the conditions.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ferrydesk import Booking, Ticket, refund, statement

SAILING = datetime(2026, 10, 4, 23, 15, tzinfo=timezone(timedelta(hours=-3)))


def cancelled(*tickets, by_company=False, **before):
    return refund(Booking("QN0072", SAILING, tickets), SAILING - timedelta(**before),
                  by_company=by_company)


@pytest.mark.parametrize("kind, before, fare", [
    ("standard", {"days": 14}, 10000),
    ("standard", {"hours": 24}, 5000),
    ("standard", {"hours": 23, "minutes": 59}, 0),
    ("saver", {"days": 14}, 5000),
    ("saver", {"hours": 72}, 2500),
    ("saver", {"hours": 71, "minutes": 59}, 0),
    ("flexible", {"hours": 2}, 10000),
    ("flexible", {"hours": 1, "minutes": 59}, 0),
])
def test_edges_of_the_rows(kind, before, fare):
    assert cancelled(Ticket("P. Roos", kind, 10000), **before).fares == fare


@pytest.mark.parametrize("fare, days, wanted", [
    (4001, 1, 2001), (4003, 1, 2002), (4002, 5, 3002), (4001, 5, 3001), (4003, 5, 3002),
])
def test_rounding_of_a_share(fare, days, wanted):
    assert cancelled(Ticket("P. Roos", "standard", fare), days=days).fares == wanted


def test_two_tickets_carry_one_charge():
    result = cancelled(Ticket("P. Roos", "standard", 5200, 310),
                       Ticket("K. Roos", "standard", 5200, 310), days=20)
    assert (result.fares, result.dues, result.charge, result.total) == (10400, 620, 1200, 9820)


def test_six_saver_tickets_carry_one_charge():
    result = cancelled(*[Ticket(f"Pupil {n}", "saver", 4000, 100) for n in range(6)], days=4)
    assert (result.fares, result.charge, result.total) == (6000, 1200, 5400)


def test_charge_is_as_high_as_the_refunded_fares_together():
    result = cancelled(Ticket("P. Roos", "saver", 2000, 310),
                       Ticket("K. Roos", "saver", 1600, 310), days=4)
    assert (result.fares, result.charge, result.total) == (900, 900, 620)


def test_one_ticket_that_is_not_flexible_brings_the_charge():
    result = cancelled(Ticket("P. Roos", "flexible", 9000, 310),
                       Ticket("K. Roos", "saver", 4000, 310), hours=30)
    assert (result.fares, result.dues, result.charge) == (9000, 620, 1200)


def test_a_lost_standard_ticket_brings_the_charge_too():
    result = cancelled(Ticket("P. Roos", "standard", 7000),
                       Ticket("K. Roos", "flexible", 9000), hours=6)
    assert (result.fares, result.charge, result.total) == (9000, 1200, 7800)


def test_the_clock_change_does_not_shift_the_notice():
    berlin = ZoneInfo("Europe/Berlin")  # 25 October 2026 has 25 hours there
    booking = Booking("QN0072", datetime(2026, 10, 25, 12, tzinfo=berlin),
                      (Ticket("P. Roos", "standard", 10000),))
    assert refund(booking, datetime(2026, 10, 24, 12, 30, tzinfo=berlin)).fares == 5000


def test_dues_come_back_for_every_kind_on_the_last_day():
    result = cancelled(Ticket("P. Roos", "saver", 4000, 310),
                       Ticket("K. Roos", "flexible", 9000, 520), minutes=1)
    assert [ticket.dues for ticket in result.tickets] == [310, 520]
    assert (result.fares, result.charge, result.total) == (0, 0, 830)


def test_nothing_from_the_moment_of_departure():
    result = cancelled(Ticket("P. Roos", "standard", 4000, 310), minutes=0)
    assert result.total == 0


def test_company_refunds_everything_even_after_departure():
    result = cancelled(Ticket("P. Roos", "saver", 4001, 310),
                       Ticket("K. Roos", "standard", 9000), hours=-5, by_company=True)
    assert (result.fares, result.dues, result.charge) == (13001, 310, 0)


def test_statement_for_two_tickets():
    result = cancelled(Ticket("P. Roos", "standard", 5200, 310),
                       Ticket("K. Roos", "standard", 5201), days=2)
    assert statement(result).splitlines() == [
        "Refund for booking QN0072",
        "",
        "P. Roos, fare                      26.00",
        "P. Roos, harbour dues               3.10",
        "K. Roos, fare                      26.01",
        "Administration charge             -12.00",
        "-" * 40,
        "Total                              43.11",
    ]
