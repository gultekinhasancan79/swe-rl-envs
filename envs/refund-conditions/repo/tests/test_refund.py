from __future__ import annotations

from ferrydesk import Ticket


def test_standard_ticket_three_weeks_before(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8900, 450), days=21)
    assert result.tickets[0].fare == 8900
    assert result.charge == 1200
    assert result.total == 8150


def test_standard_ticket_a_week_before(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), days=7)
    assert result.tickets[0].fare == 6600
    assert result.total == 5850


def test_standard_ticket_two_days_before(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), days=2)
    assert result.tickets[0].fare == 4400


def test_saver_ticket_a_week_before(cancel):
    result = cancel(Ticket("Jon Berg", "saver", 6000, 450), days=7)
    assert result.tickets[0].fare == 1500
    assert result.total == 750


def test_exactly_three_days_before(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), hours=72)
    assert result.tickets[0].fare == 6600


def test_a_minute_less_than_three_days_before(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), hours=71, minutes=59)
    assert result.tickets[0].fare == 4400


def test_half_a_cent_goes_to_the_passenger(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8905), days=2)
    assert result.tickets[0].fare == 4453


def test_harbour_dues_come_back_on_the_last_day(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), hours=5)
    assert (result.fares, result.dues, result.charge) == (0, 450, 0)
    assert result.total == 450


def test_flexible_ticket_on_the_last_day(cancel):
    result = cancel(Ticket("Noor Aziz", "flexible", 14200, 450), hours=3)
    assert result.charge == 0
    assert result.total == 14650


def test_flexible_ticket_next_to_a_lost_saver_ticket(cancel):
    result = cancel(
        Ticket("Noor Aziz", "flexible", 14200, 450),
        Ticket("Sami Aziz", "saver", 6000, 450),
        days=2,
    )
    assert [ticket.fare for ticket in result.tickets] == [14200, 0]
    assert result.charge == 0
    assert result.total == 15100


def test_charge_is_not_taken_from_harbour_dues(cancel):
    result = cancel(Ticket("Jon Berg", "saver", 2000, 450), days=5)
    assert (result.fares, result.charge, result.total) == (500, 500, 450)


def test_flexible_tickets_are_free_of_charge(cancel):
    result = cancel(
        Ticket("Noor Aziz", "flexible", 14200, 450),
        Ticket("Car up to 5 m", "flexible", 9900),
        days=10,
    )
    assert result.charge == 0
    assert result.total == 24550


def test_nothing_after_departure(cancel):
    result = cancel(Ticket("Noor Aziz", "flexible", 14200, 450), hours=-1)
    assert result.total == 0


def test_sailing_cancelled_by_the_company(cancel):
    result = cancel(Ticket("Jon Berg", "saver", 6000, 450), hours=1, by_company=True)
    assert result.charge == 0
    assert result.total == 6450
