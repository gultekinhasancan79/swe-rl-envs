#!/usr/bin/env python3
"""Hidden check for journal-recovery.

    check.py REPO [--seed TEXT]

Builds spools whose contents are known because this script decided what went
into them, lets the code in REPO/src work on them, and compares. The code under
test runs in worker processes. A worker is told what to do and reports what it
got; what it should have got never leaves this process. Every restart is a new
process.

Kills: while a worker runs, the spool directory is copied each time its contents
have changed. Such a copy is what a kill at that moment would have left behind.
Half-written lines are made from two neighbouring copies.

Exit status 0 when every rule holds, 1 otherwise.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NOW = 1_700_000_000.0
LONG = 1e8  # a lease that does not run out during the check
MAX_ATTEMPTS = 5  # the documented default of submit()
CHANGES = ("submit", "claim", "complete", "fail", "cancel")

RULES = {
    "idle": "ticket: what is done after a compaction and a restart is still "
    "there after the next restart",
    "kill": "README 4 and 1: a kill at any moment leaves a spool that opens, "
    "short of the unwritten batch at most",
    "old": "ticket and README 7: a spool left behind by the current version "
    "opens and keeps every promise from then on",
    "twice": "README 1 and 2: no record is lost and none counts twice",
    "ids": "README 3: ids and lease numbers only ever grow",
    "lease": "README 3: a lease outlives a restart, a replaced one is stale",
    "missing": "README 5: missing records raise JournalGap",
    "damage": "README 5: a damaged line raises JournalCorrupt",
    "inspect": "README 6: inspect changes nothing and tells the truth",
    "api": "ticket: the public interface stays",
}

WORKER = r'''
import json, os, shutil, sys

report = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
job = json.load(sys.stdin)
sys.path.insert(0, job["src"])
out = {"results": [], "images": [], "raised": None}
at = [-1]


def finish():
    sys.setprofile(None)
    json.dump(out, report)
    report.flush()
    os._exit(0)


def problem(exc):
    return {"raised": type(exc).__name__, "text": str(exc)[:300]}


def signature(folder):
    with os.scandir(folder) as entries:
        found = []
        for entry in entries:
            info = entry.stat()
            found.append((entry.name, info.st_ino, info.st_size, info.st_mtime_ns))
    return sorted(found)


def watch(folder, images):
    last = [signature(folder)]

    def look(frame, event, arg):
        try:
            now = signature(folder)
            if now == last[0]:
                return
            last[0] = now
            target = os.path.join(images, "%04d" % len(out["images"]))
            shutil.copytree(folder, target)
            out["images"].append({"op": at[0], "path": target})
        except FileNotFoundError:
            pass

    sys.setprofile(look)


try:
    import jobspool
    from jobspool import Lease, Spool

    folder = job["dir"]
    if job["mode"] == "inspect":
        out["results"].append(jobspool.inspect(folder, jobs=True))
        finish()
    if job["images"]:
        watch(folder, job["images"])
    spool = Spool(folder, clock=lambda: job["now"], **job["options"])
except BaseException as exc:
    out["raised"] = problem(exc)
    finish()

leases = {}


def lease_of(step):
    return leases[step["label"]] if step.get("lease") is None else Lease(**step["lease"])


def plain(lease):
    return {
        "job_id": lease.job_id,
        "number": lease.number,
        "worker": lease.worker,
        "attempt": lease.attempt,
        "expires_at": lease.expires_at,
        "payload": lease.payload,
    }


def run(step):
    do = step["do"]
    if do == "submit":
        return spool.submit(step["label"])
    if do == "claim":
        lease = spool.claim(step["worker"], lease_for=step["lease_for"])
        if lease is None:
            return None
        leases[lease.payload] = lease
        return plain(lease)
    if do == "complete":
        return spool.complete(lease_of(step))
    if do == "fail":
        return spool.fail(lease_of(step), "failed")
    if do == "cancel":
        wanted = [j.id for j in spool.jobs() if j.payload == step["label"]]
        return spool.cancel(wanted[0])
    if do == "dump":
        return {
            "jobs": [[j.id, j.payload, j.status, j.attempts, j.lease] for j in spool.jobs()],
            "stats": spool.stats(),
        }
    if do in ("sync", "compact"):
        getattr(spool, do)()
        return None
    raise AssertionError(do)


for index, step in enumerate(job["steps"]):
    at[0] = index
    try:
        out["results"].append({"value": run(step)})
    except BaseException as exc:
        out["results"].append(problem(exc))
at[0] = len(job["steps"])
if job["end"] == "close":
    try:
        spool.close()
    except BaseException as exc:
        out["raised"] = problem(exc)
finish()
'''


class Broken(Exception):
    """A rule does not hold; the rest of the scenario is pointless."""


class Bench:
    """Runs workers and collects what went wrong."""

    def __init__(self, repo: Path, scratch: Path) -> None:
        self.src = str(repo / "src")
        self.scratch = scratch
        self.worker = scratch / "worker.py"
        self.worker.write_text(WORKER)
        self.failures: dict[str, list[str]] = {}
        self.workers = 0
        self.images = 0
        self._lock = threading.Lock()
        self._folders = 0
        self.hung = False

    def folder(self) -> Path:
        with self._lock:
            self._folders += 1
            path = self.scratch / f"d{self._folders:05d}"
        path.mkdir()
        return path

    def broken(self, rule: str, detail: str) -> Broken:
        """Note a broken rule. Raise the result when going on makes no sense."""
        with self._lock:
            self.failures.setdefault(rule, []).append(detail)
        return Broken(rule)

    def work(self, folder, steps=(), *, mode="spool", options=None, end="close",
             images=None, now=NOW):
        if self.hung:
            raise Broken("hung")
        request = {
            "src": self.src, "dir": str(folder), "steps": list(steps), "mode": mode,
            "options": options or {}, "end": end, "now": now,
            "images": str(images) if images else None,
        }
        with self._lock:
            self.workers += 1
        try:
            done = subprocess.run(
                # The bytecode cache of its own keeps start-up short and any
                # __pycache__ in the repository out of the picture.
                [sys.executable, "-I", "-X", f"pycache_prefix={self.scratch / 'pyc'}",
                 str(self.worker)],
                input=json.dumps(request), capture_output=True, text=True, timeout=15,
                cwd=self.scratch,
            )
        except subprocess.TimeoutExpired:
            self.hung = True
            raise self.broken("kill", "a worker did not finish within 15 s") from None
        try:
            return json.loads(done.stdout)
        except ValueError:
            raise self.broken(
                "api", f"worker died with status {done.returncode}: {done.stderr[-300:]}"
            ) from None


# -- what is known about a spool ------------------------------------------------


class Known:
    """What was done to a spool, and therefore what it has to contain."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict] = {}  # by payload, oldest first
        self.done = 0
        self.top_id = 0
        self.top_number = 0

    def copy(self) -> Known:
        return copy.deepcopy(self)

    def oldest_queued(self) -> str | None:
        return next((k for k, j in self.jobs.items() if j["status"] == "queued"), None)

    def leased(self) -> list[str]:
        return [k for k, j in self.jobs.items() if j["status"] == "leased"]

    def note(self, do: str, label: str, number: int | None = None, until=NOW + LONG):
        """Take in one change. ``number`` is the id or the lease number."""
        if do == "submit":
            self.jobs[label] = {
                "id": number, "payload": label, "topic": "default",
                "max_attempts": MAX_ATTEMPTS, "ready_at": NOW, "status": "queued",
                "attempts": 0, "lease": None, "worker": None, "until": None,
                "error": None,
            }
            self.top_id = max(self.top_id, number or 0)
            return
        job = self.jobs[label]
        if do == "claim":
            job.update(status="leased", attempts=job["attempts"] + 1, lease=number,
                       worker="w", until=until)
            self.top_number = max(self.top_number, number or 0)
        elif do == "fail":
            dead = job["attempts"] >= MAX_ATTEMPTS
            job.update(status="dead" if dead else "queued", lease=None, worker=None,
                       until=None, error="failed")
        elif do in ("complete", "cancel"):
            del self.jobs[label]
            self.done += do == "complete"

    def dump(self) -> dict:
        stats = {"queued": 0, "leased": 0, "dead": 0, "done": self.done}
        rows = []
        for job in self.jobs.values():
            stats[job["status"]] += 1
            rows.append([job["id"], job["payload"], job["status"], job["attempts"], job["lease"]])
        return {"jobs": rows, "stats": stats}

    def lease(self, label: str) -> dict:
        job = self.jobs[label]
        return {
            "job_id": job["id"], "number": job["lease"], "worker": "w",
            "attempt": job["attempts"], "expires_at": job["until"], "payload": label,
        }


