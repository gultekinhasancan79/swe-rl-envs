"""Acceptance check for late-events-rollup.

    python check.py REPO [--seed TEXT]

Every scenario is a story about one or two shops. The story decides which sale
ends up on which page and writes that down; only then does it pick times and
versions that lead there. The expected figures are therefore known before any
code of the candidate runs, and there is no second implementation of the book
here: no time zone is looked up and no watermark is computed. Day boundaries
come from the table ``CALENDARS``, which is typed in from the published rules.

The candidate runs in a process of its own and answers questions through the
names that the README lists under "Library", and through the command line.
Expected values never leave this process.

Each rule quotes the sentence of README.md (or of the ticket) that it rests on.
Exit status: 0 if every rule holds, 1 if not.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import random
import secrets
import select
import subprocess
import sys
import tempfile
import time

TIME_LIMIT = 36.0
REPLY_LIMIT = 10.0
MAX_REPLY = 4 << 20
DEADLINE = time.monotonic() + TIME_LIMIT

FIELDS = ("day", "hours", "sales", "takings", "largest", "late", "corrections", "net")
SECOND, HOUR, DAY = timedelta(seconds=1), timedelta(hours=1), timedelta(days=1)


class Broken(Exception):
    """A rule does not hold."""


class Gone(Broken):
    """The candidate process has died or stopped answering."""


# ---------------------------------------------------------------------------
# Day boundaries, by hand

# zone, first day, its start in UTC, number of the odd day and its length.
# All other days in reach have 24 hours.
CALENDARS = {
    "Berlin, March": ("Europe/Berlin", "2025-03-22", "2025-03-21T23:00:00+00:00", 8, 23),
    "Berlin, October": ("Europe/Berlin", "2025-10-18", "2025-10-17T22:00:00+00:00", 8, 25),
    "New York, March": ("America/New_York", "2025-03-01", "2025-03-01T05:00:00+00:00", 8, 23),
    "New York, November": ("America/New_York", "2025-10-25", "2025-10-25T04:00:00+00:00", 8, 25),
    "Santiago, April": ("America/Santiago", "2025-03-28", "2025-03-28T03:00:00+00:00", 8, 25),
    "Santiago, September": ("America/Santiago", "2025-08-30", "2025-08-30T04:00:00+00:00", 8, 23),
    "Sydney, April": ("Australia/Sydney", "2025-03-29", "2025-03-28T13:00:00+00:00", 8, 25),
    "Kolkata, June": ("Asia/Kolkata", "2025-06-01", "2025-05-31T18:30:00+00:00", 8, 24),
}
DAYS = 45


@dataclass(frozen=True)
class Calendar:
    zone: str
    first: date
    starts: tuple[datetime, ...]

    @classmethod
    def of(cls, name: str) -> Calendar:
        zone, first, start, odd, hours = CALENDARS[name]
        starts = [datetime.fromisoformat(start)]
        for number in range(DAYS):
            starts.append(starts[-1] + (hours if number == odd else 24) * HOUR)
        return cls(zone, date.fromisoformat(first), tuple(starts))

    def day_at(self, instant: datetime) -> int:
        return bisect_right(self.starts, instant) - 1


# ---------------------------------------------------------------------------
# Stories


@dataclass
class Leaf:
    """What a page has to say: its sales by id, and what was taken back on it."""

    lines: dict[str, tuple[int, bool]] = field(default_factory=dict)
    corrections: int = 0


class Story:
    """The life of one shop, told in days that are closed one after another.

    ``now`` is the number of the oldest open day. The storyteller moves it, and
    every other step is chosen so that it cannot move by accident.
    """

    def __init__(self, rng: random.Random, shop: str, *, calendar: str | None = None,
                 grace: int | None = None, keep: int = 30) -> None:
        self.rng, self.shop, self.keep = rng, shop, keep
        self.calendar = Calendar.of(calendar or rng.choice(sorted(CALENDARS)))
        self.starts = self.calendar.starts
        self.grace = rng.choice((0, 3, 6, 6, 12, 30, 50)) if grace is None else grace
        self.first = self.now = rng.randint(4, 7)
        self.leaves: dict[int, Leaf] = {}
        self.records: list[dict] = []
        self.versions: dict[str, list[dict]] = {}
        self.page: dict[str, int] = {}
        self.voided: dict[str, int] = {}
        # The first record puts the watermark into the first open day.
        self._sell(*self._mover(self.now))

    def settings(self) -> dict:
        return {"name": self.shop, "zone": self.calendar.zone,
                "grace_hours": self.grace, "keep_days": self.keep}

    # -- times

    def _between(self, low: datetime, high: datetime) -> datetime:
        """A whole second in [low, high), quite often the first or the last."""
        last = int((high - low) / SECOND) - 1
        return low + self.rng.choice((0, last, *(self.rng.randint(0, last) for _ in range(3)))) * SECOND

    def _limit(self, now: int) -> datetime:
        """The first sale time that closes day ``now``."""
        return self.starts[now + 1] + self.grace * HOUR

    def _mover(self, now: int) -> tuple[int, datetime]:
        """A time that makes ``now`` the oldest open day."""
        at = self._between(self.starts[now] + self.grace * HOUR, self._limit(now))
        return self.calendar.day_at(at), at

    def _open_day(self) -> tuple[int, datetime]:
        days = range(self.now, self.calendar.day_at(self._limit(self.now) - SECOND) + 1)
        day = self.rng.choice(days)
        return day, self._between(self.starts[day], min(self.starts[day + 1], self._limit(self.now)))

    def _closed_day(self, oldest: int = 0) -> tuple[int, datetime]:
        day = self.rng.randint(max(0, oldest), self.now - 1)
        return day, self._between(self.starts[day], self.starts[day + 1])

    # -- steps

    def _send(self, sale: str, rev: int, at: datetime, amount: int | None) -> dict:
        record = {"shop": self.shop, "sale": sale, "rev": rev, "at": at.isoformat()}
        record |= {"void": True} if amount is None else {"amount": amount}
        self.records.append(record)
        self.versions.setdefault(sale, []).append(record)
        return record

    def _put(self, sale: str, day: int, amount: int) -> None:
        late = day < self.now
        self.page[sale] = self.now if late else day
        self.leaf(self.page[sale]).lines[sale] = amount, late

    def _take(self, sale: str) -> None:
        page = self.page.pop(sale)
        if page >= self.now:
            del self.leaf(page).lines[sale]
        else:
            self.leaf(self.now).corrections -= self.leaf(page).lines[sale][0]

    def leaf(self, number: int) -> Leaf:
        return self.leaves.setdefault(number, Leaf())

    def amount(self) -> int:
        return self.rng.randint(1, 50_000)

    def _sell(self, day: int, at: datetime, amount: int | None = None) -> str:
        sale = f"{self.shop}-{self.rng.getrandbits(40):010x}"
        amount = amount or self.amount()
        rev = 1
        if self.rng.random() < 0.15:
            # An earlier version that is still on its way. It may name any time.
            rev = 2
            self.versions[sale] = [{
                "shop": self.shop, "sale": sale, "rev": 1, "amount": self.amount(),
                "at": self._between(self.starts[0], self.starts[-1]).isoformat(),
            }]
        self._send(sale, rev, at, amount)
        self._put(sale, day, amount)
        return sale

    def sell(self, amount: int | None = None) -> str:
        return self._sell(*self._open_day(), amount)

    def sell_late(self, amount: int | None = None, oldest: int = 0) -> str:
        return self._sell(*self._closed_day(oldest), amount)

    def change(self, sale: str, day_at: tuple[int, datetime] | None = None,
               amount: int | None = None) -> None:
        last = self.versions[sale][-1]
        if day_at is None:
            at = datetime.fromisoformat(last["at"])
            day_at = self.calendar.day_at(at), at
        self._take(sale)
        amount = amount or self.rng.choice((last["amount"], self.amount()))
        self._send(sale, last["rev"] + self.rng.randint(1, 3), day_at[1], amount)
        self._put(sale, day_at[0], amount)

    def void(self, sale: str) -> None:
        last = self.versions[sale][-1]
        self.voided[sale] = self.page[sale]
        self._take(sale)
        self._send(sale, last["rev"] + 1, datetime.fromisoformat(last["at"]), None)

    def void_first(self) -> None:
        """A void that comes in before the sale it cancels."""
        sale = f"{self.shop}-{self.rng.getrandbits(40):010x}"
        _, at = self._open_day()
        self._send(sale, 2, at, None)
        self._send(sale, 1, at, self.amount())

    def repeat(self) -> None:
        """Send a version again that is not news."""
        known = [s for s, page in (self.page | self.voided).items() if page >= self.now - self.keep]
        if known:
            self.records.append(self.rng.choice(self.versions[self.rng.choice(known)]))

    def advance(self, days: int = 1) -> None:
        """Close days, by a new sale or by one that is changed to a later time."""
        mover = self._mover(self.now + days)
        movable = self.changeable()
        if movable and self.rng.random() < 0.3:
            self.change(self.rng.choice(movable), mover)
        else:
            self._sell(*mover)
        self.now += days

    def changeable(self, where: str = "anywhere") -> list[str]:
        """Sales that can still be changed, as the keep days have it."""
        return [sale for sale, page in self.page.items()
                if page >= self.now - self.keep and {
                    "anywhere": True,
                    "open": page >= self.now,
                    "issued": page < self.now,
                    "late": page == self.now and self.leaves[page].lines[sale][1],
                    "was late": page < self.now and self.leaves[page].lines[sale][1],
                }[where]]

    def pick(self, where: str) -> str | None:
        sales = self.changeable(where)
        return self.rng.choice(sales) if sales else None

    # -- the outcome

    def statement(self, number: int) -> dict:
        leaf = self.leaf(number)
        amounts = [amount for amount, _ in leaf.lines.values()]
        return {
            "shop": self.shop,
            "day": (self.calendar.first + number * DAY).isoformat(),
            "hours": (self.starts[number + 1] - self.starts[number]) / HOUR,
            "sales": len(amounts),
            "takings": sum(amounts),
            "largest": max(amounts, default=0),
            "late": sum(late for _, late in leaf.lines.values()),
            "corrections": leaf.corrections,
            "net": sum(amounts) + leaf.corrections,
        }

    def issued(self) -> list[dict]:
        return [self.statement(number) for number in range(self.first, self.now)]

    def open(self) -> list[dict]:
        written = [n for n, leaf in self.leaves.items() if leaf.lines or leaf.corrections]
        return [self.statement(n) for n in range(self.now, max(self.now, *written) + 1)]

    def in_reach(self) -> int:
        """Sales on pages that are open or were closed less than the keep days ago."""
        return sum(page >= self.now - self.keep for page in self.page.values())


def ordinary(story: Story, steps: int, *, late: bool, oldest: int = 0) -> None:
    """Tell a story with a bit of everything."""
    rng = story.rng
    for _ in range(steps):
        step = rng.choices(
            ("sell", "sell_late", "change", "void", "advance", "repeat", "void_first"),
            (6, 5 if late else 0, 6, 4, 3, 2, 1),
        )[0]
        if step in ("change", "void"):
            where = rng.choice(("open", "late", "was late", "issued", "anywhere") if late else ("open", "issued"))
            sale = story.pick(where)
            if sale is None:
                continue
            if step == "void":
                story.void(sale)
            else:
                goes = rng.choice(("nowhere", "open", "closed") if late else ("nowhere", "open"))
                if goes == "nowhere" and not late and story.page[sale] < story.now:
                    goes = "open"
                story.change(sale, {"nowhere": lambda: None, "open": story._open_day,
                                    "closed": story._closed_day}[goes]())
        elif step == "advance":
            story.advance(rng.choice((1, 1, 1, 2, 3)) if story.now < DAYS - 14 else 1)
        elif step == "sell_late":
            story.sell_late(oldest=oldest)
        else:
            getattr(story, step)()
        if story.now > DAYS - 8:
            break


# ---------------------------------------------------------------------------
# The candidate's process

WORKER = r'''
import dataclasses, json, os, sys, tempfile
replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
sys.path.insert(0, sys.argv[1])
import tillbook

FIELDS = ("shop", "hours", "sales", "takings", "largest", "late", "corrections", "net")
state = os.path.join(tempfile.mkdtemp(dir=sys.argv[2]), "state.json")
desk = shops = None

def plain(statements):
    return [{"day": s.day.isoformat(), **{name: getattr(s, name) for name in FIELDS}} for s in statements]

def answer(question):
    global desk, shops
    do = question["do"]
    if do == "new":
        shops = [tillbook.Shop(**shop) for shop in question["shops"]]
        desk = tillbook.Desk(shops)
        return {}
    if do == "receive":
        try:
            return {"statements": plain(desk.receive(tillbook.parse_record(r) for r in question["records"]))}
        except (tillbook.UnknownShop, tillbook.BadRecord) as error:
            return {"refused": type(error).__name__}
    if do == "restart":
        tillbook.save(desk, state)
        desk = tillbook.load(state, shops)
        return {}
    if do == "load":
        desk = tillbook.load(question["path"], shops)
        return {}
    if do == "pages":
        return {"statements": plain(desk.open_pages(question["shop"]))}
    if do == "registered":
        return {"count": desk.registered(question["shop"])}

for line in sys.stdin:
    try:
        reply = answer(json.loads(line))
    except Exception as error:
        reply = {"error": f"{type(error).__name__}: {error}"}
    replies.write(json.dumps(reply) + "\n")
    replies.flush()
'''


class Candidate:
    def __init__(self, repo: Path, scratch: Path) -> None:
        self.source, self.scratch = repo / "src", scratch
        self.env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C.UTF-8"}
        self._process: subprocess.Popen | None = None
        self._buffer = b""

    def _start(self) -> subprocess.Popen:
        self._buffer = b""
        return subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", WORKER, str(self.source), str(self.scratch)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=self.scratch, env=self.env,
        )

    def close(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.wait()
            self._process = None

    def ask(self, do: str, **question) -> dict:
        if self._process is None:
            self._process = self._start()
        try:
            self._process.stdin.write(json.dumps({"do": do, **question}).encode() + b"\n")
            self._process.stdin.flush()
            reply = json.loads(self._line())
        except (OSError, ValueError) as error:
            self.close()
            raise Gone(f"no usable answer to {do!r} ({type(error).__name__})") from None
        if not isinstance(reply, dict) or "error" in reply:
            raise Broken(f"{do}: {str(reply)[:300]}")
        return reply

    def _line(self) -> bytes:
        until = min(DEADLINE, time.monotonic() + REPLY_LIMIT)
        pipe = self._process.stdout.fileno()
        while b"\n" not in self._buffer:
            left = until - time.monotonic()
            if left <= 0 or not select.select([pipe], [], [], left)[0]:
                raise OSError("timeout")
            chunk = os.read(pipe, 1 << 16)
            if not chunk or len(self._buffer) > MAX_REPLY:
                raise OSError("closed")
            self._buffer += chunk
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line

    def command(self, *args: str) -> tuple[int, str]:
        try:
            done = subprocess.run(
                [sys.executable, "-B", "-m", "tillbook", *args],
                timeout=max(0.1, min(REPLY_LIMIT, DEADLINE - time.monotonic())),
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                cwd=self.scratch, env=self.env | {"PYTHONPATH": str(self.source)},
            )
        except subprocess.TimeoutExpired:
            raise Gone(f"tillbook {args[0]} does not come to an end") from None
        return done.returncode, done.stdout


# ---------------------------------------------------------------------------
# Playing a story and comparing


def compare(what: str, expected: list[dict], actual: list[dict]) -> None:
    days = [entry["day"] for entry in expected]
    got = [entry.get("day") for entry in actual]
    if days != got:
        raise Broken(f"{what}: expected the days {', '.join(days) or 'none'}, got {', '.join(map(str, got)) or 'none'}")
    for want, have in zip(expected, actual):
        wrong = [f"{name} {have.get(name)!r} instead of {want[name]!r}"
                 for name in FIELDS if have.get(name) != want[name]]
        if wrong:
            raise Broken(f"{what}, {want['shop']} {want['day']}: {', '.join(wrong)}")


def interleave(rng: random.Random, stories: list[Story]) -> list[dict]:
    order = [story for story in stories for _ in story.records]
    rng.shuffle(order)
    queues = {id(story): iter(story.records) for story in stories}
    return [next(queues[id(story)]) for story in order]


def chunks(rng: random.Random, records: list[dict], largest: int) -> Iterator[list[dict]]:
    done = 0
    while done < len(records):
        size = rng.randint(1, largest)
        yield records[done:done + size]
        done += size


def play(candidate: Candidate, stories: list[Story], batches, *,
         restart: Callable[[], bool] = lambda: False) -> None:
    """Hand over ``batches`` and compare everything that comes back."""
    candidate.ask("new", shops=[story.settings() for story in stories])
    statements: list[dict] = []
    for batch in batches:
        reply = candidate.ask("receive", records=batch)
        refused = any(is_stray(record) for record in batch)
        if refused != ("refused" in reply):
            raise Broken("a bad record was not refused" if refused else f"a good batch was refused: {reply}")
        statements += reply.get("statements", [])
        if restart():
            candidate.ask("restart")
    verify(candidate, stories, statements)


def verify(candidate: Candidate, stories: list[Story], statements: list[dict]) -> None:
    for story in stories:
        mine = [entry for entry in statements if entry.get("shop") == story.shop]
        compare("statements", story.issued(), mine)
        compare_open(story.open(), candidate.ask("pages", shop=story.shop)["statements"])


def compare_open(expected: list[dict], actual: list[dict], what: str = "open pages") -> None:
    """Whether empty pages at the end are listed makes no difference to anybody."""
    def written(pages: list[dict]) -> list[dict]:
        pages = list(pages)
        while pages and not any(pages[-1].get(name) for name in FIELDS[2:]):
            pages.pop()
        return pages

    compare(what, written(expected), written(actual))


def is_stray(record: dict) -> bool:
    return record.get("shop") == "nowhere" or "rev" not in record


def stray(rng: random.Random) -> dict:
    at = "2025-06-01T12:00:00+00:00"
    return rng.choice((
        {"shop": "nowhere", "sale": f"x-{rng.getrandbits(32)}", "rev": 1, "at": at, "amount": 100},
        {"shop": "harbour", "sale": "cut-off", "at": at},
    ))


def pair(rng: random.Random, tell: Callable[[Story], None], keep: Callable[[], int] = lambda: 30) -> list[Story]:
    stories = [Story(rng, shop, keep=keep()) for shop in ("harbour", "midtown")[:rng.randint(1, 2)]]
    for story in stories:
        tell(story)
    return stories


def singly(records: list[dict]) -> list[list[dict]]:
    return [[record] for record in records]


# ---------------------------------------------------------------------------
# Rules

RULES: list[tuple[str, int, Callable]] = []


def rule(quote: str, times: int):
    def register(check: Callable) -> Callable:
        RULES.append((quote, times, check))
        return check
    return register


@rule("Rule 1-3: a day is midnight to midnight in the shop, 'open until the watermark reaches its end'; "
      "'every day gets exactly one statement, in order'", 16)
def on_time(candidate, rng, number) -> None:
    story = Story(rng, "harbour", calendar=sorted(CALENDARS)[number % len(CALENDARS)])
    ordinary(story, 60, late=False)
    while story.now < 14:  # past the odd day
        story.sell()
        story.advance()
    play(candidate, [story], singly(story.records))


@rule("Records: a version without a higher `rev` 'is ignored: it has no effect on anything'", 8)
def repeats(candidate, rng, number) -> None:
    story = Story(rng, "harbour")
    for _ in range(25):
        rng.choice((story.sell, story.void_first, story.repeat, story.repeat, story.repeat))()
        if rng.random() < 0.2:
            story.advance()
    play(candidate, [story], singly(story.records))


@rule("Rule 5: 'If the page that the old version is on is still open, the old version leaves that page "
      "without a trace. If that page has been issued, the old amount is subtracted from `corrections`'", 16)
def late_sales(candidate, rng, number) -> None:
    stories = pair(rng, lambda story: ordinary(story, 60, late=True))
    play(candidate, stories, singly(interleave(rng, stories)))


@rule("Figures: `largest` is 'the largest of these amounts', the amounts of the sales on the page", 10)
def largest(candidate, rng, number) -> None:
    story = Story(rng, "harbour")
    for _ in range(4):
        # The runner-up is a late sale, the sale on top goes away.
        story.advance()
        low, middle, top = sorted(rng.sample(range(60_000, 10**6), 3))
        story.sell(low)
        story.sell_late(middle)
        first = story.sell_late(top) if rng.random() < 0.5 else \
            story._sell(story.now, story.starts[story.now] + HOUR, top)
        if rng.random() < 0.5:
            story.void(first)
        else:
            story.change(first, amount=rng.randint(1, 50_000))
    story.advance()
    play(candidate, [story], singly(story.records))


@rule("Rule 9: 'A sale can be changed until `keep_days` more days have been closed after the day whose page it is on'", 12)
def still_known(candidate, rng, number) -> None:
    story = Story(rng, "harbour", keep=rng.randint(1, 3))
    for _ in range(4):
        # A sale from before the keep days comes in, and is changed as late as it can be.
        old = _old_sale(story)
        for _ in range(rng.randint(1, story.keep)):
            story.sell()
            story.advance()
        if rng.random() < 0.5:
            story.void(old)
        else:
            story.change(old)
        ordinary(story, 6, late=True)
    play(candidate, [story], singly(story.records))


def _old_sale(story: Story) -> str:
    """A late sale whose own day was closed more than the keep days ago."""
    day = story.rng.randint(0, story.now - story.keep - 1)
    return story._sell(day, story._between(story.starts[day], story.starts[day + 1]))


@rule("Rule 9: 'Then the register forgets it, so that it does not grow for ever'", 6)
def forgotten(candidate, rng, number) -> None:
    story = Story(rng, "harbour", keep=rng.randint(0, 3))
    candidate.ask("new", shops=[story.settings()])
    done = 0
    for _ in range(10):
        for _ in range(rng.randint(1, 4)):
            story.sell()
            story.sell_late()
        for _ in range(2):
            sale = story.pick("anywhere")
            if sale:
                story.change(sale)
        story.advance(rng.choice((1, 1, 2)))
        for record in story.records[done:]:
            candidate.ask("receive", records=[record])
        done = len(story.records)
        count = candidate.ask("registered", shop="harbour")["count"]
        if count != story.in_reach():
            raise Broken(f"with {story.keep} keep days the register has {count!r} sales instead of {story.in_reach()}")


@rule("Rule 6: 'where a batch ends has no influence on any figure'", 14)
def batches(candidate, rng, number) -> None:
    def tell(story: Story) -> None:
        ordinary(story, 40, late=True)
        settled_in_one_go(story)
        ordinary(story, 10, late=True)

    stories = pair(rng, tell, keep=lambda: rng.choice((3, 30)))
    records = interleave(rng, stories)
    play(candidate, stories, [records] if number % 2 else chunks(rng, records, rng.choice((3, 10, 40))))


def settled_in_one_go(story: Story) -> None:
    """What can go wrong between two batches, without the gap between them."""
    low, runner_up, top = sorted(story.rng.sample(range(60_000, 10**6), 3))
    story.advance()
    kept, second, first = story.sell_late(low), story.sell_late(runner_up), story.sell_late(top)
    story.void(first)
    story.advance()
    story.void(second)           # after the page was closed, so it still counts there
    story.sell_late(oldest=story.now - 1)
    story.change(kept)


@rule("Rule 7: a desk loaded from a checkpoint 'carries on as if it had never been stopped'", 14)
def restarts(candidate, rng, number) -> None:
    stories = pair(rng, lambda story: ordinary(story, 60, late=True), keep=lambda: rng.choice((2, 30)))
    records = interleave(rng, stories)
    often = 1.0 if number % 2 else 0.3
    play(candidate, stories, chunks(rng, records, rng.choice((1, 4))), restart=lambda: rng.random() < often)


def with_strays(rng: random.Random, records: list[dict]) -> list[list[dict]]:
    """Batches that are cut short by a bad record. What was behind it comes next."""
    result: list[list[dict]] = []
    for batch in chunks(rng, records, 14):
        while len(batch) > 1 and rng.random() < 0.7:
            cut = rng.randint(1, len(batch))
            behind = batch[cut:]
            result.append([*batch[:cut], stray(rng), *behind])
            batch = behind
        if batch:
            result.append(batch)
    # One more batch for what is outstanding at the end, without any news in it.
    return [*result, records[-1:]]


@rule("Rule 8: 'Statements that had become due by then are not lost: they come with the next batch'", 14)
def refused(candidate, rng, number) -> None:
    stories = pair(rng, lambda story: ordinary(story, 60, late=True))
    play(candidate, stories, with_strays(rng, interleave(rng, stories)))


@rule("Rules 7 and 8: due statements 'come with the next batch', and a loaded desk 'carries on as if it had "
      "never been stopped'; `run` 'saves the checkpoint, also when it stops at a refused record'", 14)
def refused_and_restarted(candidate, rng, number) -> None:
    stories = pair(rng, lambda story: ordinary(story, 60, late=True))
    play(candidate, stories, with_strays(rng, interleave(rng, stories)), restart=lambda: True)


@rule("Rule 8: 'The records in front of it are booked, the ones behind it are not'", 3)
def nothing_behind(candidate, rng, number) -> None:
    story = Story(rng, "harbour")
    for _ in range(rng.randint(2, 6)):
        story.sell()
    front = [dict(record) for record in story.records]
    expected = story.open()
    behind = story.sell()
    candidate.ask("new", shops=[story.settings()])
    candidate.ask("receive", records=[*front, stray(rng), *story.versions[behind][-1:]])
    compare_open(expected, candidate.ask("pages", shop="harbour")["statements"], "open pages after a refused record")


@rule("Usage: `run` 'prints the statements that become due and saves the checkpoint, also when it stops "
      "at a refused record'; exit codes 0 and 2", 3)
def command_line(candidate, rng, number) -> None:
    stories = pair(rng, lambda story: ordinary(story, 45, late=True))
    folder = Path(tempfile.mkdtemp(dir=candidate.scratch))
    settings = [story.settings() for story in stories]
    (folder / "shops.json").write_text(json.dumps(
        {entry["name"]: {k: v for k, v in entry.items() if k != "name"} for entry in settings}))
    records = interleave(rng, stories)
    cut = rng.randint(len(records) // 3, len(records) - 2)
    statements = []
    for part, code in (([*records[:cut], stray(rng), *records[cut:]], 2), (records[cut:], 0)):
        (folder / "journal.jsonl").write_text("".join(json.dumps(record) + "\n" for record in part))
        status, output = candidate.command(
            "run", "--shops", str(folder / "shops.json"), "--checkpoint", str(folder / "state.json"),
            "--batch-size", str(rng.choice((7, 25, 500))), str(folder / "journal.jsonl"))
        if status != code:
            raise Broken(f"tillbook run: exit code {status} instead of {code}")
        try:
            statements += [json.loads(line) for line in output.splitlines()]
        except ValueError:
            raise Broken("tillbook run: the output is not one JSON object per line") from None
    candidate.ask("new", shops=settings)
    candidate.ask("load", path=str(folder / "state.json"))
    verify(candidate, stories, statements)


def main() -> int:
    parser = argparse.ArgumentParser(description="Acceptance check for late-events-rollup.")
    parser.add_argument("repo", type=Path)
    parser.add_argument("--seed", default=None)
    args = parser.parse_args()
    seed = args.seed or secrets.token_hex(6)
    print(f"seed: {seed}")

    held = failed = 0
    with tempfile.TemporaryDirectory(prefix="tillbook-") as scratch:
        candidate = Candidate(args.repo.resolve(), Path(scratch))
        try:
            for quote, times, check in RULES:
                try:
                    for number in range(times):
                        check(candidate, random.Random(f"{seed}/{check.__name__}/{number}"), number)
                    held += 1
                except Broken as problem:
                    failed += 1
                    print(f"FAIL {check.__name__}\n     {quote}\n     {problem}")
                    if isinstance(problem, Gone) and time.monotonic() > DEADLINE:
                        print("     out of time, the remaining rules were not checked")
                        break
        finally:
            candidate.close()
    print(f"{'FAILED' if failed else 'PASSED'}: {held} of {len(RULES)} rules hold")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
