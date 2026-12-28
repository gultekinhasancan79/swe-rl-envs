from __future__ import annotations

import pytest

from jobspool import SnapshotCorrupt
from jobspool.snapshot import SnapshotStore


def test_nothing_stored_yet(tmp_path):
    assert SnapshotStore(tmp_path).load() is None


def test_write_replaces_the_previous_snapshot(tmp_path):
    store = SnapshotStore(tmp_path)
    store.write({"position": 1})
    store.write({"position": 2})
    assert store.load() == {"position": 2}
    assert [path.name for path in tmp_path.iterdir()] == ["snapshot"]


def test_a_damaged_snapshot_is_an_error(tmp_path):
    store = SnapshotStore(tmp_path)
    store.write({"position": 12})
    path = tmp_path / "snapshot"
    path.write_bytes(path.read_bytes().replace(b"12", b"13"))
    with pytest.raises(SnapshotCorrupt):
        store.load()
