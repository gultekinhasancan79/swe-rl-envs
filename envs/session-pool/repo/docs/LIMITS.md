# Limits for the pool

The warehouse controller will soon accept only a fixed number of sessions per service
and punish everyone who goes over it. This is how the pool has to behave from then on.
Nothing of it is built yet.

```python
pool = Pool(open_session, size=8, max_uses=None, max_idle=None)

session = await pool.acquire(timeout=None, urgent=False)
await pool.release(session, broken=False)
async with pool.session(timeout=None, urgent=False) as session: ...
pool.resize(12)
pool.stats()
await pool.close(grace=None)
```

The arguments of `Pool` after `open_session`, and all arguments of `acquire`, `session`
and `close`, can be given by name. All times are in seconds on the clock of the event loop.

A session **exists** from the moment its opening starts until its closing has ended. In
between it is being opened, idle, lent, or being closed.

"At once" below means at the same time on the clock of the loop: whatever is due happens
before the clock moves on.

## Rules

1. **Size.** No opening starts while `size` or more sessions exist. So there are never
   more than `size`, except for a while after rule 13 has lowered it.
2. **Serving a caller.** `acquire` lends the idle session that came back last. If none is
   idle, a new one is opened. If rule 1 forbids that, the caller waits in line.
3. **The line.** First come, first served. An urgent caller stands in front of all callers
   that are not urgent, and behind the urgent ones that came earlier.
4. **Nobody waits for nothing.** A session that comes back goes to the first caller in line
   at once. When a place becomes free, a new session is opened at once for the first caller
   in line. That caller has left the line: it waits for this session and gets no other.
5. **Openings are not broken off.** If the caller has gone by the time its session is open,
   the session is treated like one that comes back.
6. **Failed openings.** An error from `open_session` is raised by the `acquire` that the
   session was being opened for, unchanged. If that caller has gone, nobody gets it. The
   place is free again.
7. **Timeout.** `acquire` raises `PoolTimeout`, a `PoolError`, when `timeout` seconds have
   gone by since the call, no matter whether the caller is in line or its session is being
   opened. A timeout that is not greater than 0 is a `ValueError`.
8. **Coming back.** `release` makes a session idle or hands it to the next caller. A broken
   session is closed instead, and so is one that has been lent `max_uses` times. `release`
   returns when that is done, for a session that is closed when its closing has ended.
   Releasing something that is not lent is a `ValueError`.
9. **Idle sessions.** One that has been idle for `max_idle` seconds is closed at that moment.
10. **Cancellation.** A task can be cancelled at any moment, also while it is in `acquire`,
    `release` or `close`. That never costs the pool a session or a place. If a session was
    already meant for a cancelled `acquire`, it goes on as if it had not been lent. What
    `release` and `close` have to do gets done all the same.
11. **Failed closings.** An error from the `close()` of a session is logged and goes no
    further. The session no longer exists.
12. **Shutdown.** With the call of `close`, the pool is closed: `acquire` raises
    `PoolClosed`, also in all callers that are in line or wait for an opening, at once.
    Idle sessions are closed at once and all at the same time, the lent ones when they come back,
    and one that is being opened as soon as it is open. With `grace`, sessions that are still
    lent after that many seconds are closed without waiting any longer; releasing one of
    them later does nothing. `close` returns when no session exists any more. Further
    calls wait for the same moment, and their `grace` is ignored.
13. **Resizing.** `resize` changes `size`; less than 1 is a `ValueError`. New places are
    used at once (rule 4). A pool has a surplus while more than `size` sessions exist that
    are not being closed. During a surplus, idle sessions are closed at once, the one that
    has been idle longest first, and a session that comes back is closed instead of being
    handed on.
14. **Numbers.** `stats()` has the fields `open` (sessions that exist), `idle`, `lent` and
    `waiting` (callers in line, without those whose session is being opened).
