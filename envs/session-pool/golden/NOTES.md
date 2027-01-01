# Reference solution — WMS-644

## Design

- Every decision is made in a method that does not wait: lending, taking back, closing,
  serving the line. No task can be cancelled in the middle of one.
- Opening and closing run in tasks that belong to the pool. A caller that is cancelled or
  runs out of time leaves without breaking them off.
- A caller in line is a future. If the caller goes away after its future has got a
  session, the session is taken back as if it had not been lent (`_leave`).
- A session counts from the start of its opening to the end of its closing, so four
  numbers make up `open`: being opened, idle, lent, being closed.

`other_pool.py` is a second correct solution. It keeps a list of slots with states and
applies the rules in one method until nothing is left to do. The verifier accepts both.

## Mistakes that the verifier has to notice

- **The session is lost with its caller.** `acquire` is cancelled between the moment at
  which the session was set aside and the next turn of the caller's task.
- **`release` can be cut off.** The closing of a broken session runs inside `release`
  without protection, and its place never becomes free.
- **Closing sessions do not count.** The replacement is opened while the controller still
  has the old one.
- **A failed opening wakes nobody.** The place is free again, but the line stands still.
- **An unclaimed session is thrown away.** The caller gave up during the opening, and the
  new session is closed instead of going to the next one.
- **Nothing is taken for a session.** `release(None)` returns silently, because a lookup that
  finds nothing gives `None` as well.

These and nine others are in
[`tests/adversarial_candidates.py`](../../../tests/adversarial_candidates.py).
