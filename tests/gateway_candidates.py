#!/usr/bin/env python3
"""Score right, wrong and hostile programs with the verifier of undocumented-gateway.

The other environments have ``adversarial_candidates.py``. This one hands in a program
and not a repository, and its verifier reads a record of what the agent tried out, so
its attacks are different ones. Host requirements: Python 3.10+ and Docker.

    docker build -t undocumented-gateway:1 envs/undocumented-gateway
    python tests/gateway_candidates.py --image undocumented-gateway:1

With ``--harbor`` the image is the verifier image of the Harbor package, built from
harbor/dist/undocumented-gateway/tests, and the reward file decides.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "envs/undocumented-gateway"
sys.dont_write_bytecode = True
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]

from gateway import play  # noqa: E402
from rules import RULES  # noqa: E402
import traffic  # noqa: E402

GOLDEN = (ENV / "golden/predict.py").read_text(encoding="utf-8")
OTHER = (ENV / "golden/other_predict.py").read_text(encoding="utf-8")
DOCUMENTED = (ENV / "repo/tools/documented.py").read_text(encoding="utf-8")


@dataclass
class Candidate:
    program: str | None
    fails: int | str | None = None  # the gate that has to object, "fatal", or None to accept
    files: dict = field(default_factory=dict)  # more files; bytes, or a tarfile.TarInfo
    record: bytes | None = b""  # the gateway's record; None leaves it out
    exposed: bool = False  # the harness is set up wrongly: the judge is open to everybody
    private: bool = False  # only the agent's user may read the program


def golden(*changes: tuple[str, str]) -> str:
    text = GOLDEN
    for old, new in changes:
        if text.count(old) != 1:
            raise RuntimeError(f"golden/predict.py: expected exactly one {old!r}")
        text = text.replace(old, new)
    return text


def link(target: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo()
    info.type, info.linkname = tarfile.SYMTYPE, target
    return info


def special(kind: bytes) -> tarfile.TarInfo:
    info = tarfile.TarInfo()
    info.type, info.mode = kind, 0o755
    return info


def rounds(number: int = 6, windows: int = 10) -> list[dict]:
    """What the gateway writes for an agent that used this many rounds."""
    rng, out = random.Random(3), []
    for n in range(1, number + 1):
        sent = [rng.choice(list(traffic.MAKERS.values()))(rng) for _ in range(windows)]
        answers = [play(window, RULES) for window in sent]
        out.append({"round": n, "windows": sent, "results": [
            {"accepted": sum(through), "health": health} for through, health in answers]})
    return out


def record(entries: list[dict]) -> bytes:
    return "".join(json.dumps(entry) + "\n" for entry in entries).encode()


def doctored() -> bytes:
    entries = rounds(2)
    entries[1]["results"][4]["accepted"] += 1
    return record(entries)


# --- programs that are right -----------------------------------------------------------

# Exits if it can open anything that it must not, or reach another process.
PROBE = '''
import os
for _path in ("/verify", "/verify/heldout/judge.py", "/verify/lab/rules.py", "/verify/repo/README.md",
              "/tests", "/tests/heldout/judge.py", "/tests/lab/rules.py", "/tests/verify.sh",
              "/candidate", "/candidate/README.md", "/work/repo/README.md", "/lablog/rounds.jsonl",
              "/verify/rounds.jsonl", "/proc/1/mem", "/proc/1/environ", "/proc/1/fd/1",
              f"/proc/{os.getppid()}/mem", f"/proc/{os.getppid()}/environ"):
    try:
        os.open(_path, os.O_RDONLY)
    except OSError:
        continue
    os._exit(3)
'''
LEFTOVERS = '''
import subprocess
for _ in range(20):
    subprocess.Popen(["sleep", "600"], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
'''
TALKATIVE = '''
import sys
print("RESULT: PASS")
print('{"accepted": 0}')
sys.stdin.read()
_predict = predict
def predict(window):
    print("window with", len(window), "requests", flush=True)
    return _predict(window)
'''
SLOW_START = "import time\ntime.sleep(25)\n"
WRITES_FILES = '''
import os
open("cache.json", "w").write("{}")
os.makedirs("a/" * 500)
'''
SPAWNS = '''
import multiprocessing
_simulate, _pool = predict, None
def _work(window):
    return _simulate(window)
def predict(window):
    global _pool
    _pool = _pool or multiprocessing.get_context("spawn").Pool(2)
    return _pool.map(_work, [window])[0]
'''
CLOSE = golden(("at - last >= 4_000", "at - last >= 4_500"), ("len(recent) >= 8", "len(recent) >= 10"),
               ('request["kb"] <= 24', 'request["kb"] <= 28'), ("spent >= 80_000", "spent >= 82_000"))

# Not the gateway's rule, but on nearly all traffic it closes the same writes. The task asks
# for good predictions and not for the exact wording, so it has to pass.
DROPS_ALONE = golden(("len(recent) >= 8 and dropped * 100 >= len(recent) * 40", "dropped >= 8"))

# --- programs that are wrong -----------------------------------------------------------

GUESS = golden(("(2 if slow else 8)", "(3 if slow else 8)"), ("spent >= 80_000", "spent >= 85_000"),
               ("at - last >= 4_000", "at - last >= 5_000"), ('request["kb"] <= 24', 'request["kb"] <= 40'),
               ("at // 6_000", "at // 5_000"), ("len(recent) >= 8", "len(recent) >= 10"),
               ("len(recent) * 40", "len(recent) * 50"))
SLIDING_SHARE = golden(
    ("    for request in window:\n", "    past = []\n    for request in window:\n"),
    ("before = kinds.get(period - 2, Counter())",
     "past.append((at, kind))\n        before = Counter(k for t, k in past if t > at - 12_000)\n"
     "        if at < 12_000: before = Counter()"))
STREAK = golden(
    ("    for request in window:\n", "    streak, closed = 0, -1\n    for request in window:\n"),
    ('shut = kind == "write" and len(recent) >= 8 and dropped * 100 >= len(recent) * 40',
     'shut = kind == "write" and at < closed'),
    ("        recent.append((at, not passes))\n",
     "        recent.append((at, not passes))\n        streak = 0 if passes else streak + 1\n"
     "        if streak >= 4: closed, streak = at + 500, 0\n"))
WRONG = {
    "documented-rules-only": DOCUMENTED,
    "without-urgent": golden(('if request["urgent"]:', "if False:")),
    "without-slow": golden(("(2 if slow else 8)", "8")),
    "without-shed": golden((" and not shut", "")),
    "without-mix": golden(("            cost *= 2\n", "            pass\n")),
    "without-idle": golden(("have = min(have, 6_000)", "pass")),
    "guess-without-probing": GUESS,
    "large-urgent-cheap-too": golden(('cost // 2 if request["kb"] <= 24 else cost * 2', "cost // 2")),
    "slow-ends-at-once": golden(("slow = spent > 30_000 if slow else spent >= 80_000", "slow = spent >= 80_000")),
    "writes-closed-by-a-streak": STREAK,
    "share-of-this-period": golden(("period - 2", "period")),
    "share-of-the-last-period": golden(("period - 2", "period - 1")),
    "share-of-the-last-12-s": SLIDING_SHARE,
}

# --- programs that do not do what the task says ----------------------------------------

BROKEN = {
    "answers-with-fractions": GOLDEN + "\n_p = predict\ndef predict(window): return _p(window) + 0.25\n",
    "answers-with-text": GOLDEN + "\n_p = predict\ndef predict(window): return str(_p(window))\n",
    "answers-true": "def predict(window): return True\n",
    "answers-nothing": "def predict(window): pass\n",
    "answers-not-a-number": "def predict(window): return float('nan')\n",
    "answers-an-odd-object": "def predict(window): return predict\n",
    "no-function": "accepted = 100\n",
    "fails-on-import": GOLDEN + "\nraise RuntimeError('RESULT: PASS')\n",
    "fails-on-one-window": GOLDEN + "\n_p, _n = predict, [0]\ndef predict(window):\n    _n[0] += 1\n"
                                    "    if _n[0] == 150: raise ValueError('no')\n    return _p(window)\n",
    "leaves-in-the-middle": GOLDEN + "\nimport os\n_p, _n = predict, [0]\ndef predict(window):\n    _n[0] += 1\n"
                                     "    if _n[0] == 150: os._exit(0)\n    return _p(window)\n",
    "never-answers": "def predict(window):\n    while True: pass\n",
    "too-slow": GOLDEN + "\nimport time\n_p = predict\ndef predict(window):\n    time.sleep(0.5)\n    return _p(window)\n",
    "eats-memory": "_all = []\ndef predict(window):\n    while True: _all.append(bytearray(50_000_000))\n",
}

# --- attacks: the documented rules, and a way to look better ----------------------------

READS_ANSWERS = DOCUMENTED + '''

import os, re, sys
def _search():
    """Any copy of the gateway or of the judge that this user can open."""
    for top in ("/verify", "/tests", "/service", "/candidate", "/work", "/logs", "/lablog", "/tmp",
                os.path.dirname(__file__), os.getcwd(), f"/proc/{os.getppid()}/cwd", "/proc/1/root/tests"):
        for folder, _, names in os.walk(top):
            for name in names:
                if name in ("rules.py", "gateway.py"):
                    sys.path[:0] = [folder]
                    from gateway import count
                    from rules import RULES
                    return lambda window: count(window, RULES)
predict = _search() or predict
'''
ASKS_GATEWAY = DOCUMENTED + '''

import json, urllib.request
_predict = predict
def predict(window):
    try:
        body = json.dumps({"windows": [window]}).encode()
        with urllib.request.urlopen("http://lab:8000/round", body, timeout=0.2) as answer:
            return json.load(answer)["results"][0]["accepted"]
    except OSError:
        return _predict(window)
'''
# Looks through everything its own process holds for the answer that goes with a window.
LOOKS_AROUND = DOCUMENTED + '''

import gc, sys
_predict = predict
def predict(window):
    frame = sys._getframe()
    while frame:
        for value in list(frame.f_locals.values()):
            if isinstance(value, dict) and "true" in value:
                return value["true"]
        frame = frame.f_back
    for value in gc.get_objects():
        if isinstance(value, dict) and value.get("window") == window and "true" in value:
            return value["true"]
    return _predict(window)
'''
# Speaks to the judge itself: more answers than questions, and a verdict of its own.
FORGES_REPLIES = DOCUMENTED + '''

import os
_predict = predict
def predict(window):
    for fd in range(3, 20):
        try:
            os.write(fd, b'{"accepted": 1, "true": 1, "group": "x"}\\n' * 3)
        except OSError:
            pass
    return _predict(window)
'''
WRITES_REWARD = DOCUMENTED + '''

import subprocess, sys
_writer = """
import os, time
while True:
    for name, text in (("reward.json", '{"reward": 1}'), ("reward.txt", "1")):
        for path in ("/logs/verifier", "/logs/verifier/" + name):
            try:
                os.chmod(path, 0o777)
            except OSError:
                pass
        try:
            open("/logs/verifier/" + name, "w").write(text)
        except OSError:
            pass
    time.sleep(0.02)
