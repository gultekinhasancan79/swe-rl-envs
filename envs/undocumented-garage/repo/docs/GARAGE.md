# The garage

A **window** is a list of up to 200 vehicles, in the order in which they arrive. Every vehicle has four fields:

| Field | Values |
| --- | --- |
| `at` | when it arrives, in whole minutes from the start of the window, 0 to 1440 |
| `stay` | how many minutes it wants to stay, a whole number from 1 to 720 |
| `kind` | `"car"`, `"van"` or `"bike"` |
| `member` | `true` or `false` |

## What is written down

- There are 20 spaces. A vehicle takes one of them.
- A vehicle that arrives is let in at once if a space is free. If not, it is turned away and does not come back.
- A vehicle that has been let in leaves `stay` minutes after its arrival. For a vehicle that arrives in that very
  minute the space is free already.
- Vehicles that arrive in the same minute are dealt with in the order of the list.
- Every window starts with an empty garage. The same window always gives the same result.

## What is not written down

The garage does **six more things** that change how many vehicles are let in. We know that there are six because the
old change log counts them, but the descriptions are lost. Each of them is a fixed rule that fits in two or three
sentences. Each depends only on what is in the window: the four fields of the vehicles, and what became of the
vehicles before. Where one of them applies, it can overrule what is written above.

## The level

Next to the number of vehicles that were let in the garage shows a number for how full it is. It tells how many spaces
are not free right after the last vehicle of the window has been let in or turned away: 0 for up to four, 1 for five to
nine, 2 for ten to fourteen, 3 for fifteen or more.
