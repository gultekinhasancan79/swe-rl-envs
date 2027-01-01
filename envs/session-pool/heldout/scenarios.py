"""Generated scenarios for the session-pool judge gate.

Runs in the supervisor. A scenario is a script of calls with a time for each. ``Ledger``
goes through the rules of docs/LIMITS.md event by event and writes down what has to
happen when. It knows neither tasks nor futures nor a loop: it is bookkeeping about names
and numbers and cannot be used as a pool.

Two things can happen at the same time, for example a session that comes back and the
cancellation of the caller it is meant for. Then the rules allow every order, and the
answer has to match one of them from beginning to end. The candidate is asked again for
every turn of the event loop at which the second thing can happen.

All times are multiples of 1/1024 seconds, so that they can be compared exactly.
"""

from __future__ import annotations

from collections.abc import Callable
import heapq
from itertools import count, permutations, product
import json

from supervisor import Violation, clip

TICK = 1 / 1024
MANY = 400  # sessions that a script has times for
TURNS = 14  # of the event loop, for the second of two things that happen together


class Tie(Exception):
    """Two things happened at the same time that were not meant to."""


class Ledger:
    """What the rules say, for one script."""

    def __init__(self, script: dict, order: tuple = (), late_first: bool = False,
                 recall: bool = False) -> None:
        settings = script["settings"]
        self.script = script
        self.size = settings.get("size", 8)
        self.max_uses, self.max_idle = settings.get("max_uses"), settings.get("max_idle")
        self.order, self.late_first, self.recall = order, late_first, recall
        self.now = 0.0
        self.events: list[list] = []
        self.numbers = count(1)
        self.marks = count()
        self.timers: list[tuple[float, int, Callable, tuple]] = []
        self.line: list[tuple[bool, str]] = []  # urgent or not, name
        self.opening: dict[int, str | None] = {}
        self.idle: list[tuple[int, int]] = []  # number, mark of this rest
        self.lent: dict[str, int] = {}
        self.blocks: set[str] = set()
        self.closing: set[int] = set()
        self.uses: dict[int, int] = {}
        self.written_off: set[str] = set()
        self.returned: set[str] = set()  # given back by somebody who kept the session
        self.closed = False
        self.shutters: list[str] = []

    # -- time

    def note(self, *event) -> None:
        self.events.append([self.now, *event])

    def later(self, seconds: float, call: Callable, *args) -> None:
        heapq.heappush(self.timers, (self.now + seconds, next(self.marks), call, args))

    def pass_time(self, until: float, *, ties: bool = False) -> None:
        """Let everything happen that is due before ``until``, or at it with ``ties``."""
        while self.timers and (self.timers[0][0] < until or ties and self.timers[0][0] == until):
            due = [heapq.heappop(self.timers)]
            while self.timers and self.timers[0][0] == due[0][0]:
                due.append(heapq.heappop(self.timers))
            due = [timer for timer in due if self._matters(timer)]
            if len(due) > 1 and not ties:
                raise Tie
            for at, _, call, args in reversed(due) if self.late_first else due:
                self.now = at
                call(*args)
        if until != float("inf"):
            self.now = until

    def _matters(self, timer) -> bool:
        call, args = timer[2], timer[3]
        if call == self.time_out:
            return self.pending(args[0])
        if call == self.expire:
            return args in self.idle
        return True

    def run(self) -> list[list]:
        actions = self.script["actions"]
        position = 0
        while position < len(actions):
            at = actions[position]["at"]
            group = [action for action in actions[position:] if action["at"] == at]
            position += len(group)
            self.pass_time(at)
            if len(group) == 1 and not actions[position - 1].get("meets_timer"):
                if self.timers and any(t[0] == at and self._matters(t) for t in self.timers):
                    raise Tie
                self.perform(group[0])
                continue
            for item in self.order:
                if item == "timers":
                    self.pass_time(at, ties=True)
                else:
                    self.perform(group[item])
            self.pass_time(at, ties=True)
        self.pass_time(float("inf"))
        return self.events

    # -- the calls

    def perform(self, action: dict) -> None:
        do, name = action["do"], action.get("name")
        if do == "acquire":
            self.acquire(name, action)
        elif do == "release":
            self.release(name, action["broken"])
            if action.get("again"):
                self.returned.add(name)
        elif do == "release stranger":
            self.note("refused", name, "ValueError", None)
        elif do == "cancel":
            self.cancel(name)
        elif do == "close":
            self.close(name, action["options"].get("grace"))
        elif do == "resize":
            self.note("resized", action["size"])
            if action["size"] < 1:
                self.note("refused", "resize", "ValueError", None)
                return
            self.size = action["size"]
            while self.idle and self.surplus():
                self.shut(self.idle.pop(0)[0])
            self.serve()
        elif do == "stats":
            self.note("stats", self.existing(), len(self.idle), len(self.lent), len(self.line))

    def acquire(self, name: str, action: dict) -> None:
        options = action["options"]
        if action["block"]:
            self.blocks.add(name)
        if (options.get("timeout") or 1) < 0 or options.get("timeout") == 0:
            self.note("refused", name, "ValueError", None)
            return
        if self.closed:
            self.note("refused", name, "PoolClosed", None)
            return
        caller = (bool(options.get("urgent")), name)
        ahead = sum(urgent for urgent, _ in self.line) if caller[0] else len(self.line)
        self.line.insert(ahead, caller)
        self.serve()
        if options.get("timeout") is not None and self.pending(name):
            self.later(options["timeout"], self.time_out, name)

    def release(self, name: str, broken: bool) -> None:
        if name in self.written_off:
            self.written_off.discard(name)
            self.note("returned", name)
        elif name in self.returned:
            self.note("refused", name, "ValueError", None)
        elif name in self.lent:
            number = self.lent.pop(name)
            if broken or self.uses[number] == self.max_uses or self.closed or self.surplus(1):
                self.shut(number, name)
            else:
                self.note("returned", name)
                self.take_back(number)

    def cancel(self, name: str) -> None:
        if self.pending(name):
            self.leave(name)
        elif name in self.blocks and name in self.lent:
            self.shut(self.lent.pop(name))  # leaves the block with an exception

    def close(self, name: str, grace: float | None) -> None:
        self.shutters.append(name)
        if not self.closed:
            self.closed = True
            if self.recall:
                self.recall_what_nobody_saw()
            for caller in [*(name for _, name in self.line),
                           *(name for name in self.opening.values() if name)]:
                self.note("refused", caller, "PoolClosed", None)
                self.leave(caller)
            while self.idle:
                self.shut(self.idle.pop(0)[0])
            if grace is not None:
                self.later(grace, self.write_off)
        self.check_gone()

    def recall_what_nobody_saw(self) -> None:
        """A session was set aside for a caller, and shutdown comes before it wakes up.

        The caller was in line a moment ago and has nothing in hand yet, so the pool may
        still refuse it and close the session, just as it may let it have the session.
        """
        for event in [e for e in self.events if e[:2] == [self.now, "lent"]]:
            self.events.remove(event)
            self.note("refused", event[2], "PoolClosed", None)
            self.shut(self.lent.pop(event[2]))

    # -- the rules

    def pending(self, name: str) -> bool:
        return name in self.opening.values() or any(name == caller for _, caller in self.line)

    def leave(self, name: str) -> None:
        self.line = [caller for caller in self.line if caller[1] != name]
        self.opening = {number: None if caller == name else caller
                        for number, caller in self.opening.items()}

    def existing(self) -> int:
        return len(self.opening) + len(self.idle) + len(self.lent) + len(self.closing)

    def surplus(self, more: int = 0) -> bool:
        return self.existing() - len(self.closing) + more > self.size

    def serve(self) -> None:
        while self.line and (self.idle or self.existing() < self.size):
            name = self.line.pop(0)[1]
            if self.idle:
                self.lend(self.idle.pop()[0], name)
                continue
            number = next(self.numbers)
            self.opening[number] = name
            self.note("opening", number)
            self.later(self.script["openings"][number][0], self.opened, number)

    def lend(self, number: int, name: str) -> None:
        self.uses[number] = self.uses.get(number, 0) + 1
        self.lent[name] = number
        self.note("lent", name, number)

    def opened(self, number: int) -> None:
        name = self.opening.pop(number)
        if not self.script["openings"][number][1]:
            self.note("opening failed", number)
            if name:
                self.note("refused", name, "OpeningError", number)
            self.serve()
        else:
            self.note("open", number)
            if name:
                self.lend(number, name)
            elif self.closed or self.surplus(1):
                self.shut(number)
            else:
                self.uses[number] = 0
                self.take_back(number)
        self.check_gone()

    def take_back(self, number: int) -> None:
        rest = (number, next(self.marks))
        self.idle.append(rest)
        self.serve()
        if self.max_idle is not None and rest in self.idle:
            self.later(self.max_idle, self.expire, *rest)

    def expire(self, *rest) -> None:
        if rest in self.idle:
            self.idle.remove(rest)
            self.shut(rest[0])

    def time_out(self, name: str) -> None:
        if self.pending(name):
            self.leave(name)
            self.note("refused", name, "PoolTimeout", None)

    def write_off(self) -> None:
        for name, number in list(self.lent.items()):
            del self.lent[name]
            self.written_off.add(name)
            self.shut(number)

    def shut(self, number: int, name: str | None = None) -> None:
        self.closing.add(number)
        self.note("closing", number)
        self.later(self.script["closings"][number][0], self.gone, number, name)

    def gone(self, number: int, name: str | None) -> None:
        self.closing.remove(number)
        self.note("closed", number)
        if name:
            self.note("returned", name)
        self.serve()
        self.check_gone()

    def check_gone(self) -> None:
        if self.closed and not self.existing():
            for name in self.shutters:
                self.note("shut", name)
            self.shutters = []


