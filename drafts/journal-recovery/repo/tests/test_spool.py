from __future__ import annotations

import pytest

from jobspool import Spool, SpoolClosed, StaleLease, UnknownJob


@pytest.fixture
def spool(tmp_path, clock):
    with Spool(tmp_path / "spool", clock=clock) as spool:
        yield spool


def test_oldest_job_first(spool):
    first = spool.submit("a")
    second = spool.submit("b")
    assert spool.claim("w").job_id == first
    assert spool.claim("w").job_id == second
    assert spool.claim("w") is None


def test_topics_and_delays(spool, clock):
    spool.submit("later", delay=10)
    spool.submit("mail", topic="mail")
    assert spool.claim("w") is None
    assert spool.claim("w", topic="mail").payload == "mail"
    clock.advance(10)
    assert spool.claim("w").payload == "later"


def test_complete_removes_the_job(spool):
    job_id = spool.submit("a")
    spool.complete(spool.claim("w"))
    assert spool.jobs() == []
    assert spool.stats() == {"queued": 0, "leased": 0, "dead": 0, "done": 1}
    with pytest.raises(UnknownJob):
        spool.get(job_id)


def test_fail_until_dead_then_retry(spool, clock):
    job_id = spool.submit("a", max_attempts=2)
    spool.fail(spool.claim("w"), "boom", retry_in=5)
    assert spool.claim("w") is None
    clock.advance(5)
    spool.fail(spool.claim("w"), "boom again")
    assert (spool.get(job_id).status, spool.get(job_id).error) == ("dead", "boom again")
    spool.retry(job_id)
    assert spool.claim("w").attempt == 1


def test_a_replaced_lease_is_stale(spool, clock):
    spool.submit("a")
    old = spool.claim("w1", lease_for=30)
    clock.advance(30)
    new = spool.claim("w2", lease_for=30)
    assert new.attempt == 2
    with pytest.raises(StaleLease):
        spool.complete(old)
    spool.complete(spool.extend(new, 60))


def test_closed_spool(tmp_path):
    spool = Spool(tmp_path)
    spool.close()
    spool.close()
    with pytest.raises(SpoolClosed):
        spool.submit("a")
