"""Draws the windows that the judge asks about, and the agent's eight examples.

Each maker below produces traffic in which one of the hidden rules can matter. The makers
do not look at the hidden numbers. ``pick`` does: it keeps a window only if the rule of its
group makes a clear difference there, or none, and no other rule more than one request, neither
if it is left out nor if one of its numbers is a little off.

``draw()`` always gives the set on which the models were measured. Any other seed gives
new windows for the same rules.
"""

from __future__ import annotations

from collections.abc import Callable
import random

from cache import CLIENTS, DOCUMENTED, NAMES, count, nearly, without
from rules import RULES

SEED = 20_261_230
ACTIVE, QUIET = 30, 10  # windows of a group in which its rule matters, and does not
LEAST, STRAY = 6, 1     # by how much its rule matters at least, and any other at most


class Shelf:
    """The objects of a window: a key always has the same size and client."""

    def __init__(self, rng):
        self.rng, self.known, self.free = rng, {}, rng.sample(range(1000), 400)

    def new(self, low, high, client=None):
        key = self.free.pop()
        self.known[key] = (self.rng.randint(low, high), client or self.rng.choice(CLIENTS))
        return key

    def some(self, total, low, high, client=None):
        """New objects of about ``total`` KB."""
        keys, size = [], 0
        while size + low <= total:
            keys.append(self.new(low, min(high, total - size), client))
            size += self.known[keys[-1]][0]
        return keys

    def ask(self, at, key):
        kb, client = self.known[key]
        return {"at": int(at), "key": key, "kb": kb, "client": client}


def tidy(window):
    window = [r for r in window if r["at"] <= 60_000]
    window.sort(key=lambda r: r["at"])
    return window[:200]


def rounds(rng, shelf, keys, at, times, gap):
    """Asks for all keys a number of times, each time in another order."""
    out = []
    for _ in range(times):
        for key in rng.sample(keys, len(keys)):
            out.append(shelf.ask(at, key))
            at += gap * rng.uniform(0.6, 1.4)
    return out, at


def large(rng):
    shelf, at, out = Shelf(rng), 0, []
    for _ in range(rng.randint(2, 4)):
        keys = shelf.some(rng.randint(16, 30), 2, 6) + [shelf.new(7, 30) for _ in range(rng.randint(1, 3))]
        part, at = rounds(rng, shelf, keys, at, rng.randint(3, 6), rng.uniform(40, 160))
        out += part
        at += rng.uniform(200, 1500)
    return tidy(out)


def expire(rng):
    shelf = Shelf(rng)
    keys = shelf.some(rng.randint(20, 60), 2, 7)
    end, at, out = rng.choice((rng.uniform(2, 14), rng.uniform(15, 58))) * 1000, 0, []
    gap = max(end / 190, rng.uniform(100, 700))
    while at < end:
        part, at = rounds(rng, shelf, keys, at, 1, gap)
        out += part
        if rng.random() < 0.2:
            at += rng.uniform(1, 6) * 1000
    return tidy(out)


def share(rng):
    shelf, at, out = Shelf(rng), 0, []
    for _ in range(rng.randint(1, 3)):
        main = rng.choice(CLIENTS)
        keys = shelf.some(rng.randint(18, 58), 2, 6, main)
        keys += [k for c in CLIENTS if c != main for k in shelf.some(rng.randint(0, 5), 2, 3, c)]
        part, at = rounds(rng, shelf, keys, at, rng.randint(3, 7), rng.uniform(60, 420))
        out += part
        at += rng.uniform(300, 3000)
    return tidy(out)


def loyal(rng):
    shelf, at, out = Shelf(rng), 0, []
    for _ in range(rng.randint(2, 4)):
        hot = shelf.some(rng.randint(10, 32), 2, 5)
        part, at = rounds(rng, shelf, hot, at, rng.randint(1, 6), rng.uniform(40, 150))
        out += part
        cold = shelf.some(rng.randint(40, 80), 4, 7)
        part, at = rounds(rng, shelf, cold, at, 1, rng.uniform(80, 420))
        out += part
        part, at = rounds(rng, shelf, hot, at, rng.randint(1, 2), rng.uniform(40, 150))
        out += part
        at += rng.uniform(500, 4000)
    return tidy(out)


