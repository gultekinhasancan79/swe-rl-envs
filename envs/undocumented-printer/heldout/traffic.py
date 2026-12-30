"""Draws the windows that the judge asks about, and the agent's eight examples.

Each maker below produces jobs in which one of the hidden rules can matter. The makers do
not look at the hidden numbers. ``pick`` does: it keeps a window only if the rule of its
group makes a clear difference there, or none, and no other rule more than one job, neither
if it is left out nor if one of its numbers is a little off (``nearly`` in printer.py).

``draw()`` always gives the same set. Any other seed gives new windows for the same rules.
"""

from __future__ import annotations
from collections.abc import Callable
import random
from printer import DOCUMENTED, TEAMS, NAMES, count, nearly, without
from rules import RULES

SEED = 20_270_101
ACTIVE, QUIET = 30, 10  # windows of a group in which its rule matters, and does not
LEAST, STRAY = 6, 1     # by how much its rule matters at least, and any other at most
END = 1800


class Desk:
    """Jobs that come in one after another."""

    def __init__(self, rng):
        self.rng, self.at, self.out = rng, 0, []

    def send(self, pages, team, rush=False):
        self.out.append({"at": int(self.at), "pages": max(1, int(pages)), "team": team, "rush": bool(rush)})

    def busy(self, seconds, load, low, high, team, rush=0.0):
        """Jobs that ask for ``load`` pages a second. ``team`` names one, or makes one up each time."""
        end = self.at + seconds
        while self.at < end and len(self.out) < 200:
            pages = self.rng.randint(low, high)
            self.send(pages, team() if callable(team) else team, self.rng.random() < rush)
            self.at += pages / load * self.rng.uniform(0.6, 1.4)

    def burst(self, number, load, low, high, team, rush=0.0):
        """A number of jobs that ask for ``load`` pages a second."""
        for _ in range(number):
            if len(self.out) < 200:
                self.busy(0.01, load, low, high, team, rush)

    def quiet(self, seconds):
        self.at += seconds

    def window(self):
        return [job for job in self.out if job["at"] <= END][:200]


def gap(rng, low, high):
    """A pause; often one that is long enough for everything before it to be over."""
    return rng.randint(low, high) if rng.random() < 0.4 else rng.randint(100, 260)


def any_team(rng):
    return lambda: rng.choice(TEAMS)


def limit(rng):
    desk, team = Desk(rng), rng.choice(TEAMS)
    small = rng.random() < 0.4
    for _ in range(rng.randint(3, 8)):
        desk.busy(rng.randint(30, 120), rng.uniform(0.3, 0.8), 2, 10, team)
        for _ in range(rng.randint(1, 3)):
            pages = rng.randint(12, 29) if small else rng.randint(20, 110)
            desk.send(pages, team)
            desk.at += pages + rng.randint(0, 40)
        desk.quiet(rng.randint(10, 60))
    return desk.window()


def setup(rng):
    desk = Desk(rng)
    mixed = rng.random() < 0.7
    for _ in range(rng.randint(4, 12)):
        team = any_team(rng) if mixed else rng.choice(TEAMS)
        desk.burst(rng.randint(6, 13), rng.uniform(1, 3), rng.randint(2, 7), rng.choice((8, 11, 14)), team)
        desk.quiet(gap(rng, 40, 120))
    return desk.window()


def hurry(rng):
    desk = Desk(rng)
    share = rng.choice((0.2, 0.5, 0.8, 1))
    for _ in range(rng.randint(4, 12)):
        desk.burst(rng.randint(5, 13), rng.uniform(1.2, 4), rng.randint(2, 6), rng.choice((8, 12, 20)), rng.choice(TEAMS), share)
        desk.quiet(gap(rng, 40, 120))
    return desk.window()


def rest(rng):
    desk = Desk(rng)
    team = rng.choice(TEAMS)
    for _ in range(rng.randint(1, 5)):
        desk.busy(rng.randint(30, 140), rng.uniform(0.7, 1.7), 1, rng.choice((3, 4, 6, 10)), team)
        desk.quiet(gap(rng, 30, 120))
    return desk.window()


def crowd(rng):
    desk = Desk(rng)
    few = rng.random() < 0.4  # too few to be a crowd, but enough for the order to matter
    for _ in range(rng.randint(5, 12)):
        if few:
            desk.burst(rng.randint(3, 6), rng.uniform(4, 15), rng.randint(3, 10), 29, rng.choice(TEAMS))
        else:
            desk.burst(rng.randint(5, 13), rng.uniform(2, 12), rng.randint(1, 3), rng.choice((14, 20, 29)),
                       rng.choice(TEAMS), rng.choice((0, 0, 0.3)))
        desk.quiet(gap(rng, 60, 140))
    return desk.window()


def echo(rng):
    desk, team = Desk(rng), rng.choice(TEAMS)
    lazy = rng.random() < 0.35
    while desk.at < END and len(desk.out) < 190:
        for _ in range(rng.randint(2, 6)):  # much to do, and short pauses in between
            desk.busy(rng.randint(30, 80), rng.uniform(0.3, 0.6) if lazy else rng.uniform(0.9, 1.3), 4, 12, team)
            desk.quiet(rng.randint(5, 12))
        for _ in range(rng.randint(1, 4)):  # more than can be done at once
            desk.busy(rng.randint(5, 25), rng.uniform(2, 5), 6, 18, team)
            desk.quiet(rng.randint(50, 100))
    return desk.window()


MAKERS: dict[str, Callable] = {"limit": limit, "hurry": hurry, "setup": setup, "rest": rest, "crowd": crowd, "echo": echo}


def pick(rng, rules, name, active=ACTIVE, quiet=QUIET):
    """Windows for the group of one rule."""
    names = [other for other in MAKERS if getattr(rules, other)]
    on, off = [], []
    for _ in range(40_000):
        if len(on) >= active and len(off) >= quiet:
            return on + off
        window = MAKERS[name](rng)
        if len(window) < 15:
            continue
        true = count(window, rules)
        differences = (abs(true - count(window, without(rules, name))), abs(true - count(window, DOCUMENTED)))
        matters = min(differences)
        if matters == 0 and (differences[0] or differences[1] > STRAY or len(off) >= quiet):
            continue
        if 0 < matters < LEAST or matters >= LEAST and len(on) >= active:
            continue
        if any(abs(true - count(window, without(rules, other))) > STRAY for other in names if other != name):
            continue
        if any(abs(true - count(window, near)) > STRAY for other, near in nearly(rules) if other != name):
            continue
        (on if matters else off).append(window)
    raise RuntimeError(f"{name}: {len(on)} active and {len(off)} quiet windows")


def ordinary(rng, with_large):
    """Last week: a few jobs at a time, sometimes more than can be printed, and now and then a very large one."""
    desk = Desk(rng)
    while desk.at < 1500 and len(desk.out) < 90:
        team = rng.choice(TEAMS)
        desk.burst(rng.randint(2, 7), rng.uniform(0.6, 3), rng.randint(3, 8), rng.randint(10, 28), team, rng.choice((0, 0.2)))
        if with_large and rng.random() < 0.5:
            desk.send(rng.randint(100, 200), team)
        desk.quiet(rng.randint(80, 220))
    return desk.window()


def examples(rng):
    """Eight windows in which only the rule about large jobs changes how many are printed. They do not show where it begins."""
    out = []
    for with_large in (False, True, False, False, True, False, True, False):
        for _ in range(40_000):
            window = ordinary(rng, with_large)
            true, documented = count(window, RULES), count(window, DOCUMENTED)
            if any(count(window, without(RULES, name)) != true for name in NAMES if name != "limit"):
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
