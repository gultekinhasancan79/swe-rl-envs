"""Draws the windows that the judge asks about, and the agent's eight examples.

Each maker below produces readings in which one of the hidden rules can matter. The makers
do not look at the hidden numbers. ``pick`` does: it keeps a window only if the rule of its
group makes a clear difference there, or none, and no other rule more than one reading, neither
if it is left out nor if one of its numbers is a little off.

``draw()`` always gives the set on which the models were measured. Any other seed gives
new windows for the same rules.
"""

from __future__ import annotations

from collections.abc import Callable
import random

from heater import DOCUMENTED, NAMES, count, nearly, without
from rules import RULES

SEED = 20_261_231
ACTIVE, QUIET = 30, 10  # windows of a group in which its rule matters, and does not
LEAST, STRAY = 6, 1     # by how much its rule matters at least, and any other at most
END = 7200


class Room:
    """Readings of a room whose temperature goes to one goal after another."""

    def __init__(self, rng, temp, step):
        self.rng, self.at, self.temp, self.step, self.out = rng, 0, temp, step, []

    def read(self, temp=None, door=False, wait=None):
        self.out.append({"at": int(self.at), "temp": int(self.temp if temp is None else temp), "door": door})
        self.at += max(1, (wait or self.step) * self.rng.uniform(0.8, 1.2))

    def go(self, goal, speed, door=False):
        """To a temperature, at most ``speed`` tenths a reading."""
        while abs(goal - self.temp) > 0.5 and len(self.out) < 200:
            self.temp += max(-speed, min(speed, goal - self.temp))
            self.read(door=door)

    def stay(self, number, door=False, noise=1):
        base = self.temp
        for _ in range(number):
            self.temp = base + self.rng.uniform(-noise, noise)
            self.read(door=door)
        self.temp = base

    def window(self):
        return [r for r in self.out if r["at"] <= END][:200]


def mild(rng) -> bool:
    """Whether a window only comes close to its rule."""
    return rng.random() < 0.4


def run(rng):
    slow = mild(rng)
    room = Room(rng, rng.randint(192, 200), rng.choice((6, 10, 15, 25)))
    for _ in range(rng.randint(2, 8)):
        room.go(rng.randint(186, 189), rng.uniform(0.6, 1.2) if slow else rng.uniform(1, 2.5))
        room.go(rng.randint(211, 214 if slow else 222), rng.uniform(0.5, 1) if slow else rng.uniform(3, 7))
        room.stay(rng.randint(3, 40))
        room.go(rng.randint(192, 200), rng.uniform(0.6, 1.2) if slow else rng.uniform(1, 2.5))
    return room.window()


def door(rng):
    brief = mild(rng)
    room = Room(rng, rng.randint(192, 205), rng.choice((6, 10, 15)))
    for _ in range(rng.randint(2, 6)):
        room.go(rng.randint(180, 188), rng.uniform(0.6, 1.5))
        room.stay(rng.randint(10, 25) if brief else rng.randint(2, 15))
        room.stay(rng.randint(1, 2) if brief else rng.randint(5, 30), door=True)
        room.stay(rng.randint(5, 20))
        if rng.random() < 0.6:
            room.go(rng.randint(211, 214), rng.uniform(0.6, 1.5))
            room.stay(rng.randint(5, 20))
    return room.window()


def spike(rng):
    low = mild(rng)
    room = Room(rng, rng.randint(194, 206), rng.choice((15, 25, 35)))
    if rng.random() < 0.5:
        room.go(186, 1)
    for _ in range(rng.randint(5, 14)):
        room.go(rng.randint(195, 206), 1)
        room.stay(rng.randint(3, 14))
        away = rng.choice((-1, 1)) * (rng.randint(3, 14) if low else rng.randint(20, 80))
        for _ in range(rng.choice((1, 1, 2, 4, 7))):  # a wrong reading, or a jump that lasts
            room.read(temp=room.temp + away + rng.uniform(-3, 3))
    return room.window()


def drop(rng):
    slow = mild(rng)
    room = Room(rng, rng.randint(200, 215), rng.choice((10, 15, 20)))
    for _ in range(rng.randint(2, 7)):
        room.go(rng.randint(211, 216), rng.uniform(0.5, 1.2))
        room.stay(rng.randint(4, 20))
        room.go(rng.randint(192, 202), rng.uniform(0.3, 0.8) if slow else rng.uniform(1, 6))
        room.stay(rng.randint(3, 25))
    return room.window()


def tired(rng):
    seldom = mild(rng)
    room = Room(rng, rng.randint(186, 200), rng.choice((30, 36)))
    while room.at < END and len(room.out) < 200:
        room.go(rng.randint(186, 189), rng.uniform(0.8, 1.5))
        room.go(rng.randint(196, 204), rng.uniform(0.8, 1.5))
        room.stay(rng.randint(2, 6) if seldom else rng.randint(5, 45), noise=2)
        if seldom or rng.random() < 0.5:
            room.go(212, 1.5)
            room.stay(rng.randint(20, 45) if seldom else rng.randint(2, 25))
    return room.window()


def wary(rng):
    always = mild(rng)
    room = Room(rng, rng.randint(192, 204), rng.choice((10, 15, 25)))
    for _ in range(rng.randint(2, 6)):
        gentle = always or rng.random() < 0.4  # one time on ends the caution
        # Cold enough for any controller, or only for one that is not cautious.
        room.go(rng.choice((rng.randint(150, 164), rng.randint(174, 188))), rng.uniform(1, 2.4))
        room.go(211 if gentle else rng.randint(213, 235), rng.uniform(1, 6))
        room.stay(rng.randint(2, 10))
        if rng.random() < 0.5:
            room.go(rng.randint(174, 189), rng.uniform(0.8, 1.6))
            room.stay(rng.randint(3, 25))
            room.go(rng.randint(192, 200), rng.uniform(0.8, 1.6))
    return room.window()


MAKERS: dict[str, Callable] = {"door": door, "run": run, "drop": drop, "spike": spike, "tired": tired, "wary": wary}


def pick(rng, rules, name, active=ACTIVE, quiet=QUIET):
    """Windows for the group of one rule."""
    names = [other for other in MAKERS if getattr(rules, other)]
    on, off = [], []
    for _ in range(50_000):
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


def ordinary(rng, with_door):
    """Last week: the temperature moves slowly, the heater is seldom on, and now and then somebody
    leaves the door open."""
    room = Room(rng, rng.randint(193, 207), rng.choice((30, 36)))
    for _ in range(rng.randint(1, 2)):
        room.go(rng.randint(186, 189), rng.uniform(0.3, 0.8))
        room.go(rng.randint(192, 200), rng.uniform(0.3, 0.8))
        if with_door:
            room.stay(rng.randint(8, 20), door=True)
        room.go(rng.randint(211, 214), rng.uniform(0.3, 0.8))
        room.stay(rng.randint(10, 60))
    return room.window()


def examples(rng):
    """Eight windows that show no rule but the one about the door, and not after how long."""
    out = []
    for with_door in (False, True, False, False, True, False, True, False):
        for _ in range(40_000):
            window = ordinary(rng, with_door)
            true, documented = count(window, RULES), count(window, DOCUMENTED)
            if any(count(window, without(RULES, name)) != true for name in NAMES if name != "door"):
                continue
            if with_door and abs(documented - true) < 3 or not with_door and (documented != true or not true):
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
