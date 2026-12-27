"""Untrusted half of the judge gate: runs inside the candidate process.

It only translates JSON lines into calls. The supervisor serves the pages one
request at a time and keeps the expected results to itself, so nothing here is
worth tampering with: the answers still have to be right. It starts under
``python -I`` and adds the candidate's directory, its only argument, after its
own imports.
"""

from __future__ import annotations

import json
import os
import sys


def main() -> None:
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # a stray print() in the candidate must not corrupt a reply
    requests = sys.stdin

    sys.path.append(sys.argv[1])
    from pagewalk import Page, PaginationError, collect_all

    # By identity and not by name, as pytest.raises and == do in the test suites.
    kinds = {"PaginationError": PaginationError, "RuntimeError": RuntimeError,
             "ValueError": ValueError, "TypeError": TypeError}

    def reply(message: dict) -> None:
        replies.write(json.dumps(message) + "\n")
        replies.flush()

    def fetch(cursor, page_size):
        reply({"fetch": [cursor, page_size]})
        answer = json.loads(requests.readline())
        if "backend_error" in answer:
            raise ConnectionError(answer["backend_error"])
        if "not_a_page" in answer:
            return answer["not_a_page"]
        return Page(tuple(answer["items"]), answer["next_cursor"])

    for line in iter(requests.readline, ""):
        request = json.loads(line)
        if "snapshot" in request:
            source = list(request["snapshot"])
            page = Page.from_iterable(source, next_cursor=request["next_cursor"])
            source.append("added after the page was built")
            try:
                page.next_cursor = page.next_cursor
                read_only = False
            except AttributeError:  # what a frozen dataclass raises
                read_only = True
            reply({"items": list(page.items), "frozen": isinstance(page.items, tuple)
                   and len(page.items) == len(request["snapshot"]),
                   "read_only": read_only, "next_cursor": page.next_cursor})
            continue
        options = request["collect"]
        try:
            value = collect_all(fetch, **options)
        except Exception as error:
            reply({
                "raised": [name for name, kind in kinds.items() if isinstance(error, kind)],
                "message": "\n".join([str(error), *getattr(error, "__notes__", ())]),
            })
        else:
            reply({"returned": value,
                   "type": "list" if isinstance(value, list) else type(value).__name__})


if __name__ == "__main__":
    main()
