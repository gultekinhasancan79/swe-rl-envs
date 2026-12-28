"""Rebuild the queue from what is on disk."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .errors import JournalGap
from .journal import Journal
from .snapshot import SnapshotStore
from .state import QueueState


def recover(
    directory: Path, *, readonly: bool = False, **options: Any
) -> tuple[QueueState, Journal]:
    """Load the snapshot, then apply the records that came after it.

    ``options`` are passed on to :class:`Journal`.
    """
    stored = SnapshotStore(directory).load()
    state = QueueState() if stored is None else QueueState.from_dict(stored)

    journal = Journal(directory, readonly=readonly, **options)
    if journal.first is not None and journal.first > state.position + 1:
        raise JournalGap(
            f"{directory}: records {state.position + 1} to {journal.first - 1} "
            "are missing"
        )
    for record in journal.records(after=state.position):
        state.apply(record)
    return state, journal
