"""Shared fixtures for the tillbook test suite."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from tillbook import Desk, Record, Shop

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    """Directory holding the checked-in journal and shop file."""
    return FIXTURES


@pytest.fixture
def harbour() -> Shop:
    return Shop("harbour", "Europe/Berlin", grace_hours=6, keep_days=3)


@pytest.fixture
def desk(harbour) -> Desk:
    return Desk([harbour])


@pytest.fixture
def record():
    """Write a record for ``harbour`` in one line. No amount means a void."""

    def make(sale_id: str, at: str, amount: int | None = None, rev: int = 1) -> Record:
        return Record("harbour", sale_id, rev, datetime.fromisoformat(at), amount)

    return make
