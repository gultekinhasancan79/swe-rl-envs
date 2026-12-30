# Reference solution

This page gives the task away.

## The six rules

1. **Large jobs are refused.** A job of more than 40 pages never gets into the line.
2. **Rush jobs do not wait for long.** A rush job is given up after 20 seconds and not after 60.
3. **Another team takes longer.** A job of another team than the one printed before it takes 5
   seconds more.
4. **The printer cools down.** After 18 jobs without a pause of 5 seconds it stands still for 20
   seconds before the next one.
5. **A crowd is served by size.** While more than 4 jobs wait, the shortest goes first, rush or not.
6. **Much work makes it impatient later.** Time is cut into periods of 2 minutes. If the jobs that
   were begun in a period have pages for at least 75% of it, jobs are given up after 30 seconds two
   periods later.

`predict.py` is the reference. It is written apart from [`lab/printer.py`](../lab/printer.py) and
agrees with it on every judge window.

## Mistakes that the verifier has to notice

- **A rule is missing.** In 30 of the 40 windows of a group its own rule changes the number of
  printed jobs by at least 6, and in none of the 40 does another rule change it by more than 1. So
  leaving a rule out fails its group.
- **Half the limit** in rule 1.
- **Rush jobs wait as long as others** in rule 2.
- **Every job takes longer** in rule 3.
- **The printer cools down although it paused** in rule 4.
- **The longest job goes first** in rule 5.
- **The delay of rule 6 is missed**: the work of the present period, or of an older one.

[`tests/family.py`](../../../tests/family.py) hands these in and expects a failure in each.

## What it does not notice

A program passes with some details wrong. The task asks for good predictions and not for the wording
of the rules. With the numbers above:

- any limit from 27 to 55 pages in rule 1,
- a pause of 1 to 9 seconds in rule 4,
- a crowd of more than 2, 3 or 5 jobs in rule 5, or a crowd in which rush jobs still go first,
- in rule 6, the time for another team counted as work.

Rule 3 is the one that has to be exact: with 4 seconds in place of 5 its group fails. A single window
can measure it.

The number for the backlog is taken when the printer is free, also if it then cools down first. The
verifier does not ask for that number.
