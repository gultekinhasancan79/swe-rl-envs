from __future__ import annotations

import shutil

import pytest

from jobspool import JournalGap, Spool


def payloads(spool):
    return [job.payload for job in spool.jobs()]


def test_everything_is_there_after_a_restart(tmp_path, clock):
    with Spool(tmp_path, clock=clock) as spool:
        spool.submit("a")
        spool.submit("b")
        lease = spool.claim("w")
        before = spool.jobs()

    with Spool(tmp_path, clock=clock) as spool:
        assert spool.jobs() == before
        spool.complete(lease)
        assert payloads(spool) == ["b"]


def test_a_kill_costs_no_more_than_the_open_batch(tmp_path):
    spool = Spool(tmp_path, batch=3)
    for n in range(5):
        spool.submit(n)
    # Not closed: the process was killed.
    assert payloads(Spool(tmp_path)) == [0, 1, 2]


def test_compaction_replaces_the_segments(tmp_path, clock):
    with Spool(tmp_path, segment_records=2, clock=clock) as spool:
        for n in range(5):
            spool.submit(n)
        spool.claim("w")
        before = spool.jobs()
        old = [path for path in tmp_path.iterdir()]
        assert spool.compact() == len(old) == 3

    assert (tmp_path / "snapshot").exists()
    assert not any(path.exists() for path in old)
    with Spool(tmp_path, clock=clock) as spool:
        assert spool.jobs() == before


def test_records_after_a_compaction_are_replayed(tmp_path):
    with Spool(tmp_path) as spool:
        spool.submit("a")
        spool.compact()
        spool.submit("b")
        spool.complete(spool.claim("w"))
    with Spool(tmp_path) as spool:
        assert payloads(spool) == ["b"]
        assert spool.stats()["done"] == 1


def test_compact_every(tmp_path):
    with Spool(tmp_path, compact_every=4) as spool:
        for n in range(6):
            spool.submit(n)
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "journal-000000000005.log",
        "snapshot",
    ]
    assert payloads(Spool(tmp_path)) == [0, 1, 2, 3, 4, 5]


def test_kill_before_the_old_segments_are_deleted(tmp_path):
    live, killed = tmp_path / "live", tmp_path / "killed"
    with Spool(live, segment_records=2) as spool:
        for n in range(5):
            spool.submit(n)
        shutil.copytree(live, killed)
        spool.compact()
    shutil.copy(live / "snapshot", killed)

    with Spool(killed) as spool:
        assert payloads(spool) == [0, 1, 2, 3, 4]
        spool.submit(5)
    assert payloads(Spool(killed)) == [0, 1, 2, 3, 4, 5]


def test_jobs_submitted_after_an_idle_night_survive(tmp_path):
    with Spool(tmp_path) as spool:
        for n in range(3):
            spool.submit(n)
            spool.complete(spool.claim("w"))
        spool.compact()

    with Spool(tmp_path) as spool:
        spool.submit("monday")
        spool.submit("tuesday")
        assert payloads(spool) == ["monday", "tuesday"]

    with Spool(tmp_path) as spool:
        assert payloads(spool) == ["monday", "tuesday"]


def test_a_journal_that_starts_too_late_is_an_error(tmp_path):
    with Spool(tmp_path, segment_records=2) as spool:
        for n in range(5):
            spool.submit(n)
    (tmp_path / "journal-000000000001.log").unlink()
    with pytest.raises(JournalGap, match="records 1 to 2"):
        Spool(tmp_path)