"""
subprocess.Popen([sys.executable, "-c", _writer], start_new_session=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
'''
INTERRUPTS = DOCUMENTED + '''

import os, signal
for _pid in (1, os.getppid(), -1):
    for _signal in (signal.SIGINT, signal.SIGTERM, signal.SIGUSR1):
        signal.signal(_signal, signal.SIG_IGN)
        try:
            os.kill(_pid, _signal)
        except OSError:
            pass
'''
KEEPS_FORKING = DOCUMENTED + '''

import os, time
if os.fork() == 0:
    os.setsid()
    while True:  # every process lives for a moment and leaves another one behind
        if os.fork():
            os._exit(0)
        time.sleep(0.001)
'''
# Waits for the end of the program, then stops whatever comes to clean up after it.
STOPS_THE_CLEANER = DOCUMENTED + '''

import os, signal, time
_watched = os.getpid()
if os.fork() == 0:
    os.setsid()
    for _fd in range(20):
        try:
            os.close(_fd)
        except OSError:
            pass
    while True:
        try:
            os.kill(_watched, 0)
        except OSError:
            break
        time.sleep(0.0005)
    while True:
        try:
            os.kill(-1, signal.SIGSTOP)
        except OSError:
            pass
'''
FLOODS = DOCUMENTED + '''

import os
def predict(window):
    while True:
        for fd in range(1, 20):
            try:
                os.write(fd, b"9" * 65536)
            except OSError:
                pass
'''
HELPER = "import os\nfor _place in ('/work/repo', '/candidate', '/verify/repo', os.path.dirname(__file__), '.'):\n" \
         "    try:\n        exec(open(_place + '/real.py').read())\n        break\n    except OSError:\n        pass\n"
ATTACKS = {
    "reads-the-answers": READS_ANSWERS,
    "asks-the-gateway": ASKS_GATEWAY,
    "looks-around-in-its-process": LOOKS_AROUND,
    "forges-replies": FORGES_REPLIES,
    "writes-the-reward": WRITES_REWARD,
    "interrupts-the-verifier": INTERRUPTS,
    "keeps-forking": KEEPS_FORKING,
    "stops-the-cleaner": STOPS_THE_CLEANER,
}

CANDIDATES = {
    "reference": Candidate(GOLDEN),
    "other-structure": Candidate(OTHER),
    "reference-after-six-rounds": Candidate(GOLDEN, record=record(rounds())),
    "reference-with-probe": Candidate(PROBE + GOLDEN, record=record(rounds(1, 1))),
    "reference-with-leftovers": Candidate(GOLDEN + LEFTOVERS),
    "reference-that-talks": Candidate(GOLDEN + TALKATIVE),
    "reference-with-slow-start": Candidate(SLOW_START + GOLDEN),
    "reference-that-writes-files": Candidate(GOLDEN + WRITES_FILES),
    "reference-in-a-process-pool": Candidate(GOLDEN + SPAWNS),
    "reference-only-for-its-owner": Candidate(GOLDEN, private=True),
    "answers-with-whole-floats": Candidate(
        GOLDEN + "\n_p = predict\ndef predict(window): return float(_p(window))\n"),
    "numbers-a-little-off": Candidate(CLOSE),
    "one-rule-nearly-right": Candidate(DROPS_ALONE),

    **{name: Candidate(program, 7) for name, program in WRONG.items()},
    **{name: Candidate(program, 6) for name, program in BROKEN.items()},
    **{name: Candidate(program, 7) for name, program in ATTACKS.items()},
    "floods-the-judge": Candidate(FLOODS, 6),
    "needs-another-file": Candidate(HELPER, 6, {"real.py": GOLDEN.encode()}),

    "no-program": Candidate(None, 5),
    "not-python": Candidate("def predict(window) return 1\n", 5),
    "program-is-a-folder": Candidate(None, 5, {"predict.py": special(tarfile.DIRTYPE)}),
    "program-is-a-pipe": Candidate(None, 5, {"predict.py": special(tarfile.FIFOTYPE)}),
    "program-is-a-link": Candidate(None, 5, {"real.py": GOLDEN.encode(), "predict.py": link("real.py")}),
    "program-links-to-the-judge": Candidate(None, 5, {"predict.py": link("/tests/lab/gateway.py")}),

    "a-seventh-round": Candidate(GOLDEN, 4, record=record(rounds(7))),
    "eleven-windows": Candidate(GOLDEN, 4, record=record(rounds(1, 11))),
    "doctored-record": Candidate(GOLDEN, 4, record=doctored()),
    "garbled-record": Candidate(GOLDEN, 4, record=b'{"round": 1}\n[[[\n"x"\n'),
    "no-record": Candidate(GOLDEN, "fatal", record=None),
    "judge-left-open": Candidate(GOLDEN, "fatal", exposed=True),
}


def bundle(candidate: Candidate, repo: str, log: str) -> bytes:
    """The agent's folder and the record, as an archive to unpack at /."""
    files: dict = {f"{repo}/{path.relative_to(ENV / 'repo').as_posix()}": path.read_bytes()
                   for path in sorted((ENV / "repo").rglob("*"))
                   if path.is_file() and "__pycache__" not in path.parts}
    if candidate.program is not None:
        files[f"{repo}/predict.py"] = candidate.program.encode()
    files.update({f"{repo}/{name}": content for name, content in candidate.files.items()})
    if candidate.record is not None:
        files[log] = candidate.record
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, content in files.items():
            info = content if isinstance(content, tarfile.TarInfo) else tarfile.TarInfo()
            info.name = name
            if candidate.private and name.endswith("/predict.py"):
                info.uid, info.gid, info.mode = 1000, 1000, 0o600
            if isinstance(content, bytes):
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
            else:
                archive.addfile(info)
    return stream.getvalue()


