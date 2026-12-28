"""The rules of the book, one at a time."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from tillbook import Desk, Record, Statement, UnknownShop

MONDAY, TUESDAY, WEDNESDAY = date(2025, 5, 12), date(2025, 5, 13), date(2025, 5, 14)


def test_a_day_is_closed_when_the_watermark_reaches_its_end(desk, record):
    # Tuesday starts at 22:00 UTC, and there are six hours of grace.
    assert desk.receive([record("a", "2025-05-12T09:00:00Z", 500)]) == []
    assert desk.receive([record("b", "2025-05-13T03:59:59Z", 700)]) == []

    statements = desk.receive([record("c", "2025-05-13T04:00:00Z", 900)])

    assert statements == [
        Statement("harbour", MONDAY, 24, sales=1, takings=500, largest=500, late=0, corrections=0)
    ]
    assert [(page.day, page.sales) for page in desk.open_pages("harbour")] == [(TUESDAY, 2)]


def test_a_sale_for_a_closed_day_goes_on_the_oldest_open_page(desk, record):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 500)])
    desk.receive([record("b", "2025-05-13T09:00:00Z", 700)])

    assert desk.receive([record("c", "2025-05-12T10:00:00Z", 900)]) == []

    assert desk.open_pages("harbour") == [
        Statement("harbour", TUESDAY, 24, sales=2, takings=1600, largest=900, late=1, corrections=0)
    ]


def test_a_correction_on_an_open_page_replaces_the_old_figures(desk, record):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 500), record("b", "2025-05-12T10:00:00Z", 900)])

    desk.receive([record("b", "2025-05-12T10:00:00Z", 300, rev=2)])

    assert desk.open_pages("harbour") == [
        Statement("harbour", MONDAY, 24, sales=2, takings=800, largest=500, late=0, corrections=0)
    ]


def test_a_correction_can_move_a_sale_to_another_day(desk, record):
    desk.receive([record("a", "2025-05-12T21:50:00Z", 500), record("b", "2025-05-12T09:00:00Z", 100)])

    desk.receive([record("a", "2025-05-12T22:10:00Z", 500, rev=2)])

    monday, tuesday = desk.open_pages("harbour")
    assert (monday.sales, monday.takings, monday.largest) == (1, 100, 100)
    assert (tuesday.sales, tuesday.takings, tuesday.late) == (1, 500, 0)


def test_a_void_after_the_statement_is_a_correction_on_the_open_page(desk, record):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 500)])
    desk.receive([record("b", "2025-05-13T09:00:00Z", 700)])

    assert desk.receive([record("a", "2025-05-12T09:00:00Z", rev=2)]) == []

    [tuesday] = desk.open_pages("harbour")
    assert (tuesday.sales, tuesday.takings, tuesday.corrections, tuesday.net) == (1, 700, -500, 200)


def test_days_without_sales_get_a_statement_too(desk, record):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 500)])

    statements = desk.receive([record("b", "2025-05-15T09:00:00Z", 700)])

    assert [(s.day.day, s.sales, s.largest) for s in statements] == [(12, 1, 500), (13, 0, 0), (14, 0, 0)]


def test_repeated_and_outdated_versions_are_ignored(desk, record):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 400, rev=2)])

    desk.receive([
        record("a", "2025-05-12T09:00:00Z", 400, rev=2),
        record("a", "2025-05-19T09:00:00Z", 500, rev=1),
    ])

    [monday] = desk.open_pages("harbour")
    assert (monday.day, monday.sales, monday.takings) == (MONDAY, 1, 400)


def test_a_void_that_overtakes_its_sale_keeps_it_out(desk, record):
    desk.receive([
        record("a", "2025-05-12T09:00:00Z", rev=2),
        record("a", "2025-05-12T09:00:00Z", 500, rev=1),
    ])

    [monday] = desk.open_pages("harbour")
    assert (monday.sales, monday.takings, monday.corrections) == (0, 0, 0)


def test_a_day_of_25_hours_is_closed_an_hour_later(desk, record):
    desk.receive([record("a", "2025-10-26T09:00:00Z", 500)])

    assert desk.receive([record("b", "2025-10-27T04:59:59Z", 700)]) == []
    [sunday] = desk.receive([record("c", "2025-10-27T05:00:00Z", 900)])

    assert (sunday.day, sunday.hours) == (date(2025, 10, 26), 25)


def test_the_register_forgets_sales_after_the_keep_days(desk, record):
    for day in range(12, 16):
        desk.receive([record(f"s-{day}", f"2025-05-{day}T09:00:00Z", 100)])
    assert desk.registered("harbour") == 4

    desk.receive([record("s-16", "2025-05-16T09:00:00Z", 100)])

    assert desk.registered("harbour") == 4


def test_sales_in_order_can_be_cut_into_any_batches(harbour, record):
    sales = [record(f"s-{n}", f"2025-05-{12 + n // 3}T{10 + n % 3}:00:00Z", 100 + n) for n in range(12)]
    whole, single = Desk([harbour]), Desk([harbour])

    assert whole.receive(sales) == [s for sale in sales for s in single.receive([sale])]
    assert whole.open_pages("harbour") == single.open_pages("harbour")


def test_an_unknown_shop_is_refused_and_what_came_before_it_stays(desk, record):
    stray = Record("airport", "x", 1, datetime.fromisoformat("2025-05-12T09:00:00Z"), 100)

    with pytest.raises(UnknownShop, match="airport"):
        desk.receive([record("a", "2025-05-12T09:00:00Z", 500), stray, record("b", "2025-05-12T09:30:00Z", 1)])

    assert [page.takings for page in desk.open_pages("harbour")] == [500]
