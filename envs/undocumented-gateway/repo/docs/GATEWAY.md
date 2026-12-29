# The gateway

A **window** is a list of up to 200 requests from one client, in time order. Every request has four fields:

| Field | Values |
| --- | --- |
| `at` | when it arrives, in whole milliseconds from the start of the window, 0 to 60000 |
| `kind` | `"read"`, `"write"` or `"list"` |
| `kb` | size in whole kilobytes, 0 to 256 |
| `urgent` | `true` or `false`, set by the client |

## What is written down

- A client has an allowance. It starts a window with 20 units, which is also the most it can have.
- The allowance grows by 8 units a second, evenly, one thousandth of a unit at a time.
- A request costs 1 unit, and 1 more for every full 16 KB: 0 to 15 KB cost 1 unit, 16 to 31 KB cost 2, and so on.
- A request gets through if the allowance covers its cost, and the cost is taken off. Otherwise it is dropped and
  nothing is taken off.
- Requests that arrive in the same millisecond are handled in the order of the list.
- Every window starts afresh: the gateway remembers nothing from earlier windows. The same window always gives the same
  result.

## What is not written down

The gateway does **five more things** that change how many requests get through. We know that there are five because
the old change log counts them, but the descriptions are lost. Each of them is a fixed rule that fits in two or three
sentences. Each depends only on what is in the window: the four fields of the requests, and what became of the
requests before.

## The health number

After the last request of a window the gateway shows a health number from 0 (bad) to 5 (good). More than one thing
goes into it.