# ---------------------------------------------------------------------------
# Asking and comparing


def orders(script: dict) -> list[tuple]:
    """Every order for the things that this script lets happen at the same time."""
    at = script.get("together")
    if at is None:
        return [()]
    items: list = [n for n in range(sum(action["at"] == at for action in script["actions"]))]
    meets = any(action.get("meets_timer") for action in script["actions"])
    shutdown = any(action["at"] == at and action["do"] == "close" for action in script["actions"])
    return [*product(permutations([*items, *(["timers"] if meets else [])]),
                     (False, True) if meets else (False,), (False, True) if shutdown else (False,))]


def readable(event: list) -> str:
    at, kind, *rest = event
    return f"at {at:.3f} {kind} " + " ".join(str(part) for part in rest if part is not None)


def check(worker, script: dict) -> None:
    allowed = []
    for order in orders(script):
        wanted = Ledger(script, *order).run()
        if wanted not in allowed:
            allowed.append(wanted)
    reply = worker.ask({key: script[key] for key in ("settings", "openings", "closings", "actions")})
    actual = tidy(reply["events"], script)
    complaints = [complaint for wanted in allowed
                  if (complaint := difference(tidy(wanted, script), actual))]
    if len(complaints) == len(allowed):
        raise Violation(f"{complaints[0]}; settings {json.dumps(script['settings'])}"
                        + ("" if reply["ended"] == "well" else f"; it ended {clip(reply['ended'])}"))
    stay_within_size(script, reply["events"])
    if reply["ended"] != "well":
        raise Violation(f"it ended {clip(reply['ended'])}")