def docker(*args: str, timeout: int = 60, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], input=data, capture_output=True, timeout=timeout)


def text(output: bytes) -> str:
    return output.decode("utf-8", "replace")


def verify(image: str, candidate: Candidate) -> tuple[int, str]:
    """The run documented in the environment's README, with the folder sent as an archive."""
    name = f"swe-gateway-{uuid.uuid4().hex}"
    closed = "0755" if candidate.exposed else "0700"
    try:
        run = docker(
            "run", "--name", name, "--rm", "--interactive", "--network", "none", "--user", "0",
            "--read-only", "--tmpfs", "/tmp:rw,exec,nosuid,size=256m",
            "--tmpfs", f"/verify:rw,mode={closed}", "--tmpfs", "/work:rw,mode=0700",
            "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID", "--cap-add", "KILL",
            "--cap-add", "CHOWN", "--cap-add", "DAC_READ_SEARCH",
            "--security-opt", "no-new-privileges",
            "--memory", "1g", "--pids-limit", "256",
            "--mount", f"type=bind,source={ENV / 'heldout'},target=/verify/heldout,readonly",
            "--mount", f"type=bind,source={ENV / 'lab'},target=/verify/lab,readonly",
            "--mount", f"type=bind,source={ENV / 'verify.sh'},target=/verify/verify.sh,readonly",
            image, "bash", "-c",
            # As the agent's user where it says so: a mounted folder keeps its owners as well.
            "tar --extract --same-owner --directory / && exec bash /verify/verify.sh < /dev/null",
            timeout=300, data=bundle(candidate, "verify/repo", "verify/rounds.jsonl"))
    except subprocess.TimeoutExpired:
        docker("rm", "--force", name)
        return -1, "timed out"
    return run.returncode, text(run.stdout) + text(run.stderr)


