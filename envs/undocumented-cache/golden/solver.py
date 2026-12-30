#!/usr/bin/env python3
"""Evidence that sixty windows are enough: works the hidden numbers out from a cache's answers.

    python golden/solver.py                 # the shipped rules
    python golden/solver.py --setup 100 101 # rules drawn at random, each with windows of its own

It knows the *shape* of the six rules and a grid of possible numbers, and nothing else. So
it shows that the budget holds enough information. It does not show how hard it is to find
the shapes, which is what the task asks for. The search is the one of undocumented-gateway.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import math
from pathlib import Path
import random
import sys

ENV = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]

from cache import DOCUMENTED, NAMES, Echo, Expire, Flip, Large, Loyal, Rules, Share, count, play  # noqa: E402
from rules import RULES  # noqa: E402
import traffic  # noqa: E402

GRID = {
    "large": [Large(a) for a in (8, 10, 12, 14, 16, 20, 24)],
    "expire": [Expire(a) for a in (5_000, 6_000, 8_000, 10_000, 12_000, 15_000)],
    "share": [Share(a) for a in (45, 50, 60, 70, 75)],
    "loyal": [Loyal(a, b) for a in (1, 2, 3, 4) for b in (4_000, 6_000, 10_000)],
    "flip": [Flip(a, b) for a in (10, 15, 20, 30) for b in (20, 30, 40)],
    "echo": [Echo(a, b, c) for a in (4_000, 5_000, 6_000) for b in (60, 70, 80) for c in (1, 2, 3)],
}
ROUNDS, WINDOWS = 6, 10


def guess(rng: random.Random) -> Rules:
    return Rules(**{name: rng.choice(GRID[name]) for name in NAMES})


def miss(window, answer, rules) -> int:
    hits, fill = play(window, rules)
    return abs(sum(hits) - answer[0]) + (fill != answer[1])


def error(seen, rules, enough=math.inf) -> int:
    """How far the rules are from every answer so far; stops counting at ``enough``."""
    total = 0
    for window, answer in seen:
        total += miss(window, answer, rules)
        if total >= enough:
            break
    return total


def fit(seen, starts, rng, sweeps=3):
    """The rules that explain the answers best, changing one rule at a time."""
    best = None
    for current in starts:
        off = error(seen, current)
        for _ in range(sweeps):
            before = off
            for name in rng.sample(NAMES, len(NAMES)):
                for value in GRID[name]:
                    changed = replace(current, **{name: value})
                    if (new := error(seen, changed, off)) < off:
                        current, off = changed, new
            if off in (0, before):
                break
        if best is None or off < best[1]:
            best = current, off
        if off == 0:
            break
    return best


def tells_apart(window, current, name, values, others) -> float:
    """Bits a window gives about one rule, less the trouble that the others may cause."""
    outcomes = Counter(count(window, replace(current, **{name: value})) for value in values)
    total, middle = sum(outcomes.values()), count(window, current)
    bits = -sum(n / total * math.log2(n / total) for n in outcomes.values())
    mine = getattr(current, name)
    return bits - 0.4 * sum(abs(count(window, replace(other, **{name: mine})) - middle) > 1
                            for other in others)


def solve(ask, rng):
    """``ask`` sends one round and returns (hits, fill) for each window."""
    seen, current, left = [], guess(rng), {name: list(GRID[name]) for name in NAMES}
    for _ in range(ROUNDS):
        others = [Rules(**{name: rng.choice(left[name]) for name in NAMES}) for _ in range(4)]
        planned, windows = Counter(), []
        for _ in range(WINDOWS):
            name = max(NAMES, key=lambda n: math.log2(len(left[n])) / (1 + planned[n]) + rng.random() / 100)
            planned[name] += 1
            values = rng.sample(left[name], min(24, len(left[name])))
            windows.append(max((traffic.MAKERS[name](rng) for _ in range(30)),
                               key=lambda w: tells_apart(w, current, name, values, others)))
        seen += zip(windows, ask(windows))
        current, off = fit(seen, [current, guess(rng), guess(rng)], rng)
        left = {name: [value for value in GRID[name]
                       if error(seen, replace(current, **{name: value}), off + 1) <= off] for name in NAMES}
    return current, off


def shares(found: Rules, rules: Rules, groups: dict) -> dict[str, float]:
    """For each group, the error as a share of the one that the documented rules make."""
    out = {}
    for name, windows in groups.items():
        true = [count(window, rules) for window in windows]
        base = sum(abs(count(window, DOCUMENTED) - t) for window, t in zip(windows, true))
        out[name] = round(sum(abs(count(window, found) - t) for window, t in zip(windows, true)) / base, 2)
    return out


def drawn(seed: int) -> tuple[Rules, dict]:
    rng = random.Random(seed)
    while True:
        rules = guess(rng)
        try:
            return rules, {name: traffic.pick(rng, rules, name) for name in NAMES}
        except RuntimeError:
            continue  # with these numbers one rule hardly ever matters alone


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=1, help="of the solver's own choices")
    parser.add_argument("--setup", type=int, nargs="+", help="seeds of random rules to solve instead")
    args = parser.parse_args()
    failed = 0
    for setup in args.setup or [None]:
        rules, groups = (RULES, traffic.draw()[1]) if setup is None else drawn(setup)
        ask = lambda windows: [(sum(hits), fill) for hits, fill in
                               (play(window, rules) for window in windows)]
        found, off = solve(ask, random.Random(args.seed))
        result = shares(found, rules, groups)
        failed += max(result.values()) > 0.2
        print(f"{'shipped rules' if setup is None else f'setup {setup}'}: left error {off}, "
              f"same numbers {found == rules}, share of the documented error {result}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