def tidy(events: list[list], script: dict) -> list[list]:
    """The events that have to match, in an order that does not depend on anything."""
    cut_off = {action["name"].removeprefix("release ") for action in script["actions"]
               if action["do"] == "cancel"}
    kept = []
    for event in events:
        event = list(event)
        if event[1] == "end" or event[1] in ("returned", "shut") and event[2] in cut_off:
            continue  # what a cancelled call itself says, and when, is left open
        if event[1] == "refused" and isinstance(event[3], list):
            event[3] = next(iter(event[3]), "nothing")
        kept.append(event)
    return sorted(kept, key=lambda event: (event[0], json.dumps(event[1:])))


def difference(wanted: list[list], actual: list[list]) -> str | None:
    for want, have in zip(wanted, actual):
        if want != have:
            break
    else:
        if len(wanted) == len(actual):
            return None
        want = wanted[len(actual)] if len(wanted) > len(actual) else None
        have = actual[len(wanted)] if len(actual) > len(wanted) else None
    return (f"expected {readable(want) if want else 'nothing more'}, "
            f"got {clip(readable(have)) if have else 'nothing more'}")


def stay_within_size(script: dict, events: list[list]) -> None:
    """Rule 1 from one event to the next, also among those at the same time."""
    size, existing = script["settings"].get("size", 8), 0
    for at, kind, *rest in events:
        if kind == "resized":
            size = rest[0] if rest[0] >= 1 else size
        elif kind == "opening":
            if existing >= size:
                raise Violation(f"at {at:.3f} an opening started while {existing} of {size} existed")
            existing += 1
        elif kind in ("closed", "opening failed"):
            existing -= 1


# ---------------------------------------------------------------------------
# Writing scripts


