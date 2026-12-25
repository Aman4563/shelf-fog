# Alarms, refits and the numbers to watch

All euros on this page are those of a simulated shop. It takes recorded weekly sales for what people
want, and follows [this project's rules](method.md#one-period-in-the-shop) for orders, stock and costs.

**The alarm hardly went off, so this says nothing about refitting on alarms.** From the lowest of three
[starting levels](method.md#the-planners), alarms had the trees learn anew only once in time to change a
cost. The rule asks for two such refits from every start. Nothing ships as a trigger, and `shelffog run`
goes on learning every 13 weeks. That is not because these dates were shown to be enough.

**One of the four numbers behind the alarms was mute, which was found only after the run.** Where all
four were watched together, as the trigger did, `empty` couldn't raise an alarm. A shelf that sold out in
13 of the last 13 weeks reaches 5.471, and the level was 5.472 ([why](#how-often-the-alarms-went-off)).
On 27 March 2023, the last morning that counts, start 1 had 6 of the 7 alarms that it needed for a second
refit. With one more, and all else as it was, the rule would have said that fixed dates are enough.
Nobody can tell from the files whether the mute number cost that alarm.

**All figures and levels on this page are those of commit `2f3e8a1`, and the levels that ship now are
[newer ones](method.md#the-alarm-levels-that-ship), with which `empty` can raise an alarm.** The
comparison was not run again with them.

**No number is shown to be worth watching.** None of the four that were tried was shown to follow the
true extra cost of even one planner from every start. This doesn't rest on the alarms or their levels.

[The rule](method.md#learning-anew-by-the-calendar-or-by-alarms) was pushed on 25 December 2026 at 11:19
UTC. The one run on the comparing year began at 11:33 UTC, from the same commit, `2f3e8a1`. Where nothing
else is said, the numbers here are from [the judge's printout](results/alarms/judge.txt), or counted and
rounded from it.

All of this is about 599 rows of one dataset and one year, 18 April 2022 to 10 April 2023, with a lost
sale at €1. **That year had been played three times before, for other questions.** An interval by product
or by store is the middle 95% when whole products, or whole stores, are drawn again. No interval shows
how another year would differ.

## The judged pair: by alarms, or every 13 weeks

This is what the trees with `floor` under `share` cost when they learn anew by alarms, against the same
trees on the usual dates. [The method](method.md#the-planners) explains these words. With `floor`, a week
that sold out counts with at least what was forecast. `share` moves the order level by how many shelves
emptied, and the start is the level that it begins with.

| Start | By product | By store | Measured | By alarms | Every 13 weeks |
|---|---|---|---|---|---|
| 1 | −3.3% to −0.8% | −4.0% to −1.0% | −2.1% | €45,476.6, 1 refit | €46,469.0, 4 refits |
| 1.5 | −2.2% to +0.2% | −2.8% to −0.1% | −1.1% | €45,598.8, 2 refits | €46,091.2, 4 refits |
| 2 | −1.3% to −0.5% | −1.4% to −0.5% | −0.9% | €47,730.2, 2 refits | €48,175.8, 4 refits |

- **The trigger learned anew too rarely.** It did so on 31 October 2022 from start 1, on 14 November and
  13 March from 1.5, and on 11 July and 6 March from 2. It waits for as many new alarms as 13 quiet weeks
  bring to the rows watched that morning, 8 if that is all 599. On average, 519 could be watched, and it
  learned anew after 6 to 8 new alarms. By their levels, about 26 alarms a year would go off, averaged
  over the three starts. There were 13 to 15. (The dates and these alarms are counted from the result
  files.)
- **That was the likely end, and the rule should have said so.** The levels were set on the three starts
  together. In [that year](results/alarms/alarms.json), 4, 8 and 14 alarms went off from the starts 1,
  1.5 and 2. At this pace, start 1 gets about 10 in the weeks that count, and two refits take 13 or 14.
- **These tables count every refit of the year.** The calendar's fourth, on 10 April 2023, came too late
  to change a cost. So the like-for-like count is 1, 2 and 2 against 3.
- **It would not have shipped anyway.** It was measured to cost 0.9% to 2.1% less, and the rule asks for
  3% from every start.
- **Its lower cost doesn't speak for alarms.** Other dates for the same calendar do as much, as
  [shown below](#the-dates-alone-move-the-cost).

## Refits every 4 weeks

They stand beside the trigger, and no rule judges them. Of their 13 refits, 12 came in time to change a
cost.

| Against | Start | By product | By store | Measured | Every 4 weeks | The other |
|---|---|---|---|---|---|---|
| Every 13 weeks | 1 | −10.2% to −3.9% | −11.1% to −5.5% | −7.3% | €43,090.8, 13 refits | €46,469.0, 4 refits |
| | 1.5 | −3.0% to −0.5% | −3.3% to −1.0% | −1.8% | €45,266.4, 13 refits | €46,091.2, 4 refits |
| | 2 | −2.9% to −1.2% | −2.8% to −1.8% | −2.2% | €47,132.0, 13 refits | €48,175.8, 4 refits |
| By alarms | 1 | −7.5% to −2.8% | −7.8% to −4.4% | −5.2% | €43,090.8, 13 refits | €45,476.6, 1 refit |
| | 1.5 | −1.8% to +0.1% | −1.2% to +0.1% | −0.7% | €45,266.4, 13 refits | €45,598.8, 2 refits |
| | 2 | −1.8% to −0.5% | −1.9% to −0.6% | −1.3% | €47,132.0, 13 refits | €47,730.2, 2 refits |

They were measured to cost less than both from every start, and all intervals against the usual dates lie
below zero. That is worth a rule of its own, written before another year is played. It is not a result yet,
also because of what comes next. [The final test](final-test.md) asks it, on a year of which
[part was seen before](final-test.md#what-was-seen-before). [Its rehearsal](final-test.md#the-rehearsal)
played the comparing year on four calendars. There, learning every 4 weeks was measured at −1.3%, +0.1% and
−1.2% against every 13 weeks, not at the −7.3%, −1.8% and −2.2% above.

## The dates alone move the cost

The usual calendar could have begun 1 to 12 weeks later. Each of these 13 calendars learns anew 4 times
in the year:

| Start | The usual dates | Begun 1 to 12 weeks later | Of the 13, cost more than the trigger | Cost more than every 4 weeks |
|---|---|---|---|---|
| 1 | €46,469.0, 4 refits | −4.4% to +1.0%, €44,407.2 to €46,951.6, 4 refits each | 7 | 13 |
| 1.5 | €46,091.2, 4 refits | −3.7% to +0.6%, €44,363.0 to €46,349.0, 4 refits each | 7 | 8 |
| 2 | €48,175.8, 4 refits | −2.4% to +0.1%, €47,034.6 to €48,239.4, 4 refits each | 6 | 12 |

The usual dates were among the dearer ones: only 2, 4 and 1 of the 13 cost more. But they bring only 3
refits in time to change a cost, and 11 of the 12 others bring 4. (The one that brings 3 too, begun 12
weeks later, costs +0.1%, +0.3% and +0.1%.) Dates matter all the same: those 11 alone spread from −4.4%
to +1.0%, from −3.7% to +0.6% and from −2.4% to −0.1%. So a gain of two points can come from the choice
of the dates, and the intervals by product and by store don't hold this kind of luck. (The last column,
the ranks and the refits in time were counted from the result files after the verdict.)

**A refit at every alarm** is no test of alarms either. It came to 11 to 14 refits, about as many as
every 4 weeks:

| Start | By product | By store | Measured | At every alarm | Every 13 weeks |
|---|---|---|---|---|---|
| 1 | −5.4% to −1.5% | −4.9% to −2.6% | −3.5% | €44,836.0, 14 refits | €46,469.0, 4 refits |
| 1.5 | −3.3% to −1.0% | −3.4% to −1.7% | −2.2% | €45,068.0, 13 refits | €46,091.2, 4 refits |
| 2 | −1.2% to −0.4% | −1.2% to +0.0% | −0.8% | €47,777.6, 11 refits | €48,175.8, 4 refits |

## Which number follows the true extra cost?

The extra cost is what a planner costs more than the same one shown all sales. No shop can know it. These
are rank correlations with it over 50 spans of three weeks: the 95% interval by week, and the measured
value in brackets. **Bold** means that the intervals by product and by store lie above zero too.

| Planner | Start | `sales` | `in-stock` | `empty` | `censored` | Plain score, not judged |
|---|---|---|---|---|---|---|
| `trees/none` | 1 | −0.40 to +0.25 (−0.08) | −0.40 to +0.65 (+0.17) | −0.92 to +0.53 (−0.47) | −0.73 to +0.40 (−0.24) | −0.61 to +0.96 (+0.54) |
| `trees/none` | 1.5 | −0.22 to +0.99 (+0.83) | −0.42 to +0.82 (+0.34) | −0.92 to +0.06 (−0.65) | −0.23 to +0.60 (+0.23) | −0.14 to +1.00 (+0.92) |
| `trees/none` | 2 | −0.02 to +0.97 (+0.76) | −0.94 to +0.27 (−0.63) | −0.94 to +0.07 (−0.67) | −0.10 to +0.57 (+0.27) | −0.07 to +0.99 (+0.86) |
| `trees/floor` | 1 | −0.27 to +0.96 (+0.69) | −0.88 to +0.39 (−0.45) | −0.92 to +0.09 (−0.63) | −0.19 to +0.36 (+0.09) | **+0.08 to +1.00 (+0.91)** |
| `trees/floor` | 1.5 | −0.21 to +0.87 (+0.50) | −0.89 to +0.36 (−0.49) | −0.82 to +0.37 (−0.37) | −0.14 to +0.55 (+0.24) | −0.45 to +0.98 (+0.69) |
| `trees/floor` | 2 | −0.56 to +0.65 (+0.08) | −0.84 to +0.32 (−0.41) | −0.91 to +0.08 (−0.62) | −0.24 to +0.70 (+0.30) | −0.19 to +0.92 (+0.60) |
| `average/none` | 1 | −0.70 to +0.40 (−0.22) | **+0.17 to +0.88 (+0.65)** | **+0.02 to +0.89 (+0.62)** | **+0.06 to +0.83 (+0.56)** | −0.85 to +0.14 (−0.51) |
| `average/none` | 1.5 | −0.25 to +0.74 (+0.33) | −0.14 to +0.72 (+0.37) | −0.30 to +0.71 (+0.28) | **+0.18 to +0.86 (+0.63)** | −0.57 to +0.49 (−0.06) |
| `average/none` | 2 | −0.23 to +0.81 (+0.41) | −0.53 to +0.57 (+0.03) | −0.57 to +0.67 (+0.08) | −0.16 to +0.75 (+0.38) | −0.55 to +0.77 (+0.20) |
| `average/floor` | 1 | −0.26 to +0.72 (+0.31) | −0.41 to +0.62 (+0.14) | −0.43 to +0.65 (+0.16) | **+0.13 to +0.82 (+0.56)** | −0.44 to +0.63 (+0.14) |
| `average/floor` | 1.5 | −0.13 to +0.79 (+0.43) | −0.53 to +0.55 (+0.01) | −0.58 to +0.58 (+0.01) | −0.00 to +0.78 (+0.48) | −0.36 to +0.74 (+0.27) |
| `average/floor` | 2 | −0.42 to +0.68 (+0.19) | −0.62 to +0.59 (−0.02) | −0.73 to +0.52 (−0.17) | −0.13 to +0.71 (+0.36) | −0.36 to +0.79 (+0.34) |

By the rule, a number follows a planner's extra cost only if it does so from every start. **None of the
four does that for any planner.**

- `sales`, the error that most shops report, follows from no start of any planner.
- `censored` follows in 3 of the 6 runs of the moving average, `in-stock` and `empty` in 1 each. In the 6
  runs of the trees, none of the four does. (The plain score does in one of them, but isn't judged.)
  There are 48 links, so one of them could well pass by luck alone.
- **For the trees, `empty` pointed the wrong way.** Their extra cost was measured higher when fewer
  shelves emptied, in all 6 runs. By product and by store, the intervals of these links lie below zero.
  By week, they reach above it. It fits how these trees lose money: in all 6 runs, holding more goods
  made up at least 74% of their extra cost, counted from the result files. An empty shelf can't show
  that.
- "Not shown" doesn't mean that there is no link. The 50 spans are worth between 5 and 50 separate weeks,
  and for half of the 48 links of the four numbers it is 12 or fewer.

### The plain score is a trap

It reads a sold-out week as "at least this many" and looks better when it is lower. In all 12 runs, it
was measured lower when more shelves were empty, with correlations of −0.59 to −0.88. The interval by
week lies below zero in 4 of them.

For these trees it would have looked like a good number: +0.54 to +0.92 with their extra cost. But full
shelves raise that score, and full shelves are what these trees lose money on. The moving average with
`none` from start 1 lost sales instead. There the plain score was measured at −0.51, so it looked better
in the weeks that cost more. (The interval by week reaches +0.14.)

## How often the alarms went off

These are alarms per 100 watched rows and year. The levels allowed 5 on the tuning year.

| Watched | Trees, 1 | 1.5 | 2 | Moving average, 1 | 1.5 | 2 |
|---|---|---|---|---|---|---|
| `sales` | 1.9 | 2.3 | 2.5 | 5.0 | 5.6 | 4.2 |
| `in-stock` | 2.5 | 3.1 | 3.5 | 6.0 | 6.0 | 5.4 |
| `empty` | 0.8 | 1.0 | 1.5 | 1.7 | 1.3 | 0.4 |
| `censored` | 2.5 | 2.9 | 2.3 | 3.5 | 3.1 | 3.3 |
| All four together, `empty` mute | 2.9 | 2.9 | 2.9 | 5.0 | 5.4 | 4.4 |

All planners here use `floor`, on the usual dates. Fewer of the trees' alarms went off than the levels
allow. On 12 made-up shops with levels of their own, it had been 2.9 to 9.1.

**Why `empty` was mute among the four.** It counts weeks, so it can take only a few values. In the tuning
year, the highest one, 13 sold-out weeks of 13, already came up more often than each number may go off
when four are watched. So the level ended just above it: at 5.472 where 5.471 is the most for the trees,
and at 5.562 where 5.561 is the most for the moving average. Watched alone, `empty` may raise more
alarms, and there its level could be reached. All other levels could be reached too.
[A test](../tests/unit/test_monitor.py) now asks this for each side of each number that ships.

## SIMULATED changes

Here, a computer changed the recorded sales from a drawn week on. **Thinned** means that each unit stays
with a chance of 70%, and **raised** that each brings another one with a chance of 30%. This happens in
all rows at once. There are 150 draws of each kind, and they decide nothing.

- **After a simulated change, the trigger learned anew later than the calendar**: after 10.3 to 17.4
  weeks on average, not 7.2.
- **A simulated change of 30% in the whole shop is hardly noticed.** It adds alarms in fewer than 1 of
  100 rows, also when a number is watched alone. In some cases fewer rows raise one than without it.

<details>
<summary><b>SIMULATED: what the weeks after a change cost</b></summary>

All are compared with refits every 13 weeks. Costs, refits and the weeks to the next refit are averages
over the draws, counted from the change on. Where no refit followed, the weeks to the end of the year
count.

**SIMULATED, thinned:**

| Way | Start | By draw | By product | By store | Measured | Cost | Refits | Weeks to the next |
|---|---|---|---|---|---|---|---|---|
| Every 13 weeks | 1 | | | | | €25,660.5 | 3.4 | 7.2 |
| | 1.5 | | | | | €25,931.3 | 3.4 | 7.2 |
| | 2 | | | | | €24,750.1 | 3.4 | 7.2 |
| By alarms | 1 | −0.7% to −0.2% | −0.9% to +0.0% | −1.2% to +0.1% | −0.4% | €25,547.7 | 1.3 | 15.6 |
| | 1.5 | −0.6% to +0.1% | −0.9% to +0.5% | −0.9% to +0.1% | −0.3% | €25,863.4 | 1.9 | 10.3 |
| | 2 | +0.4% to +0.8% | +0.0% to +0.9% | +0.3% to +1.2% | +0.6% | €24,887.8 | 1.5 | 14.3 |
| Every 4 weeks | 1 | +0.4% to +1.0% | −0.2% to +1.7% | +0.2% to +1.0% | +0.7% | €25,837.0 | 9.9 | 2.7 |
| | 1.5 | +0.6% to +1.6% | −0.1% to +2.5% | +0.7% to +1.3% | +1.1% | €26,213.6 | 9.9 | 2.7 |
| | 2 | −0.2% to +0.2% | −0.6% to +0.5% | −0.8% to +0.5% | −0.0% | €24,744.3 | 9.9 | 2.7 |
| At every alarm | 1 | −0.4% to +0.2% | −0.8% to +0.5% | −0.5% to +0.4% | −0.1% | €25,632.8 | 8.0 | 5.9 |
| | 1.5 | +0.7% to +1.5% | +0.2% to +1.9% | +0.8% to +1.4% | +1.1% | €26,220.8 | 9.1 | 4.4 |
| | 2 | −0.2% to +0.3% | −0.4% to +0.5% | −0.3% to +0.2% | +0.0% | €24,755.1 | 9.1 | 4.0 |

**SIMULATED, raised:**

| Way | Start | By draw | By product | By store | Measured | Cost | Refits | Weeks to the next |
|---|---|---|---|---|---|---|---|---|
| Every 13 weeks | 1 | | | | | €53,349.5 | 3.4 | 7.2 |
| | 1.5 | | | | | €50,887.2 | 3.4 | 7.2 |
| | 2 | | | | | €49,961.7 | 3.4 | 7.2 |
| By alarms | 1 | −0.5% to +0.1% | −1.0% to +0.7% | −1.5% to +0.5% | −0.2% | €53,228.7 | 2.9 | 12.6 |
| | 1.5 | −1.7% to −1.1% | −2.5% to −0.0% | −3.6% to −0.4% | −1.4% | €50,188.7 | 2.3 | 10.6 |
| | 2 | −1.5% to −1.3% | −2.3% to −0.3% | −2.9% to −0.6% | −1.4% | €49,261.1 | 1.4 | 17.4 |
| Every 4 weeks | 1 | −5.9% to −5.0% | −7.7% to −2.7% | −8.0% to −4.5% | −5.5% | €50,430.8 | 9.9 | 2.7 |
| | 1.5 | −4.1% to −3.4% | −5.6% to −1.6% | −6.1% to −2.8% | −3.7% | €48,979.0 | 9.9 | 2.7 |
| | 2 | −0.4% to −0.3% | −0.7% to +0.1% | −0.9% to +0.4% | −0.3% | €49,789.7 | 9.9 | 2.7 |
| At every alarm | 1 | −4.1% to −3.0% | −5.2% to −1.5% | −5.3% to −2.7% | −3.5% | €51,469.3 | 13.3 | 4.1 |
| | 1.5 | −3.4% to −2.7% | −4.3% to −1.4% | −4.4% to −2.4% | −3.0% | €49,359.4 | 11.9 | 4.6 |
| | 2 | −0.8% to −0.6% | −1.4% to −0.1% | −1.3% to +0.3% | −0.7% | €49,621.0 | 9.5 | 4.1 |

- From the starts 1 and 1.5, refits every 4 weeks were measured 5.5% and 3.7% cheaper after a rise, and
  0.7% and 1.1% dearer after a fall. From start 2 there was little between them.
- By draw, the widest interval is 1.1 points wide. So 150 draws were enough for about half a point to
  either side.

</details>

<details>
<summary><b>SIMULATED: which rows raise an alarm, and what it suspects</b></summary>

These are watched rows with an alarm within 13 weeks of the change, beyond those that would have had one
without it. All four numbers are watched together, with `empty` mute. Right are the alarms that suspect a
fall after thinning and a rise after raising, out of all alarms in the 150 draws.

| Change | Forecasts | Start | By draw | By product | By store | Measured | Their share of the units sold | The same without the change | Right suspicions |
|---|---|---|---|---|---|---|---|---|---|
| Thinned | Trees | 1 | +0.0% to +0.1% | −0.3% to +0.3% | −0.1% to +0.3% | +0.0% | 0.6% | 5.8% | 249 of 381 |
| | | 1.5 | +0.3% to +0.4% | +0.1% to +0.5% | +0.2% to +0.6% | +0.3% | 0.4% | 0.6% | 328 of 539 |
| | | 2 | +0.3% to +0.3% | +0.1% to +0.5% | +0.2% to +0.6% | +0.3% | 0.4% | 0.3% | 308 of 511 |
| | Moving average | 1 | +0.3% to +0.4% | +0.1% to +0.8% | +0.2% to +0.7% | +0.4% | 3.9% | 1.2% | 562 of 740 |
| | | 1.5 | +0.3% to +0.4% | +0.2% to +0.7% | +0.3% to +0.7% | +0.4% | 4.4% | 2.4% | 681 of 832 |
| | | 2 | +0.8% to +0.9% | +0.4% to +1.3% | +0.6% to +1.3% | +0.8% | 10.3% | 3.8% | 859 of 1224 |
| Raised | Trees | 1 | +0.3% to +0.4% | +0.0% to +0.9% | +0.0% to +0.8% | +0.3% | 15.6% | 5.8% | 123 of 601 |
| | | 1.5 | +0.3% to +0.3% | +0.0% to +0.7% | +0.0% to +0.4% | +0.3% | 9.8% | 0.6% | 4 of 525 |
| | | 2 | +0.0% to +0.1% | −0.0% to +0.1% | +0.0% to +0.1% | +0.0% | 1.0% | 0.3% | 0 of 334 |
| | Moving average | 1 | −0.0% to +0.0% | −0.1% to +0.1% | −0.2% to +0.1% | +0.0% | 3.4% | 1.2% | 57 of 472 |
| | | 1.5 | −0.2% to −0.2% | −0.5% to +0.0% | −0.6% to −0.0% | −0.2% | 1.2% | 2.4% | 36 of 393 |
| | | 2 | −0.3% to −0.3% | −0.8% to +0.0% | −0.9% to +0.0% | −0.3% | 1.0% | 3.8% | 6 of 397 |

- **What the alarm suspects says little.** After a fall, "demand fell" is right, but almost the same
  share of alarms says so without one. After a rise, hardly any alarm says that demand rose. Most of the
  trees' alarms say that the shelf hides demand. That isn't wrong, because more shelves empty then. (With
  `empty` mute, only `censored` and `sales` could say so.) Most of the moving average's say that demand
  fell.

**SIMULATED: what these alarms suspect**, and in brackets what they suspect in the same weeks without the
change. The right suspicion is in bold. These shares are over all three starts, and were counted from the
result files after the verdict:

| Change | Forecasts | Demand fell | Demand rose | The shelf hides demand |
|---|---|---|---|---|
| Thinned | Trees | **62%** (59%) | 0% (2%) | 38% (39%) |
| | Moving average | **75%** (71%) | 2% (8%) | 23% (21%) |
| Raised | Trees | 39% (59%) | **9%** (2%) | 52% (39%) |
| | Moving average | 63% (71%) | **8%** (8%) | 29% (21%) |

</details>

## What this doesn't show

- **That alarms are useless.** These looked at each row by itself, with levels that let few go off and
  one number of four mute. And the trigger waited for six to eight of them. Other alarms may do better.
- **That fixed dates are enough,** or that refits every 4 weeks are better. The one couldn't be judged,
  and the other wasn't.
- **What an alarm can't see.** All four numbers come from the shop's own log and forecasts. So they can't
  know what people wanted at an empty shelf. A forecast that has learned from low sales agrees with them,
  and nothing goes off. (With the [newer levels](method.md#the-alarm-levels-that-ship), `empty` does, but
  after 18 sold-out weeks in a row at the earliest, or 21 with the moving average.) Most single rows sell
  so little that chance hides a change. And no alarm here looks at the whole shop at once.
- **What `censored` can't see.** It never reads a sold-out week as a forecast that was too high, because
  it puts in what the forecast itself expects behind that week. On made-up rows that sell out in 9 of 10
  weeks, a forecast of three times the demand even looks a little better than the right one.
- **What the real shelves hid.** Recorded sales stand in for demand.

## Where the numbers come from

- The run took one free machine 97 minutes. [Its record](results/alarms/comparing-year.json) names the
  commit, the machine, the libraries and the hash of all 363 result files. They take up 44 MB and aren't
  in this repository. To make them again, push commit `2f3e8a1` to a branch `runs/refits-<name>`. The
  judge, `eval/gate_trigger.py`, knows them by these hashes. So it still takes them, although the code and
  the levels have changed. Judge a run that is made again with the code of that commit: each file also
  names its processor, so on another one it gets a new hash, which today's judge doesn't know.
- What refits every 13 weeks cost was known from an earlier run. This one gave the same to the last digit
  from all three starts.
- [The alarm levels](results/alarms/alarms.json) are from the tuning year alone. That step ran before the
  rule was written. It was repeated with the final code, at commit `2f3e8a1`, and gave the same files.
  `src/shelffog/settings.json` holds them there.
  [Its record](results/alarms/tuning-year.json) names the commit `9533d52…-changed`, because this step
  itself writes the levels into `settings.json`.
- All numbers are worked out from the VN2 sales, published by SupChains under CC BY 4.0
  ([terms](DATA_TERMS.md)).
