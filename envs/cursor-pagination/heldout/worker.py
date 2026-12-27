"""Untrusted half of the judge gate: runs inside the candidate process.

It only translates JSON lines into calls. The supervisor serves the pages one
request at a time and keeps the expected results to itself, so nothing here is
worth tampering with: the answers still have to be right.
"""

from __future__ import annotations

import json
import os
import sys


def main() -> None:
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # a stray print() in the candidate must not corrupt a reply
    requests = sys.stdin

    from pagewalk import Page, collect_all

    def reply(message: dict) -> None:
        replies.write(json.dumps(message) + "\n")
        replies.flush()

    def fetch(cursor, page_size):
        reply({"fetch": [cursor, page_size]})
        answer = json.loads(requests.readline())
        if "not_a_page" in answer:
            return answer["not_a_page"]
        return Page(tuple(answer["items"]), answer["next_cursor"])

    for line in iter(requests.readline, ""):
        options = json.loads(line)["collect"]
        try:
            value = collect_all(fetch, **options)
        except Exception as error:
            reply({
                "raised": [cls.__name__ for cls in type(error).__mro__],
                "message": str(error),
            })
        else:
            reply({"returned": value, "type": type(value).__name__})


if __name__ == "__main__":
    main()
