"""Generated scenarios for the cursor-pagination judge gate.

Runs in the supervisor. Each scenario invents a backend, and the expected
result follows from how the backend was built, so there is no reference
implementation here for a candidate to borrow. The candidate sees a page only
by asking for it with the right cursor.
"""

from __future__ import annotations

from supervisor import Violation, clip, expect

ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789-_/=+ é✓"


def token(rng) -> str:
    return "".join(rng.choices(ALPHABET, k=rng.randint(6, 14)))


def items(rng, count: int) -> list[str]:
    """Drawn from a small pool so that duplicates are common."""
    pool = [token(rng) for _ in range(max(1, count // 2))]
    return [rng.choice(pool) for _ in range(count)]


def build_chain(rng, sizes: list[int]) -> dict:
    """``{cursor: (items, next_cursor)}`` for a backend with pages of ``sizes``."""
    cursors = [None, *(f"{n}{token(rng)}" for n in range(1, len(sizes))), None]
    return {cursors[n]: (items(rng, size), cursors[n + 1])
            for n, size in enumerate(sizes)}


def walk(worker, backend, options: dict) -> tuple[dict, int]:
    """Serve one ``collect_all`` call; return its outcome and the fetch count."""
    message = worker.ask({"collect": options})
    due, fetches = None, 0
    while "fetch" in message:
        expect(message["fetch"], [due, options["page_size"]], "fetch arguments")
        fetches += 1
        if fetches > 200:
            raise Violation("kept fetching without end")
        page, due = backend(due)
        message = worker.ask({"items": page, "next_cursor": due})
    return message, fetches


def expect_error(message: dict, kind: str, text: str) -> None:
    raised, detail = message.get("raised"), message.get("message")
    if not isinstance(raised, list) or kind not in raised or text not in str(detail):
        raise Violation(f"expected {kind} mentioning {text!r}, got {clip(message)}")


def collects_everything(sizes_for):
    def scenario(worker, rng, sandbox) -> None:
        page_size = rng.randint(2, 8)
        chain = build_chain(rng, sizes_for(rng, page_size))
        message, fetches = walk(worker, chain.__getitem__, {"page_size": page_size})
        wanted = [item for page, _ in chain.values() for item in page]
        expect(message, {"returned": wanted, "type": "list"}, "collected items")
        expect(fetches, len(chain), "number of fetches")
    return scenario


def mixed(rng, size):
    return [rng.randint(0, size) for _ in range(rng.randint(2, 9))]


def full(rng, size):
    return [size] * rng.randint(2, 6)


def short(rng, size):
    return [rng.randint(1, size - 1) for _ in range(rng.randint(2, 6))]


def empty_between(rng, size):
    return [size, *[0] * rng.randint(1, 4), rng.randint(1, size)]


def empty_first(rng, size):
    return [0, rng.randint(1, size), 0, rng.randint(1, size)]


def empty_last(rng, size):
    return [size, rng.randint(1, size), 0]


def single(rng, size):
    return [rng.randint(0, size)]


def empty_string_cursor(worker, rng, sandbox) -> None:
    first, second = items(rng, 1), items(rng, 2)
    backend = {None: (first, ""), "": (second, None)}
    message, _ = walk(worker, backend.__getitem__, {"page_size": rng.randint(3, 9)})
    expect(message, {"returned": first + second, "type": "list"}, "collected items")


def cursor_loop(worker, rng, sandbox) -> None:
    page_size = rng.randint(2, 6)
    chain = build_chain(rng, [rng.randint(0, page_size) for _ in range(rng.randint(2, 6))])
    last = list(chain)[-1]
    target = rng.choice([cursor for cursor in chain if cursor is not None])
    chain[last] = (chain[last][0], target)
    message, _ = walk(worker, chain.__getitem__, {"page_size": page_size})
    expect_error(message, "PaginationError", "cursor loop")


def page_limit(worker, rng, sandbox) -> None:
    page_size, limit = rng.randint(2, 6), rng.randint(1, 6)
    serial = iter(range(1000))

    def endless(cursor):
        return items(rng, rng.randint(0, page_size)), f"{next(serial)}{token(rng)}"

    message, fetches = walk(worker, endless, {"page_size": page_size, "max_pages": limit})
    expect_error(message, "PaginationError", f"max_pages={limit}")
    if fetches > limit:
        raise Violation(f"fetched {fetches} pages with max_pages={limit}")


def bad_arguments(worker, rng, sandbox) -> None:
    good, bad = rng.randint(1, 9), -rng.randint(0, 9)
    for options, name in (({"page_size": bad}, "page_size"),
                          ({"page_size": good, "max_pages": bad}, "max_pages")):
        expect_error(worker.ask({"collect": options}), "ValueError", name)


def not_a_page(worker, rng, sandbox) -> None:
    message = worker.ask({"collect": {"page_size": 3}})
    expect(message, {"fetch": [None, 3]}, "first fetch")
    expect_error(worker.ask({"not_a_page": items(rng, 3)}), "TypeError", "must return Page")


SCENARIOS = [
    *[("mixed page sizes", collects_everything(mixed))] * 12,
    *[("full pages", collects_everything(full))] * 3,
    *[("short pages", collects_everything(short))] * 5,
    *[("empty pages between", collects_everything(empty_between))] * 4,
    *[("empty first page", collects_everything(empty_first))] * 3,
    *[("empty last page", collects_everything(empty_last))] * 3,
    *[("single page", collects_everything(single))] * 3,
    ("empty string cursor", empty_string_cursor),
    *[("cursor loop", cursor_loop)] * 6,
    *[("page limit", page_limit)] * 4,
    ("invalid arguments", bad_arguments),
    ("invalid fetcher result", not_a_page),
    # Again at the end, so that the calls above cannot have left state behind.
    *[("mixed page sizes", collects_everything(mixed))] * 4,
]