def flip(rng):
    shelf, at, out = Shelf(rng), 0, []
    for _ in range(rng.randint(1, 3)):
        hot = shelf.some(rng.randint(12, 34), 2, 5)
        part, at = rounds(rng, shelf, hot, at, rng.randint(1, 2), rng.uniform(30, 90))
        out += part
        cold = shelf.some(rng.randint(70, 170), 2, 6)
        part, at = rounds(rng, shelf, cold, at, 1, rng.uniform(15, 60))
        out += part
        again = rng.choice((hot, hot, cold[-len(hot):], cold[:len(hot)]))
        part, at = rounds(rng, shelf, again, at, rng.randint(1, 2), rng.uniform(20, 80))
        out += part
        at += rng.uniform(300, 3000)
    return tidy(out)


def echo(rng):
    shelf, at, out = Shelf(rng), 0, []
    main, even = rng.choice(CLIENTS), rng.random() < 0.35
    while at < 50_000 and len(out) < 185:
        if rng.random() < 0.15:
            main = rng.choice(CLIENTS)
        length = rng.uniform(3, 6) * 1000
        if even:
            keys = [key for client in CLIENTS for key in shelf.some(rng.randint(4, 8), 2, 4, client)]
        else:
            keys = shelf.some(rng.randint(8, 20), 2, 4, main)
            keys += [shelf.new(2, 4, client) for client in CLIENTS if client != main and rng.random() < 0.6]
        times = rng.randint(2, 3)
        part, at = rounds(rng, shelf, keys, at, times, length / (times * len(keys)))
        out += part
    return tidy(out)


MAKERS: dict[str, Callable] = {"large": large, "expire": expire, "share": share, "loyal": loyal, "flip": flip, "echo": echo}


def pick(rng, rules, name, active=ACTIVE, quiet=QUIET):
    """Windows for the group of one rule."""
    names = [other for other in MAKERS if getattr(rules, other)]
    on, off = [], []
    for _ in range(40_000):
        if len(on) >= active and len(off) >= quiet:
            return on + off
        window = MAKERS[name](rng)
        if len(window) < 20:
            continue
        true = count(window, rules)
        differences = (abs(true - count(window, without(rules, name))), abs(true - count(window, DOCUMENTED)))
        matters = min(differences)
        if matters == 0 and (max(differences) > STRAY or len(off) >= quiet):
            continue
        if 0 < matters < LEAST or matters >= LEAST and len(on) >= active:
            continue
        if any(abs(true - count(window, without(rules, other))) > STRAY for other in names if other != name):
            continue
        # A small mistake in another rule must not cost this group either.
        if any(abs(true - count(window, near)) > STRAY for other, near in nearly(rules) if other != name):
            continue
        (on if matters else off).append(window)
    raise RuntimeError(f"{name}: {len(on)} active and {len(off)} quiet windows")


def ordinary(rng, with_large):
    """Last week's traffic: small working sets that change, and now and then a large object."""
    shelf, at, out = Shelf(rng), 0, []
    while at < 20_000 and len(out) < 120:
        keys = shelf.some(rng.randint(24, 44), 2, 6) + [shelf.new(26, 40) for _ in range(with_large)]
        part, at = rounds(rng, shelf, keys, at, rng.randint(1, 3), rng.uniform(100, 260))
        out += part
        at += rng.uniform(200, 2500)
    return tidy(out)


def examples(rng):
    """Eight windows that show no rule but the one about large objects, and not where it begins."""
    out = []
    for with_large in (0, 1, 0, 0, 1, 0, 1, 0):
        for _ in range(40_000):
            window = ordinary(rng, with_large)
            true, documented = count(window, RULES), count(window, DOCUMENTED)
            if any(count(window, without(RULES, name)) != true for name in NAMES if name != "large"):
                continue
            if with_large and abs(documented - true) < 3 or not with_large and documented != true:
                continue
            out.append(window)
            break
        else:
            raise RuntimeError("no example, quiet windows")
    return out


def draw(seed: object = SEED):
    """The examples, and forty windows for each of the rules."""
    rng = random.Random(seed)
    shown, groups = examples(rng), {}
    for name in rng.sample(NAMES, len(NAMES)):
        groups[name] = pick(rng, RULES, name)
        rng.shuffle(groups[name])
    return shown, groups
