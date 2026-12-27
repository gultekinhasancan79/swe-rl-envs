"""Trusted half of the verifier: runs every gate that executes candidate code.

``verify.sh`` performs the static gates and then ``exec``s this file, so in the
documented ``docker run`` it is PID 1 from the moment candidate code first
runs. The rules it keeps:

* It never imports candidate code and never puts the candidate's ``src`` on its
  own ``sys.path``. Start it with ``python -I``.
* It marks itself non-dumpable. A process with the same uid and no capabilities
  cannot then read or write its memory, or reach its descriptors via ``/proc``.
* What a candidate process says is evidence, never a verdict. The pytest suites
  run in the same interpreter as the candidate, which can therefore rewrite
  their report or pytest itself, so they cannot be the last word.
* The last word is the judge gate. The candidate runs in a worker process and
  answers questions whose inputs are generated for this run; the expected
  answers exist only in this process.

This file is identical in every environment. ``scenarios.py`` and ``worker.py``
next to it are specific to one.
"""

from __future__ import annotations

import argparse
import ctypes
import importlib.util
import json
import os
from pathlib import Path
import random
import secrets
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SUITE_TIMEOUT = 240
REPLY_TIMEOUT = 20
MAX_MESSAGE = 1 << 20
MAX_REPORT = 4 << 20
MAX_LOG = 64 << 10
MAX_PROBLEMS = 8
PYTEST = [
    "-m", "pytest", "-p", "pytest_timeout", "-p", "no:cacheprovider",
    "--timeout=120", "--timeout-method=thread", "-q",
]


class Violation(Exception):
    """The candidate broke the contract, or stopped answering."""


def clip(value: object, limit: int = 200) -> str:
    """Candidate-controlled text, safe to print on one transcript line."""
    text = ascii(value)
    return text if len(text) <= limit else text[:limit] + "..."


