#!/usr/bin/env python3
"""Check a task that harbor/family/make.py has made. No model is needed.

    python harbor/family/make.py cache medium 1
    python tests/family.py harbor/dist-family/cache-medium-1

It checks that the reference solution agrees with the service, that a program without one of
the rules fails, and that sixty trials are enough for a solver that knows the shape of the
rules. With ``--image`` it also lets the verifier score right, wrong and hostile programs:

    docker build -t cache-medium-1:harbor harbor/dist-family/cache-medium-1/tests
    python tests/family.py harbor/dist-family/cache-medium-1 --image cache-medium-1:harbor

A package that ``harbor/build.py`` has made, such as harbor/dist/undocumented-cache, can be
checked in the same way.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module, util
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "harbor/family")]
from make import FIELDS, fingerprint, load_solver  # noqa: E402

sys.dont_write_bytecode = True

# Programs that have one rule nearly right: changes to the reference solution of the cache.
# Those of the gateway are in gateway_candidates.py, with the numbers of its shipped task.
NEARLY = {
    "cache": {
        "expire": {"a-hit-extends-the-time": ('at - item["stored"] <', 'at - item["asked"] <')},
        "large": {"half-the-size-limit": (r"(?<=if kb > )\d+", lambda found: str(int(found[0]) // 2))},
        "share": {"share-of-each-client-without-its-limit": (
            r'while sum\(item\["kb"\] for item in shelf if item\["client"\] == client\) \+ kb > [\d_]+:', "while False:")},
        "loyal": {"needs-twice-the-hits": (r'(?<=item\["hits"\] < )\d+', lambda found: str(int(found[0]) * 2))},
        "flip": {"flips-after-every-miss": (r"newest_first = [^\n]+", "newest_first = bool(last) and not last[-1]"),
                 "always-the-newest-first": (r"newest_first = [^\n]+", "newest_first = True")},
        "echo": {"share-of-this-period": (r"asked\.get\(period - \d+,", "asked.get(period,"),
                 "share-of-an-older-period": (r"asked\.get\(period - \d+,", "asked.get(period - 4,")},
    },
    "heater": {
        "door": {"a-shut-door-changes-nothing": (r"None if not reading\[.door.\] else ", "opened if not reading['door'] else ")},
        "run": {"half-the-time-on": (r"(?<=at - started < )\d+", lambda found: str(int(found[0]) // 2))},
        "spike": {"jumps-are-never-believed": (r"\(doubted is None or [^\n]*:", "True:")},
        "drop": {"only-between-two-readings": ("for then, warmer in counted)", "for then, warmer in counted[-1:])")},
        "tired": {"share-of-this-period": (r"(at // \d+) - \d+, \[\]", lambda found: f"{found[1]}, []"),
                  "share-of-an-older-period": (r"(at // \d+) - \d+, \[\]", lambda found: f"{found[1]} - 4, []")},
        "wary": {"wary-every-time": (r"cautious = [^\n]+", "cautious = started is not None")},
    },
    "printer": {
        "limit": {"half-the-limit": (r'(?<=job\["pages"\] <= )\d+', lambda found: str(int(found[0]) // 2))},
        "hurry": {"rush-jobs-wait-as-long-as-others": (r"\(min\(longest, \d+\) if ", "(longest if ")},
        "setup": {"every-job-takes-longer": (r'if team not in \(None, job\["team"\]\):', "if team is not None:")},
        "rest": {"cools-down-although-it-paused": (r"in_a_row = 0 if free - stopped >= 5 else in_a_row", "pass")},
        "crowd": {"longest-first": (r"job = min\(line,", "job = max(line,")},
        "echo": {"work-of-this-period": (r"(?<=begun\.get\(free // )(\d+) - \d+, 0", lambda found: f"{found[1]}, 0"),
                 "work-of-an-older-period": (r"(?<=begun\.get\(free // )(\d+) - \d+, 0", lambda found: f"{found[1]} - 4, 0")},
    },
    "garage": {
        "long": {"half-the-stay": (r"(?<=stay > )\d+(?=:)", lambda found: str(int(found[0]) // 2))},
        "keep": {"nobody-gets-the-last-spaces": (r'0 if vehicle\["member"\] else ', "")},
        "size": {"every-kind-takes-more": (r'(\d+) if kind == "\w+" else 1', lambda found: found[1])},
        "exit": {"nobody-waits-for-another": (r"max\(inside\[0\]\[0\], gone \+ (\d+)\)([\s\S]*?)max\(wants, gone \+ \d+\)",
                                              lambda found: f"inside[0][0] + {found[1]}{found[2]}wants + {found[1]}")},
        "clean": {"every-space-is-cleaned": (r"if stayed >= \d+:", "if True:")},
        "echo": {"this-period": (r"(?<=entered\.get\(at // )(\d+) - \d+", lambda found: found[1]),
                 "an-older-period": (r"(?<=entered\.get\(at // )(\d+) - \d+", lambda found: f"{found[1]} - 4"),
                 "every-kind-takes-more-then": (r"before\.count\(kind\)", "max(map(before.count, before))")},
    },
}


def load(program: Path):
    spec = util.spec_from_file_location("program", program)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.predict


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("task", type=Path)
    parser.add_argument("--image", help="the verifier image of the task")
    parser.add_argument("--jobs", type=int, default=4, help="programs scored at the same time")
    parser.add_argument("--solver-seeds", type=int, default=2, metavar="N")
    args = parser.parse_args()
    task = args.task.resolve()

    # The task's own service, rules and windows, and not the ones in envs/: they are
    # imported first, so the modules below find them in place.
    lab = task / "tests/lab"
    family = next(name for name in FIELDS if (lab / f"{name}.py").exists())
    sys.path[:0] = [str(lab), str(task / "tests/heldout")]
    service = import_module(family)
    from rules import RULES
    import traffic
    solver = load_solver(family)
    if Path(service.__file__).parent != lab or solver.RULES is not RULES or solver.traffic is not traffic:
        raise SystemExit("not the task's own rules")
    solver.NAMES = names = traffic.NAMES
    count, play, without = service.count, service.play, service.without
    judge = (task / "tests/heldout/judge.py").read_text(encoding="utf-8")
    bar = int(re.search(r"^BAR = (\d+)", judge, re.MULTILINE)[1]) / 100

    problems, rng = [], random.Random(1)
    measured = json.loads((ROOT / "harbor/family/measured.json").read_text(encoding="utf-8"))
    if measured.get(task.name, fingerprint(task)) != fingerprint(task):
        problems.append("this is not the task that was measured under this name")
    _, groups = traffic.draw()
    solution = task / "solution/files/predict.py"
    predict, documented = load(solution), load(task / "environment/repo/tools/documented.py")
    more = [maker(rng) for maker in traffic.MAKERS.values() for _ in range(100)]
    asked = [window for windows in groups.values() for window in windows]
    if wrong := sum(predict(window) != count(window, RULES) for window in asked + more):
        problems.append(f"the reference is wrong on {wrong} windows")
    if wrong := sum(documented(window) != count(window, service.DOCUMENTED) for window in asked + more):
        problems.append(f"tools/documented.py is not the documented rules on {wrong} windows")

    left_out = {name: solver.shares(without(RULES, name), RULES, groups)[name] for name in names}
    problems += [f"a program without {name} passes" for name, share in left_out.items() if share <= bar]

    exact = 0
    for seed in range(1, args.solver_seeds + 1):
        found, _ = solver.solve(lambda windows: [(sum(counted), state) for counted, state in
                                                 (play(window, RULES) for window in windows)],
                                random.Random(seed))
        exact += found == RULES
        if max(solver.shares(found, RULES, groups).values()) > bar:
            problems.append(f"sixty trials were not enough for the solver, seed {seed}")
    guesses = [solver.shares(solver.guess(rng), RULES, groups) for _ in range(200)]
    lucky = sum(max(shares.values()) <= bar for shares in guesses)
    print(f"{task.name}: {len(asked)} windows, groups {', '.join(groups)}; without a rule at least "
          f"{min(left_out.values()):.2f} of the documented error; solver exact {exact} of "
          f"{args.solver_seeds}; guessed numbers pass {lucky} of 200", flush=True)

    if args.image:
        problems += score(args.image, args.jobs, family, task, service, RULES, traffic)
    for problem in problems:
        print(f"  PROBLEM: {problem}")
    return 1 if problems else 0


def score(image, jobs, family, task, service, rules, traffic) -> list[str]:
    """Lets the verifier in the image score programs of which the right verdict is known."""
    if family != "gateway":  # gateway_candidates.py asks for a module of that name
        sys.modules["gateway"] = service
    import gateway_candidates as known
    Candidate, names = known.Candidate, traffic.NAMES
    reference = (task / "solution/files/predict.py").read_text(encoding="utf-8")
    documented = (task / "environment/repo/tools/documented.py").read_text(encoding="utf-8")
    source = (task / f"tests/lab/{family}.py").read_text(encoding="utf-8")

    def program(some_rules) -> str:
        return source + f"\n\nRULES = {some_rules!r}\n\n\ndef predict(window):\n    return count(window, RULES)\n"

    def rounds(number: int = 6) -> list[dict]:
        rng, out = random.Random(3), []
        for n in range(1, number + 1):
            sent = [rng.choice(list(traffic.MAKERS.values()))(rng) for _ in range(10)]
            out.append({"round": n, "windows": sent, "results": [
                dict(zip(FIELDS[family], (sum(counted), state)))
                for counted, state in (service.play(window, rules) for window in sent)]})
        return out

    doctored = rounds(2)
    doctored[1]["results"][4][FIELDS[family][0]] += 1
    candidates = {
        "reference": Candidate(reference),
        "service-with-its-rules": Candidate(program(rules)),
        "reference-after-six-rounds": Candidate(reference, record=known.record(rounds())),
        "reference-with-probe": Candidate(known.PROBE + reference),
        "documented-rules-only": Candidate(documented, 7),
        **{f"without-{name}": Candidate(program(service.without(rules, name)), 7) for name in names},
        **{name: Candidate(documented + trick.replace("from gateway import", f"from {family} import")
                           .replace('"gateway.py"', f'"{family}.py"'), 7) for name, trick in known.TRICKS.items()},
        "floods-the-judge": Candidate(documented + known.FLOODS, 6),
        "a-seventh-round": Candidate(reference, 4, record=known.record(rounds(7))),
        "doctored-record": Candidate(reference, 4, record=known.record(doctored)),
    }
    for rule, changes in NEARLY.get(family, {}).items():
        for name, (old, new) in changes.items() if rule in names else ():
            text, number = re.subn(old if "\\" in old else re.escape(old),
                                   new if callable(new) else lambda _, new=new: new, reference)
            if number != 1:
                raise SystemExit(f"{name}: expected exactly one {old!r}")
            candidates[name] = Candidate(text, 7)

    def one(item):
        name, candidate = item
        code, output = known.verify_in_harbor_image(image, candidate)
        return name, known.problem(candidate.fails, code, output), output

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        scored = list(pool.map(one, candidates.items()))
    print(f"  {sum(not why for _, why, _ in scored)}/{len(scored)} programs scored as expected", flush=True)
    return [f"{name}: {why}\n{output}" for name, why, output in scored if why]


if __name__ == "__main__":
    sys.exit(main())
