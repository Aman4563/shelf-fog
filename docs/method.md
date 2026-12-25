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
- **The future.** Planners replay random shops of 5 rows, two of which begin to sell late.
  This project's planners are made for weeks and get 78 shops of 42 weeks. The tests' own planners get
  34 of those and 16 with goods that expire, of 70 days. That is long enough for a planner that learns
  and adjusts itself every 13 weeks. The shops cycle through the three costs of a lost sale. Entries
  that differ in the first or the fixed level only share the 78 shops. So each of the 37 fixed levels
  plays two or three, and each starting level meets all three costs. The trees play in shops of 25
  rows: in one of 5, trees with up to 200 examples in a leaf would never split. Rows open by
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
is one number for all rows. There are 37 levels: 0 to 3 in steps of 0.125, then to 6 in steps of 0.25.
At 0 nothing is ordered. Each tuned planner runs three times, starting from level 1, 1.5 and 2.

**Views of an empty shelf.** A week that ended empty says "at least this many". There are four ways
to learn from it:

- `none` believes the record.
- `drop` leaves the week out.
- `floor` puts the forecast that was in force then in its place, if that is higher than the sales. It
  is a third of the three-week forecast. Where there was none, or a negative one, the mean of the last
  13 weeks that did not end empty stands in for it.
- `censored` keeps the sales and the mark. Only the count trees can read it.

**Forecasts.**

- A moving average of a row's last usable weeks. Once a full year is on record, it is corrected for
  the season with one factor per week number, shared by all rows.
- TSB, the method of Teunter, Syntetos and Babai for slow sellers. It has no season.
- Boosted trees (LightGBM with a Tweedie loss): one model for all rows, learned anew every 13 weeks,
  each time from the planner's own log. With fewer than 50 examples it falls back on the moving
  average. Whether a shelf emptied is not among its inputs.
- Count trees: the same trees with a loss for whole units and their own number of rounds. With the view
  `censored`, that loss knows that an empty shelf means "at least".
  [The page about this loss](censored-loss.md) says how they are judged.

The trees have fixed seeds and use at most 2 threads. They give the same result on every run on one machine.
**They can differ between kinds of machines**, because sums may be rounded in another way there. In
the small made-up shop of the tests, a Mac with Apple's processor and Linux on x86-64 agree. That
doesn't show that they agree on the real sales. There, 299 of 300 costs of the older planners came out
the same on such a Mac and on Linux on ARM, and one of the older trees' differed by €3.80. The count
trees ran on ARM only.

**Tuners.** All three see only the shop's own log:

- `share` acts every 4 weeks. If more shelves emptied in the last 13 weeks than a target, the level
  goes up to the next one; if fewer, down to the one below. Where no shelf can be judged, it stays.
- `replay` acts every 13 weeks. It replays all 37 levels on the planner's own repaired log of the last
  26 weeks, with the forecasts issued then, and takes the cheapest. A replay needs a number for every
  week, so under `censored` it uses the numbers of `floor`.
- `adaptive` acts every week. It moves the level by a quarter of the gap between the share of shelves
  that emptied last week and the target of `share`. The level can lie between two of the 37.

The target of `share` is the share of empty shelves at the cheapest level with all sales shown, on the
tuning period. **Learning it needs the true cost, which a shop doesn't have.** There is a target for
each cost of a lost sale. If one can't be learned, only the planners that need it don't run.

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
involved, so every view gets the same ones. The target of `share` is learned with all sales shown
too. **Both favour the yardstick that is shown all sales**, so part of the damage may come from there.

**Heavy runs** use the free machines that GitHub lends to public projects, one machine for all that is
compared. A push to a branch `runs/rounds-*`, `runs/tune-*` or `runs/grid-*` starts one. Anyone can read
its log and download its files, so there is a second lock. A result is kept only if it was made from the
sales up to the week of 10 April 2023, which `eval/pack.py` knows by their hash. The tests ask for the
closed year, and for the closed days of the fresh-food sales, and check that both are refused.

The grid in `eval/arms.yaml` is run cell by cell. A
finished cell is reused only if the sales, the code, its settings, the libraries, the kind of machine
and the commit are the same. The grid doesn't run with changes that are in no commit.

If the cheapest level is 6, it is not used, because a cheaper one may lie beyond. Level 0 is a natural
end: nobody can order less than nothing. The range was fixed before any cost was seen and won't be
widened afterwards.

A second, smaller table counts weeks marked as out of stock as weeks without demand. In the main one
they have no usable record. The second table is printed, and nothing is judged by it.

A row whose shelf stayed bare for the last 13 weeks, with nothing ordered, is counted as **dead**. Its
own sales are zero, so a planner that believes them won't order again. It stays in every total.

Some rows open with an empty shelf and nothing on its way, because their mean rounds to nothing. The
evaluation prints how many.

### How damage is judged

These rules were written down before any planner had run on the real sales.

**Damage** is the cost of a planner that learns from its own sales as they are, divided by the cost
of the same planner shown all sales, minus 1. It is judged with a lost sale at €1, for the trees and
the moving average, under the tuner `share`. The other tuner is a cross-check.

- **Three starting levels.** The `share` tuner swings, and what it costs in the scored year depends on
  where it began. So damage is claimed only if both intervals, by product and by store, lie above zero
  from all three starts. Otherwise the printout says `DEPENDS ON THE STARTING LEVEL`, shows all three,
  and no single figure is quoted.
- **For this year and these shops.** The intervals draw products or stores again, 4,000 times. The
  year is one draw, and no interval shows how another year would differ.
