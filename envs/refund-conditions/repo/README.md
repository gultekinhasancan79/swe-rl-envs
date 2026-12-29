# ferrydesk

Works out what a passenger gets back for a cancelled ferry booking. The booking desk
and the self-service page both call it.

```python
from datetime import datetime
from ferrydesk import Booking, Ticket, refund, statement

booking = Booking(
    reference="KX4410",
    departure=datetime.fromisoformat("2026-07-18T08:30:00+02:00"),
    tickets=(Ticket("Ada Holm", "standard", fare=8900, dues=450),),
)
result = refund(booking, datetime.fromisoformat("2026-07-10T12:00:00+02:00"))
print(statement(result))
```

- All amounts are whole cents.
- `refund(booking, cancelled_at, by_company=False)` returns a `Refund`: one
  `TicketRefund` for each ticket, in the order of the booking, and the
  administration charge.
- `statement(refund)` renders the text that goes into the e-mail to the passenger.

The rules are section 7 of [the conditions of carriage](docs/CONDITIONS.md).

```
src/ferrydesk/models.py      bookings and tickets
src/ferrydesk/notice.py      the share of a fare that is refunded
src/ferrydesk/refund.py      the refund for a booking
src/ferrydesk/statement.py   the text for the passenger
```

Run the tests with `python -m pytest`.
