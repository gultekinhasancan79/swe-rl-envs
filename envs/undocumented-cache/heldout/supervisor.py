"""Trusted half of the verifier: runs every gate that executes candidate code.

``verify.sh`` performs the static gates and then ``exec``s this file, so with plain
Docker it is PID 1 from the moment candidate code first runs. The rules it keeps:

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
* Started as root with ``--run-as``, it gives candidate code a user of its own,
  which can write neither the verdict nor anything the supervisor reads back.
  Harbor needs this: there the reward is a file in the same container.
* It always ends with a verdict, inside a time limit, whatever the candidate
  does: a hang, a crash or an odd answer is a failure and not a harness error.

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
# With vfork this process would sleep until its child has started, and nothing but SIGKILL
# could wake it. A candidate that stops the child in that moment would hold it for ever.
# Without vfork the alarm below can end the wait.
subprocess._USE_VFORK = False

HERE = Path(__file__).resolve().parent
TIME_LIMIT = 240  # for the whole run; callers allow at least 300 s
TEST_TIMEOUT = 50  # three suites that hang in one test each still leave time
REPLY_TIMEOUT = 20
MAX_MESSAGE = 1 << 20
MAX_REPORT = 4 << 20
MAX_LOG = 64 << 10
MAX_PROBLEMS = 8
# A bytecode cache that can never exist: compiled files that came with the
# candidate must not run in place of the source a reviewer reads.
NO_BYTECODE = "/dev/null/pycache"
PYTEST = [
    "-m", "pytest", "-p", "pytest_timeout", "-p", "no:cacheprovider",
    f"--timeout={TEST_TIMEOUT}", "--timeout-method=thread", "-q",
]
DEADLINE = time.monotonic() + TIME_LIMIT


class Violation(Exception):
    """The candidate broke the contract."""


class Silence(Violation):
    """The candidate stopped answering. One is enough to end the judge."""


class OutOfTime(BaseException):
    """The last resort: whatever this process is waiting for, the run ends here."""


START_LIMIT = 15
_start_by = float("inf")  # when the process that is being started has to run


def end_after(seconds: float) -> None:
    """From now on, look at the clock every second, wherever this process is waiting."""
    end = time.monotonic() + seconds

    def ring(*_: object) -> None:  # the candidate can send this signal, too: only the time counts
        nonlocal end
        if time.monotonic() >= end:
            end = time.monotonic() + 20  # for cleaning up
            raise OutOfTime(f"no verdict within {seconds:.0f} seconds")
        if time.monotonic() >= _start_by:
            raise Silence("a process of the candidate kept the next one from starting")

    signal.signal(signal.SIGALRM, ring)
    signal.setitimer(signal.ITIMER_REAL, 1, 1)


def stop_clock() -> None:
    """Before exit: Python gives its handlers up on the way out, and a ring would then kill
    this process and replace its exit status."""
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, signal.SIG_IGN)


def start(args: list[str], **options: object) -> subprocess.Popen:
    """Popen for candidate code, with a limit on the time until the process runs."""
    global _start_by
    _start_by = time.monotonic() + START_LIMIT
    try:
        return subprocess.Popen(args, **options)
    finally:
        _start_by = float("inf")


def time_left(at_most: float) -> float:
    return max(0.0, min(at_most, DEADLINE - time.monotonic()))


def clip(value: object, limit: int = 200) -> str:
    """Candidate-controlled text, safe to print on one transcript line."""
    text = ascii(value)
    return text if len(text) <= limit else text[:limit] + "..."


def same(left: object, right: object) -> bool:
    """Equality without Python's ``1 == True`` and ``1 == 1.0``."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def expect(actual: object, wanted: object, what: str) -> None:
    """Compare, and report the innermost difference rather than two long values."""
    if same(actual, wanted):
        return
    while True:
        # Only descends when both sides have the same keys, so every key that is
        # printed comes from the supervisor and not from the candidate.
        if isinstance(wanted, dict) and isinstance(actual, dict) and actual.keys() == wanted.keys():
            keys = list(wanted)
        elif isinstance(wanted, list) and isinstance(actual, list) and len(actual) == len(wanted):
            keys = range(len(wanted))
        else:
            break
        key = next(key for key in keys if not same(actual[key], wanted[key]))
        what, actual, wanted = f"{what}[{key!r}]", actual[key], wanted[key]
    raise Violation(f"{what}: expected {clip(wanted)}, got {clip(actual)}")


