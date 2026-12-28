"""A few days of one shop, compared with the till roll."""

from __future__ import annotations

from datetime import date

from tillbook import Desk, Statement, load_shops, parse_record


def test_statements_for_harbour_match_the_till_roll(fixtures):
    desk = Desk(load_shops(fixtures / "shops.json"))
    lines = (fixtures / "harbour.jsonl").read_text(encoding="utf-8").splitlines()

    statements = [s for line in lines for s in desk.receive([parse_record(line)])]

    assert statements == [
        Statement("harbour", date(2025, 5, 12), 24, sales=3, takings=4735, largest=2275, late=0, corrections=0),
        Statement("harbour", date(2025, 5, 13), 24, sales=3, takings=5415, largest=3150, late=0, corrections=0),
        Statement("harbour", date(2025, 5, 14), 24, sales=2, takings=2455, largest=2010, late=0, corrections=0),
    ]
