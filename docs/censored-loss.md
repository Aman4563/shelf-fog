# A training loss that knows what an empty shelf means

Written on 24 December 2026, before the new trees had run on the real sales. The rule and its numbers
don't change afterwards. Results will be added below it.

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
plain sums.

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