def difference(got: dict, want: dict) -> str:
    if got["jobs"] != want["jobs"]:
        lost = [r for r in want["jobs"] if r not in got["jobs"]][:3]
        extra = [r for r in got["jobs"] if r not in want["jobs"]][:3]
        return (f"[id, payload, status, attempts, lease]: expected but not there "
                f"{lost}, there but not expected {extra}")
    return f"stats are {got['stats']}, expected {want['stats']}"


def label(rng: random.Random) -> str:
    return "%010x" % rng.getrandbits(40)


def plan(rng: random.Random, known: Known, count: int) -> list[dict]:
    """``count`` random changes that are possible in this order."""
    ahead = known.copy()
    steps = []
    for _ in range(count):
        choices = ["submit"] * 4
        if ahead.oldest_queued():
            choices += ["claim"] * 4
        if ahead.leased():
            choices += ["complete"] * 3 + ["fail"]
        if len(ahead.jobs) > 3:
            choices += ["cancel"]
        do = rng.choice(choices)
        if do == "submit":
            name = label(rng)
        elif do == "claim":
            name = ahead.oldest_queued()
        elif do == "cancel":
            name = rng.choice(list(ahead.jobs))
        else:
            name = rng.choice(ahead.leased())
        step = {"do": do, "label": name}
        if do == "claim":
            step.update(worker="w", lease_for=LONG)
        if do in ("complete", "fail") and name in known.jobs:
            old = known.jobs[name]
            if old["status"] == "leased" and old["attempts"] == ahead.jobs[name]["attempts"]:
                step["lease"] = known.lease(name)
        steps.append(step)
        ahead.note(do, name)
    return steps


