"""Command line: ``run``, ``pages`` and ``audit``."""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from itertools import batched
import json
from pathlib import Path
import sys

from . import checkpoint
from .audit import balance
from .desk import Desk
from .errors import TillbookError
from .records import parse_record
from .report import balance_line, json_line, table
from .shops import load_shops


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.command(args)
    except TillbookError as error:
        print(f"tillbook: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        print(f"tillbook: {error.filename}: no such file", file=sys.stderr)
        return 3


def run(args: argparse.Namespace) -> int:
    """Book a journal and print the statements that become due."""
    desk = _desk(args)
    with args.journal.open(encoding="utf-8") as journal:
        lines = (line for line in journal if line.strip())
        try:
            for batch in batched(lines, args.batch_size):
                for statement in desk.receive(parse_record(line) for line in batch):
                    print(json_line(statement))
        finally:
            checkpoint.save(desk, args.checkpoint)
    return 0


def pages(args: argparse.Namespace) -> int:
    """Print the open pages."""
    desk = _desk(args)
    for shop in desk.shops:
        print(shop)
        print(table(desk.open_pages(shop)))
    return 0


def audit(args: argparse.Namespace) -> int:
    """Check that the book holds the same money as the journal."""
    desk = _desk(args)
    book = [json.loads(line) for line in _lines(args.statements)]
    book += [page.as_dict() for shop in desk.shops for page in desk.open_pages(shop)]
    results = balance((parse_record(line) for line in _lines(args.journal)), book)
    for result in results:
        print(balance_line(result))
    return 0 if all(result.difference == 0 for result in results) else 1


def _desk(args: argparse.Namespace) -> Desk:
    shops = load_shops(args.shops)
    if args.checkpoint.exists():
        return checkpoint.load(args.checkpoint, shops)
    return Desk(shops)


def _lines(path: Path) -> Iterator[str]:
    with path.open(encoding="utf-8") as file:
        yield from (line for line in file if line.strip())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tillbook", description=__doc__)
    commands = parser.add_subparsers(required=True)

    def add(name: str, command) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=command.__doc__)
        sub.add_argument("--shops", type=Path, required=True)
        sub.add_argument("--checkpoint", type=Path, required=True)
        sub.set_defaults(command=command)
        return sub

    parser_run = add("run", run)
    parser_run.add_argument("--batch-size", type=int, default=500)
    parser_run.add_argument("journal", type=Path)
    add("pages", pages)
    parser_audit = add("audit", audit)
    parser_audit.add_argument("--statements", type=Path, required=True)
    parser_audit.add_argument("journal", type=Path)
    return parser
