# The final test

One year of the weekly sales was kept back: 17 April 2023 to 8 April 2024. The planners of this repository
play it once, by [a rule](../eval/final.yaml) that was written before. This page explains that rule. **They
have not played it yet.** [Part of the year was seen before](#what-was-seen-before), so whatever comes out
will carry this label:

> Exploratory. Part of this year was seen while the project was designed, and no second dataset has
> confirmed it.

## What is asked

In the middle stands one planner: the trees with `floor`, tuned by `share`, which learn anew every 13
weeks. [The method](method.md#the-planners) explains these words. Questions 2 to 5 each change one thing
about it. Question 1 asks about the trees themselves.

| | Question | Compared | On the comparing year |
|---|---|---|---|
| 1 | Does believing the record cost money? | The trees with `none`, against the same trees shown all sales, a yardstick | +63.2%, +23.0%, +16.6% |
| 2 | Does the simple repair pay? | The middle, against the same trees with `none` | −30.9%, −13.2%, −4.5% |
| 3 | Are trees worth it? | The middle, against the moving average with `floor` | +1.8%, +1.8%, +5.6% |
| 4 | Does learning anew every 4 weeks pay? | The middle, but every 4 weeks, against the middle | −7.3%, −1.8%, −2.2% |
| 5 | Does tuning by a replay of the shop's own log pay? | The middle, but tuned by `replay`, against the middle | −11.3%, −12.1%, −11.7% |

**Why these five.** The last column was known when they were chosen. It is what the one planner cost more
than the other from 18 April 2022 to 10 April 2023, from the starting levels 1, 1.5 and 2. A year that had a
part in choosing a question can't answer it, so another one is asked. `replay` was cheaper there, but
`share` stays in the middle, because it has been the judge since before any of these costs were known.

## What was seen before

An early private trial, before this repository existed, played moving averages there: all four views, at
fixed order levels, with a simpler program without a season, from April 2022 on. Its costs were read, also
those of each view's cheapest level in that very year, and so were its forecast errors, so what a dashboard
would pick for the moving average was seen too. An average over 26 weeks was compared there with one over
13, and plain facts about the year's sales were read. Ours uses 26, chosen on the tuning year. No trees and
no tuner ever ran on that year. How small a difference one such year can show was worked out there as well,
and the bar of 3% was set after that.

So one side of question 3, the moving average, was partly seen, at fixed levels and by a simpler program.

## How it is judged

- **The weeks.** Each planner begins on 12 April 2021, and its stock is never restarted. The 52 weeks from
  17 April 2023 to 8 April 2024 are scored, with a lost sale at €1.
- **Four calendars.** On the comparing year, [the dates alone](alarms.md#the-dates-alone-move-the-cost)
  moved a cost by up to 4.4%. So each planner is played four times from each starting level. After the same
  first year, all that it does at intervals, learning anew and moving its level, comes 0, 3, 6 or 9 weeks
  later. For things done every 4 weeks these are all four possible calendars, and for those done every 13
  weeks four of thirteen. Costs are averaged over the four, and planners compared on the same calendar.
- **Luck.** Whole products are drawn again 4,000 times, and so are whole stores. The p of a question is
  two-sided, and the largest of its six, from three levels and two kinds of draws. Holm's method holds the
  five questions together at 5%.
- **A difference is claimed** only if Holm's method says so, if at least 3% were measured from every level,
  and if all twelve pairs of a level and a calendar have the same sign. Everything else is "not shown", with
  all its numbers. **That never means "makes no difference"**, above all for question 1.
- **What we will say** stands [in the rule](../eval/final.yaml), a sentence for each outcome of each
  question: believing the record cost money or did not, the trees were worth it or were not, and the repair,
  learning every 4 weeks and the replay each paid or did not, or it is not shown.
  [The judge](../eval/gate_final.py) puts the numbers in and changes no word.
- **Why believing the record costs money**, if it does, is asked [as before](method.md#how-damage-is-judged):
  extra holding cost and lost sales apart, and the same trees at fixed levels.
- **Printed beside and never claimed:** questions 1 to 3 with the other two tuners, 1 and 2 for the moving
  average, marked as seen before, what the repair takes away of the damage, each calendar, what a dashboard
  would pick, dead rows, and all five if nobody had wanted anything in weeks marked as out of stock.

## What it can't show

- **Other shops and other years.** This is one retailer and one year. The shelves are simulated, and
  recorded sales stand in for demand, so what the real shelves hid stays hidden.
- **Small differences.** A true difference of exactly 3% can be claimed at most about half the time: it is
  measured below 3% as often as above.
- **The competition.** Its eight weeks after 8 April 2024 are not part of this test.

## One door

[`eval/final.py`](../eval/final.py) is the only way to that year. It opens for a commit of `main` with
nothing else in the checkout, for this rule and the code that it names by a digest, and only if there is no
trace of an earlier run. A second run takes a reason, and then both results are shown. A rehearsal by the
same commands plays the comparing year once more. That year is known, so it finds nothing new.

**Changes of the rule** before it was merged, each with its reason:

- 26 December 2026, after a first rehearsal. The last part of the judge's printout says how small a
  difference can be seen. It gave the smaller chance of two directions as the largest possible one, and left
  out the twelve signs. Now it gives both directions and counts the signs. So the rule names another digest.
  No question, limit or sentence changed, and none of the five answers.
