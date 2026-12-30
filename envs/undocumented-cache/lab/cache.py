"""The cache: the documented rules plus six that the agent is not told about.

A window is a list of requests in time order, each with ``at`` (ms), ``key``, ``kb`` (1 to
128) and ``client`` ("web", "app" or "jobs"). A key has one size and one client.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace

CAP = 64  # KB
CLIENTS = ("web", "app", "jobs")
NAMES = ("large", "expire", "share", "loyal", "flip", "echo")
# What a good program may be off by. One step also covers "more than" for "at least".
STEPS = {"large": {"kb": 1}, "expire": {"ms": 1}, "share": {"pct": 2}, "loyal": {"rest": 1},
         "flip": {"last": 1, "pct": 1}, "echo": {"share_pct": 1}}


@dataclass(frozen=True)
class Large:
    """Objects above this size are not stored."""
    kb: int


@dataclass(frozen=True)
class Expire:
    """An object goes some time after it was stored, however often it was asked for."""
    ms: int


@dataclass(frozen=True)
class Share:
    """One client may hold a part of the cache; beyond that its own objects make room."""
    pct: int


@dataclass(frozen=True)
class Loyal:
    """An object with enough hits stays when room is needed, unless nobody asked for it lately."""
    hits: int
    rest: int


@dataclass(frozen=True)
class Flip:
    """While few of the last requests were hits, the object asked for last makes room."""
    last: int
    pct: int


@dataclass(frozen=True)
class Echo:
    """A client that dominates one period has nothing stored, some periods later."""
    period: int
    share_pct: int
    delay: int


@dataclass(frozen=True)
class Rules:
    large: Large | None = None
    expire: Expire | None = None
    share: Share | None = None
    loyal: Loyal | None = None
    flip: Flip | None = None
    echo: Echo | None = None


DOCUMENTED = Rules()


def play(window: list[dict], rules: Rules) -> tuple[list[bool], int]:
    """Which requests are hits, and how full the cache is after the last one, in quarters."""
    store: OrderedDict = OrderedDict()  # key -> [kb, client, stored at, hits, last asked], least recent first
    used, hits = 0, []
    seen: dict[int, dict[str, int]] = {}  # period -> requests of each client

    def drop(key):
        nonlocal used
        used -= store.pop(key)[0]

    for request in window:
        at, key, kb, client = request["at"], request["key"], request["kb"], request["client"]
        if rules.expire:
            for old in [k for k, v in store.items() if at - v[2] >= rules.expire.ms]:
                drop(old)
        barred = False
        if rules.echo:
            period = at // rules.echo.period
            before = seen.get(period - rules.echo.delay, {})
            number = sum(before.values())
            barred = number >= 8 and before.get(client, 0) * 100 >= number * rules.echo.share_pct
            here = seen.setdefault(period, {})
            here[client] = here.get(client, 0) + 1
        if key in store:
            store.move_to_end(key)
            store[key][3] += 1
            store[key][4] = at
            hits.append(True)
            continue
        hits.append(False)
        room = CAP * rules.share.pct // 100 if rules.share else CAP
        if barred or kb > room or rules.large and kb > rules.large.kb:
            continue
        if rules.share:
            while sum(v[0] for v in store.values() if v[1] == client) + kb > room:
                drop(next(k for k, v in store.items() if v[1] == client))
        flipped = False
        if rules.flip and len(hits) > rules.flip.last:  # the present request is not one of them
            flipped = sum(hits[-1 - rules.flip.last:-1]) * 100 < rules.flip.last * rules.flip.pct
        while used + kb > CAP:
            free = [k for k, v in store.items() if not rules.loyal
                    or v[3] < rules.loyal.hits or at - v[4] >= rules.loyal.rest] or list(store)
            drop(free[-1 if flipped else 0])
        store[key] = [kb, client, at, 0, at]
        used += kb
    return hits, used * 4 // CAP


def count(window: list[dict], rules: Rules) -> int:
    return sum(play(window, rules)[0])


def without(rules: Rules, name: str) -> Rules:
    return replace(rules, **{name: None})


def nearly(rules: Rules):
    """The same rules with one number a little off, as (name of the rule, rules)."""
    for name in NAMES:
        rule = getattr(rules, name)
        for number, step in STEPS.get(name, {}).items() if rule else ():
            for off in (-step, step):
                changed = replace(rule, **{number: getattr(rule, number) + off})
                yield name, replace(rules, **{name: changed})
