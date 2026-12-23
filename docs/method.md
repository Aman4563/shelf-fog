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

**Real sales stand in for demand.** The simulator needs to know what people wanted, and the files
only hold what was sold. So "demand" here means recorded sales, which are too low wherever the real
shelf was empty. The [data terms](DATA_TERMS.md#what-the-files-cant-show) say what is missing.

## What a planner may know

A planner gets a `ShopLog` and nothing else:

| In the log | Not in the log |
|---|---|
| Units sold | Units wanted |
| `ended_empty`: the last unit was sold | Lost sales, or whether there were any |
| `not_observed`: no usable record | Anything about a later period |
| Its own orders, shelf and goods on their way | Another planner's log |
| Dates, and the codes of products and stores | The true cost |
| Real history before the replay | |

`ended_empty` means that **at least** this many units were wanted. A shelf that met demand exactly
looks the same as one that fell short. A shelf that is bare because old goods were thrown away does
not count, because nobody was turned away.

A log can be opened with `all_sales_shown`. Its `sold` then holds everything that was wanted. That is
a yardstick, not something a shop could do, and the mark stays on the log.

## How the wall is checked

- **The future.** Each planner replays 50 random shops. Demand and marks are then changed from every
  period *t* onwards. Every order up to and including *t*, and every log handed over by then, must
  stay the same.
- **Behind an empty shelf.** In the same shops, more is wanted wherever the shelf sold out anyway. No
  order and no log may change at all. Planners that are shown all sales can't pass this, so they are
  left out and labelled.
- **Imports.** `scripts/check_wall.py` refuses a module of this package that imports the shop, the
  evaluation or the recorded sales, or that uses common ways around an import.
- **The log itself.** Its fields are a fixed list, and the tests follow every reference from it to
  make sure that it leads to no other data.

Leaks are planted on purpose to see that these checks can fail: planners that read today's demand,
yesterday's demand, a later mark, the true cost or another planner's sales, and logs that hold lost
units, mark only the shelves that fell short, or carry a mark one period early.

## What the seal does, and what it doesn't

A planner that is written in the normal way sees only its log. Each log it gets is a separate copy
that ends with the period before, in arrays that can't be edited. The demand has no public way to
read its numbers. Printed, it shows only its size, and it refuses to be pickled.

This stops mistakes. It doesn't stop somebody who wants to cheat:

- Python can't truly hide an object. Code in the same process can walk through the interpreter's
  memory or call stack and find the demand. The import check knows the common ways, not all of them.
- The evaluation builds the planners. If it hands one the demand, only the two replay tests can
  notice, and only for planners that are in their list. A test fails if a class with an `order`
  method in this package is missing from it. It can't see planners defined elsewhere.
- The random shops are small and made up. A planner that reads the real sales from the disk would
  pass, because nothing it reads would change with the shop.
- A setting tuned with knowledge of lost sales carries that knowledge into the planner. No test of
  the planner can see that, so such settings must be labelled where they are chosen.

## Checked against known answers

- The [organiser's six order files](../tests/fixtures/official/README.md) must cost exactly what the
  organiser published: €913.8 for the two setup weeks and €4,334.0 for the six weeks that count,
  and the published cost of each week.
- The organiser's benchmark, rewritten for this project and shown all sales as the competitors were,
  must write the same six orders for all 599 rows.
- One case is worked out by hand. No unit may appear or vanish. In small shops, orders placed with
  full knowledge of demand must cost exactly as much as the cheapest of all possible orders.

These figures check the simulator. They say nothing about the planners of this project.
