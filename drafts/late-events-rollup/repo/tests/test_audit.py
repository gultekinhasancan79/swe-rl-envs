"""The balance check against the journal."""

from __future__ import annotations

from tillbook.audit import balance
from tillbook.report import balance_line


def test_the_latest_version_of_each_sale_counts(record):
    journal = [
        record("a", "2025-05-12T09:00:00Z", 500),
        record("b", "2025-05-12T10:00:00Z", 900),
        record("b", "2025-05-12T10:00:00Z", 300, rev=2),
        record("a", "2025-05-12T09:00:00Z", rev=2),
    ]

    [result] = balance(journal, [{"shop": "harbour", "net": 250}, {"shop": "harbour", "net": 50}])

    assert (result.journal, result.book, result.difference) == (300, 300, 0)


def test_missing_money_is_reported(record):
    [result] = balance([record("a", "2025-05-12T09:00:00Z", 1500)], [])

    assert balance_line(result) == "harbour: journal 15.00, book 0.00, off by -15.00"
