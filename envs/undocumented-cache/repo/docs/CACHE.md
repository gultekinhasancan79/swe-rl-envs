# The cache

A **window** is a list of up to 200 requests, in time order. Every request has four fields:

| Field | Values |
| --- | --- |
| `at` | when it arrives, in whole milliseconds from the start of the window, 0 to 60000 |
| `key` | the object that is asked for, a whole number from 0 to 9999 |
| `kb` | the size of the object in whole kilobytes, 1 to 128 |
| `client` | who asks: `"web"`, `"app"` or `"jobs"` |

Within a window an object always has the same size and the same client.

## What is written down

- The cache holds up to 64 KB of objects. It is empty at the start of a window.
- A request is a hit if the cache holds the object. Otherwise it is a miss, and the object is fetched from the store
  and kept in the cache.
- If there is not enough room for a new object, objects are thrown out until there is, the one that was asked for
  least recently first. An object of more than 64 KB is not kept, and nothing is thrown out for it.
- Fetching takes no time: a request for the same object a moment later is a hit.
- Requests that arrive in the same millisecond are handled in the order of the list.
- Every window starts afresh: the cache remembers nothing from earlier windows. The same window always gives the same
  result.

## What is not written down

The cache does **six more things** that change how many requests are hits. We know that there are six because
the old change log counts them, but the descriptions are lost. Each of them is a fixed rule that fits in two or three
sentences. Each depends only on what is in the window: the four fields of the requests, and what became of the
requests before.

## The fill level

After the last request of a window the cache shows how full it is: 0 below a quarter, 1 from a quarter, 2 from a half,
3 from three quarters, and 4 if it holds exactly 64 KB.
