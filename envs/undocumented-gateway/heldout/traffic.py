"""Draws the windows that the judge asks about, and the agent's eight examples.

Each maker below produces traffic in which one of the hidden rules can matter. The makers
do not look at the hidden numbers. ``pick`` does: it keeps a window only if the rule of its
group makes a clear difference there, or none, and no other rule more than one request.

``draw()`` always gives the set on which the models were measured. Any other seed gives
new windows for the same rules.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import random

from gateway import DOCUMENTED, KINDS, NAMES, count, without
from rules import RULES

SEED = 20_261_228
ACTIVE, QUIET = 30, 10  # windows of a group in which its rule matters, and does not
LEAST, STRAY = 6, 1     # by how much its rule matters at least, and any other at most
URGENT_FROM = 64        # KB; ordinary traffic marks only large requests as urgent


def request(at: float, kind: str, kb: int, urgent: bool = False) -> dict:
    return {"at": int(at), "kind": kind, "kb": int(kb), "urgent": bool(urgent)}


def tidy(window: list[dict]) -> list[dict]:
    window = [r for r in window if r["at"] <= 60_000]
    window.sort(key=lambda r: r["at"])
    return window[:200]


def rotate(rng: random.Random) -> Iterator[str]:
    """Kinds without a dominant one."""
    kinds = list(KINDS)
    rng.shuffle(kinds)
    while True:
        rng.shuffle(kinds)
        yield from kinds


def mostly(rng: random.Random, kind: str, other: float = 0.0) -> Iterator[str]:
    while True:
        yield kind if rng.random() >= other else rng.choice([k for k in KINDS if k != kind])


def flow(rng, start, end, units, kb, kinds, urgent=0.0) -> list[dict]:
    """Requests from start to end that ask for ``units`` a second."""
    at, out = start, []
    while at < end:
        size = rng.choice(kb) + rng.randrange(0, 8)
        out.append(request(at, next(kinds), size, rng.random() < urgent))
        at += (1 + size // 16) * 1000 / units * rng.uniform(0.7, 1.3)
    return out


def calm(rng, start, low=4, high=8) -> tuple[list[dict], float]:
    """A little of everything, so that the allowance fills up without a silence."""
    length = rng.uniform(low, high) * 1000
    return flow(rng, start, start + length, rng.uniform(1.2, 2.5), (0,), rotate(rng)), start + length


def urgent(rng) -> list[dict]:
    at, out = 0, []
    for _ in range(rng.randrange(3, 7)):
        big = rng.random() < 0.4
        length = rng.uniform(0.8, 2) * 1000
        out += flow(rng, at, at + length, rng.uniform(20, 50),
                    (64, 80, 96, 128) if big else (0, 8, 16, 24, 32, 40, 48, 56),
                    rotate(rng), rng.choice((0.5, 0.8, 1)))
        more, at = calm(rng, at + length)
        out += more
    return tidy(out)


def slow(rng) -> list[dict]:
    at, out, kinds = 0, [], rotate(rng)
    while at < 50_000 and len(out) < 190:
        length = rng.uniform(4, 18) * 1000
        out += flow(rng, at, at + length, rng.uniform(5, 18),
                    rng.choice(((32, 48), (48, 64), (16, 48, 80))), kinds)
        at += length + rng.uniform(300, 2500)
        if rng.random() < 0.5:
            length = rng.uniform(3, 9) * 1000
            out += flow(rng, at, at + length, rng.uniform(1.5, 4), (0, 16), kinds)
            at += length
    return tidy(out)


def shed(rng) -> list[dict]:
    at, out = 0, []
    for _ in range(rng.randrange(3, 6)):
        mixed = rng.random() < 0.15
        kinds = rotate(rng) if mixed else mostly(rng, "write", rng.choice((0, 0, 0.1, 0.3)))
        length = rng.uniform(1.5, 4) * 1000
        out += flow(rng, at, at + length, rng.uniform(10, 32),
                    rng.choice(((0,), (0, 8), (0, 16))), kinds)
        more, at = calm(rng, at + length)
        out += more
    return tidy(out)


def mix(rng) -> list[dict]:
    at, out = 0, []
    while at < 50_000 and len(out) < 190:
        main = rng.choice(("read", "list"))
        for _ in range(rng.randrange(2, 4)):
            kinds = (mostly(rng, main, rng.choice((0, 0.1, 0.2, 0.35))) if rng.random() < 0.8
                     else rotate(rng))
            length = rng.uniform(4, 7) * 1000
            out += flow(rng, at, at + length, rng.uniform(1.2, 2.5), (0,), kinds)
            at += length
            kinds = (mostly(rng, main, rng.choice((0, 0.1, 0.3))) if rng.random() < 0.85
                     else rotate(rng))
            length = rng.uniform(0.7, 1.4) * 1000
            out += flow(rng, at, at + length, rng.uniform(15, 40),
                        rng.choice(((0, 16), (16, 32), (0, 32))), kinds)
            at += length
    return tidy(out)


def idle(rng) -> list[dict]:
    at, out = 0, []
    for _ in range(rng.randrange(5, 10)):
        length = rng.uniform(0.3, 1.2) * 1000
        out += flow(rng, at, at + length, rng.uniform(15, 50),
                    rng.choice(((0, 8), (0, 16), (16, 32))), rotate(rng))
        at += length + rng.uniform(1.5, 9) * 1000
    return tidy(out)


MAKERS: dict[str, Callable] = {"urgent": urgent, "slow": slow, "shed": shed, "mix": mix, "idle": idle}


def pick(rng, rules, name, active=ACTIVE, quiet=QUIET) -> list[list[dict]]:
    """Windows for the group of one rule."""
    on, off = [], []
    for _ in range(40_000):
        if len(on) >= active and len(off) >= quiet:
            return on + off
        window = MAKERS[name](rng)
        if len(window) < 20:
            continue
        true = count(window, rules)
        differences = (abs(true - count(window, without(rules, name))),
                       abs(true - count(window, DOCUMENTED)))
        matters = min(differences)
        if matters == 0 and (max(differences) > STRAY or len(off) >= quiet):
            continue
        if 0 < matters < LEAST or matters >= LEAST and len(on) >= active:
            continue
        if any(abs(true - count(window, without(rules, other))) > STRAY
               for other in NAMES if other != name):
            continue
        (on if matters else off).append(window)
    raise RuntimeError(f"{name}: {len(on)} active and {len(off)} quiet windows")


def ordinary(rng, with_urgent: bool) -> list[dict]:
    """Last week's traffic: everything mixed, in pulses with calm between them."""
    at, out, kinds = 0, [], rotate(rng)
    while at < 40_000:
        length = rng.uniform(1, 2.2) * 1000
        part = flow(rng, at, at + length, rng.uniform(12, 30),
                    (0, 16, 32, 64, 96, 128) if with_urgent else (0, 16, 32, 48), kinds)
        for item in part:
            item["urgent"] = with_urgent and item["kb"] >= URGENT_FROM
        more, at = calm(rng, at + length, 4, 7)
        out += part + more
    return tidy(out)


def examples(rng) -> list[list[dict]]:
    """Eight windows that show no rule but the one about urgent requests, and only half of that."""
    out = []
    for with_urgent in (False, True, False, False, True, False, True, False):
        while True:
            window = ordinary(rng, with_urgent)
            true, documented = count(window, RULES), count(window, DOCUMENTED)
            if any(count(window, without(RULES, name)) != true for name in NAMES if name != "urgent"):
                continue
            if with_urgent and documented - true < 4:
                continue
            if not with_urgent and (documented != true or true > len(window) - 8):
                continue
            out.append(window)
            break
    return out


def draw(seed: object = SEED) -> tuple[list[list[dict]], dict[str, list[list[dict]]]]:
    """The examples, and forty windows for each of the five rules."""
    rng = random.Random(seed)
    shown, groups = examples(rng), {}
    for name in rng.sample(NAMES, len(NAMES)):
        groups[name] = pick(rng, RULES, name)
        rng.shuffle(groups[name])
    return shown, groups
