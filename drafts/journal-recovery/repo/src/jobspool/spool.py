"""The public face of the package."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import Any, Callable

from .compaction import compact
from .errors import SpoolClosed, StaleLease, UnknownJob
from .recovery import recover
from .snapshot import SnapshotStore
from .state import DEAD, LEASED, Job


@dataclass(frozen=True)
class Lease:
    """The right to work on a job. Plain data: it may outlive the process."""

    job_id: int
    number: int
    worker: str
    attempt: int
    expires_at: float
    payload: Any = None


class Spool:
    """A job queue in ``directory``. One process at a time may have it open.

    ``batch`` and ``segment_records`` are described in :class:`Journal`.
    ``compact_every`` compacts by itself whenever that many records were added
    since the last compaction.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str],
        *,
        batch: int = 1,
        segment_records: int = 1000,
        compact_every: int | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._compact_every = compact_every
        self._added = 0
        self._snapshots = SnapshotStore(self._directory)
        self._state, self._journal = recover(
            self._directory, batch=batch, segment_records=segment_records
        )
        self._closed = False

    def __enter__(self) -> Spool:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    # -- producing -------------------------------------------------------------

    def submit(
        self,
        payload: Any,
        *,
        topic: str = "default",
        delay: float = 0.0,
        max_attempts: int = 5,
    ) -> int:
        """Queue a job and return its id."""
        return self._add(
            {
                "op": "submit",
                "payload": payload,
                "topic": topic,
                "max_attempts": max_attempts,
                "ready_at": self._clock() + delay,
            }
        )

    def cancel(self, job_id: int) -> None:
        """Drop an unfinished job, whatever its status."""
        self.get(job_id)
        self._add({"op": "cancel", "job": job_id})

    def retry(self, job_id: int) -> None:
        """Put a dead job back into the queue with its attempts reset."""
        job = self.get(job_id)
        if job.status != DEAD:
            raise ValueError(f"job {job_id} is {job.status}, not dead")
        self._add({"op": "retry", "job": job_id, "ready_at": self._clock()})

    # -- working ---------------------------------------------------------------

    def claim(
        self, worker: str, *, topic: str = "default", lease_for: float = 60.0
    ) -> Lease | None:
        """Lease the oldest job that is ready, or return None."""
        self._check_open()
        now = self._clock()
        job = self._state.next_claimable(topic, now)
        if job is None:
            return None
        until = now + lease_for
        number = self._add(
            {"op": "claim", "job": job.id, "worker": worker, "until": until}
        )
        return Lease(job.id, number, worker, job.attempts, until, job.payload)

    def extend(self, lease: Lease, lease_for: float = 60.0) -> Lease:
        """Move the end of a lease to ``lease_for`` seconds from now."""
        self._held(lease)
        until = self._clock() + lease_for
        self._add({"op": "extend", "job": lease.job_id, "until": until})
        return replace(lease, expires_at=until)

    def complete(self, lease: Lease) -> None:
        """Finish the job. It leaves the queue for good."""
        self._held(lease)
        self._add({"op": "done", "job": lease.job_id})

    def fail(self, lease: Lease, error: str = "", *, retry_in: float = 0.0) -> None:
        """Give the job back, or bury it when it has no attempts left."""
        job = self._held(lease)
        self._add(
            {
                "op": "fail",
                "job": job.id,
                "error": error,
                "dead": job.attempts >= job.max_attempts,
                "ready_at": self._clock() + retry_in,
            }
        )

    def _held(self, lease: Lease) -> Job:
        self._check_open()
        job = self._state.jobs.get(lease.job_id)
        if job is None or job.status != LEASED or job.lease != lease.number:
            raise StaleLease(f"lease {lease.number} on job {lease.job_id}")
        return job

    # -- looking ---------------------------------------------------------------

    def get(self, job_id: int) -> Job:
        self._check_open()
        job = self._state.jobs.get(job_id)
        if job is None:
            raise UnknownJob(f"no unfinished job {job_id}")
        return replace(job)

    def jobs(self, topic: str | None = None) -> list[Job]:
        """Copies of all unfinished jobs, oldest first."""
        self._check_open()
        return [replace(job) for job in self._state.unfinished(topic)]

    def stats(self) -> dict[str, int]:
        self._check_open()
        return self._state.counts()

    # -- upkeep ----------------------------------------------------------------

    def sync(self) -> None:
        """Write out the records of an unfinished batch."""
        self._check_open()
        self._journal.flush()

    def compact(self) -> int:
        """Replace the journal by a snapshot; return the segments deleted."""
        self._check_open()
        self._added = 0
        return compact(self._state, self._journal, self._snapshots)

    def close(self) -> None:
        if not self._closed:
            self._journal.close()
            self._closed = True

    def _add(self, op: dict[str, Any]) -> int:
        self._check_open()
        record = self._journal.append(op)
        self._state.apply(record)
        self._added += 1
        if self._compact_every is not None and self._added >= self._compact_every:
            self.compact()
        return record.position

    def _check_open(self) -> None:
        if self._closed:
            raise SpoolClosed(f"{self._directory} was closed")