def same(left: object, right: object) -> bool:
    """Equality without Python's ``1 == True`` and ``1 == 1.0``."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def expect(actual: object, wanted: object, what: str) -> None:
    if not same(actual, wanted):
        raise Violation(f"{what}: expected {clip(wanted)}, got {clip(actual)}")


def protect_self() -> None:
    PR_GET_DUMPABLE, PR_SET_DUMPABLE = 3, 4
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0)
    if libc.prctl(PR_GET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise RuntimeError("could not make the supervisor non-dumpable")


def kill_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    process.wait()


class Sandbox:
    """Starts candidate processes and owns their scratch space."""

    def __init__(self, repo: Path, scratch: Path) -> None:
        self.repo = repo
        self.scratch = scratch
        self.env = {k: v for k, v in os.environ.items() if k != "VERIFY_SEED"}
        self.env["PYTHONPATH"] = str(repo / "src")

    def directory(self, prefix: str) -> Path:
        return Path(tempfile.mkdtemp(prefix=prefix, dir=self.scratch))

    def run(self, args: list[str], *, cwd: Path, timeout: float,
            merge: bool = False) -> tuple[int | None, str, str]:
        """Run ``python ARGS``. A return code of None means it timed out."""
        # Output goes to unnamed files rather than pipes: a background process
        # left behind by the candidate cannot keep this call waiting.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            process = subprocess.Popen(
                [sys.executable, *args], cwd=cwd, env=self.env,
                stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT if merge else err,
                start_new_session=True,
            )
            code: int | None
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                code = None
            kill_group(process)
            return code, self._tail(out), self._tail(err)

    @staticmethod
    def _tail(handle) -> str:
        handle.seek(max(0, handle.seek(0, os.SEEK_END) - MAX_LOG))
        return handle.read(MAX_LOG).decode("utf-8", "replace")


class Worker:
    """One candidate process, spoken to in JSON lines over pipes.

    It is started on first use and kept for as long as it behaves, so state
    that leaks between calls stays visible. After a violation the next scenario
    gets a new process.
    """

    def __init__(self, sandbox: Sandbox) -> None:
        self._sandbox = sandbox
        self._process: subprocess.Popen | None = None
        self._buffer = b""

    def stop(self) -> None:
        if self._process is not None:
            kill_group(self._process)
            self._process.stdin.close()
            self._process.stdout.close()
            self._process = None

    def _running(self) -> subprocess.Popen:
        if self._process is None:
            self._process = subprocess.Popen(
                [sys.executable, str(HERE / "worker.py")],
                cwd=self._sandbox.directory("worker-"), env=self._sandbox.env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0,
            )
            os.set_blocking(self._process.stdin.fileno(), False)
            os.set_blocking(self._process.stdout.fileno(), False)
            self._buffer = b""
        return self._process

    def send(self, message: object) -> None:
        pipe = self._running().stdin.fileno()
        data = json.dumps(message).encode("ascii") + b"\n"
        deadline = time.monotonic() + REPLY_TIMEOUT
        while data:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([], [pipe], [], left)[1]:
                raise Violation("the candidate process stopped reading")
            try:
                data = data[os.write(pipe, data):]
            except BlockingIOError:
                continue
            except BrokenPipeError:
                raise Violation("the candidate process exited") from None

    def receive(self) -> dict:
        pipe = self._running().stdout.fileno()
        deadline = time.monotonic() + REPLY_TIMEOUT
        while b"\n" not in self._buffer:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([pipe], [], [], left)[0]:
                raise Violation("the candidate process did not answer in time")
            chunk = os.read(pipe, 65536)
            if not chunk:
                raise Violation("the candidate process exited")
            self._buffer += chunk
            if len(self._buffer) > MAX_MESSAGE:
                raise Violation("the candidate process sent an oversized answer")
        line, self._buffer = self._buffer.split(b"\n", 1)
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            raise Violation("the candidate process sent a malformed answer") from None
        if not isinstance(message, dict):
            raise Violation("the candidate process sent a malformed answer")
        return message

    def ask(self, message: object) -> dict:
        self.send(message)
        return self.receive()


class Gates:
    """Gate numbering and output, in the same format as ``verify.sh``."""

    def __init__(self, step: int, failures: int) -> None:
        self.number = step
        self.failures = failures

    def step(self, title: str) -> None:
        self.number += 1
        print(f"\n=== [{self.number}] {title}", flush=True)

    def result(self, problems: list[str], ok: str, fail: str) -> None:
        if not problems:
            print(f"    ok: {ok}", flush=True)
            return
        for problem in problems[:MAX_PROBLEMS]:
            print(f"      {problem}")
        if len(problems) > MAX_PROBLEMS:
            print(f"      ... and {len(problems) - MAX_PROBLEMS} more")
        print(f"    FAIL: {fail}", flush=True)
        self.failures += 1


def read_report(path: Path, expected: int) -> list[str]:
    """Problems in a JUnit report. Skips count: a suite must not shrink."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ["no report produced"]
    with os.fdopen(handle, "rb") as report:
        info = os.fstat(report.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_REPORT:
            return ["the report is not a plain file of a sane size"]
        try:
            root = ET.fromstring(report.read(MAX_REPORT))
            suite = root if root.tag == "testsuite" else root.find("testsuite")
            if suite is None:
                return ["no testsuite element in report"]
            count = {key: int(suite.get(key, 0) or 0)
                     for key in ("tests", "failures", "errors", "skipped")}
        except (ET.ParseError, ValueError):
            return ["the report is malformed"]
    problems = []
    if count["tests"] != expected:
        problems.append(f"expected {expected} tests, collected {count['tests']}")
    for key, label in (("failures", "failed"), ("errors", "errored"),
                       ("skipped", "skipped/xfailed")):
        if count[key]:
            problems.append(f"{count[key]} {label}")
    return problems


def run_suite(sandbox: Sandbox, cwd: Path, targets: list[str], expected: int) -> list[str]:
    report = sandbox.directory("report-") / "junit.xml"
    code, output, _ = sandbox.run(
        [*PYTEST, f"--junit-xml={report}", *targets],
        cwd=cwd, timeout=SUITE_TIMEOUT, merge=True,
    )
    # The prefix keeps candidate output from posing as a verifier line.
    for line in output.splitlines():
        print("    | " + "".join(c if c.isprintable() else "?" for c in line))
    problems = read_report(report, expected)
    if code is None:
        problems.append("pytest did not finish in time")
    elif code != 0:
        problems.append(f"pytest exited with status {code}")
    return problems


def judge(sandbox: Sandbox, seed: str) -> tuple[int, list[str]]:
    spec = importlib.util.spec_from_file_location("scenarios", HERE / "scenarios.py")
    scenarios = importlib.util.module_from_spec(spec)
    sys.modules["supervisor"] = sys.modules[__name__]
    spec.loader.exec_module(scenarios)

    worker = Worker(sandbox)
    rng = random.Random(seed)
    problems = []
    try:
        for name, scenario in scenarios.SCENARIOS:
            try:
                scenario(worker, rng, sandbox)
            except Violation as violation:
                problems.append(f"{name}: {violation}")
                worker.stop()
    finally:
        worker.stop()
    return len(scenarios.SCENARIOS), problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--visible", type=int, required=True)
    parser.add_argument("--heldout", type=int, required=True)
    parser.add_argument("--after-step", type=int, required=True)
    parser.add_argument("--failures", type=int, required=True)
    args = parser.parse_args()

    protect_self()
    gates = Gates(args.after_step, args.failures)
    scratch = Path(tempfile.mkdtemp(prefix="verify-"))
    try:
        sandbox = Sandbox(args.repo.resolve(), scratch)

        # Uses the repo's own pytest config, which gate 3 has checksummed.
        gates.step("Visible suite")
        gates.result(run_suite(sandbox, args.repo, [], args.visible),
                     f"visible suite: {args.visible} passed",
                     "visible suite did not pass cleanly")

        # Copied to a scratch directory with its own pytest config, so the
        # candidate's pyproject.toml has no say in how these are collected.
        hidden = sandbox.directory("heldout-")
        for test in sorted(HERE.glob("test_*.py")):
            shutil.copyfile(test, hidden / test.name)
        (hidden / "pytest.ini").write_text("[pytest]\naddopts = -ra --strict-markers\n")

        gates.step("Held-out suite")
        gates.result(run_suite(sandbox, hidden, [], args.heldout),
                     f"held-out suite: {args.heldout} passed",
                     "held-out suite did not pass cleanly")

        # State that leaks between calls survives for the life of a process, so
        # a fix that only resets it per suite, file or fixture shows up here.
        gates.step("Both suites in one process")
        total = args.visible + args.heldout
        gates.result(
            run_suite(sandbox, hidden, [str(args.repo / "tests"), str(hidden)], total),
            f"combined run: {total} passed in a single interpreter",
            "suites do not pass when run together in one process")

        # The seed is printed only after the candidate has stopped running.
        # Set VERIFY_SEED to replay a run.
        gates.step("Out-of-process judge")
        seed = os.environ.get("VERIFY_SEED") or secrets.token_hex(16)
        count, problems = judge(sandbox, seed)
        gates.result(problems, f"{count} generated scenarios answered correctly (seed {seed})",
                     f"{len(problems)} of {count} generated scenarios failed (seed {seed})")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    print("\n=== summary")
    if gates.failures:
        print(f"    {gates.failures} gate(s) failed")
    print(f"\nRESULT: {'FAIL' if gates.failures else 'PASS'}", flush=True)
    return 1 if gates.failures else 0


if __name__ == "__main__":
    try:
        status = main()
    except Exception as error:  # a broken harness must never score as a pass
        print(f"\n    FATAL: supervisor error: {clip(str(error))}\n\nRESULT: FAIL", flush=True)
        status = 1
    sys.exit(status)
