"""Generated scenarios for the cursor-pagination judge gate.

Runs in the supervisor. Each scenario invents a backend, and the expected
result follows from how the backend was built, so there is no reference
implementation here for a candidate to borrow. The candidate sees a page only
by asking for it with the right cursor.
"""

from __future__ import annotations

from supervisor import Violation, clip, expect

DEFAULT_PAGE_SIZE = 100
DEFAULT_MAX_PAGES = 1000
ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789-_/=+ é✓"


def token(rng) -> str:
    return "".join(rng.choices(ALPHABET, k=rng.randint(6, 14)))


def items(rng, count: int) -> list[str]:
    """Drawn from a small pool so that duplicates are common."""
    pool = ["", *(token(rng) for _ in range(max(1, count // 2)))]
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
        expect(message["fetch"], [due, options.get("page_size", DEFAULT_PAGE_SIZE)],
               "fetch arguments")
        fetches += 1
        if fetches > max(DEFAULT_MAX_PAGES, options.get("max_pages", 0)) + 50:
            raise Violation("kept fetching without end")
        page, due = backend(due)
        message = worker.ask({"items": page, "next_cursor": due})
    return message, fetches


def expect_error(message: dict, kind: str, text: str) -> None:
    raised, detail = message.get("raised"), message.get("message")
    kinds = {kind, "RuntimeError"} if kind == "PaginationError" else {kind}
    if not isinstance(raised, list) or not kinds <= set(raised) or text not in str(detail):
        raise Violation(f"expected {kind} mentioning {text!r}, got {clip(message)}")


def collects_everything(sizes_for):
    def scenario(worker, rng, sandbox) -> None:
        # Small sizes, sizes real callers use, and the default left unsaid.
        page_size = rng.choice([rng.randint(2, 8), rng.randint(9, 250), DEFAULT_PAGE_SIZE])
        options = {} if page_size == DEFAULT_PAGE_SIZE else {"page_size": page_size}
        chain = build_chain(rng, sizes_for(rng, page_size))
        if rng.random() < 0.3:
            options["max_pages"] = len(chain)  # exactly enough
        message, fetches = walk(worker, chain.__getitem__, options)
        wanted = [item for page, _ in chain.values() for item in page]
        expect(message, {"returned": wanted, "type": "list"}, "collected items")
        expect(fetches, len(chain), "number of fetches")
    return scenario


def mixed(rng, size):
    return [rng.randint(0, size) for _ in range(rng.randint(2, 9))]


def many(rng, size):
    return [rng.randint(0, min(size, 4)) for _ in range(rng.randint(30, 150))]


def full(rng, size):
    return [size] * rng.randint(2, 4)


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
    # The limit lets a candidate that only reports the loop at the end do so.
    message, _ = walk(worker, chain.__getitem__, {"page_size": page_size, "max_pages": 50})
    expect_error(message, "PaginationError", "cursor loop")


def long_cursor_loop(worker, rng, sandbox) -> None:
    """A loop over several pages, which a check for a repeated page misses."""
    chain = build_chain(rng, [rng.randint(0, 3) for _ in range(rng.randint(4, 45))])
    cursors = list(chain)
    chain[cursors[-1]] = (items(rng, 1), cursors[1])
    message, _ = walk(worker, chain.__getitem__, {"page_size": 3, "max_pages": 50})
    expect_error(message, "PaginationError", "cursor loop")


def large_page_size(low: int, high: int):
    def scenario(worker, rng, sandbox) -> None:
        chain = build_chain(rng, [rng.randint(0, 5) for _ in range(rng.randint(2, 6))])
        message, _ = walk(worker, chain.__getitem__, {"page_size": rng.randint(low, high)})
        wanted = [item for page, _ in chain.values() for item in page]
        expect(message, {"returned": wanted, "type": "list"}, "collected items")
    return scenario


def long_empty_run(worker, rng, sandbox) -> None:
    chain = build_chain(rng, [2, *[0] * rng.randint(20, 200), 3])
    message, _ = walk(worker, chain.__getitem__, {"page_size": rng.randint(3, 100)})
    wanted = [item for page, _ in chain.values() for item in page]
    expect(message, {"returned": wanted, "type": "list"}, "collected items")


def longest_walk(worker, rng, sandbox) -> None:
    """Nothing but empty pages up to the last one, and more of them than the default limit.

    Walked twice with the same cursors: no call may remember those of another.
    """
    count = DEFAULT_MAX_PAGES + rng.randint(1, 300)
    chain = build_chain(rng, [2, *[0] * (count - 2), 1])
    wanted = [item for page, _ in chain.values() for item in page]
    for _ in range(2):
        message, _ = walk(worker, chain.__getitem__, {"max_pages": count})
        expect(message, {"returned": wanted, "type": "list"}, "collected items")


def default_limit(worker, rng, sandbox) -> None:
    """The documented default: 1000 pages are fine, and an endless backend stops there."""
    chain = build_chain(rng, [1] * DEFAULT_MAX_PAGES)
    message, _ = walk(worker, chain.__getitem__, {})
    wanted = [item for page, _ in chain.values() for item in page]
    expect(message, {"returned": wanted, "type": "list"}, "collected items")
    serial = iter(range(DEFAULT_MAX_PAGES * 2))
    message, fetches = walk(worker, lambda cursor: (["x"], f"{next(serial)}{token(rng)}"), {})
    expect_error(message, "PaginationError", f"max_pages={DEFAULT_MAX_PAGES}")
    if fetches > DEFAULT_MAX_PAGES:
        raise Violation(f"fetched {fetches} pages with the default max_pages")


def failure_after(pages: tuple[int, int], answer: dict):
    """A page that cannot be had must not look like the end of the data."""
    def scenario(worker, rng, sandbox) -> None:
        message = worker.ask({"collect": {"page_size": 3}})
        for n in range(rng.randint(*pages)):
            if "fetch" not in message:
                raise Violation(f"stopped early: {clip(message)}")
            message = worker.ask({"items": items(rng, rng.randint(1, 3)), "next_cursor": f"{n}{token(rng)}"})
        message = worker.ask(answer)
        if "raised" not in message:
            raise Violation(f"expected an exception, got {clip(message)}")
        if "not_a_page" in answer:
            expect_error(message, "TypeError", "must return Page")
    return scenario


def page_snapshot(worker, rng, sandbox) -> None:
    values, cursor = items(rng, rng.randint(1, 5)), rng.choice([None, token(rng)])
    expect(worker.ask({"snapshot": values, "next_cursor": cursor}),
           {"items": values, "frozen": True, "read_only": True, "next_cursor": cursor}, "Page.from_iterable")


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
    *[("many pages", collects_everything(many))] * 3,
    *[("full pages", collects_everything(full))] * 3,
    *[("short pages", collects_everything(short))] * 5,
    *[("empty pages between", collects_everything(empty_between))] * 4,
    *[("empty first page", collects_everything(empty_first))] * 3,
    *[("empty last page", collects_everything(empty_last))] * 3,
    *[("single page", collects_everything(single))] * 3,
    ("empty string cursor", empty_string_cursor),
    *[("cursor loop", cursor_loop)] * 5,
    *[("cursor loop over several pages", long_cursor_loop)] * 2,
    *[("page limit", page_limit)] * 4,
    ("invalid arguments", bad_arguments),
    ("invalid fetcher result", not_a_page),
    ("page built from an iterable", page_snapshot),
    ("large page size", large_page_size(251, 10_000)),
    ("huge page size", large_page_size(10_001, 10**9)),
    *[("long run of empty pages", long_empty_run)] * 2,
    ("longest walk, twice", longest_walk),
    ("default page limit", default_limit),
    ("no page on a later fetch", failure_after((1, 4), {"not_a_page": None})),
    ("invalid page on a later fetch", failure_after((1, 4), {"not_a_page": ["x"]})),
    ("backend error on the first fetch", failure_after((0, 0), {"backend_error": "backend down"})),
    ("backend error on a later fetch", failure_after((1, 4), {"backend_error": "backend down"})),
    # Again at the end, so that the calls above cannot have left state behind.
    *[("mixed page sizes", collects_everything(mixed))] * 4,
]
