from __future__ import annotations

import pytest

from jobspool import JournalCorrupt
from jobspool.journal import Journal


def fill(journal, count):
    return [journal.append({"op": "note", "n": n}).position for n in range(count)]


def names(directory):
    return sorted(path.name for path in directory.iterdir())


def test_positions_count_on_across_segments_and_reopening(tmp_path):
    journal = Journal(tmp_path, segment_records=2)
    assert fill(journal, 3) == [1, 2, 3]
    journal.close()

    journal = Journal(tmp_path, segment_records=2)
    assert fill(journal, 2) == [4, 5]
    journal.close()

    assert names(tmp_path) == [
        "journal-000000000001.log",
        "journal-000000000003.log",
        "journal-000000000005.log",
    ]
    assert [r.position for r in Journal(tmp_path).records()] == [1, 2, 3, 4, 5]


def test_records_after_a_position(tmp_path):
    journal = Journal(tmp_path, segment_records=2)
    fill(journal, 5)
    assert [(r.position, r.op["n"]) for r in journal.records(after=3)] == [(4, 3), (5, 4)]


def test_a_batch_is_written_when_it_is_full(tmp_path):
    journal = Journal(tmp_path, batch=3)
    fill(journal, 2)
    assert names(tmp_path) == []
    fill(journal, 1)
    assert [r.position for r in Journal(tmp_path, readonly=True).records()] == [1, 2, 3]


def test_drop_through_keeps_segments_with_newer_records(tmp_path):
    journal = Journal(tmp_path, segment_records=2)
    fill(journal, 6)
    assert journal.drop_through(5) == 2
    assert names(tmp_path) == ["journal-000000000005.log"]
    assert journal.first == 5


def test_an_incomplete_last_line_is_cut_off(tmp_path):
    journal = Journal(tmp_path)
    fill(journal, 2)
    journal.close()
    path = tmp_path / "journal-000000000001.log"
    whole = path.read_bytes()
    path.write_bytes(whole + b'1234abcd {"op":"no')

    journal = Journal(tmp_path)
    assert path.read_bytes() == whole
    assert fill(journal, 1) == [3]


def test_a_damaged_line_is_an_error(tmp_path):
    journal = Journal(tmp_path)
    fill(journal, 3)
    journal.close()
    path = tmp_path / "journal-000000000001.log"
    path.write_bytes(path.read_bytes().replace(b'"n":1', b'"n":7'))

    with pytest.raises(JournalCorrupt, match="record 2"):
        Journal(tmp_path)
