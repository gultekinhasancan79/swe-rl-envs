# The print queue

A **window** is a list of up to 200 jobs, in time order. Every job has four fields:

| Field | Values |
| --- | --- |
| `at` | when it comes in, in whole seconds from the start of the window, 0 to 1800 |
| `pages` | how many pages it has, a whole number from 1 to 200 |
| `team` | who sent it: `"red"`, `"blue"` or `"green"` |
| `rush` | `true` or `false`, set by the sender |

## What is written down

- There is one printer. It prints one job at a time, one page a second.
- Jobs that have come in wait in a line. Whenever the printer is free and a job waits, it begins one at once: the rush
  job that came in first, or if there is none, the job that came in first.
- A job that has waited for more than 60 seconds when the printer is free is given up. It is never printed.
- A job that comes in at the second in which the printer gets free is in the line already.
- Jobs that come in at the same second stand in the order of the list.
- When the last job has come in, the printer goes on until no job waits.
- Every window starts afresh, with a free printer and an empty line. The same window always gives the same result.

## What is not written down

The queue does **six more things** that change how many jobs are printed. We know that there are six because the old
change log counts them, but the descriptions are lost. Each of them is a fixed rule that fits in two or three
sentences. Each depends only on what is in the window: the four fields of the jobs, and what became of the jobs
before.

## The backlog

Next to the number of printed jobs the queue shows a number for the backlog. It tells how many jobs wait at the first
moment at which all jobs have come in and the printer is free, the one that it begins then included: 0 for none, 1 for
one to three, 2 for four to nine, 3 for ten or more. Jobs that are given up at that moment do not count.