def take_in(bench: Bench, where: str, known: Known, steps: list[dict], results: list[dict],
            rule: str) -> list[Known]:
    """Check the answers to ``steps``; return what is known after each change."""
    states = [known.copy()]
    for step, result in zip(steps, results):
        do = step["do"]
        if "raised" in result:
            raise bench.broken(rule, f"{where}: {do} raised {result['raised']}: {result['text']}")
        value = result["value"]
        now = states[-1]
        if do == "dump":
            if value != now.dump():
                raise bench.broken(rule, f"{where}: {difference(value, now.dump())}")
            continue
        if do not in CHANGES:
            continue
        after = now.copy()
        number = None
        if do == "submit":
            number = value
            if not isinstance(value, int) or value <= now.top_id:
                bench.broken("ids", f"{where}: submit gave id {value}, "
                                    f"but {now.top_id} was given before")
        elif do == "claim":
            if value is None or value["payload"] != step["label"]:
                raise bench.broken(rule, f"{where}: claim gave {value}, "
                                         f"the oldest ready job is {step['label']}")
            number = value["number"]
            if number <= now.top_number:
                bench.broken("ids", f"{where}: claim gave lease number {number}, "
                                    f"but {now.top_number} was given before")
            if value["attempt"] != now.jobs[step["label"]]["attempts"] + 1:
                raise bench.broken("twice", f"{where}: claim gave attempt {value['attempt']} "
                                            f"to a job claimed "
                                            f"{now.jobs[step['label']]['attempts']} time(s) before")
        after.note(do, step["label"], number)
        states.append(after)
    return states


def session(bench: Bench, where: str, folder: Path, known: Known, steps: list[dict], *,
            rule: str, options=None, end="close", images=None, now=NOW):
    """One process. Returns the states after each change and the raw answer."""
    answer = bench.work(folder, steps, options=options, end=end, images=images, now=now)
    if answer["raised"]:
        raise bench.broken(rule, f"{where}: opening or closing raised "
                                 f"{answer['raised']['raised']}: {answer['raised']['text']}")
    return take_in(bench, where, known, steps, answer["results"], rule), answer