def protect_self() -> None:
    PR_GET_DUMPABLE, PR_SET_DUMPABLE, PR_SET_NO_NEW_PRIVS = 3, 4, 38
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0)
    if libc.prctl(PR_GET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise RuntimeError("could not make the supervisor non-dumpable")
    # Inherited by candidate processes: no setuid program can raise their rights.
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise RuntimeError("could not give up new privileges")


def kill_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    process.wait()


def reap() -> None:
    """Collect adopted processes that have already ended; they count as pids."""
    try:
        while os.getpid() == 1 and os.waitpid(-1, os.WNOHANG)[0]:
            pass
    except ChildProcessError:
        pass


def running_as(uid: int) -> bool:
    """Whether a process of this user is alive; a zombie is not."""
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines())
            if int(fields["Uid"].split()[0]) == uid and fields["State"].split()[0] != "Z":
                return True
        except (OSError, KeyError):
            continue  # it ended while we looked
    return False


# Ends every process of the user in argv[1]. Only its effective uid is that user's, which
# is enough to signal those processes. They cannot signal it back, for example to stop it.
END_ALL = """
import os, sys
uid = int(sys.argv[1])
os.setgroups([]); os.setresgid(uid, uid, uid); os.setresuid(uid + 1, uid, uid + 1)
os.kill(-1, 9)
"""


