# Reference solution

This page gives the task away.

## The six rules

1. **Large objects are not stored.** Objects of more than 12 KB always miss, and nothing is thrown
   out for them.
2. **Objects expire.** An object goes 12 seconds after it was stored. A hit does not extend that.
3. **A client has a share.** The objects of one client may take up 70% of the cache, 44 KB. If a
   new one does not fit into that, the client's own objects make room, the one that was asked for
   least recently first, even if the cache is not full.
4. **Loyal objects stay.** If the cache is full, an object with at least 3 hits is passed over,
   unless nobody has asked for it for 10 seconds. If every object is loyal, none is
   protected.
5. **The order turns round.** While fewer than 30% of the last 15 requests were hits, the object
   that was asked for most recently makes room, and not the one asked for least recently. Rule 4
   still protects loyal objects, and rule 3 is not affected.
6. **A dominant client is left out later.** Time is cut into periods of 5 seconds. If one client
   made at least 70% of the requests of a period with 8 or more, nothing new is stored for it two
   periods later.

The fill level is the part of the 64 KB that is in use, in quarters, rounded down.

`predict.py` is the reference. It is written apart from [`lab/cache.py`](../lab/cache.py) and
agrees with it on every judge window.

## Mistakes that the verifier has to notice

- **A rule is missing.** In 30 of the 40 windows of a group its own rule changes the count by at
  least 6, and in none of the 40 does another rule change it by more than 1. So leaving a rule out
  fails its group.
- **A hit extends the time** in rule 2.
- **The limit of rule 1 or rule 4 is far off**: half the size, or twice the hits.
- **The order turns after every miss**, or for the whole window, in rule 5.
- **The delay of rule 6 is missed**: the share of the present period, or of an older one.

[`tests/family.py`](../../../tests/family.py) hands these in and expects a failure in each.

## What it does not notice

- Whether a large object pushes others out before it is turned away. The document rules that out
  for objects above 64 KB and says nothing about the others.
- The 10 seconds in rule 4. A program in which loyal objects always stay makes no mistake here, and
  passes most of the generated tasks as well.

The task asks for good predictions and not for the wording of the rules, so such programs may pass.
