"""Untrusted half of the judge gate: runs inside the candidate process.

It only translates JSON lines into calls. The expected results stay with the
supervisor, so nothing here is worth tampering with: the answers still have to
be right. It starts under ``python -I`` and adds the candidate's directory, its
only argument, after its own imports.
"""

from __future__ import annotations

from datetime import datetime
import json
import os
import sys


def main() -> None:
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # a stray print() in the candidate must not corrupt a reply

    sys.path.append(sys.argv[1])
    from ferrydesk import Booking, Ticket, refund, statement

    def perform(request: dict) -> dict:
        booking = Booking(
            reference=request["reference"],
            departure=datetime.fromisoformat(request["departure"]),
            tickets=tuple(Ticket(name, kind, fare=fare, dues=dues)
                          for name, kind, fare, dues in request["tickets"]),
        )
        # Callers leave the option out unless the company cancelled.
        options = {"by_company": True} if request["by_company"] else {}
        result = refund(booking, datetime.fromisoformat(request["cancelled_at"]), **options)
        return {
            "reference": result.reference,
            "tickets": [[ticket.name, ticket.fare, ticket.dues] for ticket in result.tickets],
            "charge": result.charge,
            "fares": result.fares,
            "dues": result.dues,
            "total": result.total,
            "statement": statement(result),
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
