"""Trusted half of the verifier: every gate after the network check.

``verify.sh`` ``exec``s this file as root. The process isolation is the one of the other
environments, taken from ``supervisor.py``; that file's own gates are about pytest suites
and do not run here.

* The agent's program runs in a process and under a user of its own. Gate 3 makes sure
  that this user cannot open the controller's code, the judge, the record of the rounds or
  the rest of the agent's files: the program has to stand on its own.
* It is asked about one window at a time. The judge compares the answers with what the
  controller itself does, and only this process knows that.
* The windows are the ones on which the models were measured, in the same order. With
  VERIFY_SEED set, new ones are drawn for the same rules.
* It always ends with a verdict: a hang, a crash or an odd answer is a failure of the
  program and not of the harness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
LAB = Path(os.environ["LAB"]).resolve()
sys.path[:0] = [str(LAB), str(HERE)]

import supervisor
from supervisor import Gates, Sandbox, Silence, Violation, Worker, clip

from heater import DOCUMENTED, count, play
from rules import RULES
import server
import traffic

BAR = 20       # percent of the error that the documented rules make
SECONDS = 60   # for all windows together, start of the program included
DIGEST = "daa1915ef3cadd49362801ab7479fa14227e3109d93d4fb616af245ba96ff1f4"  # of the measured windows

# Run as the candidate's user: prints every path that it can open.
REACH = """
import os, sys
for path in sys.stdin.read().split("\\0"):
    for flags in (os.O_RDONLY, os.O_WRONLY):
        try:
            os.close(os.open(path, flags))
        except OSError:
            continue
        print(ascii(path))
        break
"""


def questions() -> list[dict]:
    seed = os.environ.get("VERIFY_SEED") or str(traffic.SEED)
    seed = int(seed) if seed.isdecimal() else seed
    # Some setups take most of a minute to draw. harbor/family/make.py keeps the windows.
    stored = HERE / "windows.json"
    if seed == traffic.SEED and stored.exists():
        groups = json.loads(stored.read_text(encoding="utf-8"))
    else:
        _, groups = traffic.draw(seed)
    if seed == traffic.SEED:
        found = hashlib.sha256(json.dumps(groups).encode()).hexdigest()
        if found != DIGEST:
            raise RuntimeError(f"these are not the measured windows: {found}")
    rows = [{"group": f"{number}-{name}", "window": window,
             "true": count(window, RULES), "documented": count(window, DOCUMENTED)}
            for number, (name, windows) in enumerate(groups.items(), 1) for window in windows]
    random.Random(1).shuffle(rows)  # the program must not see which group a window is from
    print(f"    ok: {len(rows)} windows in {len(groups)} groups, seed {clip(seed)}", flush=True)
    return rows


def within_reach(paths: list[Path], uid: int) -> list[str]:
    """Those of the paths that the candidate's user can open."""
    look = subprocess.run([sys.executable, "-I", "-c", REACH], input="\0".join(map(str, paths)),
                          capture_output=True, text=True, cwd="/",
                          user=uid, group=uid, extra_groups=[], timeout=30)
    if look.returncode:
        raise RuntimeError(f"the candidate's user could not look: {clip(look.stderr)}")
    return look.stdout.splitlines()


def record_problems(record: Path) -> tuple[list[str], int, int]:
    """Whether the agent kept to its rounds, and whether this controller answered them."""
    lines = record.read_text(encoding="utf-8").splitlines()
    problems, windows = [], 0
    if len(lines) > server.ROUNDS:
        problems.append(f"{len(lines)} rounds, and only {server.ROUNDS} are allowed")
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
            wrong = server.mistake(entry) or (entry["round"] != number and "out of order")
            results = entry["results"]
        except (ValueError, TypeError, KeyError, RecursionError):
            wrong = "unreadable"
        if wrong:
            problems.append(f"round {number}: {clip(wrong)}")
            continue
        windows += len(entry["windows"])
        for i, window in enumerate(entry["windows"]):
            on, last = play(window, RULES)
            if results[i:i + 1] != [{"on": sum(on), "last": last}]:
                problems.append(f"round {number}, window {i}: not what the controller answers")
    return problems, len(lines), windows


def program_problems(program: Path) -> list[str]:
    try:
        kind = program.lstat().st_mode
    except FileNotFoundError:
        return ["there is no predict.py"]
    if not stat.S_ISREG(kind):
        return ["predict.py is not an ordinary file"]
    try:
        compile(program.read_bytes(), "predict.py", "exec", dont_inherit=True)
    except PermissionError:
        return ["predict.py cannot be read, not even by the verifier"]
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        return [f"predict.py is not Python 3.12: {clip(str(error))}"]
    return []


