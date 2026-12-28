from __future__ import annotations

import json

from jobspool import Spool, inspect
from jobspool.cli import main


def contents(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir()}


def test_inspect(tmp_path, capsys):
    with Spool(tmp_path) as spool:
        spool.submit("a")
        spool.submit("b")
        spool.complete(spool.claim("w"))
    assert main(["inspect", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "counts": {"queued": 1, "leased": 0, "dead": 0, "done": 1},
        "position": 4,
        "segments": ["journal-000000000001.log"],
    }


def test_inspect_leaves_an_incomplete_line_alone(tmp_path):
    with Spool(tmp_path) as spool:
        spool.submit("a")
    with open(tmp_path / "journal-000000000001.log", "ab") as segment:
        segment.write(b"0000")
    before = contents(tmp_path)
    assert [job["payload"] for job in inspect(tmp_path, jobs=True)["jobs"]] == ["a"]
    assert contents(tmp_path) == before


def test_compact_command(tmp_path, capsys):
    with Spool(tmp_path) as spool:
        spool.submit("a")
    assert main(["compact", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "1 segment(s) deleted\n"


def test_missing_directory(tmp_path, capsys):
    assert main(["inspect", str(tmp_path / "nope")]) == 3
    assert "no such spool" in capsys.readouterr().err