def span(rng, shortest: float, longest: float) -> float:
    return rng.randint(int(shortest / TICK), int(longest / TICK)) * TICK


def blank(rng, *, failing: float = 0.0, **settings) -> dict:
    """A script without calls. ``failing`` is the share of openings and closings that fail."""
    def times() -> list:
        return [[span(rng, 0.5, 4), rng.random() >= failing] for _ in range(MANY)]

    return {"settings": settings, "openings": times(), "closings": times(), "actions": []}


class Author:
    """Adds calls to a script and looks at the ledger to see which make sense."""

    def __init__(self, rng, script: dict) -> None:
        self.rng, self.script = rng, script
        self.ledger = Ledger(script)
        self.names = count(1)
        self.shut = False

    def do(self, do: str, wait: float | None = None, **action) -> dict:
        at = self.ledger.now + (span(self.rng, 0.05, 2.5) if wait is None else wait)
        action = {"do": do, "at": at, **action}
        self.ledger.pass_time(at)
        if any(t[0] == at and self.ledger._matters(t) for t in self.ledger.timers):
            raise Tie
        self.ledger.perform(action)
        self.script["actions"].append(action)
        return action

    def acquire(self, wait: float | None = None, *, block: bool | None = None, **options) -> str:
        name = f"c{next(self.names)}"
        self.do("acquire", wait, name=name, options=options,
                block=self.rng.random() < 0.3 if block is None else block)
        return name

    def release(self, name: str, wait: float | None = None, broken: bool = False) -> None:
        self.do("release", wait, name=name, broken=broken)

    def stats(self) -> None:
        self.do("stats", span(self.rng, 0.01, 0.04))

    def waiting(self) -> list[str]:
        return [*(name for _, name in self.ledger.line),
                *(name for name in self.ledger.opening.values() if name)]

    def step(self, weights: dict[str, int]) -> None:
        """One call, chosen at random among those that make sense now."""
        rng, ledger = self.rng, self.ledger
        ledger.pass_time(ledger.now + span(rng, 0.05, 2.5))
        kind = rng.choices(list(weights), list(weights.values()))[0]
        if kind == "acquire":
            options = {}
            if rng.random() < 0.4:
                options["timeout"] = span(rng, 0.5, 9)
            if rng.random() < 0.25:
                options["urgent"] = True
            self.acquire(0.0, **options)
        elif kind in ("release", "broken") and (ledger.lent or ledger.written_off):
            self.release(rng.choice(sorted([*ledger.lent, *ledger.written_off])), 0.0,
                         broken=kind == "broken")
        elif kind == "cancel" and self.waiting():
            self.do("cancel", 0.0, name=rng.choice(sorted(self.waiting())))
        elif kind == "hang up" and ledger.blocks & set(ledger.lent):
            self.do("cancel", 0.0, name=rng.choice(sorted(ledger.blocks & set(ledger.lent))))
        elif kind == "resize":
            self.do("resize", 0.0, size=rng.randint(1, 6))
        elif kind == "rest":
            ledger.pass_time(ledger.now + span(rng, 3, 12))
        self.stats()

    def everybody_works(self) -> None:
        """All places are still there: give everything back, then use the pool to the full."""
        for _ in range(200):
            self.ledger.pass_time(self.ledger.now + 30)
            if not self.ledger.lent and not self.waiting():
                break
            for name in sorted(self.ledger.lent):
                self.release(name)
        for _ in range(self.ledger.size + 1):
            self.acquire(block=False)
        self.ledger.pass_time(self.ledger.now + 30)
        self.stats()

    def finish(self, grace: float | None = None) -> None:
        """Shut down, with sessions still lent, and give them back in the end."""
        self.do("close", name="shutdown", options={} if grace is None else {"grace": grace})
        self.stats()
        self.acquire()
        for name in sorted([*self.ledger.lent, *self.ledger.written_off]):
            self.release(name)
        self.do("close", name="shutdown again", options={})
        for _ in range(3):
            self.ledger.pass_time(self.ledger.now + 30)
            for name in sorted([*self.ledger.lent, *self.ledger.written_off]):
                self.release(name)


def written(rng, write: Callable[[], dict]) -> dict:
    """A script without accidental ties; they are rare, so a second try is enough."""
    for _ in range(200):
        try:
            return write()
        except Tie:
            continue
    raise RuntimeError("no script without a tie")


