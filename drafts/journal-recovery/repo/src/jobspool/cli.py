"""Command line entry point for ``jobspool``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Sequence

from .errors import SpoolError
from .inspection import inspect
from .spool import Spool

EXIT_OK = 0
EXIT_BAD_SPOOL = 1
EXIT_MISSING = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jobspool", description="Look after a spool directory."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    look = commands.add_parser("inspect", help="print the state of a spool as JSON")
    look.add_argument("directory")
    look.add_argument("--jobs", action="store_true", help="list unfinished jobs too")

    shrink = commands.add_parser("compact", help="compact a spool that is not in use")
    shrink.add_argument("directory")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not os.path.isdir(args.directory):
        print(f"jobspool: no such spool: {args.directory}", file=sys.stderr)
        return EXIT_MISSING
    try:
        if args.command == "inspect":
            report = inspect(args.directory, jobs=args.jobs)
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            with Spool(args.directory) as spool:
                print(f"{spool.compact()} segment(s) deleted")
    except SpoolError as exc:
        print(f"jobspool: {exc}", file=sys.stderr)
        return EXIT_BAD_SPOOL
    return EXIT_OK