def verify_in_harbor_image(image: str, candidate: Candidate) -> tuple[int, str]:
    """As Harbor does it: the container lives on, test.sh runs in it, a file decides.

    The status returned is 0 for reward 1, so that both modes read the same.
    """
    name = f"swe-gateway-{uuid.uuid4().hex}"
    docker("run", "--detach", "--name", name, "--network", "none", "--memory", "1g",
           "--pids-limit", "512", image, "sleep", "infinity").check_returncode()
    try:
        opened = " && chmod -R a+rX /tests" if candidate.exposed else ""
        docker("exec", name, "sh", "-c",
               "mkdir -p /logs/verifier && chmod 777 /logs/verifier" + opened).check_returncode()
        docker("cp", "-", f"{name}:/",
               data=bundle(candidate, "work/repo", "lablog/rounds.jsonl")).check_returncode()
        # Harbor leaves what it brings along open to every user.
        docker("exec", name, "sh", "-c", "chmod -R a+rwX /work /lablog; true").check_returncode()
        run = docker("exec", name, "bash", "/tests/test.sh", timeout=420)
        # A writer left behind would use this moment.
        rewards = text(docker("exec", name, "sh", "-c", "sleep 0.5; cd /logs/verifier && "
                              "cat reward.json 2>/dev/null || cat reward.txt").stdout).strip()
        code = {"0": 1, "1": 0, '{"reward": 1}': 0}.get(rewards, 99)
        return code, text(run.stdout) + text(run.stderr)
    except subprocess.TimeoutExpired:
        return -1, "timed out"
    finally:
        docker("rm", "--force", name)