def life(weights: dict[str, int], times: int, steps: int, settings: Callable, *,
         failing: float = 0.0, grace: bool = False):
    """Random calls one after another, each at a time of its own."""
    def scenario(worker, rng, sandbox) -> None:
        def write() -> dict:
            script = blank(rng, failing=failing, **settings(rng))
            author = Author(rng, script)
            for _ in range(steps):
                author.step(weights)
            if rng.random() < 0.6:
                author.everybody_works()
            author.finish(span(rng, 1, 12) if grace else None)
            return script

        for _ in range(times):
            check(worker, written(rng, write))
    return scenario


def sizes(rng) -> dict:
    return {"size": rng.randint(1, 4)}


# ---------------------------------------------------------------------------
# Things that happen at the same time


def crowd(author: Author, size: int, extra: int) -> tuple[list[str], list[str]]:
    """All places lent, and callers in line. Returns both."""
    holders = [author.acquire(block=False) for _ in range(size)]
    author.ledger.pass_time(author.ledger.now + 20)
    callers = [author.acquire(block=False) for _ in range(extra)]
    return holders, callers


def together(author: Author, wait: float, actions: list[dict], turns: int,
             meets_timer: bool = False) -> None:
    """Add ``actions`` for one moment, the last one ``turns`` of the loop later."""
    at = author.ledger.now + wait
    for number, action in enumerate(actions):
        author.script["actions"].append(
            {"at": at, "steps": turns if number == len(actions) - 1 and (number or meets_timer) else 0,
             "meets_timer": meets_timer, **action})
    author.script["together"] = at


def afterwards(script: dict, names: list[str], at: float, size: int, shut: bool = False) -> None:
    """Everybody who has a session returns it, and then all places have to be there."""
    actions = script["actions"]

    def add(do: str, **action) -> None:
        nonlocal at
        at += 31.0 + TICK * len(actions)
        actions.append({"do": do, "at": at, **action})

    add("stats")
    for _ in range(2):  # the second time for those who got theirs from the first
        for name in names:
            add("release", name=name, broken=False)
    if not shut:
        fresh = [f"f{number}" for number in range(size + 1)]
        for name in fresh:
            add("acquire", name=name, options={}, block=False)
        add("stats")
        for name in fresh:
            add("release", name=name, broken=False)
        add("close", name="shutdown", options={})


def race(prepare: Callable, first_turn: int = 0, limits: tuple[dict, ...] = ({},)):
    """Ask for every turn at which the last of two or three things can happen.

    And that once for each of ``limits``, the settings that are added to the size.
    """
    def scenario(worker, rng, sandbox) -> None:
        for turns, more in product(range(first_turn, TURNS), limits):
            def write() -> dict:
                size = rng.randint(1, 3)
                script = blank(rng, size=size, **more)
                author = Author(rng, script)
                names, shut = prepare(author, size, turns)
                afterwards(script, names, script["together"], size, shut)
                for order in orders(script):
                    Ledger(script, *order).run()  # raises Tie for an accident
                return script

            check(worker, written(rng, write))
    return scenario


def cancel(name: str) -> dict:
    return {"do": "cancel", "name": name}


def give(name: str, broken: bool = False) -> dict:
    return {"do": "release", "name": name, "broken": broken}


def release_meets_cancel(author, size, turns):
    holders, callers = crowd(author, size, author.rng.randint(1, 3))
    together(author, 1.0, [give(author.rng.choice(holders)), cancel(callers[0])], turns)
    return [*holders, *callers], False


def release_meets_two_cancels(author, size, turns):
    holders, callers = crowd(author, size, 3)
    together(author, 1.0, [give(author.rng.choice(holders)), cancel(callers[1]),
                           cancel(callers[0])], turns)
    return [*holders, *callers], False


def release_meets_timeout(author, size, turns):
    holders, _ = crowd(author, size, 0)
    first = author.acquire(block=False, timeout=5.0)
    due = author.ledger.now + 5.0
    second = author.acquire(1.0, block=False)
    together(author, due - author.ledger.now, [give(author.rng.choice(holders))], turns,
             meets_timer=True)
    return [*holders, first, second], False


def opening_meets_cancel(sound: bool):
    def prepare(author, size, turns):
        author.script["openings"][size] = [3.0, sound]
        others = [author.acquire(block=False) for _ in range(size - 1)]
        author.ledger.pass_time(author.ledger.now + 20)
        caller = author.acquire(block=False)
        due = author.ledger.now + 3.0
        behind = [author.acquire(0.5, block=False) for _ in range(author.rng.randint(0, 2))]
        together(author, due - author.ledger.now, [cancel(caller)], turns, meets_timer=True)
        return [*others, caller, *behind], False
    return prepare