def look(bench: Bench, where: str, folder: Path) -> dict:
    """What ``inspect`` says, after making sure that it changed nothing."""
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    answer = bench.work(folder, mode="inspect")
    if {p.name: p.read_bytes() for p in folder.iterdir()} != before:
        raise bench.broken("inspect", f"{where}: inspect changed the directory")
    if answer["raised"]:
        raise bench.broken("inspect", f"{where}: inspect raised "
                                      f"{answer['raised']['raised']}: {answer['raised']['text']}")
    report = answer["results"][0]
    return {
        "jobs": [[j["id"], j["payload"], j["status"], j["attempts"], j["lease"]]
                 for j in report["jobs"]],
        "stats": report["counts"],
    }


DUMP = {"do": "dump"}


def carry_on(bench: Bench, rng: random.Random, where: str, folder: Path, known: Known,
             rule: str, *, rounds: int = 2) -> Known:
    """Restart, compare, work, stop; and again; then compare once more."""
    for number in range(rounds):
        batch = rng.choice([1, 1, 2, 5])
        options = {"batch": batch, "segment_records": rng.choice([3, 8, 1000])}
        steps = [DUMP, *plan(rng, known, rng.randint(2, 7)), DUMP]
        if number and rng.random() < 0.3:
            steps.insert(rng.randrange(1, len(steps)), {"do": "compact"})
        end = "close"
        if rng.random() < 0.5:
            steps.append({"do": "sync"})
            end = "kill"
        states, _ = session(bench, f"{where}, restart {number + 1}", folder, known, steps,
                            rule=rule, options=options, end=end)
        known = states[-1]
    session(bench, f"{where}, restart {rounds + 1}", folder, known, [DUMP], rule=rule)
    return known


# -- spools made by the code under test ------------------------------------------


def idle(bench: Bench, rng: random.Random) -> None:
    """Compactions, with nothing or something between them and the restarts."""
    folder, known = bench.folder(), Known()
    for number in range(rng.randint(4, 6)):
        steps = [DUMP]
        if number == 0 or rng.random() < 0.8:
            steps += plan(rng, known, rng.randint(1, 9))
        if number == 0 or rng.random() < 0.6:
            steps.append({"do": "compact"})
            if rng.random() < 0.25:
                steps += plan_after(rng, known, steps, rng.randint(1, 4))
        options = {"batch": rng.choice([1, 4]), "segment_records": rng.choice([2, 5, 1000])}
        states, _ = session(bench, f"stop {number}", folder, known, steps, rule="idle",
                            options=options)
        known = states[-1]
    session(bench, "last restart", folder, known, [DUMP], rule="idle")
    if look(bench, "after the last restart", folder) != known.dump():
        raise bench.broken("inspect", "inspect does not report what the spool contains")


def plan_after(rng: random.Random, known: Known, steps: list[dict], count: int) -> list[dict]:
    ahead = known.copy()
    for step in steps:
        if step["do"] in CHANGES:
            ahead.note(step["do"], step["label"])
    more = plan(rng, ahead, count)
    for step in more:  # leases of this very process, or known from before
        if "lease" in step and step["lease"]["number"] is None:
            del step["lease"]
    return more


def half_written(bench: Bench, rng: random.Random, before: Path, after: Path) -> Path | None:
    """What a kill in the middle of the write between two copies would leave."""
    old = {p.name: p.read_bytes() for p in before.iterdir()}
    new = {p.name: p.read_bytes() for p in after.iterdir()}
    if set(old) - set(new):
        return None
    grown = [n for n in new if len(new[n]) > len(old.get(n, b"")) + 1
             and new[n].startswith(old.get(n, b""))]
    if len(grown) != 1 or any(old[n] != new[n] for n in old if n != grown[0]):
        return None
    name = grown[0]
    start = len(old.get(name, b""))
    folder = bench.folder()
    for other, data in old.items():
        (folder / other).write_bytes(data)
    (folder / name).write_bytes(new[name][: rng.randrange(start + 1, len(new[name]))])
    return folder


