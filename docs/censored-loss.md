# A training loss that knows what an empty shelf means

Written on 24 December 2026, before the new trees had run on the real sales. The rule and its numbers
haven't changed since. The [result of the first run](#result-of-the-first-run) was added below it on the
same day: **with the settings of the older trees, the new loss is not shown to help.** A
[second and last run](#a-second-and-last-run) follows, with one change and the same rule.

Two descriptions were corrected before that result was opened. What the two kinds of trees see of an emptied week was
corrected after the step on the tuning year. That the judged pair differs in three things, and not in two,
was added when the cells of the validation year were there and nobody had opened them.

## The question

A shelf that emptied says "at least this many were wanted". The view `floor` replaces such a week by
the forecast that was in force then, and the trees learn from it as if it were a fact. A loss can use
the mark itself instead. Is that worth having beside `floor`?

## What is compared

| | `trees` with `floor` | `count-trees` with `censored` |
|---|---|---|
| Columns and settings of the trees | the same | the same |
| An emptied week among the inputs | the forecast of that time, if higher | its sales, without a mark |
| Loss | Tweedie, on the total of three weeks | negative binomial, on each of the three weeks |
| A week that left goods on the shelf, in the loss | its sales | the chance of exactly its sales, P(D = x) |
| An emptied week, in the loss | the forecast of that time, if higher | the chance of that many or more, P(D ≥ x) |

The negative binomial has mean *m* and variance *m* + spread × *m*². The three weeks of a total share
one mean. The code is in `src/shelffog/loss.py`, and the tests check the loss and its gradient against
plain sums. For an emptied week the trees don't step by the true second derivative, but by the one that
the full demand would have on average. It is larger, so these steps are shorter.

**Each week is judged by itself.** The simpler rule would call the whole total "at least" as soon as
one of its weeks ended empty. It overshoots, because it forgets which week was cut off. On made-up
sales, where the true mean is known and 40% of the weeks end empty:

| Made-up sales | Believing the record | Week by week | Whole total "at least" |
|---|---|---|---|
| Stock drawn apart from demand, spread 0.1 to 2 | −17% to −58% | −1% to +1% | +15% to +37% |
| Stock carried over, spread 0.5 and 1 | −29%, −41% | +0.4%, +1.3% | +8%, +11% |

These figures hold when the spread is right. With half of it the mean comes out up to 29% too low,
and with twice as much up to 90% too high. So the spread matters, and it is one number for all rows.

## What is fitted, and with which settings

- **Trees:** 100 rounds, 15 leaves, rate 0.0367, at least 50 examples in a leaf, 86% of the columns,
  L2 of 1, learned anew every 13 weeks. These settings were chosen earlier, on the tuning year, for the
  Tweedie loss. The new trees take them as they are, which favours the older ones.
- **Spread:** one of 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.65, 0.8, 1, 1.25, 1.6, 2, 2.5 and 3.2. It is the
  one that gives the weeks after each morning of the tuning year the best chance, with all sales shown.
  A shop couldn't learn it that way. If the choice falls on either end of the list, the run stops.
- **Targets and fixed levels** are learned again for every planner, on the tuning year.

## Where it runs

Each step is one job on one free GitHub machine of the kind `ubuntu-24.04-arm`, for 5 hours at most.
Choosing on the tuning year is one step, and the whole grid of the validation year is the other. So
everything that is compared comes from the same machine, the older planners included. No figure that
was measured on another kind of machine goes into a comparison. The logs show what is done and never
what it costs. The judge, `eval/gate_loss.py`, runs once, when every cell is there. A step that breaks
off is repeated as a whole.

## What counts as better

Judged are the validation year, a lost sale at €1 and the tuner `share`, from its three starting
levels.

1. The new trees **beat** `floor` if they cost at least **3%** less from every start, and both
   intervals of the difference, by product and by store, lie below zero from every start.
2. `floor` **is enough** if it recovers at least **90%** of the damage from every start. The damage is
   what `trees` cost more with their own sales as they are than with all sales shown. Without damage,
   there is nothing left to recover.

| | `floor` is enough | `floor` is not enough |
|---|---|---|
| They beat `floor` | They stay | They stay |
| They don't | **Dropped** | Not dropped by this rule, and nothing is claimed for them |

The printout also takes the difference apart, because three things change at once: the loss, what an
empty shelf is taken for, and the share of empty shelves that `share` aims at, which each kind of trees
learned for itself. It shows the same pair under the other tuners as well. `replay` has no such target.
None of that decides anything.

## What was known when this was written

- The 3% and the 90% were fixed before any planner had run on the real sales. How to read them, from
  every start and with both intervals, was fixed on 24 December.
- By then the older trees had run on the validation year, on another kind of machine. `floor` recovered
  about 80%, 70% and 32% of their damage from the starts 1, 1.5 and 2. **So the second half of the rule
  was unlikely to be met, and a drop was unlikely, whatever the new trees do.**
- Most of that damage was holding cost: the trees ordered too much. So it is not shown to come from
  hidden demand, and what `floor` recovers there isn't either.
- The new trees had run on made-up sales only, with every view.

## What this can't show

- It is about boosted trees on one dataset and one year. It says nothing about the moving average.
- Recorded sales stand in for demand, so what the real shelves hid stays hidden.
- The new trees are not told which of their inputs were cut off. Their loss knows, their inputs
  don't: a week that sold 3 and emptied looks like any other week that sold 3.

## A level that adjusts itself

The tuner `adaptive` moves the level every week by 0.25 times the gap between the share of shelves
that emptied and its target. The target is that of `share`. This is the update of adaptive conformal
inference ([Gibbs and Candès, 2021](https://arxiv.org/abs/2106.00170)) with an empty shelf in the place
of a miss. The 0.25 was fixed beforehand and isn't tuned.

It is reported and not judged: the share it aimed at, the share that was measured, and its cost beside
`share`. It promises nothing about later shares, because an order arrives two weeks later, and what a
shelf couldn't sell changes the forecasts.

## Result of the first run

The judge ran once, when all 376 cells of the validation year were there. They come from one machine
and one commit, `b1001b3`. Where nothing else is said, the numbers of this section are from
[its printout](results/censored-loss/first-run/judge.txt), or counted and rounded from it. The files
beside it name the machines and the hash of every cell.

**The new loss, with the 100 rounds that were chosen for the older trees, is not shown to help. The rule
doesn't drop it either, and nothing is claimed for it.**

| Start | `trees` with `floor` | `count-trees` with `censored` | Difference | By product | By store |
|---|---|---|---|---|---|
| 1 | €46,469.0 | €44,520.6 | −4.2% | −10.1% to **+1.2%** | −8.0% to −1.0% |
| 1.5 | €46,091.2 | €43,131.6 | −6.4% | −11.1% to −1.4% | −9.0% to −1.9% |
| 2 | €48,175.8 | €43,415.0 | −9.9% | −13.6% to −5.8% | −13.1% to −6.6% |

- **They don't beat `floor`.** They cost at least 3% less from every start, but from start 1 the interval
  by product reaches above zero. The rule asks for both intervals from every start. **By the plain 3%,
  without intervals, they would have passed.**
- **`floor` is not enough.** It recovered 79.7%, 70.3% and 31.6% of the damage to `trees`, and the rule
  asks for 90%. That damage was mostly holding cost, because the trees ordered too much. So these shares
  don't say how much hidden demand `floor` finds.

### Reported and not judged

**The sign turns with the tuner.** This is what the new trees cost against `trees` with `floor`:

| Tuner | Start 1 | Start 1.5 | Start 2 |
|---|---|---|---|
| `share`, the judged one | −4.2% | −6.4% | −9.9% |
| `replay` | +7.6% | +7.3% | +3.8% |
| `adaptive` | +3.9% | +2.8% | +2.9% |

With each at its cheapest fixed level of the tuning year, which no shop knows, they cost 6.8% more. So
the lower cost under `share` doesn't show that the new trees see more of the hidden demand. One thing
that differs under `share` is its target: 22.5% empty shelves for the new trees and 30.3% for the older
ones. From the starts 1.5 and 2 the new trees lost fewer sales (€5,253.0 and €6,510.0 less) and held
more (€2,293.4 and €1,749.2 more).

**Among the count trees, which share one target, `censored` cost 5.8% to 7.8% less than `floor`** under
`share`. Most of that was less holding. Lost sales rose by €3,133.0 and €2,949.0 from the starts 1 and 2,
and fell by €768.0 from 1.5. So this, too, is mostly about ordering too much, and not about hidden
demand. **With the other tuners that saving is gone:** `censored` cost 0.6% less, 2.4% more and 4.1% more
with `replay`, 0.5%, 0.1% and 0.2% more with `adaptive`, and 2.7% more at fixed levels. For 2.4%, 4.1%
and 2.7%, both intervals lie above zero.

**The older planners had run before, on another kind of machine.** Of their 300 results, 299 cost the
same here, to the last digit. One differs: `trees` with `floor` at its cheapest fixed level, with a lost
sale at €0.20, cost €14,879.2 here and €14,875.4 there.

### The new trees may have stopped learning too early

This was found after the result. It may explain the result and doesn't change it.

The 100 rounds were chosen for the Tweedie loss, and the new loss climbs more slowly towards rows that
sell much. By formula, a row that sells 66 units a week gets to 78% of its mean in 100 rounds, and to 94%
with the Tweedie loss. That is for a leaf of its own and a start at the mean of all rows, and
`tests/unit/test_loss.py` works it out. The forecasts show the same gap. Here all sales are shown, as only a yardstick can see them:

| Forecast error | New trees | Older trees |
|---|---|---|
| The six rows that sell most, 22.6% of these units | 36.6% | 29.6% |
| The smaller 90% of the rows | 55.0% | 55.1% |

- With `replay` and `adaptive`, the six rows alone add €1,145.0 to €3,153.0 to what the new trees cost
  more. The other 593 rows add between −€556.2 and €524.4.
- At fixed levels it is different: there the six rows add €460.8 of €2,775.2.
- Under `share`, the interval that failed would have been −12.8% to −3.0% without the six rows. That cut
  was made after the fact, so it doesn't make the trees pass.

### What the adjusting level reached

Aimed at and measured are shares of shelves that emptied, over all weeks of the validation year. The
three figures are for the starts 1, 1.5 and 2.

| Forecaster | View | Aimed at | Measured | Cost beside `share` |
|---|---|---|---|---|
| `average` | `none` | 29.6% | 30.7%, 31.2%, 31.3% | −5.3%, −4.0%, −3.4% |
| `average` | `drop` | 29.6% | 35.4%, 34.9%, 34.2% | −0.7%, +0.4%, +1.1% |
| `average` | `floor` | 29.6% | 30.1%, 30.1%, 30.2% | −4.9%, −5.5%, −7.1% |
| `tsb` | `none` | 27.4% | 27.9%, 28.5%, 29.0% | −1.8%, −6.5%, −9.7% |
| `tsb` | `drop` | 27.4% | 30.7%, 30.7%, 31.1% | −4.2%, −5.0%, −8.2% |
| `tsb` | `floor` | 27.4% | 27.2%, 27.3%, 27.6% | −6.6%, −0.5%, −6.2% |
| `trees` | `none` | 30.3% | 28.8%, 31.5%, 33.0% | −24.7%, −12.5%, −11.3% |
| `trees` | `drop` | 30.3% | 38.6%, 39.5%, 38.2% | −2.2%, −4.3%, −0.5% |
| `trees` | `floor` | 30.3% | 30.3%, 30.9%, 31.7% | −8.6%, −8.3%, −13.6% |
| `count-trees` | `none` | 22.5% | 19.9%, 22.6%, 23.6% | −13.6%, −6.7%, −9.6% |
| `count-trees` | `floor` | 22.5% | 22.5%, 22.9%, 23.1% | −7.1%, −7.2%, −7.8% |
| `count-trees` | `censored` | 22.5% | 22.0%, 21.9%, 21.6% | −0.8%, +0.7%, −1.3% |

Without `drop`, the measured share ended within 3 points of its target. With `drop` it ended 3 to 9
points above it, and we haven't looked into why. The level cost less than `share` in 33 of these 36
comparisons, with both intervals below zero in 26. No rule was set for that beforehand, so it is a
measurement and not a claim.

### Where the numbers come from

- The printout was made again from the same cells after a review, with clearer words and with two more
  parts, 7 and 8, which judge nothing. The numbers of its judged parts are the same.
- The tuning year chose a spread of 0.65, inside the list, by
  [these scores](results/censored-loss/first-run/spreads.json). That step ran on
  [another processor](results/censored-loss/first-run/tuning-year.json) of the same machine type than
  the [validation year](results/censored-loss/first-run/validation-year.json).
- The commit of the tuning step ends in "-changed", because the step writes what it learned into the
  settings before it packs its files.
- The cells take up 19 MB and aren't in this repository. To make them again, push commit `b1001b3` to a
  branch `runs/grid-<name>`.
- All numbers are worked out from the VN2 sales, published by SupChains under CC BY 4.0
  ([terms](DATA_TERMS.md)).

## A second and last run

Written on 24 December 2026, after the first result and before anything of this run had started.

**Why.** The first run may have judged the settings and not the loss, because
[the new trees may have stopped learning too early](#the-new-trees-may-have-stopped-learning-too-early).
**This run is prompted by looking at the first one's results on the same validation year.**

- **One thing changes.** The number of rounds for the count trees is chosen on the tuning year, by the
  same score that chose the older trees' settings, from 100, 150, 200, 300, 450 and 700. The first run
  had 100. **If the choice falls on 700, the run stops and nothing is claimed.** Then spread, targets and
  levels are learned again as before.
- **The score** is the error of the forecasts for the three weeks after each morning, with all sales
  shown: the Tweedie deviance with power 1.5. While the rounds are chosen, the spread stays at the 0.65 of
  the first run.
- **The rule is the same, word for word**, as in [What counts as better](#what-counts-as-better): at
  least 3% cheaper from every start, both intervals below zero, tuner `share`, lost sale at €1.
- **This result stands, whichever way it goes, and there is no third run.**
- **The older trees keep their settings**, which were tuned for them. They run again with all others, so
  that everything compared comes from one machine and one commit.
- **The final test.** If the new trees pass this run, they are one arm there. If they don't, they stay out.

One thing is known beforehand. `floor` recovered less than 90% of the damage in the first run, and the
older trees don't change. So the second half of the rule won't order a drop.