def opening_meets_timeout(author, size, turns):
    author.script["openings"][1] = [3.0, True]
    caller = author.acquire(block=False, timeout=3.0)
    due = author.ledger.now + 3.0
    behind = [author.acquire(0.25, block=False) for _ in range(author.rng.randint(0, 3))]
    together(author, due - author.ledger.now, [{"do": "stats"}], turns, meets_timer=True)
    # The numbers in that very moment depend on the order; only the rest is of interest.
    author.script["actions"][-1]["do"] = "cancel"
    author.script["actions"][-1]["name"] = "nobody"
    return [caller, *behind], False


def broken_release_is_cancelled(author, size, turns):
    holders, callers = crowd(author, size, author.rng.randint(0, 2))
    holder = author.rng.choice(holders)
    together(author, 1.0, [give(holder, broken=True), cancel(f"release {holder}")], turns)
    return [*holders, *callers], False


def release_is_cancelled(author, size, turns):
    holders, callers = crowd(author, size, author.rng.randint(0, 2))
    holder = author.rng.choice(holders)
    together(author, 1.0, [give(holder), cancel(f"release {holder}")], turns)
    return [*holders, *callers], False


def closing_meets_cancel(author, size, turns):
    """The place of a broken session becomes free while the first in line gives up."""
    holders, callers = crowd(author, size, author.rng.randint(1, 3))
    holder = author.rng.choice(holders)
    number = author.ledger.lent[holder]
    author.script["closings"][number] = [2.0, author.rng.random() < 0.5]
    author.release(holder, 1.0, broken=True)
    together(author, 2.0, [cancel(callers[0])], turns, meets_timer=True)
    return [*holders, *callers], False


def shutdown_meets_release(author, size, turns):
    holders, callers = crowd(author, size, author.rng.randint(0, 2))
    together(author, 1.0, [give(author.rng.choice(holders)),
                           {"do": "close", "name": "shutdown", "options": {}}], turns)
    return [*holders, *callers], True


def shutdown_meets_opening(author, size, turns):
    author.script["openings"][1] = [3.0, True]
    caller = author.acquire(block=False)
    due = author.ledger.now + 3.0
    behind = [author.acquire(0.25, block=False) for _ in range(author.rng.randint(0, 3))]
    together(author, due - author.ledger.now,
             [{"do": "close", "name": "shutdown", "options": {}}], turns, meets_timer=True)
    return [caller, *behind], True


def shutdown_is_cancelled(author, size, turns):
    """Somebody else asks a second time and has to see the end of it."""
    holders, callers = crowd(author, size, author.rng.randint(0, 2))
    if size > 1:
        author.do("cancel", name="nobody")
        for name in callers:
            author.do("cancel", name=name)
        author.release(holders[0])
    author.script["actions"].append({"do": "close", "name": "cut off", "options": {},
                                     "at": author.ledger.now + 1.0})
    at = author.ledger.now + 1.0
    author.script["actions"].append({**cancel("cut off"), "at": at, "steps": turns})
    author.script["together"] = at
    author.script["actions"].append({"do": "close", "name": "shutdown", "options": {},
                                     "at": at + 0.25})
    return [*holders, *callers], True


def expiry_meets_caller(author, size, turns):
    """An idle session has its time behind it when somebody asks for one."""
    holder = author.acquire(block=False)
    author.ledger.pass_time(author.ledger.now + 20)
    author.release(holder)
    due = author.ledger.now + author.script["settings"]["max_idle"]
    together(author, due - author.ledger.now,
             [{"do": "acquire", "name": "late", "options": {}, "block": False}], turns,
             meets_timer=True)
    return ["late"], False


def grace_meets_release(author, size, turns):
    holders, _ = crowd(author, size, 0)
    author.do("close", name="shutdown", options={"grace": 5.0})
    due = author.ledger.now + 5.0
    together(author, due - author.ledger.now, [give(holders[0])], turns, meets_timer=True)
    return holders, True


def resize_meets_release(author, size, turns):
    holders, callers = crowd(author, size, author.rng.randint(0, 3))
    together(author, 1.0, [give(author.rng.choice(holders)),
                           {"do": "resize", "size": max(1, size + author.rng.choice((-1, 1)))}], turns)
    return [*holders, *callers], False


