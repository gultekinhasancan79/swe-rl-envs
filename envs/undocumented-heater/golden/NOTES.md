# Reference solution

This page gives the task away.

## The six rules

1. **An open door switches the heater off.** Once the door has been open for 60 seconds, counted
   from the first reading with an open door, the heater is off until the door is shut.
2. **A minimum time on.** Once it is on, the heater stays on for at least 240 seconds. Only the
   door ends that earlier.
3. **A fast fall switches it on.** If a reading is at least 1.0 degree colder than one of the last
   90 seconds, the heater goes on, whatever the temperature is.
4. **A jump is not believed at once.** A reading that is 4.0 degrees or more away from the last one
   that was believed counts as that one, unless the reading before it said nearly the same.
5. **A long time on tells later.** Time is cut into periods of 15 minutes. If the heater was on for
   at least 60% of the readings of a period with 5 or more, it goes off 1.2 degrees earlier two
   periods later.
6. **Caution after too much heat.** If it was warmer than 21.3 degrees since the heater was last on,
   it goes on only below 17.4 degrees. Once it is on again, that is forgotten.

`predict.py` is the reference. It is written apart from [`lab/heater.py`](../lab/heater.py) and
agrees with it on every judge window.

## Mistakes that the verifier has to notice

- **A rule is missing.** In 30 of the 40 windows of a group its own rule changes the number of
  readings by at least 6, and in none of the 40 does another rule change it by more than 1. So
  leaving a rule out fails its group.
- **A shut door changes nothing** in rule 1.
- **Half the time** in rule 2.
- **Only two readings in a row are compared** in rule 3.
- **Jumps are never believed** in rule 4, even if they last.
- **The delay of rule 5 is missed**: the share of the present period, or of an older one.
- **Caution after every time on** in rule 6.

[`tests/family.py`](../../../tests/family.py) hands these in and expects a failure in each.

## What it does not notice

- Whether the caution of rule 6 ends again. A program in which it lasts from the first time on
  passes.
- How many readings a period of rule 5 needs. A minimum of 1 or 10 gives the same results as 5.
- How close "nearly the same" is in rule 4. Half a degree passes in place of 4.0 degrees.

The task asks for good predictions and not for the wording of the rules, so such programs may pass.
