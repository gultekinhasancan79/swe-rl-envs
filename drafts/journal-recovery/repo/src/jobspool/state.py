"""The queue in memory.

``QueueState`` changes only through ``apply``. The spool applies each record
right after appending it, and recovery applies the same records again, so a
record has to carry every decision that was made: nothing in here looks at the
clock or at the options of the spool.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterator

from .errors import JournalCorrupt
from .journal import Record

QUEUED = "queued"
LEASED = "leased"
DEAD = "dead"


@dataclass
class Job:
    """An unfinished job. ``id`` is the position of its submit record."""

    id: int
    payload: Any
    topic: str
    max_attempts: int
    ready_at: float
    status: str = QUEUED
    attempts: int = 0
    #: Position of the claim record the job is held under.
    lease: int | None = None
    worker: str | None = None
    until: float | None = None
    error: str | None = None

    def claimable(self, now: float) -> bool:
        if self.status == QUEUED:
            return self.ready_at <= now
        return self.status == LEASED and self.until is not None and self.until <= now


class QueueState:
    def __init__(self) -> None:
        self.jobs: dict[int, Job] = {}
        self.done = 0
        #: Position of the last record that was applied.
        self.position = 0

    # -- queries ---------------------------------------------------------------

    def unfinished(self, topic: str | None = None) -> Iterator[Job]:
        """Unfinished jobs, oldest first."""
        for job_id in sorted(self.jobs):
            job = self.jobs[job_id]
            if topic is None or job.topic == topic:
                yield job

    def next_claimable(self, topic: str, now: float) -> Job | None:
        for job in self.unfinished(topic):
            if job.claimable(now):
                return job
        return None

    def counts(self) -> dict[str, int]:
        counts = {QUEUED: 0, LEASED: 0, DEAD: 0, "done": self.done}
        for job in self.jobs.values():
            counts[job.status] += 1
        return counts

    # -- records ---------------------------------------------------------------

    def apply(self, record: Record) -> None:
        op = record.op
        kind = op.get("op")
        if kind == "submit":
            self._submit(record.position, op)
        elif kind == "claim":
            self._claim(self._job(record), record)
        elif kind == "extend":
            self._job(record).until = op["until"]
        elif kind == "done":
            del self.jobs[self._job(record).id]
            self.done += 1
        elif kind == "fail":
            self._fail(self._job(record), op)
        elif kind == "retry":
            self._retry(self._job(record), op)
        elif kind == "cancel":
            del self.jobs[self._job(record).id]
        else:
            raise JournalCorrupt(f"record {record.position}: unknown op {kind!r}")
        self.position = record.position

    def _job(self, record: Record) -> Job:
        job = self.jobs.get(record.op["job"])
        if job is None:
            raise JournalCorrupt(
                f"record {record.position} is about job {record.op['job']}, "
                "which does not exist"
            )
        return job

    def _submit(self, position: int, op: dict[str, Any]) -> None:
        self.jobs[position] = Job(
            id=position,
            payload=op["payload"],
            topic=op["topic"],
            max_attempts=op["max_attempts"],
            ready_at=op["ready_at"],
        )

    def _claim(self, job: Job, record: Record) -> None:
        job.status = LEASED
        job.attempts += 1
        job.lease = record.position
        job.worker = record.op["worker"]
        job.until = record.op["until"]

    def _fail(self, job: Job, op: dict[str, Any]) -> None:
        job.status = DEAD if op["dead"] else QUEUED
        job.ready_at = op["ready_at"]
        job.error = op["error"]
        job.lease = job.worker = job.until = None

    def _retry(self, job: Job, op: dict[str, Any]) -> None:
        job.status = QUEUED
        job.attempts = 0
        job.ready_at = op["ready_at"]

    # -- snapshots -------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "done": self.done,
            "jobs": [asdict(job) for job in self.unfinished()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QueueState:
        state = cls()
        state.position = data["position"]
        state.done = data["done"]
        for fields in data["jobs"]:
            job = Job(**fields)
            state.jobs[job.id] = job
        return state