- **Harm from what?** The same two planners also run at their own cheapest fixed level of the tuning
  period. That is a yardstick. If the damage is there too, hidden demand spoils the forecast. If it
  isn't clear there, it comes from the swinging tuner.
- **Ordering too much is not hidden demand.** Extra holding cost, extra lost sales and lost units are
  shown apart. If most of the extra cost is holding cost from any start, the damage is not put down to
  hidden demand.
- **The dashboard** picks the view with the lowest forecast error on its own sales. It is right if no
  view costs less. If one does, the difference is shown in percent with its intervals, and nothing is
  claimed if one includes zero. The cheapest view is found on the same sales, which makes the
  difference look a little larger than it is.
- **The project stops** if, for both models and from all three starts, the wider interval ends below
  10% and the dashboard is right. If that is not met, **it proves nothing**: the printout also says
  whether the damage is surely above 0% and surely above 10%.
- **The tuner stays as it is.** One that swings less would be another planner, compared next to this
  one and not in its place.
- All results that are compared must come from the same commit, libraries and kind of machine.

The grid compares planners on the weekly VN2 sales only. Of the [daily dataset](data-profile.md), 198
rows qualified where 300 were required beforehand. The simulator can still handle daily goods that
expire.

## The shop in the browser

[`web/src/engine/`](../web/src/engine/) holds the same shop and three of the planners in TypeScript,
for [a page](#the-page) on which a visitor runs one shelf. It plays the 12 rows of the
[data file](../web/bundle/), chosen by a rule that is written in the file. The rule reads only the
sales before the game and which weeks have no usable record, never a planner's result. The study had
already run its planners on all 599 rows over these weeks. A row code is the store and the product:
4-124 is product 124 in store 4.

- The page's shop holds only these rows. So the season factors come from these 12 rows alone, and one
  of them, 60-23, made 70% of all their sales before the game: its season sets that of all. For each
  of the 12 rows the planners here order more than the same ones among all 599, and on 4-124 they pay
  about three times as much. The page says that they order more, and why. The level of `share`, one for
  all shelves of a shop, comes from these rows alone too, but in these 26 weeks it is the same in both.
- The visitor and the three planners start alike on 17 October 2022, with the study's opening stock
  and the real history before. The 26 weeks up to 10 April 2023 are played.
- The planners are the moving average of 26 weeks under the views `none` and `floor`, and the same
  one shown all sales, a yardstick. All use the tuner `share`, from level 1.5.
- Until the last week was played, a game gives out the visitor's own shop log and nothing else. That
  stops a page from showing too much by mistake. It doesn't stop a visitor, who can read the data
  file.
- Only what these planners need is there: weekly goods that never expire, and rows that are all open
  from the first week.

The tests let Python's shop and planners play 200 made-up shops and the 12 rows, and compare every
number of every week, to the last bit, with what TypeScript does. To get there, TypeScript adds long
rows of numbers in the order that NumPy does.

```sh
uv run shelffog fetch vn2
cd web && npm ci && npx playwright install chromium webkit && npm test
```

### The page

On [the page](../web/src/page/) a visitor orders stock for one product over half a year, and sees what
its shop would see. `cd web && npm ci && npm run dev` opens it. It is not online yet.

- The page opens with one of the 12 products: the middle one of the three that sold fastest before the
  game, by their mean over the last 13 weeks. That is 4-124 with 12.5 a week, between 60-23 with 30.5
  and 61-39 with 3. Eight of the others sold about one a week or less, and such a shelf shows little.
  This rule was written down before the page showed any cost. It looks at past sales alone, but the
  study had already run its planners on this row, as on all 599.
- **The page can't know.** A worker alone loads what people wanted. Until the visitor lifts the fog
  after the last week, it sends the visitor's own row of the shop log. A test plays two games with the
  same record, one of them with 40 more people behind each empty shelf. Up to the end they are equal in
  every message, in the page's code and in every pixel of the picture.
- **One shelf.** The visitor orders one product, and the other eleven get their past average, the mean of
  the last 13 weeks. Only the visitor's product is compared. Orders for the last two weeks would arrive
  after the end, so weeks 25 and 26 run by themselves.
- **The same forecast, judged twice.** Each week the planner with view `none` reads the visitor's record
  and forecasts the next three weeks together, as in the study. 24 of these forecasts have all their
  weeks inside the game. Their mean error, in packs, is worked out by what was sold and by what was
  wanted. The first one is what the study's own function gives, and a test compares the two.
- **Three prices.** The orders are the same at each price of a missed sale, and only the bill changes. The
  visitor's are given. The planners aim at another share of empty shelves for each price. But here fewer
  shelves emptied than any of these aims allows, so at each price the level went down whenever it was
  looked at, every fourth week, and the orders came out the same.
- **"Wanted" is what the real shop sold.** Its own shelf may have been empty too, so even that number can
  be too low. The page says so below its result.
- **Every sentence at the end follows from the numbers.** A test plays all 12 products in six ways, reads
  the page at each price and works out every number again from the ledgers.
- **What it says about the study** is read from the files in [`docs/results/`](results/) when the page is
  built. A file that says something else stops the build.

## Checked against known answers

- The [organiser's six order files](../tests/fixtures/official/README.md) must cost exactly what the
  organiser published: €913.8 for the two setup weeks and €4,334.0 for the six weeks that count,
  and the published cost of each week.
- The organiser's benchmark, rewritten for this project and shown all sales as the competitors were,
  must write the same six orders for all 599 rows.
- One case is worked out by hand. No unit may appear or vanish. In small shops, orders placed with
  full knowledge of demand must cost exactly as much as the cheapest of all possible orders.

These figures check the simulator. They say nothing about the planners of this project.
