# The final test

One year of the weekly sales was kept back: 17 April 2023 to 8 April 2024. The planners of this repository
play it once, by [a rule](../eval/final.yaml) that was written before. This page explains that rule. **They
have not played it yet.** [Part of the year was seen before](#what-was-seen-before), so every result will say:

> Exploratory. Part of this year was seen while the project was designed, and no second dataset has confirmed it.

## What is asked

In the middle stands one planner: the trees with `floor`, tuned by `share`, which learn anew every 13
weeks. [The method](method.md#the-planners) explains these words. Questions 2 to 5 each change one thing
about it. Question 1 asks about the trees themselves.

| | Question | Compared | Known before | Rehearsed |
|---|---|---|---|---|
| 1 | Does believing the record cost money? | The trees with `none`, against the same trees shown all sales, a yardstick | +63.2%, +23.0%, +16.6% | +53.5%, +15.1%, +18.4% |
| 2 | Does the simple repair pay? | The middle, against the same trees with `none` | −30.9%, −13.2%, −4.5% | −29.5%, −9.1%, −8.3% |
| 3 | Are trees worth it? | The middle, against the moving average with `floor` | +1.8%, +1.8%, +5.6% | −1.2%, +0.4%, +4.6% |
| 4 | Does learning anew every 4 weeks pay? | The middle, but every 4 weeks, against the middle | −7.3%, −1.8%, −2.2% | −1.3%, +0.1%, −1.2% |
| 5 | Does tuning by a replay of the shop's own log pay? | The middle, but tuned by `replay`, against the middle | −11.3%, −12.1%, −11.7% | −8.9%, −9.8%, −9.6% |

**Why these five.** The numbers are what the one planner cost more than the other on the comparing year, 18
April 2022 to 10 April 2023, from the starting levels 1, 1.5 and 2: as known when the questions were chosen,
and as [rehearsed](#the-rehearsal). A year that had a part in choosing a question can't answer it, so another
one is asked. `replay` was cheaper there, but `share` stays in the middle, because it has been the judge since
before any of these costs were known.

## What was seen before

An early private trial, before this repository existed, played moving averages there: all four views, at
fixed order levels, with a simpler program without a season, from April 2022 on. Its costs were read, also
those of each view's cheapest level in that very year, and so were its forecast errors, so what a dashboard
would pick for the moving average was seen too. One of the four was shown all sales, so for the moving
average the answers to questions 1 and 2 were seen there, at fixed levels. An average over 26 weeks was
compared there with one over 13, and plain facts about the year's sales were read. Ours uses 26, chosen on
the tuning year. No trees and no tuner ever ran on that year. How small a difference one such year can show
was worked out there as well, and the bar of 3% was set after that. So one side of question 3, the moving
average, was partly seen, at fixed levels and by a simpler program.

## How it is judged

- **The weeks.** Each planner begins on 12 April 2021, and its stock is never restarted. The 52 weeks from
  17 April 2023 to 8 April 2024 are scored, with a lost sale at €1.
- **Four calendars.** [The dates alone](alarms.md#the-dates-alone-move-the-cost) can move a cost. So each
  planner is played four times from each level. After the same first year, all that it does at intervals,
  learning anew and moving its level, comes 0, 3, 6 or 9 weeks later. So trees that learn every 13 weeks do it
  in week 52, counted from 0, and next in week 65, 55, 58 or 61. For things done every 4 weeks these are all
  possible calendars, for those done every 13 weeks four of 13. Costs are averaged over the four, and planners
  compared on the same calendar.
- **Luck.** Whole products and whole stores are drawn again, 4,000 times each. A p is twice the share of draws
  on the smaller side of zero, with one draw added above and below the line, and that of a question is the
  largest of its six: three levels, two kinds of draws. Holm's method holds the five together at 5%.
- **A difference is claimed** only if Holm's method says so, if at least 3% were measured from every level,
  and if all twelve pairs of a level and a calendar have the same sign. Everything else is "not shown", with
  all its numbers. **That never means "makes no difference"**, above all for question 1.
- **What we will say** stands [in the rule](../eval/final.yaml), a sentence for each outcome of each
  question. [The judge](../eval/gate_final.py) puts the numbers in and changes no word.
- **Why believing the record costs money**, if it does, is asked [as before](method.md#how-damage-is-judged):
  extra holding cost and lost sales apart, and the same trees at fixed levels, where "surely more" means that
  both 95% intervals, by product and by store, lie above zero.
- **Printed beside and never claimed:** questions 1 to 3 with the other two tuners, 1 and 2 for the moving
  average, marked as seen before, what the repair takes away of the damage, each calendar, what a dashboard
  would pick, dead rows, and all five if nobody had wanted anything in weeks marked as out of stock.

## The rehearsal

On 25 December 2026 the same commands played the comparing year twice more, from the branch of this rule.
That year was known, so [the printout](results/rehearsal/judge.txt) holds no finding. All 68 runs that had
been published before came out the same in every row, on two kinds of processors. The dates alone moved the
cost of the planner in the middle by −7.3% to +2.9%, that of the moving average with `floor` by −2.7% to
+2.5%, and others by up to 15.6%. On four calendars, little is left of what question 4 had shown on one.

## What it can't show

- **Other shops and other years.** This is one retailer and one year. The shelves are simulated, and
  recorded sales stand in for demand, so what the real shelves hid stays hidden.
- **Small differences.** A true difference of exactly 3% can be claimed at most about half the time: it is
  measured below 3% as often as above. In years as noisy as the comparing one, 3% would seldom be claimed,
  5% in less than half of them (for question 4 it depends on how the calendars fall), and 10% in about half
  of them or more, but for question 1 in less than a fifth.
- **The competition.** Its eight weeks after 8 April 2024 are not part of this test.

## One door

[`eval/final.py`](../eval/final.py) is the only way to that year, and [a check](../scripts/check_wall.py) refuses
the plain ways around it in `src/`, `eval/`, `scripts/` and `tests/`. It opens only for a run on GitHub that
everybody can see, of a commit of `main` with nothing else in the checkout, for this rule and the code that it
names by a digest, and if there is no trace of an earlier run. A second run takes a reason, and then both
results are shown. If the answers differ, nothing is claimed for that question. If something was repaired in
between, each run is judged by the judge of its own commit, and both printouts are published. They are made by
`eval/final.py judge`, which refuses every commit but the one that played.

**Changes of the rule** before it was merged, each with its reason, while the year stayed closed:
- 25 December 2026, between two rehearsals. The judge's last section, how small a difference can be seen, had
  given the smaller chance of two directions as the largest and left out the twelve signs. Now it gives both
  and counts the signs. No question, limit or sentence changed, and no answer.
- 25 and 26 December 2026, after a review. The rule blamed the tuner if nothing was shown at fixed levels,
  and two other causes said more than was measured. With any typed reason, the door opened for a run that
  nobody can see. After a repair, the judge would have asked for an untrue sentence. All of this is mended.
