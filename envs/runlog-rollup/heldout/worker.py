"""Untrusted half of the judge gate: runs inside the candidate process.

It only translates JSON lines into calls. The expected results stay with the
supervisor, so nothing here is worth tampering with: the answers still have to
be right. It starts under ``python -I`` and adds the candidate's directory, its
only argument, after its own imports.
"""

from __future__ import annotations

from collections import Counter
import json
import os
import sys


def main() -> None:
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # a stray print() in the candidate must not corrupt a reply

    sys.path.append(sys.argv[1])
    from runlog.records import RunRecord
    from runlog.rollup import accumulate_statuses, build_rollup, summarize_file

    counters: list[Counter] = []

    def handle(counter) -> int:
        """Same object, same number: this is how identity crosses the pipe."""
        for number, known in enumerate(counters):
            if known is counter:
                return number
        counters.append(counter)
        return len(counters) - 1

    def summary(value) -> dict:
        return {
            "path": value.path,
            "record_count": value.record_count,
            "status_counts": dict(value.status_counts),
            "total_duration_ms": value.total_duration_ms,
            "owners": list(value.owners),
        }

    def perform(request: dict) -> dict:
        operation = request["do"]
        if operation == "counter":
            return {"handle": handle(Counter(request["counts"]))}
        if operation == "inspect":
            return {"counts": dict(counters[request["handle"]])}
        if operation == "accumulate":
            records = [
                RunRecord(run_id=f"r-{n}", pipeline="p", status=status,
                          duration_ms=n, owner="o")
                for n, status in enumerate(request["statuses"])
            ]
            if "into" not in request:
                result = accumulate_statuses(iter(records))
            elif request["keyword"]:
                result = accumulate_statuses(records, into=counters[request["into"]])
            else:
                result = accumulate_statuses(records, counters[request["into"]])
            return {"handle": handle(result), "counts": dict(result),
                    "absent": result["absent"]}  # a Counter says 0
        if operation == "summarize":
            value = summarize_file(request["path"])
            answer = summary(value)
            value.status_counts["passed"] = 9999  # must not reach a later call
            return answer
        rollup = build_rollup(request["paths"], strict=request["strict"])
        return {
            "files": [summary(value) for value in rollup.files],
            "record_count": rollup.record_count,
            "status_counts": dict(rollup.status_counts),
            "total_duration_ms": rollup.total_duration_ms,
        }

    for line in iter(sys.stdin.readline, ""):
        try:
            answer = perform(json.loads(line))
        except Exception as error:
            answer = {"raised": type(error).__name__, "message": str(error)}
        replies.write(json.dumps(answer) + "\n")
        replies.flush()


if __name__ == "__main__":
    main()
