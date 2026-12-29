# tillbook

Keeps the daily takings of every shop up to date while the tills report.

Tills send their sales over whatever line the shop has. Most arrive within
seconds, some hours later, and a till that was offline hands in a week at once.
Sales are also corrected and cancelled after the fact. Accounting wants one
statement per shop and trading day all the same, and wants it once.

## Records

One JSON object per line, one line per version of a sale. Amounts are in cents.

```json
{"shop": "harbour", "sale": "h-1041", "rev": 1, "at": "2025-03-28T09:14:02Z", "amount": 1250}
{"shop": "harbour", "sale": "h-1041", "rev": 2, "at": "2025-03-28T09:14:02Z", "amount": 1150}
{"shop": "harbour", "sale": "h-1041", "rev": 3, "at": "2025-03-28T09:14:02Z", "void": true}
```

- `at` is the time of the sale, also in a void. A correction can change the
  amount, the time, or both.
- The version with the highest `rev` is the one that stands. Versions can arrive
  twice or in the wrong order. One that does not have a higher `rev` than the
  version we already know is ignored: it has no effect on anything.
- A void cancels the sale. If it overtakes the sale it cancels, the sale is
  ignored when it comes in.

## The book

Every shop has a book with one page per trading day.

1. **Trading day.** Midnight to midnight on the clock in the shop. That is 23 or
   25 hours when the clocks change.
2. **Watermark.** The latest `at` booked for the shop so far, minus
   `grace_hours`. It never moves back. A record is booked first and moves the
   watermark afterwards.
3. **Closing.** A day is open until the watermark reaches its end. At that moment
   it is closed and its page is issued as a statement. Every day gets exactly one
   statement, in order, also when nothing was sold, starting with the day the
   watermark is in after the first record of the shop. A statement is final.
4. **Putting a sale on a page.** A sale goes on the page of its own day if that
   day is open, and otherwise on the page of the oldest open day, where it counts
   as `late`.
5. **Changing a sale.** The old version is taken off and the new one, unless it
   is a void, is put on a page according to rule 4. If the page that the old
   version is on is still open, the old version leaves that page without a trace.
   If that page has been issued, the old amount is subtracted from `corrections`
   on the page of the oldest open day.
6. **Batches.** Records are handed over in batches of any size. That is a matter
   of throughput: where a batch ends has no influence on any figure.
7. **Restarts.** A desk that has been loaded from a checkpoint carries on as if
   it had never been stopped.
8. **Refused records.** An unreadable record or one for an unknown shop stops the
   batch with an error. The records in front of it are booked, the ones behind it
   are not. Statements that had become due by then are not lost: they come with
   the next batch.
9. **Memory.** A sale can be changed until `keep_days` more days have been closed
   after the day whose page it is on. Then the register forgets it, so that it
   does not grow for ever. The tills do not send changes later than that.

A page and a statement have these figures:

| Figure        | Meaning                                                       |
| ------------- | ------------------------------------------------------------- |
| `hours`       | length of the trading day                                     |
| `sales`       | number of sales on the page                                   |
| `takings`     | sum of their amounts                                          |
| `largest`     | the largest of these amounts, 0 if there are no sales         |
| `late`        | how many of these sales belong to an earlier day              |
| `corrections` | amounts taken back from statements already issued, 0 or less  |
| `net`         | `takings` + `corrections`                                     |

## Usage

```
python -m tillbook run   --shops shops.json --checkpoint state.json journal.jsonl >> statements.jsonl
python -m tillbook pages --shops shops.json --checkpoint state.json
python -m tillbook audit --shops shops.json --checkpoint state.json --statements statements.jsonl journal.jsonl
```

`run` books a journal in batches (`--batch-size`, 500 by default), prints the
statements that become due and saves the checkpoint, also when it stops at a
refused record. `pages` prints the open pages. `audit` goes back to the journal
and checks that the `net` of all statements and open pages adds up to the sales
that stand.

Exit codes: `0` ok, `1` the audit found a difference, `2` refused record or bad
settings, `3` missing file.

`shops.json` has one entry per shop:

```json
{"harbour": {"zone": "Europe/Berlin", "grace_hours": 6, "keep_days": 14}}
```

## Library

```python
from tillbook import Desk, Record, Shop, Statement, load, parse_record, save

desk = Desk([Shop("harbour", "Europe/Berlin", grace_hours=6, keep_days=14)])
statements = desk.receive(records)   # list of Statement, takes any iterable of Record
desk.open_pages("harbour")           # one Statement per open day: the oldest, and on to the last with sales
desk.registered("harbour")           # number of sales in the register
save(desk, "state.json")
desk = load("state.json", shops)
```

The back office imports these names, the fields of `Record`, `Shop` and
`Statement`, and `UnknownShop` and `BadRecord`. The inside of a checkpoint is our
own business. It is read by the version that wrote it, and a new version starts
from the journal.

## Layout

| Path                         | What it does                                 |
| ---------------------------- | -------------------------------------------- |
| `src/tillbook/records.py`    | Parsing and validation of records            |
| `src/tillbook/shops.py`      | Shop settings                                |
| `src/tillbook/tradingday.py` | Local days and their length                  |
| `src/tillbook/watermark.py`  | How far a shop has reported                  |
| `src/tillbook/register.py`   | Latest version of every sale                 |
| `src/tillbook/pages.py`      | Pages and statements                         |
| `src/tillbook/book.py`       | The book of one shop                         |
| `src/tillbook/desk.py`       | All shops                                    |
| `src/tillbook/checkpoint.py` | Saving and loading                           |
| `src/tillbook/audit.py`      | Balance check against the journal            |
| `src/tillbook/report.py`     | Text output                                  |
| `src/tillbook/cli.py`        | Command line and exit codes                  |

## Tests

```
PYTHONPATH=src python -m pytest
```
