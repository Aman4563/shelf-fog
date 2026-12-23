# Method

How the simulated shop works, what a planner may know, and how that is checked.

## One period in the shop

The rules are those of the
[VN2 Inventory Planning Challenge](https://github.com/SupChains/VN2/tree/41058c56e6e981f97f2a584a563f51ae8434d6a3),
where a period is a week. For each product in a store:

1. Before the week, the planner orders a whole number of units, 0 or more.
2. The delivery ordered two weeks earlier arrives. An order placed before week *t* is on the shelf at
   the start of week *t* + 2, so it has to last until the order after it arrives: the stock on hand
   and on its way covers weeks *t* to *t* + 2.
3. The shop sells what people want, as far as the shelf allows. The rest is lost: nobody waits.
4. Each unit left on the shelf costs €0.20 and each lost sale costs €1. Goods on their way are free.

Costs are integers, in tenths of a euro. Orders are rounded half to even (2.5 gives 2, 3.5 gives 4).

The simulator also handles goods that expire. The oldest are sold first. With a shelf life of three
days, a unit can be sold on the day it arrives and the two days after it, and is thrown away at the
end of the third day. It then costs what an expired unit costs, and nothing for holding on that day.

**Periods without a usable record.** The delivery arrives and goods age, but nothing is sold and
nothing is charged. The log marks the period as `not_observed`.

**Rows that open later.** Each product in a store has its own opening morning. Until then, the log
shows what the real shop recorded, and the row has no stock, no orders and no cost. On that morning
its opening stock appears. It may be worked out only from sales before that morning.

A row opens on the morning after its 13th live week: a week with a usable record, from its first sale
onwards. Its opening stock is worked out from the mean sales of the last 13 of them: 1.5 weeks on the
shelf and one week in each delivery on its way, in whole units. Every planner gets the same.

**Real sales stand in for demand.** The simulator needs to know what people wanted, and the files
only hold what was sold. So "demand" here means recorded sales, which are too low wherever the real
shelf was empty. The [data terms](DATA_TERMS.md#what-the-files-cant-show) say what is missing.

## What a planner may know

A planner gets a `ShopLog` and nothing else:

| In the log | Not in the log |
|---|---|
| Units sold | Units wanted |
| `ended_empty`: everything available was sold | Lost sales, or whether there were any |
| `nothing_to_sell`: the shelf was bare all along | Anything about a later period |
| `not_observed`: no usable record | When other rows will open |
| `open`: the rows that this shop runs, up to this morning | |
| Its own orders, shelf and goods on their way | Another planner's log |
| Dates, and the codes of products and stores | The true cost |
| Real history before the replay | |

`ended_empty` means that **at least** this many units were wanted. A shelf that met demand exactly
looks the same as one that fell short. A shelf that is bare because old goods were thrown away does
not count, because not everything was sold.

A shelf with `nothing_to_sell` also ended empty, but "at least 0" says nothing. So a share of empty
shelves leaves such periods out and counts them separately (`ShopLog.shelf_counts`). It uses open
periods only: the real history has no mark for "unknown", so an unmarked week there may still have
ended with an empty shelf.

An `AllSalesLog` holds in `sold` everything that was wanted. That is a yardstick, not something a
shop could do, and no copy of the log loses the mark. There, `sold` is the demand itself and **not**
"at least" that much, even where `ended_empty` is true: that mark is about the planner's own shelf.

## How the wall is checked

- **The roster.** An evaluation runs planners by name, from the list in `roster.py`, and a setting is
  part of the entry. The two tests below go through that whole list.
- **The future.** Each planner replays 50 random shops of 5 rows, two of which begin to sell late.
  This project's planners are made for weeks and get 50 shops of 42 weeks. The tests' own planners get
  34 of those and 16 with goods that expire, of 70 days. That is long enough for a planner that learns
  and adjusts itself every 13 weeks. The shops cycle through the three costs of a lost sale. Entries
  that differ in a fixed level only share the 50 shops, so each level plays two or three. Rows open by
  the rule above, the one that the evaluation uses. Sales and marks are then changed
  from a period *t* onwards, for four values of *t* in each shop. Every order up to and including *t*,
  and every log handed over by then, must stay the same.
- **Behind an empty shelf.** In the same shops, 1, 5 or 60 more units are wanted wherever the shelf
  sold out anyway. No order and no log may change at all. Planners that are shown all sales can't
  pass this, so they are labelled.
- **Separate processes.** The worlds that are compared are played in different processes. In a shared
  one, a cache of true demand would give both worlds the same answers and hide itself. A cache must
  be keyed by the content of the log, never by row and period.
- **Imports.** `scripts/check_wall.py` refuses a module of this package that imports the shop, the
  evaluation or the recorded sales, or that uses common ways around an import.
- **The log itself.** Its fields are a fixed list, and the tests follow every reference from it to
  make sure that it leads to no other data.

Leaks are planted on purpose to see that these checks can fail: planners that read today's demand,
yesterday's demand, a later mark, the true cost, true losses every 13 periods, a share of true
shortfalls, only large losses, a cache of demand or another planner's sales. Logs that hold lost
units, mark only the shelves that fell short, drop the mark after large losses, or carry a mark one
period early. An opening stock worked out from later sales, and a row that opens one week too soon.

## What the seal does, and what it doesn't

A planner that is written in the normal way sees only its log. Each log it gets is a separate copy
that ends with the period before, in arrays that can't be edited. The demand has no public way to
read its numbers. Printed, it shows only its size, and it refuses to be pickled.

This stops mistakes. It doesn't stop somebody who wants to cheat:

- Python can't truly hide an object. Code in the same process can walk through the interpreter's
  memory or call stack and find the demand. The import check knows the common ways, not all of them.
- Only planners in the roster are tested. `replay` runs no other, and the import check refuses the
  plain ways to go around it in the evaluation, not all of them.
- The random shops are small and made up. A planner that peeks more rarely than every 42 weeks or 70
  days, or only at losses that never occur there, would pass.
- A cache in memory is found, because each world has its own process. A cache on the disk is not: both
  worlds would read the same file. A planner that reads the real sales from the disk would pass for
  the same reason, because nothing it reads would change with the shop.
- The opening stock and mornings are worked out by the evaluation, in `eval/opening.py`. The tests
  use the same code; an evaluation with another way would need the same test.
- A setting tuned with knowledge of lost sales carries that knowledge into the planner. No test of
  the planner can see that, so such settings must be labelled where they are chosen.

## The planners

Before each week a planner orders up to **level × forecast**, minus the stock on hand and on its way.
The forecast is one number per row: units over the three weeks that the order must last for. The level
is one number for all rows, 0.5 to 3 in steps of 0.125, and starts at 1.

**Views of an empty shelf.** A week that ended empty says "at least this many". There are three ways
to learn from it:

- `none` believes the record.
- `drop` leaves the week out.
- `floor` puts the forecast that was in force then in its place, if that is higher than the sales. It
  is a third of the three-week forecast. Where there was none, or a negative one, the mean of the last
  13 weeks that did not end empty stands in for it.

**Forecasts.**

- A moving average of a row's last usable weeks. Once a full year is on record, it is corrected for
  the season with one factor per week number, shared by all rows.
- TSB, the method of Teunter, Syntetos and Babai for slow sellers. It has no season.
- Boosted trees (LightGBM with a Tweedie loss): one model for all rows, learned anew every 13 weeks,
  each time from the planner's own log. With fewer than 50 examples it falls back on the moving
  average. Whether a shelf emptied is not among its inputs.

The trees have fixed seeds and use at most 2 threads. They give the same result on every run on one machine.
**They can differ between kinds of machines**, because sums may be rounded in another way there. In
the small made-up shop of the tests, a Mac with Apple's processor and Linux on x86-64 agree. That
doesn't show that they agree on the real sales.

**Tuners.** Both see only the shop's own log:

- `share` acts every 4 weeks. If more shelves emptied in the last 13 weeks than a target, the level
  goes up one step; if fewer, down one step.
- `replay` acts every 13 weeks. It replays all 21 levels on the planner's own repaired log of the last
  26 weeks, with the forecasts issued then, and takes the cheapest.

The target of `share` is the share of empty shelves at the cheapest level with all sales shown, on the
tuning period. **Learning it needs the true cost, which a shop doesn't have.**

## Yardsticks are not planners

Two kinds of runs know more than a shop can. One is shown **all sales**. The other has a fixed level
picked with the **true cost** on the tuning period. Their names begin with `YARDSTICK` in the roster,
in the names of the saved files and inside them. The shop refuses to run one without that word, or a
real planner with it.

## The evaluation

| Weeks (Mondays) | Use |
|---|---|
| 2021-04-12 to 2022-04-11 | Choosing settings. Scored from 2021-10-18 |
| 2022-04-18 to 2023-04-10 | Comparing planners |
| 2023-04-17 to 2024-04-08 | Closed. Kept for a final test |

`eval/periods.py` is the only module there that can hand demand to a shop, and it refuses a closed
week. The replay starts on 2021-04-12 and its stock is never restarted, so by the time the comparison
begins each planner has lived for a year with its own decisions.

Forecast settings are chosen by their error on recorded sales, with all sales shown and no shop
involved, so all three views get the same ones. The grid in `eval/arms.yaml` is run cell by cell. A
finished cell is reused only if the sales, the code, its settings, the libraries and the kind of
machine are the same.

A cheapest level at either end of the 21 is not used, because a cheaper one may lie beyond.

A second, smaller table counts weeks marked as out of stock as weeks without demand. In the main one
they have no usable record.

A row whose shelf stayed bare for the last 13 weeks, with nothing ordered, is counted as **dead**. Its
own sales are zero, so a planner that believes them won't order again. It stays in every total.

The grid compares planners on the weekly VN2 sales only. Of the [daily dataset](data-profile.md), 198
rows qualified where 300 were required beforehand. The simulator can still handle daily goods that
expire.

## Checked against known answers

- The [organiser's six order files](../tests/fixtures/official/README.md) must cost exactly what the
  organiser published: €913.8 for the two setup weeks and €4,334.0 for the six weeks that count,
  and the published cost of each week.
- The organiser's benchmark, rewritten for this project and shown all sales as the competitors were,
  must write the same six orders for all 599 rows.
- One case is worked out by hand. No unit may appear or vanish. In small shops, orders placed with
  full knowledge of demand must cost exactly as much as the cheapest of all possible orders.

These figures check the simulator. They say nothing about the planners of this project.