def sweep(uid: int | None) -> None:
    """End and reap whatever a candidate left running.

    Its own user makes that simple: end everything that user runs. Without one,
    this works only as PID 1, which adopts every orphan. Anywhere else "every
    process" would mean the processes of whoever started the verifier.
    """
    if uid is not None:
        # End first, look afterwards: a process that keeps forking can slip past a look.
        for _ in range(50):
            subprocess.run([sys.executable, "-I", "-c", END_ALL, str(uid)], cwd="/", timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not running_as(uid):
                return
            time.sleep(0.05)
        raise RuntimeError("candidate processes could not be ended")
    if os.getpid() != 1:
        return
    while True:
        try:
            os.kill(-1, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            os.waitpid(-1, 0)
        except ChildProcessError:
            return


class Sandbox:
    """Starts candidate processes and owns their scratch space."""

    def __init__(self, repo: Path, scratch: Path, uid: int | None = None) -> None:
        self.repo = repo
        self.scratch = scratch
        self.uid = uid
        self.identity = {} if uid is None else {"user": uid, "group": uid, "extra_groups": []}
        self.env = {k: v for k, v in os.environ.items() if k != "VERIFY_SEED"}
        self.env["PYTHONPATH"] = str(repo / "src")
        self.env["PYTHONPYCACHEPREFIX"] = NO_BYTECODE
        if uid is not None:
            self.env["HOME"] = "/tmp"
            scratch.chmod(0o755)

    def directory(self, prefix: str, *, writable: bool = False) -> Path:
        """A new directory that candidate code can read, and write if asked for."""
        path = Path(tempfile.mkdtemp(prefix=prefix, dir=self.scratch))
        if self.uid is not None:
            path.chmod(0o755)
            if writable:
                os.chown(path, self.uid, self.uid)
        return path

    def run(self, args: list[str], *, cwd: Path, timeout: float,
            merge: bool = False) -> tuple[int | None, str, str]:
        """Run ``python ARGS``. A return code of None means it timed out."""
        # Output goes to unnamed files rather than pipes: a background process
        # left behind by the candidate cannot keep this call waiting.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            process = start(
                [sys.executable, *args], cwd=cwd, env=self.env,
                stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT if merge else err,
                start_new_session=True, **self.identity,
            )
            code: int | None
            try:
                code = process.wait(timeout=time_left(timeout))
            except subprocess.TimeoutExpired:
                code = None
            finally:
                kill_group(process)
                reap()
            return code, tail(out), tail(err)


def tail(handle) -> str:
    size = handle.seek(0, os.SEEK_END)
    handle.seek(max(0, size - MAX_LOG))
    text = handle.read(MAX_LOG).decode("utf-8", "replace")
    if size > MAX_LOG:
        text = f"[{size - MAX_LOG} bytes of earlier output omitted]\n{text}"
    return text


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
        self._errors = None

    def stop(self) -> None:
        if self._process is not None:
            kill_group(self._process)
            self._process.stdin.close()
            self._process.stdout.close()
            self._errors.close()
            self._process = None

    def _exited(self) -> Silence:
        try:  # the pipe closes a moment before the last words are written
            self._process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        lines = tail(self._errors).split("\n")
        reason = next((line for line in reversed(lines) if line.strip()), "no error output")
        return Silence(f"the candidate process exited: {clip(reason)}")

    def _running(self) -> subprocess.Popen:
        if self._process is None:
            # Isolated, with the candidate's src/ added by the worker after its own
            # imports: a src/json.py must not answer in place of the package.
            self._errors = tempfile.TemporaryFile()
            self._process = start(
                [sys.executable, "-I", "-B", "-X", f"pycache_prefix={NO_BYTECODE}",
                 str(HERE / "worker.py"), str(self._sandbox.repo / "src")],
                cwd=self._sandbox.directory("worker-", writable=True), env=self._sandbox.env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self._errors, start_new_session=True, bufsize=0, **self._sandbox.identity,
            )
            os.set_blocking(self._process.stdin.fileno(), False)
            os.set_blocking(self._process.stdout.fileno(), False)
            self._buffer = b""
        return self._process

    def send(self, message: object) -> None:
        pipe = self._running().stdin.fileno()
        data = json.dumps(message).encode("ascii") + b"\n"
        deadline = time.monotonic() + time_left(REPLY_TIMEOUT)
        while data:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([], [pipe], [], left)[1]:
                raise Silence("the candidate process stopped reading")
            try:
                data = data[os.write(pipe, data):]
            except BlockingIOError:
                continue
            except BrokenPipeError:
                raise self._exited() from None

    def receive(self) -> dict:
        pipe = self._running().stdout.fileno()
        deadline = time.monotonic() + time_left(REPLY_TIMEOUT)
        while b"\n" not in self._buffer:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([pipe], [], [], left)[0]:
                raise Silence("the candidate process did not answer in time")
            chunk = os.read(pipe, 65536)
            if not chunk:
                raise self._exited()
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
        except Exception:  # the candidate can write anything here
            return ["the report is malformed"]
    problems = []
    if count["tests"] != expected:
        problems.append(f"expected {expected} tests, collected {count['tests']}")
    for key, label in (("failures", "failed"), ("errors", "errored"),
                       ("skipped", "skipped/xfailed")):
        if count[key]:
            problems.append(f"{count[key]} {label}")
    return problems


def run_suite(sandbox: Sandbox, cwd: Path, arguments: list[str], expected: int) -> list[str]:
    report = sandbox.directory("report-", writable=True) / "junit.xml"
    code, output, _ = sandbox.run(
        [*PYTEST, f"--junit-xml={report}", *arguments],
        cwd=cwd, timeout=TIME_LIMIT, merge=True,
    )
    sweep(sandbox.uid)
    # The prefix keeps candidate output from posing as a verifier line.
    for line in output.splitlines():
        print("    | " + "".join(c if c.isprintable() else "?" for c in line))
    problems = read_report(report, expected)
    if code is None:
        problems.append("pytest did not finish in time")
    elif code != 0:
        problems.append(f"pytest exited with status {code}")
    return problems


def judge(sandbox: Sandbox, seed: str, expected: int) -> list[str]:
    spec = importlib.util.spec_from_file_location("scenarios", HERE / "scenarios.py")
    scenarios = importlib.util.module_from_spec(spec)
    sys.modules["supervisor"] = sys.modules[__name__]
    spec.loader.exec_module(scenarios)
    if len(scenarios.SCENARIOS) != expected:
        raise RuntimeError(f"expected {expected} scenarios, found {len(scenarios.SCENARIOS)}")

    worker = Worker(sandbox)
    problems = []
    try:
        for number, (name, scenario) in enumerate(scenarios.SCENARIOS):
            # One generator each: what a candidate does in one scenario must not
            # change the inputs of the next.
            rng = random.Random(f"{seed}:{number}")
            try:
                scenario(worker, rng, sandbox)
            except Silence as silence:
                problems.append(f"{name}: {silence}")
                if expected - number > 1:
                    problems.append(f"the last {expected - number - 1} scenarios were not asked")
                break
            except Violation as violation:
                problems.append(f"{name}: {violation}")
                worker.stop()
                sweep(sandbox.uid)  # what it left behind must not get at the next one
            except Exception as error:  # an answer of a shape no scenario expects
                problems.append(f"{name}: unusable answer ({type(error).__name__})")
                worker.stop()
                sweep(sandbox.uid)
    finally:
        worker.stop()
        sweep(sandbox.uid)
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--visible", type=int, required=True)
    parser.add_argument("--heldout", type=int, required=True)
    parser.add_argument("--scenarios", type=int, required=True)
    parser.add_argument("--after-step", type=int, required=True)
    parser.add_argument("--failures", type=int, required=True)
    parser.add_argument("--disputed", action="append", default=[], metavar="TEST",
                        help="visible test that contradicts the task, not run")
    parser.add_argument("--run-as", type=int, metavar="UID",
                        help="user for candidate code; needs root")
    args = parser.parse_args()

    protect_self()
    end_after(TIME_LIMIT + 30)
    if os.getpid() == 1:
        # Python would turn a candidate's SIGINT into an exception here. Without a
        # handler the kernel drops it, as it does every signal that PID 1 of a
        # container gets from inside. `docker rm -f` still ends a run at once.
        signal.signal(signal.SIGINT, signal.SIG_DFL)
    gates = Gates(args.after_step, args.failures)
    scratch = Path(tempfile.mkdtemp(prefix="verify-"))
    try:
        sandbox = Sandbox(args.repo.resolve(), scratch, args.run_as)

        # The repo's own pytest config, which gate 3 has checksummed. Naming it
        # keeps pytest from picking up another file that outranks it.
        config = ["-c", str(args.repo / "pyproject.toml")]
        # A test that the task text overrules. A correct candidate fails it, so it
        # cannot count; the judge asks for the behaviour that the text demands.
        config += [f"--deselect={test}" for test in args.disputed]
        left_out = f" ({len(args.disputed)} disputed left out)" if args.disputed else ""
        # The checksummed files by name, so that a test the candidate added neither
        # counts nor changes the count.
        names = [line.split(maxsplit=1)[1] for line in
                 (HERE / "CHECKSUMS.sha256").read_text().splitlines()]
        visible = [str(args.repo / name) for name in names if name.startswith("tests/test_")]
        gates.step("Visible suite")
        gates.result(run_suite(sandbox, args.repo, [*config, *visible], args.visible),
                     f"visible suite: {args.visible} passed{left_out}",
                     "visible suite did not pass cleanly")

        # Copied to a scratch directory, where this gate runs them under a config
        # of their own.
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
            run_suite(sandbox, hidden, [*config, *visible, str(hidden)], total),
            f"combined run: {total} passed in a single interpreter{left_out}",
            "suites do not pass when run together in one process")

        # The seed is printed only after every answer has been compared.
        # Set VERIFY_SEED to replay a run.
        gates.step("Out-of-process judge")
        seed = os.environ.get("VERIFY_SEED") or secrets.token_hex(16)
        gates.result(judge(sandbox, seed, args.scenarios),
                     f"{args.scenarios} generated scenarios answered correctly (seed {seed})",
                     f"not every generated scenario was answered correctly (seed {seed})")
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
    except SystemExit:
        raise
    except BaseException as error:  # a broken harness must never score as a pass
        stop_clock()
        print(f"\n    FATAL: supervisor error: {clip(repr(error))}\n\nRESULT: FAIL", flush=True)
        status = 1
    stop_clock()
    sys.exit(status)