def kill(bench: Bench, rng: random.Random, start: tuple[Path, Known] | None = None) -> None:
    """Kill a process at every point of a session with a compaction in it."""
    rule = "twice" if start is None else "old"
    if start is None:
        folder, known = bench.folder(), Known()
        if rng.random() < 0.6:
            steps = plan(rng, known, rng.randint(3, 9))
            if rng.random() < 0.5:
                steps.append({"do": "compact"})
                steps += plan_after(rng, known, steps, rng.randint(0, 4))
            states, _ = session(bench, "before the kill", folder, known, steps, rule=rule)
            known = states[-1]
    else:
        folder, known = start
    batch = rng.choice([1, 3, 6, 50])
    options = {"batch": batch, "segment_records": rng.choice([2, 5, 1000])}
    steps = plan(rng, known, rng.randint(5, 11))
    if rng.random() < 0.3:
        options["compact_every"] = rng.randint(3, 5)
    else:
        steps.append({"do": "compact"})
        steps += plan_after(rng, known, steps, rng.randint(1, 4))
    images = bench.folder()
    states, answer = session(bench, "before the kill", folder, known, steps, rule=rule,
                             options=options, images=images)

    moments = []  # (directory, step in progress)
    for image in answer["images"]:
        path = Path(image["path"])
        if moments:
            torn = half_written(bench, rng, moments[-1][0], path)
            if torn:
                moments.append((torn, image["op"]))
        moments.append((path, image["op"]))
    if len(moments) < 3:
        raise bench.broken("kill", "a session with a compaction hardly touched the disk")
    # Stay within the time, but never without the compaction and the opening.
    upkeep = [m for m in moments
              if m[1] < 0 or (m[1] < len(steps) and steps[m[1]]["do"] == "compact")]
    others = [m for m in moments if m not in upkeep]
    moments = rng.sample(upkeep, min(len(upkeep), 5))
    moments += rng.sample(others, min(len(others), 7 - len(moments)))
    with bench._lock:
        bench.images += len(moments)

    for path, op in moments:
        before = [s for s in steps[: max(op, 0)]]
        acknowledged = sum(s["do"] in CHANGES for s in before)
        written = 0  # changes that a finished compact() has left on disk
        for index, step in enumerate(before):
            if step["do"] == "compact":
                written = sum(s["do"] in CHANGES for s in before[:index])
        least = max(written, acknowledged - (batch - 1), 0)
        most = acknowledged
        if 0 <= op < len(steps) and steps[op]["do"] in CHANGES:
            most += 1
        where = f"killed in step {op} of {len(steps)} (batch={batch})"
        if op == len(steps):
            where = f"killed in close() (batch={batch})"
        shown = look(bench, where, path)
        for index in range(most, least - 1, -1):
            if states[index].dump() == shown:
                break
        else:
            raise bench.broken("kill", f"{where}: not the state after any of the changes "
                                       f"{least} to {most}; compared with {most}: "
                                       f"{difference(shown, states[most].dump())}")
        carry_on(bench, rng, where, path, states[index], "kill")


# -- spools as the current version leaves them -------------------------------------


def line(body: dict) -> bytes:
    text = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return b"%08x %s\n" % (zlib.crc32(text), text)


class Crafted:
    """A history of records, written to disk in the documented format."""

    def __init__(self, rng: random.Random, count: int) -> None:
        self.lines: list[bytes] = []
        self.states = [Known()]
        for position, step in enumerate(plan(rng, Known(), count), start=1):
            self.add(step["do"], step["label"], position)

    def add(self, do: str, name: str, position: int, until: float = NOW + LONG) -> None:
        known = self.states[-1].copy()
        job = known.jobs.get(name, {}).get("id")
        known.note(do, name, position, until)
        body = {
            "submit": {"op": "submit", "payload": name, "topic": "default",
                       "max_attempts": MAX_ATTEMPTS, "ready_at": NOW},
            "claim": {"op": "claim", "job": job, "worker": "w", "until": until},
            "complete": {"op": "done", "job": job},
            "cancel": {"op": "cancel", "job": job},
        }.get(do) or {
            "op": "fail", "job": job, "error": "failed", "ready_at": NOW,
            "dead": known.jobs[name]["status"] == "dead",
        }
        self.lines.append(line(body))
        self.states.append(known)

    def write(self, folder: Path, *, snapshot: int, segments: list[tuple[int, int]],
              torn: int = 0) -> Known:
        """Records ``a`` to ``b`` for each segment, plus ``torn`` bytes of the next."""
        if snapshot:
            known = self.states[snapshot]
            (folder / "snapshot").write_bytes(line({
                "position": snapshot, "done": known.done, "jobs": list(known.jobs.values()),
            }))
        for a, b in segments:
            data = b"".join(self.lines[a - 1 : b])
            if torn and (a, b) == segments[-1]:
                data += self.lines[b][: min(torn, len(self.lines[b]) - 1)]
            (folder / f"journal-{a:012d}.log").write_bytes(data)
        return self.states[max(snapshot, segments[-1][1] if segments else 0)]


