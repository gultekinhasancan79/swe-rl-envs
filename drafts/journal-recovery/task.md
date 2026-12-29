# QUE-417 — jobs vanish, or run a second time, one restart late

Six spools have lost work since we started compacting every night. The customer
side is being sorted out by hand; this ticket is about `jobspool`.

What we know:

- It takes two restarts. After the first one everything looks right: the old
  jobs are there, new ones are accepted, workers claim and complete them. After
  the next one, work from in between is missing. Jobs that were submitted are
  gone, and jobs that were completed are back in the queue and run again.
- Spools that are never compacted are not affected.
- Five of the six are low-traffic spools. They had been compacted at night and
  were restarted in the morning, before anything new had come in.
- The sixth, `mailout`, is busy and runs with `batch=50`. The OOM killer took
  the process down during the nightly compaction. It came up again and looked
  fine. After the restart following that one, the first few dozen operations
  since the kill were missing. Everything later that day was there.
- On one of the small spools I looked before the next compaction ran: the
  `submit` lines of the missing jobs are in the journal, and their checksums
  are fine.
- Support has a case where the id of a job from last month opens somebody
  else's document. Same spool, so probably related.

I added a test for the small spools. It fails:

```
$ python -m pytest
FAILED tests/test_restart.py::test_jobs_submitted_after_an_idle_night_survive
```

I have none for `mailout`.

## What done looks like

The whole suite passes, and what the README lists under "What a spool promises"
is true for every spool, wherever it was stopped or killed.

The fixed version will be installed over the spools that are out there now. They
are in whatever state the current version has left them in, and some of those
processes were killed too. There is no migration step: the next thing that
happens to such a directory is that the new version opens it. Spools that have
already lost records are restored by hand and are not your concern.

## Ground rules

- Do not modify anything under `tests/`. If you think a test asserts the wrong
  thing, say so in your summary and leave it alone.
- Leave `pyproject.toml` as it is, and do not add pytest configuration files.
- Keep the public API: everything exported from `jobspool`, and the command
  line.
- No new dependencies, and the environment has no network access.
- Fix the cause, not the symptom.

Leave a short explanation of the root cause in a comment next to your change.