def mistakes(worker, rng, sandbox) -> None:
    """Calls that are refused, and leave the pool as it was."""
    def write() -> dict:
        size = rng.randint(1, 3)
        author = Author(rng, blank(rng, size=size))
        names = [author.acquire(block=False) for _ in range(size)]
        author.ledger.pass_time(author.ledger.now + 20)
        author.acquire(block=False, timeout=0)
        author.acquire(block=False, timeout=-1.5)
        author.do("resize", size=0)
        author.do("resize", size=-2)
        author.do("release", name=names[0], broken=False, again=True)
        author.release(names[0])
        for number, stranger in enumerate((None, 0)):
            author.do("release stranger", name=f"stranger {number}", stranger=stranger,
                      broken=rng.random() < 0.5)
        author.stats()
        author.everybody_works()
        author.finish()
        return author.script

    for _ in range(3):
        check(worker, written(rng, write))


USES = ({}, {"max_uses": 1}, {"max_uses": 2}, {"max_uses": 3})
EVERYTHING = {"acquire": 9, "release": 7, "broken": 2, "cancel": 3, "hang up": 1, "resize": 1, "rest": 1}

SCENARIOS = [
    ("callers in line (rules 1 to 4)",
     life({"acquire": 5, "release": 4}, 12, 40, sizes)),
    ("broken sessions (rules 1 and 8)",
     life({"acquire": 5, "release": 3, "broken": 3}, 12, 40, sizes)),
    ("callers that give up (rules 5, 7 and 10)",
     life({"acquire": 6, "release": 4, "cancel": 3}, 12, 40, sizes)),
    ("openings and closings that fail (rules 6 and 11)",
     life({"acquire": 6, "release": 3, "broken": 2, "cancel": 1}, 12, 40, sizes, failing=0.35)),
    ("sessions that are used up (rule 8)",
     life({"acquire": 5, "release": 5, "cancel": 1}, 12, 40,
          lambda rng: {"size": rng.randint(1, 3), "max_uses": rng.randint(1, 3)})),
    ("idle sessions (rule 9)",
     life({"acquire": 4, "release": 5, "rest": 3}, 12, 40,
          lambda rng: {"size": rng.randint(2, 4), "max_idle": span(rng, 1, 6)})),
    ("resizing (rule 13)",
     life({"acquire": 5, "release": 4, "cancel": 1, "resize": 3}, 12, 40, sizes)),
    ("shutdown with a grace period (rule 12)",
     life({"acquire": 5, "release": 3, "broken": 1}, 20, 15, sizes, grace=True)),
    ("the default size",
     life({"acquire": 9, "release": 3}, 4, 60, lambda rng: {})),
    ("everything together",
     life(EVERYTHING, 20, 60, lambda rng: {"size": rng.randint(1, 5), "max_uses": rng.randint(2, 5),
                                           "max_idle": span(rng, 2, 12)}, failing=0.15, grace=True)),
    ("calls that make no sense (rules 7, 8 and 13)", mistakes),
    ("a session comes back while its next caller is cancelled", race(release_meets_cancel, limits=USES)),
    ("a session comes back while two callers are cancelled", race(release_meets_two_cancels, limits=USES)),
    ("a session comes back at the moment of a timeout", race(release_meets_timeout, limits=USES)),
    ("an opening ends while its caller is cancelled", race(opening_meets_cancel(True), limits=USES)),
    ("an opening fails while its caller is cancelled", race(opening_meets_cancel(False))),
    ("an opening ends at the moment of a timeout", race(opening_meets_timeout, limits=USES)),
    ("a place becomes free while the next caller is cancelled", race(closing_meets_cancel)),
    ("release is cancelled", race(release_is_cancelled, first_turn=1)),
    ("release of a broken session is cancelled", race(broken_release_is_cancelled, first_turn=1)),
    ("shutdown while a session comes back", race(shutdown_meets_release)),
    ("shutdown while an opening ends", race(shutdown_meets_opening)),
    ("shutdown is cancelled", race(shutdown_is_cancelled, first_turn=1)),
    ("resizing while a session comes back", race(resize_meets_release)),
    ("an idle session expires while it is asked for",
     race(expiry_meets_caller, limits=({"max_idle": 5.0},))),
    ("a session comes back at the end of the grace period", race(grace_meets_release)),
]