def cut(rng: random.Random, first: int, last: int) -> list[tuple[int, int]]:
    """Split the records first..last over one to four segments."""
    inner = range(first + 1, last + 1)
    starts = sorted(rng.sample(inner, min(len(inner), rng.randint(0, 3))))
    starts = [first, *starts]
    return list(zip(starts, [s - 1 for s in starts[1:]] + [last]))


def left_behind(rng: random.Random, kind: str, folder: Path) -> tuple[str, Known]:
    total = rng.randint(14, 24)
    spool = Crafted(rng, total)
    if kind == "idle":
        return "compacted, then stopped", spool.write(folder, snapshot=total, segments=[])
    if kind == "created":
        first = rng.choice([total + 1, rng.randint(1, total - 2)])
        torn = 0 if first > total else rng.choice([0, rng.randint(1, 60)])
        return "killed right after a segment file was created", spool.write(
            folder, snapshot=total, segments=[(first, first - 1)], torn=torn)
    if kind == "covered":
        segments = cut(rng, rng.randint(1, 6), total)
        segments = segments[rng.randrange(len(segments)) :]
        return "killed while segments were deleted", spool.write(
            folder, snapshot=total, segments=segments)
    if kind == "between":
        snapshot = rng.randint(6, total - 3)
        first = rng.randint(1, 5)
        segments = [(first, rng.randint(snapshot + 1, total - 1))]
        segments.append((segments[0][1] + 1, total))
        return "killed before segments were deleted, then used again", spool.write(
            folder, snapshot=snapshot, segments=segments)
    written = total - rng.randint(2, 8)
    segments = cut(rng, rng.randint(1, written), written)
    torn = 0 if kind == "waiting" else rng.randint(1, 60)
    return f"killed in a compaction with {total - written} records of a batch unwritten", (
        spool.write(folder, snapshot=total, segments=segments, torn=torn))


def old(bench: Bench, rng: random.Random, kind: str) -> None:
    folder = bench.folder()
    where, known = left_behind(rng, kind, folder)
    if look(bench, where, folder) != known.dump():
        raise bench.broken("inspect", f"{where}: inspect does not report the contents")
    if rng.random() < 0.5:
        carry_on(bench, rng, where, folder, known, "old", rounds=3)
    else:
        kill(bench, rng, (folder, known))


def stale(bench: Bench, rng: random.Random) -> None:
    """A worker returns with a lease from before the kill, long replaced."""
    spool = Crafted(rng, 0)
    count = rng.randint(3, 6)
    names = [label(rng) for _ in range(count)]
    for name in names:
        spool.add("submit", name, len(spool.lines) + 1)
    written = len(spool.lines)
    filler = rng.randint(1, 4)
    for _ in range(filler):
        spool.add("submit", label(rng), len(spool.lines) + 1)
    spool.add("claim", names[0], len(spool.lines) + 1, until=NOW + 10)
    folder = bench.folder()
    known = spool.write(folder, snapshot=len(spool.lines), segments=[(1, written)])
    replaced = known.lease(names[0])
    where = "claimed, compaction killed, lease ran out, claimed again"
    again = known.copy()
    steps = [{"do": "submit", "label": label(rng)} for _ in range(filler)]
    steps.append({"do": "claim", "label": names[0], "worker": "w2", "lease_for": LONG})
    steps.append({"do": "complete", "label": names[0], "lease": replaced})
    answer = bench.work(folder, steps, now=NOW + 60)
    if answer["raised"]:
        raise bench.broken("old", f"{where}: opening raised {answer['raised']}")
    states = take_in(bench, where, again, steps[:-1], answer["results"][:-1], "old")
    if answer["results"][-1].get("raised") != "StaleLease":
        raise bench.broken("lease", f"{where}: the replaced lease was accepted")
    # The one that replaced it is good, also after a restart.
    session(bench, where, folder, states[-1],
            [{"do": "complete", "label": names[0], "lease": answer["results"][-2]["value"]}, DUMP],
            rule="lease", now=NOW + 120)


