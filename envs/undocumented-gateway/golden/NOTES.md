# Reference solution

This page gives the task away.

## The five rules

1. **Urgent requests have another price.** Up to 24 KB they cost half, above that double.
2. **Much spending slows the refill.** Once 80 units were spent within 10 seconds, the allowance
   grows by 2 units a second instead of 8, until that sum is down to 30.
3. **Writes are shut out in a rush.** While at least 8 requests came within the last second and at
   least 40% of them were dropped, every write is dropped.
4. **A dominant kind costs double later.** Time is cut into periods of 6 seconds. If one kind made
   up at least 70% of a period with 5 or more requests, it costs double two periods later.
5. **Silence empties the allowance.** After 4 seconds without a request at most 6 units are left.

The health number is the allowance in thirds, from 0 to 3, plus 2 unless rule 2 is active.

`predict.py` is the reference. `other_predict.py` is a second correct solution that keeps the
whole history and asks every rule as a question about it. Both agree with the gateway on every
judge window.

## Mistakes that the verifier has to notice

- **A rule is missing.** In 30 of the 40 windows of a group its own rule changes the count by at
  least 6, and in none of the 40 does another rule change it by more than 1. So leaving a rule out
  fails its group.
- **The delay of rule 4 is missed.** The share of the present period, of the last one or of a
  sliding window explains some windows and not the others.
- **Rule 2 ends too early.** Without the lower limit of 30 the client leaves the slow refill at
  once.
- **Rule 3 is tied to a streak of drops.** It looks alike in windows with nothing but writes.
- **Large urgent requests are taken for cheap ones.**

These and others are in [`tests/gateway_candidates.py`](../../../tests/gateway_candidates.py).
A rule 3 that counts 8 drops instead of 8 requests with 40% dropped passes on purpose: its error
is 0.13 of the documented rules' error, and the task asks for predictions and not for the wording.
