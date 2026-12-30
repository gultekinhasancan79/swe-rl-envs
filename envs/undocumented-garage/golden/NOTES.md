# Reference solution

This page gives the task away.

## The six rules

1. **Nobody stays for very long.** A vehicle that wants to stay for more than 300 minutes is turned
   away.
2. **One kind is larger.** A van takes 2 spaces.
3. **The last spaces are for members.** Another vehicle is let in only if 4 spaces stay free.
4. **The way out is narrow.** One vehicle gets out every 2 minutes. The others wait inside, in the
   order in which they want to leave, and keep their spaces.
5. **A space is cleaned after a long stay.** If a vehicle wanted to stay for 150 minutes or more,
   its spaces stay blocked for 20 minutes after it got out.
6. **Too much of one kind needs more room later.** Time is cut into periods of 90 minutes. If at
   least 4 vehicles were let in during a period, and more than 70% of them were of one kind, every
   vehicle of that kind takes 1 space more two periods later.

Rules 2 and 4 to 6 never turn a vehicle away themselves. They change how many spaces are free. The
number of vehicles let in shows them only when the garage is nearly full.

`predict.py` is the reference. It is written apart from [`lab/garage.py`](../lab/garage.py) and
agrees with it on every judge window.

## Mistakes that the verifier has to notice

- **A rule is missing.** In 30 of the 40 windows of a group its own rule changes the number of
  vehicles let in by at least 6. In the other 10 it changes nothing. In none of the 40 does another
  rule change it by more than 1. So leaving a rule out fails its group.
- **Half the longest stay** in rule 1.
- **Every kind takes more spaces** in rule 2.
- **Members do not get the last spaces either** in rule 3.
- **Everybody gets out that much later, and nobody waits for another**, in rule 4.
- **Every space is cleaned** in rule 5.
- **The delay of rule 6 is missed**: the vehicles of the present period, or of an older one. Or
  every kind takes more spaces then.

[`tests/family.py`](../../../tests/family.py) hands these in and expects a failure in each.

A small mistake in one rule should cost only the group of that rule. The windows of the others are
chosen so that the mistakes in `nearly` of [`lab/garage.py`](../lab/garage.py) change them by 1 at
most.

## What it does not notice

A program passes with some details wrong. The task asks for good predictions and not for the wording
of the rules. With the numbers above, and each taken alone:

- a longest stay of 240 to 360 minutes in rule 1,
- whether the spaces kept for members are counted before or after the vehicle has come in, in rule 3,
- in rule 4, another order in which the vehicles get out, a first one that waits as well, or a
  waiting van that holds one space only,
- in rule 5, a long stay that begins at 130 to 160 minutes, 18 to 22 minutes of cleaning, a stay
  that counts the time in which a vehicle waits for its way out, or cleaning that is counted from
  the minute in which it wanted to leave,
- in rule 6, a share of 65% to 75%, a smallest number of 1 to 8 vehicles, or a count of all
  vehicles that arrived and not only of those let in.

Rules 2, 3 and 4 have to be exact: one space or one minute more or less fails their group. A single
window can measure each of them.
