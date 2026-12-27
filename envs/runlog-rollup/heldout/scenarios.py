"""Generated scenarios for the runlog-rollup judge gate.

Runs in the supervisor. Shards are written from counts chosen for this run, so
the expected result is known before the candidate reads anything, and there is
no reference implementation here for a candidate to borrow.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

from supervisor import Violation, clip, expect

STATUSES = ("passed", "failed", "skipped", "timeout")


def totals(files: list[dict]) -> dict:
    counts: Counter = Counter()
    for file in files:
        counts.update(file["status_counts"])
    return {
        "record_count": sum(file["record_count"] for file in files),
        "status_counts": dict(counts),
        "total_duration_ms": sum(file["total_duration_ms"] for file in files),
    }


def make_shard(rng, directory: Path, *, bad_lines: int = 0,
               largest: int = 15, name: str = "") -> tuple[dict, list[int]]:
    """Write one shard; return its expected summary and its bad line numbers."""
    statuses = rng.choices(STATUSES, weights=[rng.randint(0, 4) or 0.1 for _ in STATUSES],
                           k=rng.randint(0, largest))
    records = [
        {
            "run_id": f"{rng.getrandbits(32):08x}",
            "pipeline": f"pipeline-{rng.randint(1, 5)}",
            "status": status,
            "duration_ms": rng.randint(0, 10**6),
            "owner": f"team-{rng.randint(1, 6)}",
        }
        for status in statuses
    ]
    lines = [json.dumps(record) for record in records]
    for _ in range(bad_lines):
        lines.insert(rng.randint(0, len(lines)), rng.choice([
            '{"run_id": "cut-off", "status":',
            '["not", "an", "object"]',
            '{"run_id": "r", "pipeline": "p", "status": "exploded", "duration_ms": 1, "owner": "o"}',
            '{"run_id": "r", "status": "passed"}',
        ]) + " ")
    bad = [number for number, line in enumerate(lines, 1) if line.endswith(" ")]
    path = directory / (name or f"{rng.getrandbits(48):012x}.jsonl")
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return {
        "path": str(path),
        "record_count": len(records),
        "status_counts": dict(Counter(statuses)),
        "total_duration_ms": sum(record["duration_ms"] for record in records),
        "owners": sorted({record["owner"] for record in records}),
    }, bad


def shards(rng, sandbox, count: int, largest: int = 15, bad_lines: int = 0) -> list[dict]:
    directory = sandbox.directory("shards-")
    # Shards of different runners share base names, as real ones do.
    return [make_shard(rng, directory, largest=largest, bad_lines=bad_lines,
                       name=f"runner-{n % 3}/shard-{n // 3}.jsonl")[0] for n in range(count)]


def rollup(fewest: int, most: int, largest: int = 15, bad_lines: int = 0):
    def scenario(worker, rng, sandbox) -> None:
        files = shards(rng, sandbox, rng.randint(fewest, most), largest, bad_lines)
        for order in (files, files, files[::-1] + files[:1]):
            answer = worker.ask({"do": "rollup", "strict": not bad_lines,
                                 "paths": [file["path"] for file in order]})
            expect(answer, {"files": order, **totals(order)}, "rollup")
    return scenario


def summarize(worker, rng, sandbox) -> None:
    file = make_shard(rng, sandbox.directory("shards-"))[0]
    for _ in range(3):
        expect(worker.ask({"do": "summarize", "path": file["path"]}), file, "summary")


def pick(rng) -> list[str]:
    return rng.choices(STATUSES, k=rng.randint(1, 9))


def omitted_accumulator(worker, rng, sandbox) -> None:
    kept = {}
    for _ in range(40):
        statuses = pick(rng)
        answer = worker.ask({"do": "accumulate", "statuses": statuses})
        expect(answer.get("counts"), dict(Counter(statuses)), "tally without an accumulator")
        expect(answer.get("absent"), 0, "a status that never occurred")
        if answer.get("handle") in kept:
            raise Violation("two calls without an accumulator returned the same counter")
        kept[answer.get("handle")] = dict(Counter(statuses))
    for number, counts in kept.items():
        expect(worker.ask({"do": "inspect", "handle": number}), {"counts": counts},
               "an earlier tally after later calls")


def supplied_accumulator(empty: bool, keyword: bool):
    def scenario(worker, rng, sandbox) -> None:
        running = Counter() if empty else Counter(pick(rng))
        number = worker.ask({"do": "counter", "counts": dict(running)}).get("handle")
        for _ in range(3):
            statuses = pick(rng)
            running.update(statuses)
            answer = worker.ask({"do": "accumulate", "statuses": statuses,
                                 "into": number, "keyword": keyword})
            expect(answer, {"handle": number, "counts": dict(running), "absent": 0},
                   "tally into the caller's counter")
        expect(worker.ask({"do": "inspect", "handle": number}), {"counts": dict(running)},
               "the caller's counter afterwards")
    return scenario


def cli(sandbox, *args: str) -> tuple[int | None, str, str]:
    return sandbox.run(["-m", "runlog", *args], timeout=30,
                       cwd=sandbox.directory("cli-", writable=True))


def text_report(files: list[dict]) -> str:
    """The report the task calls stable, line for line."""
    def body(entry: dict, last: str) -> list[str]:
        counts, total = entry["status_counts"], entry["record_count"]
        rate = counts.get("passed", 0) / total if total else 0.0
        return [
            " ".join([f"  total={total}", *(f"{name}={counts.get(name, 0)}" for name in STATUSES)]),
            f"  duration {entry['total_duration_ms']} ms | pass rate {rate:.1%} | {last}",
        ]

    lines = ["runlog report", "=============", ""]
    for file in files:
        lines += [file["path"], *body(file, f"owners {', '.join(file['owners']) or '-'}"), ""]
    lines += ["OVERALL", *body(totals(files), f"files {len(files)}")]
    return "\n".join(lines) + "\n"


def cli_json(worker, rng, sandbox) -> None:
    files = shards(rng, sandbox, rng.randint(1, 6))
    code, out, _ = cli(sandbox, "--format", "json", *(file["path"] for file in files))
    expect(code, 0, "exit status")
    try:
        payload = json.loads(out)
    except (ValueError, RecursionError):
        raise Violation(f"output is not JSON: {clip(out)}") from None
    expect(payload, {"files": files, "overall": totals(files)}, "JSON report")


def cli_text(worker, rng, sandbox) -> None:
    files = shards(rng, sandbox, rng.randint(1, 6))
    code, out, _ = cli(sandbox, *(file["path"] for file in files))
    expect(code, 0, "exit status")
    expect(out.split("\n"), text_report(files).split("\n"), "text report line")


def cli_missing_file(worker, rng, sandbox) -> None:
    path = sandbox.directory("shards-") / f"{rng.getrandbits(48):012x}.jsonl"
    code, _, err = cli(sandbox, str(path))
    expect(code, 3, "exit status for a missing file")
    if "no such record file" not in err:
        raise Violation(f"missing file not reported: {clip(err)}")


def cli_bad_lines(worker, rng, sandbox) -> None:
    file, bad = make_shard(rng, sandbox.directory("shards-"), bad_lines=rng.randint(1, 3))
    code, _, err = cli(sandbox, file["path"])
    expect(code, 2, "exit status for a bad record")
    if not re.search(re.escape(f"{Path(file['path']).name}:{bad[0]}") + r"(?!\d)", err):
        raise Violation(f"first bad line {bad[0]} not named: {clip(err)}")
    files = shards(rng, sandbox, rng.randint(2, 6), bad_lines=rng.randint(1, 3))
    code, out, _ = cli(sandbox, "--skip-bad-lines", *(file["path"] for file in files))
    expect(code, 0, "exit status with --skip-bad-lines")
    expect(out.split("\n"), text_report(files).split("\n"),
           "text report line with --skip-bad-lines")


SCENARIOS = [
    *[("rollup over several shards", rollup(2, 6))] * 3,
    *[("rollup over several shards, bad lines skipped", rollup(4, 6, bad_lines=2))] * 2,
    ("rollup over many shards", rollup(12, 25)),
    ("rollup over large shards", rollup(2, 3, largest=2000)),
    ("rollup over one shard or none", rollup(0, 1)),
    *[("one file summarized repeatedly", summarize)] * 3,
    *[("accumulator omitted", omitted_accumulator)] * 3,
    *[(f"accumulator supplied ({'empty' if empty else 'filled'}, "
       f"{'keyword' if keyword else 'positional'})", supplied_accumulator(empty, keyword))
      for empty in (True, False) for keyword in (True, False)],
    # Again, in the same process: the calls above must not have left a trace.
    ("accumulator omitted", omitted_accumulator),
    ("rollup over several shards", rollup(2, 6)),
    *[("command line, JSON", cli_json)] * 2,
    *[("command line, text", cli_text)] * 2,
    ("command line, missing file", cli_missing_file),
    *[("command line, bad lines", cli_bad_lines)] * 2,
]
