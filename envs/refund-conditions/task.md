# DESK-1180 — refunds do not follow the conditions of carriage

Passengers have started to dispute refunds. Passenger services compared a handful of
statements with section 7 of the conditions of carriage and found amounts that the
conditions do not allow. They stopped after a handful, so nobody can say that the list
is complete.

I turned four of the disputes into tests. They fail today:

```
$ python -m pytest
FAILED tests/test_refund.py::test_exactly_three_days_before
FAILED tests/test_refund.py::test_half_a_cent_goes_to_the_passenger
FAILED tests/test_refund.py::test_harbour_dues_come_back_on_the_last_day
FAILED tests/test_refund.py::test_flexible_ticket_next_to_a_lost_saver_ticket
```

## What done looks like

`refund` follows section 7 in [`docs/CONDITIONS.md`](docs/CONDITIONS.md) for every
booking, not only for these four. The conditions are what passengers agreed to when
they paid, and they decide.

## Ground rules

- Do not modify anything under `tests/` or `docs/`.
- Leave `pyproject.toml` as it is, and do not add pytest configuration files.
- Keep the public API exported from `ferrydesk`, the fields of its classes and the
  layout of the statement. Two other services use them.
- No new dependencies. The environment has no network access.

When you are finished, write a short summary of what was wrong and what you changed.
I will paste it into the ticket.
