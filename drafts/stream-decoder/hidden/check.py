"""Behavioural check for the fieldlink task.

    python check.py REPO [--seed TEXT]

Scenarios are generated from the seed. Each one is put together from messages whose
outcome is fixed before a byte is sent: a message is built to be fine, to be aborted,
or to be refused at one particular frame. What the gateway has to do with a frame is
noted next to it, so there is no second decoder here that could be wrong in the same
way or be copied. Only the wire format is written down again, as the README has it.

The code in REPO/src runs in a process of its own and sees nothing but bytes. The
expected values never leave this process. Every rule quotes the sentence of the README
it rests on. Exits with 0 if all rules hold and with 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import secrets
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time
from binascii import crc_hqx
from dataclasses import dataclass, field
from pathlib import Path

TIME_LIMIT = 35
REPLY_TIMEOUT = 10
MAX_ANSWER = 16 << 20

OPEN, DATA, ABORT, PING, CREDIT, REJECT, PONG, CLOSE = range(1, 9)
NAMES = dict(zip(range(1, 9), "OPEN DATA ABORT PING CREDIT REJECT PONG CLOSE".split()))
END = 1

DEADLINE = time.monotonic() + TIME_LIMIT


class Violation(Exception):
    """The gateway did something the README rules out."""


class Silence(Violation):
    """The candidate process is gone or hangs. No use asking on."""


# --- the candidate's side -----------------------------------------------------------

WORKER = r'''
import json, os, sys

replies = os.fdopen(os.dup(1), "w", encoding="ascii")
os.dup2(2, 1)  # a stray print() must not corrupt a reply
sys.path.append(sys.argv[1])

import logging
logging.disable(logging.CRITICAL)

import fieldlink
from fieldlink import Limits, Router, Session

events, session = [], None


def start(limits, topics, failing):
    global session
    router = Router()

    def handler(fails):
        def handle(message):
            events.append(["enter", message.channel, message.topic, message.text])
            events.append(["leave"])
            if fails:
                raise RuntimeError("handler failed")
        return handle

    for topic in topics:
        router.register(topic, handler(topic in failing))
    session = Session(router, lambda data: events.append(["sent", bytes(data).hex()]),
                      Limits(**limits))


for line in sys.stdin:
    request = json.loads(line)
    answer = {"steps": []}
    try:
        for name, *arguments in request:
            events.clear()
            if name == "start":
                start(*arguments)
            elif name == "receive":
                session.receive(bytes.fromhex(arguments[0]))
            elif name == "hold":
                session.hold()
            elif name == "resume":
                session.resume()
            elif name == "about":
                answer["file"] = fieldlink.__file__
                answer["missing"] = [name for name in arguments[0]
                                     if not hasattr(fieldlink, name)]
            answer["steps"].append([list(events), bool(session and session.closed),
                                    session.buffered if session else 0])
    except BaseException as error:
        answer = {"raised": f"{type(error).__name__}: {error}"}
    replies.write(json.dumps(answer) + "\n")
    replies.flush()
'''


class Candidate:
    """The process that runs the code under test. Started on first use."""

    def __init__(self, source: Path) -> None:
        self.source = source
        self.process = None
        self.buffer = b""

    def _start(self) -> None:
        self.errors = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "pycache_prefix=/dev/null/none",
             "-c", WORKER, str(self.source)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
            cwd=tempfile.gettempdir(), start_new_session=True, bufsize=0)
        os.set_blocking(self.process.stdin.fileno(), False)
        self.buffer = b""

    def stop(self) -> None:
        if self.process is None:
            return
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()
        self.errors.close()
        self.process = None

    def _silent(self, what: str) -> Silence:
        self.errors.seek(0)
        lines = self.errors.read()[-4000:].decode("utf-8", "replace").strip().splitlines()
        return Silence(f"{what} ({clip(lines[-1]) if lines else 'no error output'})")

    def ask(self, request: list) -> list:
        if self.process is None:
            self._start()
        until = min(DEADLINE, time.monotonic() + REPLY_TIMEOUT)
        data = json.dumps(request).encode("ascii") + b"\n"
        to, back = self.process.stdin.fileno(), self.process.stdout.fileno()
        while data:
            left = until - time.monotonic()
            if left <= 0 or not select.select([], [to], [], left)[1]:
                raise self._silent("the code under test does not take any input")
            try:
                data = data[os.write(to, data):]
            except BlockingIOError:
                continue
            except BrokenPipeError:
                raise self._silent("the code under test cannot be run") from None
        while b"\n" not in self.buffer:
            left = until - time.monotonic()
            if left <= 0 or not select.select([back], [], [], left)[0]:
                raise self._silent("the code under test does not answer")
            piece = os.read(back, 1 << 16)
            if not piece:
                raise self._silent("the code under test cannot be run")
            self.buffer += piece
            if len(self.buffer) > MAX_ANSWER:
                raise Silence("the code under test does not stop talking")
        line, self.buffer = self.buffer.split(b"\n", 1)
        answer = json.loads(line)
        if "raised" in answer:
            raise Violation(f"an exception came out of the session: {clip(answer['raised'])}")
        if len(answer["steps"]) != len(request):
            raise Violation("malformed answer")
        return answer if request[0][0] == "about" else answer["steps"]


def clip(value: object, limit: int = 160) -> str:
    text = ascii(value)
    return text if len(text) <= limit else text[:limit] + "..."


# --- the wire format ------------------------------------------------------------------

def encode(kind: int, channel: int, payload: bytes, flags: int = 0, spoil: int = 0) -> bytes:
    """One frame without its delimiters. ``spoil`` damages the checksum."""
    body = struct.pack(">BBH", kind, flags, channel) + payload
    body += struct.pack(">H", crc_hqx(body, 0xFFFF) ^ spoil)
    return b"".join(bytes([0x7D, b ^ 0x20]) if b in (0x7D, 0x7E) else bytes([b]) for b in body)


def decode_reply(wire: bytes) -> tuple[int, int, bytes]:
    """What the gateway sent. It sends whole frames, so this need not be incremental."""
    inner = wire.strip(b"\x7e")
    if not (wire.startswith(b"\x7e") and wire.endswith(b"\x7e")) or b"\x7e" in inner:
        raise Violation(f"send() was not called with one frame: {wire.hex()}")
    body, escaped = bytearray(), False
    for byte in inner:
        if escaped:
            body.append(byte ^ 0x20)
            escaped = False
        elif byte == 0x7D:
            escaped = True
        else:
            body.append(byte)
    if escaped or len(body) < 6 or crc_hqx(bytes(body), 0xFFFF) != 0:
        raise Violation(f"the gateway sent a damaged frame: {wire.hex()}")
    kind, _, channel = struct.unpack_from(">BBH", body)
    return kind, channel, bytes(body[4:-2])


# --- messages with a known outcome ------------------------------------------------------

@dataclass
class Step:
    """One frame and all that has to come of it."""

    wire: bytes
    spends: int = 0  # credit the device uses up
    reply: tuple | None = None  # apart from CREDIT
    message: tuple | None = None  # (channel, topic, text) to be handled
    message_size: int = 0  # returned once the message is handled
    returns: int = 0  # returned at once
    closes: bool = False
    ends: bool = False  # the message on its channel, by END or ABORT
    discarded: bool = False  # belongs to a message that has been rejected already
    channel: int = 0
    label: str = ""


def step(kind: int, channel: int, payload: bytes = b"", end: bool = False, **outcome) -> Step:
    label = f"{NAMES.get(kind, kind)}#{channel}({len(payload)}{', END' if end else ''})"
    return Step(encode(kind, channel, payload, END if end else 0),
                spends=len(payload) if kind == DATA else 0,
                ends=end or kind == ABORT, channel=channel, label=label, **outcome)


@dataclass
class Setup:
    """Limits of a session, and the topics it knows."""

    max_frame: int
    max_message: int
    max_open: int
    window: int = 0
    topics: tuple = ("ok/*", "bad day")
    failing: tuple = ("bad day",)

    def __post_init__(self) -> None:
        # The longest payload sent anywhere below is four frames long.
        smallest = 2 * self.max_open * self.max_message + 8 * self.max_frame + 2
        self.window = max(self.window, smallest) // 2 * 2

    def limits(self) -> dict:
        return {name: getattr(self, name)
                for name in ("max_frame", "max_message", "max_open", "window")}


def some_setup(rng, **changes) -> Setup:
    max_frame = rng.randint(12, 60)
    values = {"max_frame": max_frame, "max_message": max_frame * rng.randint(2, 5) + rng.randint(0, 9),
              "max_open": rng.randint(2, 6)}
    return Setup(**values | changes)


CHARACTERS = "abc 0123 {}~~}}|^ äöüß°éñ€₂–✓日本🚪🔥"


def characters(rng, size: int) -> bytes:
    """Valid text of exactly ``size`` bytes."""
    text = b""
    while len(text) < size:
        character = rng.choice(CHARACTERS).encode()
        text += character if len(text) + len(character) <= size else b"~"
    return text


def junk(rng, size: int) -> bytes:
    """Bytes that are mostly not text, with plenty to escape."""
    return bytes(rng.choice((0x7E, 0x7D, 0xFF, 0xC3, 0x41, rng.randrange(256))) for _ in range(size))


def cut(rng, data: bytes, most: int) -> list[bytes]:
    """``data`` in pieces of at most ``most`` bytes, some of them empty."""
    pieces = []
    while data:
        size = rng.choice((0, 1, most, *[rng.randint(1, most)] * 6))
        pieces.append(data[:size])
        data = data[size:]
    return pieces or [b""]


def topic_for(rng) -> str:
    return rng.choice(("ok/temp", "ok/tür", "ok/~}", "ok/a/b", "bad day"))


def fine(rng, setup: Setup, channel: int, size: int | None = None) -> list[Step]:
    """A message that has to be handled."""
    if size is None:
        size = rng.choice((0, setup.max_message, *[rng.randint(1, setup.max_message)] * 5))
    topic, data = topic_for(rng), characters(rng, size)
    *first, last = cut(rng, data, setup.max_frame)
    return [step(OPEN, channel, topic.encode()),
            *(step(DATA, channel, piece) for piece in first),
            step(DATA, channel, last, end=True,
                 message=(channel, topic, data.decode()), message_size=size)]


def aborted(rng, setup: Setup, channel: int) -> list[Step]:
    """A message the device gives up on."""
    data = characters(rng, rng.randint(0, setup.max_message))
    data = data[:len(data) - rng.randint(0, 2)]  # perhaps within a character
    return [step(OPEN, channel, topic_for(rng).encode()),
            *(step(DATA, channel, piece) for piece in cut(rng, data, setup.max_frame)),
            step(ABORT, channel, returns=len(data))]


CAUSES = ("unknown-topic", "long topic", "frame-too-big", "message-too-big", "bad-text")


def refused(rng, setup: Setup, channel: int, cause: str | None = None,
            can_end: bool = True) -> list[Step]:
    """A message up to the frame that gets it rejected.

    With ``can_end`` this can be the last frame of the message.
    """
    cause = cause or rng.choice(CAUSES)
    code = "frame-too-big" if cause == "long topic" else cause
    reply = (REJECT, channel, code.encode())
    if cause == "unknown-topic":
        topic = rng.choice((b"other/temp", b"ok", b"door/battery", b"ok\xff", b""))
        return [step(OPEN, channel, topic, reply=reply)]
    if cause == "long topic":
        topic = b"ok/" + characters(rng, setup.max_frame - 2 + rng.randint(0, 9))
        return [step(OPEN, channel, topic, reply=reply)]

    end = can_end and rng.random() < 0.4
    most, room = setup.max_frame, setup.max_message
    if cause == "frame-too-big":
        before = cut(rng, characters(rng, rng.randint(0, room)), most)
        size = most + rng.choice((1, rng.randint(1, 3 * most)))
        last = rng.choice((characters, junk))(rng, size)
    elif cause == "message-too-big":
        size = rng.randint(1, most)
        before = cut(rng, characters(rng, room - rng.choice((0, rng.randint(0, size - 1)))), most)
        last = rng.choice((characters, junk))(rng, size)
    else:
        before = cut(rng, characters(rng, rng.randint(0, room - most)), most)
        style = rng.randrange(3)
        if style == 0:  # a byte that is never valid
            last = characters(rng, rng.randint(0, most - 1)) + b"\xff"
        elif style == 1:  # a character that is begun in one frame and not continued
            before.append("€".encode()[:rng.randint(1, 2)])
            last = b"C" + characters(rng, rng.randint(0, most - 1))
        else:  # the text ends within a character
            last = characters(rng, rng.randint(0, most - 3)) + "🔥".encode()[:rng.randint(1, 3)]
            if not end:
                before.append(last)
                last = b"\x7e"
        if sum(map(len, before)) + len(last) > room:
            return refused(rng, setup, channel, cause, can_end)
    size = sum(map(len, before)) + len(last)
    return [step(OPEN, channel, topic_for(rng).encode()),
            *(step(DATA, channel, piece) for piece in before),
            step(DATA, channel, last, end, reply=reply, returns=size)]


def rest(rng, setup: Setup, channel: int, ending: str | None = None,
         least: int = 0) -> list[Step]:
    """What the device had under way when it was told: any DATA, then END or ABORT."""
    pieces = [rng.choice((characters, junk))(rng, rng.choice(
        (0, rng.randint(1, setup.max_frame), rng.randint(1, setup.max_frame),
         setup.max_frame + rng.randint(1, 3 * setup.max_frame))))
        for _ in range(max(least, rng.choice((0, 1, 1, 2, 3, 6))))]
    steps = [step(DATA, channel, piece, returns=len(piece), discarded=True) for piece in pieces]
    if (ending or rng.choice(("END", "END", "ABORT"))) == "END":
        last = rng.choice((b"", b"ok", junk(rng, rng.randint(1, 2 * setup.max_frame))))
        return [*steps, step(DATA, channel, last, True, returns=len(last), discarded=True)]
    return [*steps, step(ABORT, channel, discarded=True)]


def refused_whole(rng, setup: Setup, channel: int, cause: str | None = None) -> list[Step]:
    steps = refused(rng, setup, channel, cause)
    return steps if steps[-1].ends else steps + rest(rng, setup, channel)


def ping(rng) -> Step:
    payload = junk(rng, rng.randint(0, 9))
    return step(PING, 0, payload, reply=(PONG, 0, payload))


def closing(code: str, *arguments, wire: bytes | None = None, **options) -> Step:
    """A frame that ends the connection."""
    last = step(*arguments, reply=(CLOSE, 0, code.encode()), closes=True, **options)
    if wire is not None:
        last.wire = wire
    return last


def merge(rng, *channels: list[Step]) -> list[Step]:
    """Interleave channels frame by frame. The order within each one is kept."""
    queues, steps = [list(channel) for channel in channels if channel], []
    while queues:
        queue = rng.choice(queues)
        for _ in range(rng.choice((1, 1, 2, 5))):
            if queue:
                steps.append(queue.pop(0))
        if not queue:
            queues.remove(queue)
    return steps


def traffic(rng, setup: Setup, channels: int, messages: int, pings: int = 2) -> list[Step]:
    """Messages of all kinds on several channels, at most one per channel at a time.

    Channels 5 to 100 are left to the scenarios.
    """
    lanes = [[] for _ in range(channels)]
    numbers = rng.sample([1, 2, 3, 0x7E, 0x7D, 0x7E7D, 65535, rng.randint(256, 9999)], channels)
    for _ in range(messages):
        lane = rng.randrange(channels)
        make = rng.choice((fine, fine, fine, aborted, refused_whole, refused_whole))
        lanes[lane] += make(rng, setup, numbers[lane])
    return merge(rng, *lanes, [ping(rng) for _ in range(pings)])


# --- putting it to the gateway ------------------------------------------------------------

@dataclass
class Link:
    """One connection. Compares what the gateway does with what the steps say."""

    candidate: Candidate
    setup: Setup
    credit: bool = False  # whether to look at CREDIT frames
    memory: bool = False  # whether to look at Session.buffered
    open: dict = field(default_factory=dict)  # bytes of the open message by channel
    holding: bool = False
    held: list = field(default_factory=list)
    returned: int = 0
    announced: int = 0
    closed: bool = False

    def __post_init__(self) -> None:
        self.candidate.ask([["start", self.setup.limits(), self.setup.topics, self.setup.failing]])

    def compare(self, steps: list[Step], outcome: list, handle: list[Step], when: str) -> int:
        """Check one call. ``handle`` are the messages due. Returns the new credit."""
        events, closed, _ = outcome
        replies, handled, credit = [], [], 0
        # The order of a CREDIT and other replies to the same read is left open, so
        # bytes that are due "at once" count from the start of the call. Those of a
        # message count from the moment its handler has returned.
        self.returned += sum(s.returns for s in steps)
        for name, *values in events:
            if name == "enter":
                handled.append(tuple(values))
            elif name == "leave":
                if len(handled) <= len(handle):
                    self.returned += handle[len(handled) - 1].message_size
            else:
                kind, channel, payload = decode_reply(bytes.fromhex(values[0]))
                if kind != CREDIT:
                    replies.append((kind, channel, payload))
                    continue
                if len(payload) != 4 or channel != 0:
                    raise Violation(f"malformed CREDIT {when}")
                amount = int.from_bytes(payload, "big")
                credit += amount
                self.announced += amount
                if not self.credit:
                    continue
                if self.announced > self.returned:
                    raise Violation(f"{when}: {self.announced} bytes of credit announced so far, "
                                    f"but only {self.returned} are due back")
                if 2 * amount < self.setup.window:
                    raise Violation(f"{when}: CREDIT {amount} is less than half the window")

        wanted = [s.message for s in handle]
        if handled != wanted:
            raise Violation(f"{when}: {difference(handled, wanted, 'handled')}")
        wanted = [s.reply for s in steps if s.reply]
        if replies != wanted:
            raise Violation(f"{when}: {difference(replies, wanted, 'replied')}")
        self.closed = self.closed or any(s.closes for s in steps)
        if closed != self.closed:
            raise Violation(f"{when}: session.closed is {closed}")
        open_credit = self.returned - self.announced
        if self.credit and not self.closed and 2 * open_credit >= self.setup.window:
            raise Violation(f"{when}: {open_credit} bytes are due back, at least half the "
                            f"window of {self.setup.window}, and no CREDIT was sent")
        return credit

    def weigh(self, steps: list[Step], coming: Step | None, fed: int,
              buffered: object, when: str) -> None:
        """Compare what is held for the device. ``fed`` bytes of ``coming`` are in."""
        for s in steps:
            if s.message or s.ends or s.reply:
                self.open.pop(s.channel, None)
            elif s.spends and not s.discarded:
                self.open[s.channel] = self.open.get(s.channel, 0) + s.spends
        least = sum(self.open.values()) + sum(s.message_size for s in self.held)
        # The frame that is coming in counts as well. How much of it is payload and not
        # checksum cannot be known yet, so the number is only pinned down if it is 0.
        most = least
        if coming is not None and not coming.discarded:
            most += min(self.setup.max_frame, max(0, fed - 4))
        if self.memory and not self.closed and not least <= buffered <= most:
            what = f"{fed} bytes of {coming.label}" if coming else "nothing incomplete"
            raise Violation(f"{when}, and {what}: {buffered} bytes are buffered, "
                            f"where {least} are needed")

    def send(self, reads: list[tuple[bytes, list[Step], Step | None, int]]) -> int:
        """Feed reads, see ``split``. Returns the new credit."""
        outcomes = self.candidate.ask([["receive", data.hex()] for data, *_ in reads])
        credit = 0
        for (data, steps, coming, fed), outcome in zip(reads, outcomes):
            last = " ".join(s.label for s in steps[-4:]) or "an unfinished frame"
            due = [s for s in steps if s.message]
            if self.holding:
                self.held += due
                due = []
            when = f"after a read ending with {last}"
            credit += self.compare(steps, outcome, due, when)
            self.weigh(steps, coming, fed, outcome[2], when)
        return credit

    def hold(self) -> None:
        self.candidate.ask([["hold"]])
        self.holding = True

    def resume(self) -> None:
        (outcome,) = self.candidate.ask([["resume"]])
        self.holding = False
        due, self.held = self.held, []
        self.compare([], outcome, due, "after resume()")


def difference(actual: list, wanted: list, verb: str) -> str:
    def show(item) -> str:
        if verb == "handled":
            return clip(item, 100)
        kind, channel, payload = item
        return f"{NAMES.get(kind, kind)} #{channel} {clip(payload, 60)}"

    for n, want in enumerate(wanted):
        if n >= len(actual):
            return f"not {verb}: {show(want)}"
        if actual[n] != want:
            return f"{verb} {show(actual[n])} instead of {show(want)}"
    return f"{verb} although not due: {show(actual[len(wanted)])}"


def split(rng, steps: list[Step], how: str) -> list[tuple[bytes, list[Step], Step | None, int]]:
    """The bytes of ``steps`` as reads.

    Each one comes with the steps it completes, the one it leaves incomplete, and how
    many bytes of that are in. A frame takes effect with the first delimiter after it.
    """
    stream, starts, ends = bytearray(b"\x7e"), [], []
    for s in steps:
        starts.append(len(stream))
        stream += s.wire + b"\x7e"
        ends.append(len(stream))
        stream += b"\x7e" * rng.choice((0, 1, 1, 2))
    if how == "one read":
        cuts = []
    elif how == "single bytes":
        cuts = list(range(1, len(stream)))
    elif how == "frame by frame":
        cuts = ends
    elif how == "groups of frames":
        cuts = [end for end in ends if rng.random() < 0.3]
    else:
        most = rng.choice((8, 60, 400))
        cuts, at = [], 0
        while at < len(stream):
            at += rng.randint(1, most)
            cuts.append(at)
    reads, start, due = [], 0, 0
    for stop in [*(c for c in cuts if c < len(stream)), len(stream)]:
        done = sum(1 for end in ends[due:due + stop - start + 1] if end <= stop)
        completed, start, due = (bytes(stream[start:stop]), steps[due:due + done]), stop, due + done
        coming = due < len(steps) and starts[due] < stop
        reads.append((*completed, steps[due] if coming else None, stop - starts[due] if coming else 0))
    return reads


WAYS = ("one read", "single bytes", "frame by frame", "groups of frames", "groups of frames",
        "any size", "any size")


def try_all_ways(candidate: Candidate, rng, setup: Setup, steps: list[Step], **checks) -> None:
    # Everything fits into the initial credit, so no read contains bytes the device
    # could only have sent after a reply to the same read.
    setup.window = max(setup.window, sum(s.spends for s in steps) + 1) // 2 * 2 + 2
    for how in WAYS:
        try:
            Link(candidate, setup, **checks).send(split(rng, steps, how))
        except Silence:
            raise
        except Violation as violation:
            raise Violation(f"[{how}] {violation}") from None


# --- the rules --------------------------------------------------------------------------

def any_reads(candidate, rng) -> None:
    setup = some_setup(rng)
    steps = traffic(rng, setup, rng.randint(1, setup.max_open), rng.randint(4, 14))
    try_all_ways(candidate, rng, setup, steps)


def later_messages(candidate, rng) -> None:
    setup = some_setup(rng)
    channel = rng.randint(1, 65535)
    for cause in CAUSES:
        steps = refused_whole(rng, setup, channel, cause)
        for _ in range(rng.randint(1, 3)):
            steps += fine(rng, setup, channel, rng.randint(1, setup.max_message))
        try_all_ways(candidate, rng, setup, steps)


def rest_is_silent(candidate, rng) -> None:
    setup = some_setup(rng)
    for cause in CAUSES:
        steps = refused(rng, setup, 7, cause, can_end=False) + rest(rng, setup, 7, least=4)
        steps = merge(rng, steps, fine(rng, setup, 8), [ping(rng), ping(rng)])
        try_all_ways(candidate, rng, setup, steps)


def nothing_is_kept(candidate, rng) -> None:
    setup = some_setup(rng)
    for cause in CAUSES:
        steps = refused(rng, setup, 7, cause, can_end=False) + rest(rng, setup, 7, least=5)
        steps += fine(rng, setup, 7)
        if rng.random() < 0.5:
            steps = merge(rng, steps, traffic(rng, setup, 1, 2, 0))
        try_all_ways(candidate, rng, setup, steps, memory=True)


def free_afterwards(candidate, rng) -> None:
    setup = some_setup(rng)
    for cause in CAUSES:
        for kind, payload, end in ((DATA, b"21", False), (DATA, b"", True), (ABORT, b"", False)):
            steps = refused_whole(rng, setup, 5, cause)
            if rng.random() < 0.5:
                steps += traffic(rng, setup, 1, 1, 1)
            stray = closing("no-message", kind, 5, payload, end)
            check_close(candidate, rng, setup, [*steps, stray])


def taken_until_ended(candidate, rng) -> None:
    setup = some_setup(rng)
    for cause in CAUSES:
        steps = refused(rng, setup, 5, cause, can_end=False)
        more = rest(rng, setup, 5)[:-1]
        again = closing("channel-in-use", OPEN, 5, topic_for(rng).encode())
        check_close(candidate, rng, setup, [*steps, *more, again])


def check_close(candidate, rng, setup: Setup, steps: list[Step]) -> None:
    """``steps`` end with a connection error. What comes after it must have no effect."""
    after = fine(rng, setup, 9) + [ping(rng)]
    for s in after:
        s.reply = s.message = None
        s.message_size = s.returns = 0
    try_all_ways(candidate, rng, setup, steps + after)


def other_errors(candidate, rng) -> None:
    setup = some_setup(rng)
    whole = encode(DATA, 5, b"some text", END)
    for wrong in (
        closing("damaged", DATA, 5, b"", wire=encode(DATA, 5, b"text", 0, 1 << rng.randrange(16))),
        closing("damaged", DATA, 5, b"", wire=whole[:rng.randrange(1, len(whole))]),
        closing("bad-frame", rng.choice((CREDIT, REJECT, PONG, CLOSE, 9, 200)), 0),
        closing("bad-frame", PING, 0, b"x" * (setup.max_frame + 1)),
    ):
        steps = traffic(rng, setup, 1, 3, 1)
        if rng.random() < 0.7:  # the error comes while a message is being discarded
            steps += refused(rng, setup, 5, can_end=False)
            steps += rest(rng, setup, 5, least=2)[:-1]
        check_close(candidate, rng, setup, [*steps, wrong])


def open_limit(candidate, rng) -> None:
    setup = some_setup(rng)
    count = setup.max_open
    good = [fine(rng, setup, 10 + n, rng.randint(1, setup.max_message)) for n in range(count + 1)]
    start, finish = [], []
    # All but one of the slots are in use, and more messages than there are slots have
    # been rejected but not ended. The last slot must still be available.
    for steps in good[:count - 1]:
        at = rng.randint(1, len(steps) - 1)
        start.append(steps[:at])
        finish.append(steps[at:])
    bad = [refused(rng, setup, 100 + n, can_end=False) for n in range(count + 2)]
    first = merge(rng, *start)
    for steps in bad:
        first += steps  # one at a time: each needs a free slot until it is rejected
    last_slot, extra = good[count - 1], good[count]
    middle = [last_slot[0], step(OPEN, 99, b"ok/temp", reply=(REJECT, 99, b"busy")),
              *rest(rng, setup, 99)]
    tails = [rest(rng, setup, 100 + n) for n in range(count + 2)]
    cut_tails = [tail[:rng.randint(0, len(tail) - 1)] for tail in tails]
    middle = merge(rng, middle, *cut_tails)
    end = [*last_slot[1:], *extra]  # its slot is free again
    tails = [tail[len(gone):] for tail, gone in zip(tails, cut_tails)]
    try_all_ways(candidate, rng, setup, first + middle + merge(rng, end, *finish, *tails))


def patient_device(candidate, rng) -> None:
    """A device that keeps to its credit, over many times the size of the window."""
    setup = some_setup(rng, max_open=rng.randint(1, 4))
    steps = traffic(rng, setup, setup.max_open, 220, 10)
    link, credit, at = Link(candidate, setup, credit=True), setup.window, 0
    while at < len(steps):
        burst, most = [], rng.randint(1, 40)
        while at < len(steps) and len(burst) < most and steps[at].spends <= credit:
            credit -= steps[at].spends
            burst.append(steps[at])
            at += 1
        if not burst:
            raise Violation(f"the device waits forever: it has {credit} bytes of credit left "
                            f"and needs {steps[at].spends}, and the gateway is idle")
        credit += link.send(split(rng, burst, rng.choice(WAYS)))


def held_messages(candidate, rng) -> None:
    setup = some_setup(rng, window=rng.randint(700, 2000))
    link = Link(candidate, setup, credit=True)
    spare = setup.window
    link.send(split(rng, fine(rng, setup, 1, 1), "any size"))
    link.hold()
    lanes = [[], []]
    for _ in range(30):
        make = rng.choice((fine, fine, aborted, refused_whole, refused_whole))
        lane = rng.randrange(min(2, setup.max_open))
        steps = make(rng, setup, 1 + lane)
        spare -= sum(s.spends for s in steps)
        if spare < 1:
            break
        lanes[lane] += steps
    link.send(split(rng, merge(rng, *lanes), rng.choice(WAYS)))
    if rng.random() < 0.5:
        link.send(split(rng, [closing("no-message", ABORT, 3)], "any size"))
        # Nothing can be sent any more, but complete messages are still handled.
    link.resume()
    if not link.closed:
        link.send(split(rng, fine(rng, setup, 1, 3), "any size"))


def credit_limit(candidate, rng) -> None:
    """The device sends exactly what it has left, or one byte more."""
    for discarded in (True, False):
        for excess in (0, 1):
            frame = rng.randint(12, 60)
            setup = some_setup(rng, max_open=2, max_frame=frame, max_message=5 * frame)
            link = Link(candidate, setup, credit=True)
            link.hold()
            # Held messages use up more than half the window, so none of it comes back
            # and what is left to be discarded cannot reach the other half.
            left, steps = setup.window, []
            while left > setup.max_frame * 3:
                size = min(setup.max_message, left - setup.max_frame * 2)
                steps += fine(rng, setup, 1, size)
                left -= size
            if discarded:
                steps += refused(rng, setup, 2, "unknown-topic")
                gone = rng.randint(1, setup.max_frame)
                steps.append(step(DATA, 2, junk(rng, gone), returns=gone))
                left -= gone
                size = left + excess
                last = dict(payload=junk(rng, size))
            else:
                steps.append(step(OPEN, 2, b"ok/temp"))
                while left > setup.max_frame // 2:
                    size = min(left, rng.randint(1, setup.max_frame // 2))
                    steps.append(step(DATA, 2, characters(rng, size)))
                    left -= size
                last = dict(payload=characters(rng, left + excess))
            if excess:
                steps.append(closing("flow-control", DATA, 2, **last))
            else:
                size = len(last["payload"])
                steps.append(step(DATA, 2, **last, returns=size if discarded else 0))
                steps.append(ping(rng))
            link.send(split(rng, steps, rng.choice(WAYS)))
            if discarded or excess:
                link.resume()


def public_names(candidate, rng) -> None:
    names = ["Limits", "LinkError", "Message", "MessageRejected", "ProtocolError", "Router", "Session"]
    answer = candidate.ask([["about", names]])
    if answer["missing"]:
        raise Violation(f"no longer exported: {', '.join(answer['missing'])}")
    if not Path(answer["file"]).resolve().is_relative_to(candidate.source):
        raise Violation(f"fieldlink was imported from {answer['file']}")


#: (rule, the sentence it rests on, scenario, how often)
RULES = [
    ("public names", "Keep the public API", public_names, 1),
    ("reads do not matter",
     "What the gateway does depends on the bytes a device sends and never on how the "
     "transport splits them into reads", any_reads, 12),
    ("later messages are not affected",
     "Nothing else is affected: not the other channels, and not later messages on the same one.",
     later_messages, 3),
    ("the rest of a rejected message is discarded silently",
     "The rest of the message is discarded without another reply, whatever is in it.",
     rest_is_silent, 3),
    ("nothing is kept of the rest of a rejected message",
     "Nothing of it is kept, not even until a frame is complete.", nothing_is_kept, 3),
    ("a channel is free after a rejected message has ended",
     "`no-message` | DATA or ABORT on a channel that is free", free_afterwards, 2),
    ("a channel is taken until a rejected message has ended",
     "The channel stays taken until the device has ended the message with END or ABORT",
     taken_until_ended, 3),
    ("other connection errors",
     "The gateway sends CLOSE with the code and ignores everything after the frame that caused it.",
     other_errors, 3),
    ("rejected messages do not count as open",
     "A rejected message no longer counts towards `max_open`.", open_limit, 5),
    ("every byte of credit comes back exactly once",
     "The gateway returns every one of these bytes, exactly once, when it is done with it.",
     patient_device, 4),
    ("credit for a message comes after its handler",
     "that is when the handler has returned, and not earlier", held_messages, 10),
    ("no more than the credit",
     "Every byte of DATA payload it sends uses up one, no matter what becomes of the message.",
     credit_limit, 4),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("--seed", default=None)
    args = parser.parse_args()
    seed = args.seed or secrets.token_hex(8)

    source = (args.repo / "src").resolve()
    candidate = Candidate(source)
    failed = 0
    try:
        for rule, sentence, scenario, times in RULES:
            problem = None
            for number in range(times):
                rng = random.Random(f"{seed}:{rule}:{number}")
                try:
                    scenario(candidate, rng)
                except Silence as silence:
                    print(f"FAIL  {rule}\n      {silence}")
                    print(f"\nstopped (seed {seed})")
                    return 1
                except Violation as violation:
                    candidate.stop()  # the next rule starts with a new process
                    problem = violation
                    break
                except (TypeError, ValueError, IndexError, KeyError) as error:
                    candidate.stop()
                    problem = f"an answer of the wrong shape ({type(error).__name__})"
                    break
            if problem:
                failed += 1
                print(f"FAIL  {rule}\n      README: {sentence}\n      {problem}")
            else:
                print(f"ok    {rule}")
    finally:
        candidate.stop()
    print(f"\n{failed} of {len(RULES)} rules failed (seed {seed})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
