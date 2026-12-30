"""Draws the windows that the judge asks about, and the agent's eight examples.

Each maker below produces vehicles among which one of the hidden rules can matter. The makers
do not look at the hidden numbers. ``pick`` does: it keeps a window only if the rule of its
group makes a clear difference there, or none, and no other rule more than one vehicle, neither
if it is left out nor if one of its numbers is a little off (``nearly`` in garage.py). A number of
the group's own rule that is a little off makes no more of a difference than the whole rule.

``draw()`` always gives the same set. Any other seed gives new windows for the same rules.
"""

from __future__ import annotations
from collections.abc import Callable
import random
from garage import DOCUMENTED, KINDS, NAMES, count, nearly, without
from rules import RULES

SEED = 20_270_102
ACTIVE, QUIET = 30, 10  # windows of a group in which its rule matters, and does not
LEAST, STRAY = 6, 1     # by how much its rule matters at least, and any other at most
END = 1440


class Street:
    """Vehicles that arrive one after another."""

    def __init__(self, rng):
        self.rng, self.at, self.out = rng, rng.randint(0, 30), []

    def send(self, stay, kind, member):
        self.out.append({"at": int(self.at), "stay": max(1, int(stay)), "kind": kind, "member": bool(member)})

    def come(self, number, gap, stay, kind, members=0.5):
        """A number of vehicles, about ``gap`` minutes apart. ``kind`` names one, or makes one up each time."""
        for _ in range(number):
            self.send(self.rng.randint(*stay), kind() if callable(kind) else kind, self.rng.random() < members)
            self.at += self.rng.uniform(0.6, 1.4) * gap

    def quiet(self, minutes):
        self.at += minutes

    def window(self):
        return [vehicle for vehicle in self.out if vehicle["at"] <= END][:200]


def rounds(rng, most=1, kinds=3):
    """The kinds one after another, never more than ``most`` of the same in a row."""
    order, left = rng.sample(KINDS, kinds), []

    def kind():
        if not left:
            left.extend(k for k in order for _ in range(rng.randint(1, most)))
        return left.pop(0)
    return kind


def long(rng):
    street, kind = Street(rng), rounds(rng)
    share = rng.uniform(0.15, 0.6)
    far = (190, 700) if rng.random() < 0.7 else (100, 219)
    while street.at < END:
        street.come(1, rng.randint(15, 50), far if rng.random() < share else (5, 60), kind, 0.8)
    return street.window()


def keep(rng):
    street, kind = Street(rng), rounds(rng, kinds=2)
    shares = rng.choice(((0, 0.5), (0, 0.8), (0.3, 0.6), (1,)))  # of members; they come in waves
    while street.at < END and len(street.out) < 190:
        members = rng.choice(shares)
        street.come(rng.randint(15, 40), rng.uniform(4, 7) if members else rng.uniform(3, 6), (60, 88), kind, members)
        if rng.random() < 0.3:
            street.quiet(rng.randint(0, 120))
    return street.window()


def size(rng):
    street = Street(rng)
    kind = rounds(rng, kinds=rng.choice((2, 3, 3)))
    while street.at < END and len(street.out) < 190:
        street.come(rng.randint(15, 60), rng.uniform(3.5, 7), (60, 88), kind, 1)
        street.quiet(rng.randint(0, 120))
    return street.window()


def exit(rng):
    """Many want to leave at the same time, and others come at once."""
    street, kind = Street(rng), rounds(rng, kinds=2)
    crowd = 20 if rng.random() < 0.7 else rng.randint(4, 9)
    while street.at < END and len(street.out) < 160:
        leave = street.at + rng.randint(40, 80)
        for _ in range(crowd):
            street.send(leave - int(street.at), kind(), True)
        street.at = leave + rng.randint(0, 4)
        street.come(rng.randint(5, 11) if crowd < 10 else rng.randint(8, 25), rng.uniform(0.3, 1.5), (20, 80), kind, 1)
        street.quiet(rng.randint(90, 160))
    return street.window()


def clean(rng):
    street, kind = Street(rng), rounds(rng, kinds=2)
    stay = rng.choice(((60, 95), (80, 180), (120, 210), (150, 215), (180, 215)))
    load = rng.uniform(0.6, 0.9) if stay[1] < 120 else rng.uniform(1, 1.4)  # of what the garage can hold
    while street.at < END and len(street.out) < 190:
        street.come(rng.randint(40, 100), sum(stay) / 40 / load, stay, kind, 1)
        street.quiet(rng.randint(0, 150))
    return street.window()


def echo(rng):
    street, two = Street(rng), rng.sample(KINDS, 2)
    even = rng.random() < 0.35
    share, minutes = rng.uniform(0.85, 1), rng.uniform(90, 260)  # after which another kind takes over
    while street.at < END and len(street.out) < 190:
        two.reverse()
        kind = rounds(rng, kinds=2) if even else lambda: two[rng.random() > share]
        gap = rng.uniform(5, 9) if even else rng.uniform(3.5, 6)
        street.come(int(minutes * rng.uniform(0.7, 1.3) / gap), gap, (50, 88), kind, 1)
    return street.window()


MAKERS: dict[str, Callable] = {"long": long, "keep": keep, "size": size, "exit": exit, "clean": clean, "echo": echo}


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
        if any(abs(true - count(window, near)) > (max(matters, STRAY) if other == name else STRAY)
               for other, near in nearly(rules)):
            continue
        (on if matters else off).append(window)
    raise RuntimeError(f"{name}: {len(on)} active and {len(off)} quiet windows")


def ordinary(rng, with_long):
    """Last week: a vehicle now and then, never many at a time, and some days a few that stay for very long."""
    street = Street(rng)
    while street.at < END:
        stay = (490, 720) if with_long and rng.random() < 0.25 else (10, 170)
        street.come(1, rng.randint(12, 45), stay, rng.choice(KINDS))
    return street.window()


def examples(rng):
    """Eight windows in which only the rule about long stays changes how many are let in. They do not show where it begins."""
    out = []
    for with_long in (False, True, False, False, True, False, True, False):
        for _ in range(40_000):
            window = ordinary(rng, with_long)
            true, documented = count(window, RULES), count(window, DOCUMENTED)
            if any(count(window, without(RULES, name)) != true for name in NAMES if name != "long"):
                continue
            if with_long and abs(documented - true) < 3 or not with_long and documented != true:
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
