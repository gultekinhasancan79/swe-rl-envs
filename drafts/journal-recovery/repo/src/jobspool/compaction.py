"""Keep the journal short."""

from __future__ import annotations

from .journal import Journal
from .snapshot import SnapshotStore
from .state import QueueState


def compact(state: QueueState, journal: Journal, snapshots: SnapshotStore) -> int:
    """Store ``state`` as the snapshot and delete the segments it replaces.

    The segments go last: until the snapshot is in place they are the only
    copy. Returns the number of deleted segments.
    """
    snapshots.write(state.to_dict())
    journal.roll()
    return journal.drop_through(state.position)