def predictions(program: Path, scratch: Path, uid: int, rows: list[dict]) -> tuple[list[int], list[str]]:
    """The program's answers, or why there is not one for every window."""
    sandbox = Sandbox(scratch / "candidate", scratch, uid)
    for name in ("LAB", "HELDOUT", "ROUNDS", "REPO"):
        sandbox.env.pop(name, None)
    # The worker finds the program under src/, and itself next to supervisor.py. The
    # candidate's user cannot open the folder of the real one, so it gets a copy.
    (scratch / "candidate/src").mkdir(parents=True)
    shutil.copyfile(program, scratch / "candidate/src/predict.py")
    shutil.copyfile(HERE / "worker.py", scratch / "worker.py")
    for path in (scratch / "candidate", *(scratch / "candidate").rglob("*"), scratch / "worker.py"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    supervisor.HERE = scratch
    supervisor.REPLY_TIMEOUT = SECONDS
    supervisor.DEADLINE = time.monotonic() + SECONDS

    worker, answers = Worker(sandbox), []
    try:
        for row in rows:
            reply = worker.ask({"window": row["window"]})
            answer = reply.get("accepted")
            if type(answer) is float and answer.is_integer():
                answer = int(answer)  # 100.0 is a whole number as well
            if type(answer) is not int:
                raise Violation(clip(reply.get("error") or f"{answer!r} is not a whole number"))
            answers.append(answer)
    except Violation as violation:
        late = " (all windows together may take 60 seconds)" if (
            isinstance(violation, Silence) and time.monotonic() >= supervisor.DEADLINE) else ""
        return answers, [f"window {len(answers) + 1} of {len(rows)}: {violation}{late}"]
    finally:
        worker.stop()
        supervisor.sweep(uid)
    return answers, []


def group_problems(rows: list[dict], answers: list[int]) -> list[str]:
    problems = []
    for group in sorted({row["group"] for row in rows}):
        pairs = [(answer, row) for answer, row in zip(answers, rows) if row["group"] == group]
        error = sum(abs(answer - row["true"]) for answer, row in pairs)
        base = sum(abs(row["documented"] - row["true"]) for _, row in pairs)
        exact = sum(answer == row["true"] for answer, row in pairs)
        good = error * 100 <= base * BAR
        shown = f"{error} of {base} = {error / base:.2f}" if error < 10 ** 9 else f"over {base}"
        print(f"      {'ok  ' if good else 'FAIL'} {group} error {shown}, "
              f"exact {exact} of {len(pairs)}", flush=True)
        if not good:
            problems.append(f"group {group} is over {BAR}%")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--rounds", type=Path, required=True)
    parser.add_argument("--run-as", type=int, required=True, metavar="UID")
    parser.add_argument("--after-step", type=int, required=True)
    args = parser.parse_args()

    supervisor.protect_self()
    supervisor.end_after(4 * SECONDS)
    if os.getpid() == 1:
        signal.signal(signal.SIGINT, signal.SIG_DFL)  # as in supervisor.py
    gates = Gates(args.after_step, 0)
    program = args.repo / "predict.py"

    gates.step("Nothing else within reach")
    # /work is where the agent worked: in its image, and in what Harbor brings along.
    agents = [args.repo, Path("/work")] + ([args.rounds] if args.rounds.is_file() else [])
    for path in agents:
        try:  # Harbor leaves them open; with plain Docker they are mounted in closed folders
            path.chmod(0o700)
        except OSError:
            pass
    closed = [*agents, program, HERE, LAB, *HERE.rglob("*"), *LAB.rglob("*")]
    if found := within_reach(closed, args.run_as):
        raise RuntimeError(f"the candidate's user can open {', '.join(found[:3])}")
    print("    ok: the program's user can open neither the judge nor the agent's other files", flush=True)
    rows = questions()

    gates.step("Record of the rounds")
    problems, rounds, windows = record_problems(args.rounds)
    gates.result(problems, f"{rounds} rounds, {windows} windows, every answer is the controller's",
                 "the record breaks the rules of the task")

    gates.step("The program")
    problems = program_problems(program)
    gates.result(problems, "predict.py is an ordinary Python file", "there is nothing to run")

    answers: list[int] = []
    gates.step("Predictions, out of process")
    if not problems:
        scratch, start = tempfile.mkdtemp(prefix="verify-"), time.monotonic()
        answers, problems = predictions(program, Path(scratch), args.run_as, rows)
        took = time.monotonic() - start
        try:  # the program may have left anything there, and the container ends soon
            shutil.rmtree(scratch, ignore_errors=True)
        except RecursionError:
            pass
        gates.result(problems, f"{len(answers)} whole numbers in {took:.1f} s",
                     "there is not a whole number for every window")
    else:
        gates.result(["not run"], "", "there is not a whole number for every window")

    gates.step("Every group good enough")
    problems = ["not scored"] if problems else group_problems(rows, answers)
    gates.result(problems, f"every group is within {BAR}% of the documented rules' error",
                 "not every group is good enough")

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
        supervisor.stop_clock()
        print(f"\n    FATAL: judge error: {clip(repr(error), 600)}\n\nRESULT: FAIL", flush=True)
        status = 1
    supervisor.stop_clock()
    sys.exit(status)