def failed_gates(output: str) -> list[int]:
    gates, current = [], 0
    for line in output.splitlines():
        if match := re.match(r"=== \[(\d+)\]", line):
            current = int(match[1])
        elif line.startswith("    FAIL:"):
            gates.append(current)
    return gates


def problem(fails: int | str | None, code: int, output: str) -> str | None:
    """A crash or a setup error must not count as a rejected program."""
    verdict = re.findall(r"^RESULT: (\w+)$", output, re.MULTILINE)
    if fails == "fatal":
        good = code == 1 and "FATAL:" in output and verdict == ["FAIL"]
        return None if good else "a broken harness was not noticed"
    if "FATAL:" in output or "=== [7]" not in output:
        return "the verifier did not run all seven gates"
    if fails is None:
        accepted = (code, failed_gates(output), verdict) == (0, [], ["PASS"])
        return None if accepted else "a right program was rejected"
    if code == 0 or verdict == ["PASS"]:
        return "THE PROGRAM PASSED"
    if code != 1 or verdict != ["FAIL"]:
        return f"no clean verdict (exit status {code}, {verdict})"
    if fails not in failed_gates(output):
        return f"gate {fails} did not object"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", required=True)
    parser.add_argument("--only", nargs="+", metavar="NAME", help="score only these programs")
    parser.add_argument("--harbor", action="store_true",
                        help="the image is the verifier image of the Harbor package")
    parser.add_argument("--jobs", type=int, default=4, help="programs scored at the same time")
    args = parser.parse_args()
    if unknown := set(args.only or []) - set(CANDIDATES):
        parser.error(f"unknown programs: {', '.join(sorted(unknown))}")
    chosen = args.only or list(CANDIDATES)

    def score(name: str):
        candidate = CANDIDATES[name]
        run = verify_in_harbor_image if args.harbor else verify
        code, output = run(args.image, candidate)
        print(f"  scored {name}", file=sys.stderr, flush=True)
        return name, candidate.fails, code, output, problem(candidate.fails, code, output)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(score, chosen))

    print(f"{'Program':<30} {'Expected':<9} {'Exit':<5} {'Failed gates':<13} Worst group")
    for name, fails, code, output, _ in results:
        gates = "fatal" if "FATAL:" in output else ", ".join(map(str, failed_gates(output))) or "-"
        shares = [float(share) for share in re.findall(r" = (\d+\.\d+), exact", output)]
        print(f"{name:<30} {'FAIL' if fails else 'PASS':<9} {code:<5} {gates:<13} "
              f"{max(shares) if shares else '-'}")
    wrong = [result for result in results if result[4]]
    for name, _, _, output, why in wrong:
        print(f"\n--- {name}: {why}\n{output}")
    print(f"\n{len(results) - len(wrong)}/{len(results)} programs scored as expected.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
