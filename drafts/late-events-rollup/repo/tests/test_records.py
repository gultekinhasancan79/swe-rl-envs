"""Parsing and validation of till records."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tillbook import BadRecord, Record, parse_record


def test_a_sale_is_read_from_a_journal_line():
    line = '{"shop": "harbour", "sale": "h-1", "rev": 1, "at": "2025-03-28T10:14:02+01:00", "amount": 1250}'

    assert parse_record(line) == Record(
        "harbour", "h-1", 1, datetime(2025, 3, 28, 9, 14, 2, tzinfo=UTC), 1250
    )


def test_a_void_has_no_amount_and_survives_a_round_trip():
    void = parse_record(
        {"shop": "harbour", "sale": "h-1", "rev": 2, "at": "2025-03-28T09:14:02Z", "void": True}
    )

    assert void.is_void
    assert parse_record(void.as_dict()) == void


@pytest.mark.parametrize(
    "change",
    [
        {"amount": 12.5},
        {"at": "2025-03-28T09:14:02"},
        {"void": True},
        {"rev": 0},
    ],
)
def test_a_record_that_makes_no_sense_is_refused(change):
    good = {"shop": "harbour", "sale": "h-1", "rev": 1, "at": "2025-03-28T09:14:02Z", "amount": 5}

    with pytest.raises(BadRecord):
        parse_record(good | change)
