"""The command line, run in process."""

from __future__ import annotations

import json

import pytest

from tillbook.cli import main

SALES = [
    {"shop": "midtown", "sale": "m-1", "rev": 1, "at": "2025-05-12T16:00:00Z", "amount": 1000},
    {"shop": "midtown", "sale": "m-2", "rev": 1, "at": "2025-05-12T18:00:00Z", "amount": 2550},
    {"shop": "midtown", "sale": "m-3", "rev": 1, "at": "2025-05-13T16:00:00Z", "amount": 700},
    {"shop": "midtown", "sale": "m-4", "rev": 1, "at": "2025-05-14T16:00:00Z", "amount": 800},
]


@pytest.fixture
def tillbook(fixtures, tmp_path):
    """Run a command on a journal made of ``records``."""

    def call(command: str, records: list[dict], *extra: str) -> int:
        journal = tmp_path / "journal.jsonl"
        journal.write_text("".join(json.dumps(record) + "\n" for record in records))
        settings = ["--shops", str(fixtures / "shops.json"), "--checkpoint", str(tmp_path / "state.json")]
        return main([command, *settings, *extra, *([] if command == "pages" else [str(journal)])])

    return call


def test_a_second_run_carries_on_from_the_checkpoint(tillbook, capsys, tmp_path):
    assert tillbook("run", SALES[:3]) == 0
    first = capsys.readouterr().out
    assert tillbook("run", SALES[2:]) == 0
    second = capsys.readouterr().out

    days = [json.loads(line) for line in (first + second).splitlines()]
    assert [(day["day"], day["sales"], day["net"]) for day in days] == [
        ("2025-05-12", 2, 3550),
        ("2025-05-13", 1, 700),
    ]

    (tmp_path / "statements.jsonl").write_text(first + second)
    assert tillbook("audit", SALES, "--statements", str(tmp_path / "statements.jsonl")) == 0
    assert capsys.readouterr().out == "midtown: journal 50.50, book 50.50, ok\n"


def test_a_refused_record_ends_the_run_with_exit_code_2(tillbook, capsys):
    assert tillbook("run", [SALES[0], SALES[1] | {"shop": "airport"}, SALES[2]]) == 2
    assert "unknown shop 'airport'" in capsys.readouterr().err

    assert tillbook("pages", []) == 0
    assert capsys.readouterr().out.splitlines()[-1].split() == [
        "2025-05-12", "24", "1", "10.00", "10.00", "0", "0.00", "10.00",
    ]
