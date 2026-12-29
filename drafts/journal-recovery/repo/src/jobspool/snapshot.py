"""The snapshot file: the whole queue state in one line."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .codec import BadLine, decode, encode
from .errors import SnapshotCorrupt


class SnapshotStore:
    """Loads and replaces the snapshot of one spool directory."""

    def __init__(self, directory: Path) -> None:
        self._path = directory / "snapshot"
        self._draft = directory / "snapshot.tmp"

    def load(self) -> dict[str, Any] | None:
        """The stored state, or None when no snapshot was taken yet."""
        try:
            line = self._path.read_bytes()
        except FileNotFoundError:
            return None
        try:
            return decode(line)
        except BadLine as exc:
            raise SnapshotCorrupt(f"{self._path}: {exc}") from None

    def write(self, state: dict[str, Any]) -> None:
        """Replace the snapshot in one step.

        The draft is complete on disk before it takes the final name, so a
        reader finds the previous snapshot or the new one, never half of it.
        """
        with open(self._draft, "wb") as draft:
            draft.write(encode(state))
            draft.flush()
            os.fsync(draft.fileno())
        os.replace(self._draft, self._path)
