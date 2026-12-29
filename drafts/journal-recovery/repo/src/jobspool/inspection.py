"""Look at a spool without opening it for work."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .recovery import recover


def inspect(directory: str | os.PathLike[str], *, jobs: bool = False) -> dict[str, Any]:
    """Describe the spool in ``directory``. Nothing on disk is changed."""
    path = Path(directory)
    state, journal = recover(path, readonly=True)
    report: dict[str, Any] = {
        "counts": state.counts(),
        "position": state.position,
        "segments": [segment.path.name for segment in journal.segments],
    }
    if jobs:
        report["jobs"] = [asdict(job) for job in state.unfinished()]
    return report
