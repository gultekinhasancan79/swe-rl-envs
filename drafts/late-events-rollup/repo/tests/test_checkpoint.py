"""Saving a desk and carrying on from the file."""

from __future__ import annotations

import json

import pytest

from tillbook import TillbookError, load, save


def test_open_pages_are_the_same_after_a_restart(desk, harbour, record, tmp_path):
    desk.receive([record("a", "2025-05-12T09:00:00Z", 500)])
    desk.receive([record("b", "2025-05-13T09:00:00Z", 700), record("c", "2025-05-13T10:00:00Z", 200)])
    desk.receive([record("a", "2025-05-12T09:00:00Z", rev=2), record("c", "2025-05-13T10:00:00Z", rev=2)])
    save(desk, tmp_path / "state.json")

    again = load(tmp_path / "state.json", [harbour])

    assert again.open_pages("harbour") == desk.open_pages("harbour")
    assert again.registered("harbour") == desk.registered("harbour") == 3
    following = [record("d", "2025-05-14T09:00:00Z", 100)]
    assert again.receive(following) == desk.receive(following)


def test_a_checkpoint_of_another_format_is_refused(desk, harbour, tmp_path):
    path = tmp_path / "state.json"
    save(desk, path)
    path.write_text(json.dumps(json.loads(path.read_text()) | {"format": 1}))

    with pytest.raises(TillbookError, match="format 1"):
        load(path, [harbour])
