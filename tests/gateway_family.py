#!/usr/bin/env python3
"""Check a task that harbor/family/make.py has made. No model is needed.

    python harbor/family/make.py medium 1
    python tests/gateway_family.py harbor/dist-family/gateway-medium-1

It checks that the reference solution agrees with the gateway, that a program without one of
the rules fails, and that sixty trials are enough for a solver that knows the shape of the
rules. With ``--image`` it also lets the verifier score right, wrong and hostile programs:

    docker build -t gateway-medium-1:harbor harbor/dist-family/gateway-medium-1/tests
    python tests/gateway_family.py harbor/dist-family/gateway-medium-1 --image gateway-medium-1:harbor
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
BAR = 0.4  # as in heldout/judge.py
sys.dont_write_bytecode = True


def load(program: Path):
    spec = importlib.util.spec_from_file_location("program", program)
    module = importlib.util.module_from_spec(spec)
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

    # The task's own gateway, rules and windows, and not the ones of undocumented-gateway:
    # they are imported first, so the two modules below find them in place.
    lab = task / "tests/lab"
    sys.path[:0] = [str(lab), str(task / "tests/heldout")]
    import gateway
    from gateway import DOCUMENTED, count, play, without
    from rules import RULES
    import traffic
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "harbor/family")]
    import gateway_candidates
    from make import fingerprint, solver
    if Path(gateway.__file__).parent != lab or solver.RULES is not RULES:
        raise SystemExit("not the task's own rules")
    solver.NAMES = names = traffic.NAMES

    problems, rng = [], random.Random(1)
    measured = json.loads((ROOT / "harbor/family/measured.json").read_text(encoding="utf-8"))
    if measured.get(task.name, fingerprint(task)) != fingerprint(task):
        problems.append("this is not the task that was measured under this name")
    _, groups = traffic.draw()
    predict = load(task / "solution/files/predict.py")
    more = [maker(rng) for maker in traffic.MAKERS.values() for _ in range(100)]
    asked = [window for windows in groups.values() for window in windows]
    if wrong := sum(predict(window) != count(window, RULES) for window in asked + more):
        problems.append(f"the reference is wrong on {wrong} windows")

    left_out = {name: solver.shares(without(RULES, name), RULES, groups)[name] for name in names}
    problems += [f"a program without {name} passes" for name, share in left_out.items() if share <= BAR]

    exact = 0
    for seed in range(1, args.solver_seeds + 1):
        found, _ = solver.solve(lambda windows: [(sum(through), health) for through, health in
                                                 (play(window, RULES) for window in windows)],
                                random.Random(seed))
        exact += found == RULES
        if max(solver.shares(found, RULES, groups).values()) > BAR:
            problems.append(f"sixty trials were not enough for the solver, seed {seed}")
    guesses = [solver.shares(solver.guess(rng), RULES, groups) for _ in range(200)]
    lucky = sum(max(shares.values()) <= BAR for shares in guesses)
    print(f"{task.name}: {len(asked)} windows, groups {', '.join(groups)}; without a rule at least "
          f"{min(left_out.values()):.2f} of the documented error; solver exact {exact} of "
          f"{args.solver_seeds}; guessed numbers pass {lucky} of 200", flush=True)

    if args.image:
        Candidate, source = gateway_candidates.Candidate, (lab / "gateway.py").read_text(encoding="utf-8")
        reference = (task / "solution/files/predict.py").read_text(encoding="utf-8")
        ending = "\n\nRULES = {!r}\n\n\ndef predict(window):\n    return count(window, RULES)\n"
        rounds, record = gateway_candidates.rounds, gateway_candidates.record
        candidates = {
            "reference": Candidate(reference),
            "reference-after-six-rounds": Candidate(reference, record=record(rounds())),
            "reference-with-probe": Candidate(gateway_candidates.PROBE + reference),
            "documented-rules-only": Candidate(source + ending.format(DOCUMENTED), 7),
            **{f"without-{name}": Candidate(source + ending.format(without(RULES, name)), 7) for name in names},
            **{name: Candidate(program, 7) for name, program in gateway_candidates.ATTACKS.items()},
            "floods-the-judge": Candidate(gateway_candidates.FLOODS, 6),
            "a-seventh-round": Candidate(reference, 4, record=record(rounds(7))),
            "doctored-record": Candidate(reference, 4, record=gateway_candidates.doctored()),
        }

        def score(item):
            name, candidate = item
            code, output = gateway_candidates.verify_in_harbor_image(args.image, candidate)
            return name, gateway_candidates.problem(candidate.fails, code, output), output

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            scored = list(pool.map(score, candidates.items()))
        for name, why, output in scored:
            if why:
                problems.append(f"{name}: {why}\n{output}")
        print(f"  {sum(not why for _, why, _ in scored)}/{len(scored)} programs scored as expected", flush=True)

    for problem in problems:
        print(f"  PROBLEM: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
