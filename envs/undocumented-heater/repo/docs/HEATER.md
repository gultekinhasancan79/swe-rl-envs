# The heater's controller

A **window** is a list of up to 200 readings, in time order. Every reading has three fields:

| Field | Values |
| --- | --- |
| `at` | when it was taken, in whole seconds from the start of the window, 0 to 7200 |
| `temp` | the temperature in tenths of a degree, a whole number from -200 to 600; 195 is 19.5 degrees |
| `door` | `true` if the door is open, `false` if it is shut |

## What is written down

- The heater is off at the start of a window.
- The controller decides at every reading whether the heater is on from then until the next one.
- If the heater is off, it goes on at a reading below 19.0 degrees. Otherwise it stays off.
- If the heater is on, it goes off at a reading above 21.0 degrees. Otherwise it stays on.
- The temperatures of a window are given. They do not depend on what the heater does.
- Readings with the same time are handled in the order of the list.
- Every window starts afresh: the controller remembers nothing from earlier windows. The same window always gives the
  same result.

## What is not written down

The controller does **six more things** that change at how many readings the heater is on. We know that
there are six because the old change log counts them, but the descriptions are lost. Each of them is a fixed rule that
fits in two or three sentences. Each depends only on what is in the window: the three fields of the readings, and what
the heater did before.

## The number of readings

After the last reading of a window the controller shows at how many readings of the window the heater was on, counted
after the decision at each reading, and 1 or 0 for whether it is on after the last one.