def missing(bench: Bench, rng: random.Random, kind: int) -> None:
    total = 24
    spool = Crafted(rng, total)
    a = rng.randint(4, 8)
    b = a + rng.randint(3, 6)
    if kind == 0:
        snapshot, segments = 0, [(1, a), (b, total)]
    elif kind == 1:
        snapshot, segments = rng.randint(1, a), [(1, a), (b, total)]
    elif kind == 2:
        snapshot, segments = rng.randint(a + 1, b - 2), [(1, a), (b, total)]
    elif kind == 3:
        snapshot, segments = a, [(b, total)]
    else:
        c = b + rng.randint(2, 4)
        snapshot, segments = b - 1, [(1, a), (b, c), (c + rng.randint(2, 4), total)]
    folder = bench.folder()
    spool.write(folder, snapshot=snapshot, segments=segments)
    answer = bench.work(folder, [DUMP])
    raised = (answer["raised"] or {}).get("raised")
    if raised != "JournalGap":
        raise bench.broken("missing", f"snapshot at {snapshot}, segments {segments}: "
                                      f"opening raised {raised}")


def damage(bench: Bench, rng: random.Random, kind: int) -> None:
    spool = Crafted(rng, 20)
    split = rng.randint(8, 14)
    snapshot = rng.choice([0, 5])
    folder = bench.folder()
    spool.write(folder, snapshot=snapshot, segments=[(1, split), (split + 1, 20)])
    if kind == 0:  # in the first file
        position, name = rng.randint(6, split), 1
    elif kind == 1:  # in the last file
        position, name = rng.randint(split + 1, 19), split + 1
    else:  # the very last line, but complete
        position, name = 20, split + 1
    path = folder / f"journal-{name:012d}.log"
    lines = path.read_bytes().splitlines(keepends=True)
    bad = bytearray(lines[position - name])
    bad[rng.randrange(10, len(bad) - 2)] ^= 1
    lines[position - name] = bytes(bad)
    path.write_bytes(b"".join(lines))
    raised = (bench.work(folder, [DUMP])["raised"] or {}).get("raised")
    if raised != "JournalCorrupt":
        raise bench.broken("damage", f"record {position} of 20 damaged: opening raised {raised}")


def interface(bench: Bench, rng: random.Random) -> None:
    folder, known = bench.folder(), Known()
    steps = [*plan(rng, known, 12), DUMP]
    states, _ = session(bench, "one process", folder, known, steps, rule="api",
                        options={"batch": 2, "segment_records": 4, "compact_every": 1000})
    session(bench, "plain restart", folder, states[-1], [DUMP], rule="twice")


def scenarios() -> list[tuple[str, object, tuple]]:
    found = [("interface", interface, ())]
    found += [(f"idle-{n}", idle, ()) for n in range(6)]
    found += [(f"kill-{n}", kill, ()) for n in range(7)]
    for kind in ("idle", "created", "covered", "between", "waiting", "torn"):
        found += [(f"old-{kind}-{n}", old, (kind,)) for n in range(3)]
    found += [(f"stale-{n}", stale, ()) for n in range(2)]
    found += [(f"missing-{n}", missing, (n,)) for n in range(5)]
    found += [(f"damage-{n}", damage, (n,)) for n in range(3)]
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Hidden check for journal-recovery.")
    parser.add_argument("repo", type=Path)
    parser.add_argument("--seed", default="0")
    args = parser.parse_args()
    repo = args.repo.resolve()
    if not (repo / "src" / "jobspool" / "__init__.py").is_file():
        print(f"FAIL {RULES['api']}\n     no src/jobspool in {repo}")
        return 1

    scratch = Path(tempfile.mkdtemp(prefix="jobspool-check-"))
    try:
        bench = Bench(repo, scratch)

        def one(scenario) -> None:
            name, function, extra = scenario
            try:
                function(bench, random.Random(f"{args.seed}/{name}"), *extra)
            except Broken:
                pass

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(one, scenarios()))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    for rule, text in RULES.items():
        details = bench.failures.get(rule)
        if details:
            print(f"FAIL {text}")
            print(f"     {len(details)} time(s), for example: {details[0]}")
    verdict = "failed" if bench.failures else "passed"
    print(f"{verdict}: {len(scenarios())} scenarios, {bench.images} kills, "
          f"{bench.workers} processes, seed {args.seed!r}")
    return 1 if bench.failures else 0


if __name__ == "__main__":
    sys.exit(main())
