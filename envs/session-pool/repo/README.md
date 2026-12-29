# sessionpool

Our services talk to the warehouse controller over sessions. Opening one takes a
moment, so they are kept and shared between the tasks of a process.

```python
from sessionpool import Pool

pool = Pool(open_session)            # open_session: an async function without arguments

async with pool.session() as session:
    await session.send("MOVE 14 22")

await pool.close()
```

`Pool` works with whatever `open_session` returns. All it needs is an async method
`close()`.

| | |
| --- | --- |
| `await pool.acquire()` | an idle session, or a new one |
| `await pool.release(session, broken=False)` | gives a session back; a broken one is closed |
| `pool.session()` | the two above as a context manager |
| `pool.stats()` | how many sessions are open, idle and lent |
| `await pool.close()` | closes all idle sessions |

A pool belongs to one event loop and takes the time from it. It logs to `sessionpool`.

```
src/sessionpool/pool.py     the pool
src/sessionpool/stats.py    its numbers
src/sessionpool/errors.py   what it raises
src/sessionpool/batch.py    runs many commands over one pool
```

Run the tests with `python -m pytest`. They use a clock that jumps from one event to the
next (`tests/clock.py`), so nothing really waits.
