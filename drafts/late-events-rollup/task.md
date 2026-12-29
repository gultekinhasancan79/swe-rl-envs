# FIN-2107 — daily statements do not match the till rolls

Accounting has started to compare our daily statements with the paper rolls from
the tills, and for some shops the two do not agree. They have stopped booking
from our statements until this is sorted out.

What we know so far:

- Shops whose tills are always online are fine. I went through a month of them,
  including the weekend when the clocks changed, and every figure is right.
- The trouble is with shops that hand in sales late. On some days the number of
  sales, the takings, the largest sale and the corrections are off.
- `net` is right on most of those days, so `tillbook audit` is happy and nobody
  noticed for weeks. The audit has been red three times: twice for the ferry
  terminal, whose till had been offline for almost a month, and once for another
  shop on the day of a deploy.
- Replaying a journal does not settle it. The live job books whatever is in the
  queue, up to 500 records at a time, and is restarted with every deploy. My
  replay on the laptop books one record at a time and never stops. For a bad week
  the two give different statements, and neither is what the README says it
  should be.

I put three days of the harbour shop into `tests/fixtures/harbour.jsonl` and
checked them against the roll by hand. The till was offline for part of Monday,
and one of the sales it handed in on Tuesday was cancelled a little later. Booked
one record at a time, Tuesday comes out like this:

```
       day  hours  sales  takings  largest  late  corrections    net
2025-05-13     24      4   140.15    86.00     1       -86.00  54.15
```

It should be 3 sales, 54.15 in takings, 31.50 for the largest, nothing late and
nothing corrected. There is a test for it, and it fails:

```
$ python -m pytest
FAILED tests/test_journal.py::test_statements_for_harbour_match_the_till_roll
```

## What done looks like

The whole suite passes, and the book keeps the rules in `README.md` for whatever
the tills send: the same records in the same order give the same statements and
the same open pages, no matter how they are cut into batches and when the job is
restarted, and those figures are the ones the rules ask for. The three days above
are only an example.

## Ground rules

- **Do not modify anything under `tests/`.** If you think a test asserts the
  wrong thing, say so in your summary and leave it alone.
- Leave `pyproject.toml` as it is, and do not add pytest configuration files.
- Keep the public API: the names, methods and fields listed under "Library" in
  the README, and the command line with its exit codes. The back office imports
  them.
- The rules in the README are what we agreed on with accounting. The code has to
  follow them, not the other way round.
- No new dependencies, and the environment has no network access.
- Fix the cause, not the example.

Leave a short explanation of the root cause in a comment next to your change.
