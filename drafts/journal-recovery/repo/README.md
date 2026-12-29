# jobspool

A job queue for one process, kept in a directory. No server, no database: the
notifier, the invoice renderer and the mail-out each have a spool of their own
on local disk.

```python
from jobspool import Spool

with Spool("/var/spool/invoices") as spool:
    spool.submit({"invoice": 4711})

    lease = spool.claim("worker-1", lease_for=60)
    try:
        render(lease.payload)
    except RenderError as exc:
        spool.fail(lease, str(exc), retry_in=30)
    else:
        spool.complete(lease)
```

`claim` hands out the oldest job that is ready, or returns `None`. A job whose
lease has run out is ready again. `fail` puts a job back until it has had
`max_attempts` claims; after that it is `dead` and stays in the spool until
somebody calls `retry` or `cancel`. `complete` and `cancel` remove a job.

```
python -m jobspool inspect [--jobs] DIR     state as JSON
python -m jobspool compact DIR              compact a spool that is not in use
```

## What a spool promises

Other teams build on these. They hold for as long as the directory exists, over
any number of restarts and compactions.

1. **What was acknowledged stays.** When a method returns, its record is in the
   journal. With `Spool(..., batch=N)` records are written N at a time, so a
   kill may cost the newest N - 1 records. It never costs an older record while
   a newer one is kept. `sync()`, `compact()` and `close()` leave nothing
   waiting.
2. **Nothing counts twice.** `attempts` is the number of claims the job has
   had. A finished job is gone and does not come back.
3. **Ids and lease numbers only ever grow.** A job id is never given to a second
   job, not even when the first one was finished and compacted away long ago:
   the renderer files its output under the id. The same goes for lease numbers.
   A lease is still good after a restart, and a worker that comes back with one
   that was replaced gets `StaleLease`. Only an id that was lost together with
   its unwritten batch may turn up again. There can be holes in the sequence.
4. **A kill is always survivable.** The process may be killed at any moment, in
   the middle of a compaction as well. The spool opens again without help.
5. **Missing data is an error.** When records that are needed to rebuild the
   queue are not there, opening raises `JournalGap`. A damaged line raises
   `JournalCorrupt`, except for an incomplete last line, which is what a kill
   leaves behind. A spool is never opened with part of its records left out.
6. **`inspect` only looks.** It changes nothing in the directory, so it can be
   pointed at a spool that is in use.
7. **Old directories keep working.** A spool written by any 1.x version opens as
   it is in every later 1.x version.

## On disk

```
journal-000000000001.log
journal-000000001001.log
snapshot
```

Every operation that changes the queue adds one record to the journal, one line
per record. Records are numbered 1, 2, 3, ... and a record's number is its
*position*. The position is not written into the line. The file name says which
position the first line has, and the lines after it count on from there. A job's
id is the position of its `submit` record, a lease's number is the position of
its `claim` record.

A segment that has reached `segment_records` lines is left alone and the next
record starts a new file.

`snapshot` is a single line with the state of the whole queue and the position
of the last record that went into it. Compaction writes a new snapshot and
deletes the segments it replaces. Without `compact_every` a spool is compacted
only when somebody calls `compact()`.

A line is the CRC-32 of the body as eight hex digits, a space, the body as
compact JSON with sorted keys, and a newline:

```
da31215d {"job":17,"op":"done"}
```

## Layout

| Path                         | What it does                               |
| ---------------------------- | ------------------------------------------ |
| `src/jobspool/spool.py`      | `Spool` and `Lease`, the public interface  |
| `src/jobspool/state.py`      | The queue in memory                        |
| `src/jobspool/journal.py`    | Reading, extending and trimming the journal |
| `src/jobspool/segments.py`   | Segment files                              |
| `src/jobspool/snapshot.py`   | The snapshot file                          |
| `src/jobspool/compaction.py` | Snapshot, then trim                        |
| `src/jobspool/recovery.py`   | From disk back to a queue                  |
| `src/jobspool/inspection.py` | `inspect`                                  |
| `src/jobspool/cli.py`        | Command line                               |

## Tests

```
PYTHONPATH=src python -m pytest
```
