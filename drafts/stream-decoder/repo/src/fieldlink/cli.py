"""Command line: replay a capture against a fresh session.

    python -m fieldlink replay site.capture --topic 'boiler/*' --topic door/events

prints what the gateway makes of every read, which is usually the quickest way
to find out what happened on a connection.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from .capture import CaptureError, load_capture
from .deframer import Deframer
from .frames import describe
from .limits import Limits
from .messages import Message
from .router import Router
from .session import Session

EXIT_OK = 0
EXIT_BAD_CAPTURE = 2
EXIT_NO_FILE = 3
EXIT_CLOSED = 4


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fieldlink")
    commands = parser.add_subparsers(dest="command", required=True)

    replay = commands.add_parser("replay", help="feed a capture to a new session")
    replay.add_argument("capture")
    replay.add_argument("--topic", action="append", default=[], metavar="TOPIC",
                        help="a topic to accept; may be given more than once")
    defaults = Limits()
    for name in ("max_frame", "max_message", "max_open", "window"):
        replay.add_argument(f"--{name.replace('_', '-')}", type=int,
                            default=getattr(defaults, name), metavar="N")
    return parser


def replay(args: argparse.Namespace) -> int:
    limits = Limits(args.max_frame, args.max_message, args.max_open, args.window)
    reads = load_capture(args.capture)

    # Our own replies go through a deframer too, so they print like any frame.
    replies = Deframer(limits.max_frame)

    def show_message(message: Message) -> None:
        print(f"  message #{message.channel} {message.topic}: {message.text}")

    def show_reply(data: bytes) -> None:
        for frame in replies.feed(data):
            print(f"  reply   {describe(frame)}")

    router = Router()
    for topic in args.topic:
        router.register(topic, show_message)
    session = Session(router, show_reply, limits)
    for number, data in enumerate(reads, start=1):
        print(f"read {number}, {len(data)} bytes")
        session.receive(data)
    return EXIT_CLOSED if session.closed else EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return replay(args)
    except FileNotFoundError as error:
        print(f"fieldlink: no such file: {error.filename}", file=sys.stderr)
        return EXIT_NO_FILE
    except CaptureError as error:
        print(f"fieldlink: {error}", file=sys.stderr)
        return EXIT_BAD_CAPTURE
