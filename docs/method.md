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
  rows: in one of 5, trees with up to 200 examples in a leaf would never split. The planners that do
  things [on later dates](final-test.md#how-it-is-judged) get 78 shops of 80 weeks, because they part from
  the others only after a year. Rows open by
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
  evaluation or the recorded sales, or that uses common ways around an import. In the evaluation, the
  scripts and the tests, it refuses the plain ways around
  [the door of the final test](final-test.md#one-door).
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
| 2023-04-17 to 2024-04-08 | Kept for [the final test](final-test.md). [Part of it was seen before](final-test.md#what-was-seen-before) |

`eval/periods.py` is the only module there that can hand demand to a shop, and it refuses the last of
these years to everything but [one door](final-test.md#one-door). The replay starts on 2021-04-12 and its
stock is never restarted, so by the time the comparison begins each planner has lived for a year with its
own decisions.

Forecast settings are chosen by their error on recorded sales, with all sales shown and no shop
involved, so every view gets the same ones. The target of `share` is learned with all sales shown
too. **Both favour the yardstick that is shown all sales**, so part of the damage may come from there.

**Heavy runs** use the free machines that GitHub lends to public projects, one machine for all that is
compared. A push to a branch `runs/rounds-*`, `runs/tune-*`, `runs/grid-*`, `runs/alarms-*` or
`runs/refits-*` starts one, and so does one to `runs/rehearsal-*` or `runs/final-*`. Anyone can read its
log and download its files, so there is a second lock. A result is kept only if it was made from the sales
up to the week of 10 April 2023, which `eval/pack.py` knows by their hash. For the final test alone it
knows those up to 8 April 2024. The tests ask for that year in many ways without its door, and for the
closed days of the fresh-food sales, and check that all are refused.

The grid in `eval/arms.yaml` is run cell by cell. A
finished cell is reused only if the sales, the code, its settings, the libraries, the kind of machine
and the commit are the same. The grid doesn't run with changes that are in no commit.

If the cheapest level is 6, it is not used, because a cheaper one may lie beyond. Level 0 is a natural
end: nobody can order less than nothing. The range was fixed before any cost of this repository's
planners was seen and won't be widened afterwards.

A second, smaller table counts weeks marked as out of stock as weeks without demand. In the main one
they have no usable record. The second table is printed, and nothing is judged by it.

A row whose shelf stayed bare for the last 13 weeks, with nothing ordered, is counted as **dead**. Its
own sales are zero, so a planner that believes them won't order again. It stays in every total.

Some rows open with an empty shelf and nothing on its way, because their mean rounds to nothing. The
evaluation prints how many.

### How damage is judged

These rules were written down before any planner of this repository had run on the real sales;
[an earlier private trial had](final-test.md#what-was-seen-before).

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
  period. That is a yardstick. If the damage is clear there too, not seeing hidden demand costs money
  even where no tuner moves the level. If it isn't clear there, no cause is shown: it may be the
  tuner, which keeps moving the level. (Until 26 December 2026 this said that the damage then comes
  from the tuner, and the judge of the grid still prints that. But what isn't shown is no evidence.)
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
for [a page](#the-page) on which a visitor runs one shelf. It can be any of the 12 rows of the
[data files](../web/bundle/), chosen by a rule that is written in the files. The rule reads only the
sales before the game and which weeks have no usable record, never a planner's result. The study had
already run its planners on all 599 rows over these weeks. A row code is the store and the product:
4-124 is product 124 in store 4.

- The visitor and the three planners each run this one shelf. They start alike on 17 October 2022,
  with the study's opening stock and the real history before. The 26 weeks up to 10 April 2023 are
  played.
- The planners are the moving average of 26 weeks under the views `none` and `floor`, and the same
  one shown all sales, a yardstick. All use the tuner `share`, from level 1.5.
- **They order exactly what they order in a shop of all 599 shelves.** A planner learns two things from
  all shelves of its shop together: the season factors and the level. Here both come from a shop of all
  599 rows that opens on the same day and is run by the same planner.
  [`scripts/make_bundle.py`](../scripts/make_bundle.py) runs it and writes down what a shelf sold in
  each week, on average, and the level of each order. From these averages the page works out the season
  factors of each morning. A test compares them with those of the planner in Python, to the last bit,
  and so it does with every order, delivery, sale and forecast, for all 12 rows, the three planners and
  the three prices of a missed sale.
- These shops of 599 shelves open in October 2022. So they are not the study's published runs, which
  open in April 2021 and never restart their stock.
- **Changed after we had seen the results on the page.** At first its shop held the 12 rows only, and
  the planners learned the season from these. One of them, 60-23, had made 70% of all their sales
  before the game, so its season set that of all. For each of the 12 rows the planners ordered more
  than they do now, and on 4-124 they paid about three times as much. The levels were the same as now.
- Until the last week was played, a game gives out the visitor's own shop log and nothing else. That
  stops a page from showing too much by mistake. It doesn't stop a visitor, who can read the data
  file.
- Only what these planners need is there: weekly goods that never expire, and rows that are all open
  from the first week.

In 200 made-up shops and in a shop of the 12 rows, the planners learn from the shelves that are there.
Python plays these too, and a test compares every number of every week, to the last bit. To get there,
TypeScript adds long rows of numbers in the order that NumPy does.

```sh
uv run shelffog fetch vn2
cd web && npm ci && npx playwright install chromium webkit && npm test
```

### One shelf in its place

A visitor runs one shelf, and one shelf can be luck. So the page also shows what each way to order costs
on all 573 shelves that opened on 17 October 2022, added up over the 26 weeks:

| A missed sale costs | The same order every week | `none` | `floor` | Shown all sales |
|---|---|---|---|---|
| €1.00 | €33,593 | €27,032 | €26,912 | €26,811 |
| €0.40 | €27,377 | €22,001 | €22,015 | €22,102 |
| €0.20 | €25,305 | €20,324 | €20,383 | €20,533 |

With the same order, a shelf orders one number every week: its average over the last 13 weeks with a
record before the game, in whole packs. The page proposes the same to its visitor. The planners are those
of the page, in their shop of 599 shelves.

**This was measured after we had seen the results on the page, and the planners weren't changed for it.**
On 4-124, the shelf that the page opens with, the same order every week costs €74.60 and the planners
€140.40 to €143.00, with a missed sale at €1. Part of the reason is the season. These are the same
planners at the same levels, if they expected every week of the year to sell alike:

| A missed sale costs | `none` | `floor` | Shown all sales |
|---|---|---|---|
| €1.00 | €22,570 | €22,457 | €22,453 |
| €0.40 | €14,717 | €14,915 | €15,879 |
| €0.20 | €12,099 | €12,401 | €13,687 |

On 4-124 they would have paid €80.40, €82.60 and €83.40 at €1. So in this half year it cost the planners
more to expect last year's season again, and the page says so. That is one half year. It doesn't show that
a season is of no use.

### The page

On [the page](../web/src/page/) a visitor orders stock for one product over half a year, and sees what
its shop would see. `cd web && npm ci && npm run dev` opens it. It is not online yet.

- The page opens with one of the 12 products: the middle one of the three that sold fastest before the
  game, by their mean over the last 13 weeks. That is 4-124 with 12.5 a week, between 60-23 with 30.5
  and 61-39 with 3. Eight of the others sold about one a week or less, and such a shelf shows little.
  This rule was written down before the page showed any cost. It looks at past sales alone, but the
  study had already run its planners on this row, as on all 599.
- **The page can't know.** A worker alone loads what people wanted and what the planners know. Until the
  visitor lifts the fog after the last week, it sends the visitor's own shop log. A test plays two games
  with the same record, one of them with 40 more people behind each empty shelf. Up to the end they are
  equal in every message, in the page's code and in every pixel of the picture, and an answer takes as
  long in both.
- **Starting again replays the same half year.** So whoever has run it before can know what people will
  want. The page says so beside the button.
- **The last two weeks.** Their orders would arrive after the end, so weeks 25 and 26 run by themselves.
- **The same forecast, judged twice.** Each week the planner with view `none` reads the visitor's record
  and forecasts the next three weeks together, as in the study. It expects the season that the same
  planner knew that morning among all 599 shelves. 24 of these forecasts have all their weeks inside the
  game. Their mean error, in packs, is worked out by what was sold and by what was wanted. The first one
  is what the study's own function gives, and a test compares the two.
- **Three prices.** The orders are the same at each price of a missed sale, and only the bill changes. The
  visitor's are given. The planners aim at another share of empty shelves for each price. But fewer of
  the 599 shelves emptied than any of these aims allows, so at each price the level went down whenever it
  was looked at, every fourth week, and the orders came out the same.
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

## Learning anew: by the calendar or by alarms

*Written on 25 December 2026, before any planner had learned at other than the usual times on the
comparing year, 18 April 2022 to 10 April 2023. Nothing in this section is changed afterwards. The
results get a page of their own, `docs/alarms.md`.*

The trees learn anew every 13 weeks. Is it better to do that when alarms go off? And which number should
a shop watch?

### Four numbers to watch

Each is worked out from the shop's own log and the forecasts that it ordered by. A forecast is for three
weeks, so each number judges the three weeks together, once they are over.

| Number | What it is | Weeks that emptied the shelf |
|---|---|---|
| `sales` | Units missed per unit sold, as most shops report it | Count like all others |
| `in-stock` | The same | A forecast with such a week is left out |
| `empty` | The share of shelves that emptied | Are what it counts |
| `censored` | Units missed per unit wanted, as far as the record tells | Count with the units to be expected behind "at least this many" |

**An alarm** is about one row. Every morning, a number adds up the row's misses over the last 13 weeks.
Misses to the same side add up, and others cancel. The sum is divided by what such a sum usually is: how
far a forecast of so many units usually misses comes from the tuning year. For `empty`, a miss is a shelf
that emptied more often than the tuner aims at. An alarm goes off when the result passes a level. Then
the row rests for 13 weeks. A row is watched once 6 forecasts of the last 13 weeks can be judged.

**The levels** are the lowest ones that raised no more than 5 alarms per 100 watched rows and year in the
scored weeks of the tuning year, 18 October 2021 to 11 April 2022, the three starts taken together.
Nobody knows whether anything changed in that year, so all of its alarms count as false. There is one set
of levels for a number that is watched alone, half of the alarms for each side, and one for all four
together, where each side of each number may raise equally many. They are in
`src/shelffog/settings.json`. Here are the [counts behind them](results/alarms/alarms.json) and the
[record of that run](results/alarms/tuning-year.json).

**What an alarm suspects** when all four are watched. The topmost line that fits holds:

1. `sales` or `in-stock` is too high: demand rose. Even the record, which can only be too low, lies far
   above the forecast.
2. `empty` or `censored` is too high: the shelf hides demand.
3. `in-stock` or `censored` is too low: demand fell.
4. `sales` is too low: the shelf hides demand. Less was sold than forecast, but not where goods were
   left.

A number that is watched alone knows only its own side. Too high means that demand rose, or for `empty`
that the shelf hides it, and too low means that demand fell.

**One more is shown and never judged: the plain score** behind `censored`. It is minus the logarithm of
the chance of the record, with P(D ≥ x) for a week that emptied the shelf and P(D = x) for the others.
Forecasts are often scored like that, and it would be easy to put on a dashboard. But P(D ≥ x) is never
smaller than P(D = x). So from week to week, this score looks better the emptier the shelves are. Take
made-up rows that want 20 units a week, and forecasts that are right. The score is 11.9 if hardly any
shelf empties, and a far better-looking 7.3 if 41% do. `censored` moves from 0.38 to 0.32, so a little of
the same is left in it.

### What is compared

The trees with `floor` under `share`, with a lost sale at €1, from the levels 1, 1.5 and 2, on all 599
rows and the 52 weeks from 18 April 2022 to 10 April 2023. Before that, all of them learn at the usual
times, the last one on 11 April 2022, and lead the same life. From then on:

| Way | When the trees learn anew | Its part |
|---|---|---|
| Every 13 weeks | 11 July, 10 October, 9 January, 10 April | What the others are compared with |
| By alarms | Once there are as many new alarms as 13 quiet weeks bring | **Judged** |
| Every 4 weeks | 13 times, from 9 May on | Beside the trigger, not judged |
| At every alarm | On each morning with a new alarm | Reported |
| Every 13 weeks, begun 1 to 12 weeks later | 4 times | Reported: what the choice of the dates alone does |

The alarms are those of all four numbers together. One model serves all rows, while alarms go off row by
row. 13 quiet weeks bring a quarter of 5 alarms per 100 watched rows. With all 599 rows watched that is
7.5, so the trigger waits for 8. The count begins again each time the trees learn.

"At every alarm" is not judged for this reason: 599 quiet rows raise 30 alarms a year, in about 23 of its
52 weeks. The trees would learn that often even if nothing had changed, and a gain could come from that
alone.

An order arrives two weeks later. So after 27 March 2023, no refit can change a cost of the year. Later
ones are counted all the same, for every way.

The moving average has nothing to learn anew. It is only watched.

### What counts as better

The verdict is one of three. They are tried in this order:

1. **The alarm hardly went off.** That holds if from one of the three starts or more, the trigger learned
   anew fewer than twice from 18 April 2022 to 27 March 2023. Then this comparison says nothing about
   refitting on alarms, whatever the costs are. Nothing ships as a trigger, and the page doesn't say that
   fixed dates are enough.
2. **The trigger ships.** For that, it must be measured to cost at least **3%** less than refits every 13
   weeks from each of the three starts, and both intervals of that difference, by product and by store,
   must lie below zero from each of them. An interval is the middle 95% when whole products, or whole
   stores, are drawn again 4,000 times. Then `shelffog run` learns anew by alarms.
3. **Nothing ships as a trigger**, and the page says that fixed dates are enough. `shelffog run` keeps to
   them. The page also says which of two things holds. A gain of 3% is **ruled out** if both intervals
   lie above −3% from every start. The lowest of these six lower ends decides that, and the page names
   it. Otherwise the gain is **only not shown**, and the page names the starts from which an interval
   reaches −3%.

With verdict 2 or 3, the same sentence says how refits every 4 weeks compare. If they were measured to
cost no more than the trigger from every start, it says that whoever can refit often needs no alarm. If
that holds from some starts only, it names them. These refits stand beside the trigger with the same
intervals in any case.

Every table of costs shows the number of refits beside the cost, for each way. Only the real sales of the
comparing year decide.

### Which number follows the true extra cost

The **extra cost** is what a planner costs more than the same one shown all sales. No shop can know it. A
number would be worth watching if it rose and fell with it.

Compared are 50 spans of three weeks, the earliest from 18 April 2022 and the latest to 16 April 2023.
For each span there is one figure of each number and one extra cost, both for the whole shop, and they
are compared by rank (Spearman). This is done for four planners under `share`, each from the three
starts: the trees and the moving average, with `none` and with `floor`.

Each correlation has three 95% intervals, of 1.96 standard deviations to either side on Fisher's scale:

- **By product and by store.** The standard deviation is that among 4,000 shops with whole products, or
  whole stores, drawn again. These intervals are a little too narrow: on made-up shops, 88% to 93% of
  them held the usual value.
- **By week.** Neighbouring spans share two of three weeks, and what goes wrong often lasts. So 50 spans
  are worth fewer separate ones. How many is worked out from how slowly both series change
  ([Pyper and Peterman, 1998](https://doi.org/10.1139/f98-104)).

What follows from them:

1. A number **follows** the extra cost of a planner if all three intervals lie above zero from every
   start.
2. A number is **worth watching** if it follows the extra cost of all four planners. The page names each
   number that is, without an order among them.
3. If there is none, the page says that no number is shown to be worth watching, and which planners each
   one follows.

"Not shown" doesn't mean that there is no link. On made-up series of 50 that change slowly, as such spans
do, the interval by week lies above zero in 15% to 29% of the cases if the true correlation is 0.28, in
53% to 89% if it is 0.56, and in 2.5% if there is none.

The plain score stands below the four numbers with the same intervals, and with its link to the share of
empty shelves. Also shown is how often each number goes off in the scored year, beside the 5 alarms per
100 rows that its levels allowed on the tuning year. This is for the trees and the moving average with
`floor`.

### Simulated changes

Nobody knows when demand really changed in these sales. So changes are **simulated**. From a drawn week
on, between 18 April and 10 October 2022, each unit that was wanted stays with a chance of 70% (thinned),
or brings another one with a chance of 30% (raised). That happens in all rows from the same week on.
There are 150 draws of each kind, and every way to learn anew meets the same ones. By a trial with 12
draws on a made-up shop, 118 would bring the interval by draw to half a point on either side, for costs
and for the rows that raise an alarm. The real sales may need more. The page shows how wide the intervals
came out.

Reported are:

- What each way costs from the change on, beside refits every 13 weeks, with the number of refits and the
  weeks until the next one.
- How many of the watched rows raise an alarm within 13 weeks, beyond those that would have raised one
  without the change, and how much of the shop's sales they hold. This is for the trees and the moving
  average with `floor`.
- How often the suspicion is right: "demand fell" after thinning, and "demand rose" after raising. When
  demand rises, more shelves empty. So "the shelf hides demand" isn't wrong then, but doesn't count as
  right.

The intervals are by draw, by product and by store. These results stand in tables of their own, named
SIMULATED. They decide nothing.

### What was known beforehand

- **The comparing year has been looked at several times already.** It was played three times for other
  questions: once for [the damage](#how-damage-is-judged) and twice for [another loss](censored-loss.md).
  What refits every 13 weeks cost there was known: €46,469.0, €46,091.2 and €48,175.8 from the three
  starts. This run should give the same again. If it doesn't, the pair is still judged on this run's own
  costs, and the page shows both figures beside the verdict.
- **The trigger had run on made-up shops only.** Up to the comparing year all ways are the same, so it
  couldn't be tried on real sales. Its 13 weeks are those of the usual calendar, and weren't tuned.
- **What it did there.** There were 12 shops of the same size, four for each of three spreads of a week's
  demand, and each set its alarm levels on its own tuning year. Without a change, the trigger learned
  anew 1 to 6 times in time to change a cost, and 2.9 times on average. The usual calendar does so 3
  times. In 3 of the 12 shops, one start or more brought fewer than two refits, and verdict 1 would have
  followed. In the 13 weeks after a simulated change, it learned anew 1.3 times if demand was raised and
  0.3 times if it was thinned, against 0.6 times in the same weeks without the change. So it answers to a
  rise and not to a fall. After a fall, fewer shelves empty, so fewer alarms suspect hidden demand, and
  the trigger counts all alarms alike.
- **Another scale for the alarms was tried on the same shops and left out.** A miss could be held against
  the spread that a forecast itself expects, so that a level means the same for a young model and an old
  one. But then 3.0 to 12.1 alarms per 100 rows went off in the scored year of these shops, 7.1 on
  average. As built, there were 2.9 to 9.1, and 6.0 on average. The levels allow 5. Most of a row's
  misses are the luck of its customers, and that doesn't shrink when a model has learned more.
- **A gain of 3% is not to be expected.** The trees learn from up to two years of sales at once, and a
  few weeks more change little of that. The whole comparison was rehearsed on one of these shops. There,
  the trigger was measured to cost up to 0.8% more than refits every 13 weeks, and refits every 4 weeks
  between 1.6% less and 1.4% more. The intervals of the judged pair were 0.6 to 1.2 points wide, so they
  can tell a gain of 3% from none.
- **Most changes stay unseen** with 5 false alarms per 100 rows and year. On a made-up shop, an alarm
  that knows what each row usually sells and how large the change is, and that sees all demand, notices
  4% of the rows within 13 weeks if demand is thinned and 6% if it is raised. 1.25% go off in 13 weeks
  anyway.

### What an alarm can't see

- **What people wanted at an empty shelf.** All four numbers come from the shop's log. `censored` knows
  that it was more, and puts in what the forecast makes likely. If the forecast is too low, so is that.
- **A forecast that has learned from low sales.** It agrees with them. The misses are small and nothing
  goes off, while the shelf goes on hiding demand.
- **Most single rows.** They sell a few units a week, and chance moves that by more than 30%.
- **A change of the whole shop at once.** Each row shifts a little, and few pass their level. The sum of
  all rows would show it, but no alarm here looks at that sum.
- **What the real shelves hid.** Recorded sales stand in for demand here.

All this is about boosted trees and a moving average on one dataset and one year. No interval shows how
another year would differ.

### How it runs

A push to a branch `runs/alarms-*` sets the levels on the tuning year. A push to `runs/refits-*` plays
the comparing year with all ways and all draws, in one job on one free machine (`ubuntu-24.04-arm`). This
is done **once**. A run that breaks off is repeated as a whole, and nobody looks at its numbers. When
every result is there, `eval/gate_trigger.py` judges them, and its whole printout is published.

The no-peeking tests let the planners that learn at other times play 78 made-up shops of 80 weeks in
which demand jumps. The ways part only after a year, and without a jump hardly any alarm goes off there.

## The alarm levels that ship

*Written on 25 December 2026, after the results in [`docs/alarms.md`](alarms.md) were known. The
comparing year was not played again for it, and these levels were never judged on that year.*

In that comparison, one of the four numbers was mute: with all four watched together, no shelf could pass
the level of `empty`. So the levels in [`settings.json`](../src/shelffog/settings.json) are newer ones.
The rule above still says how they are set, but for one change: **`empty` looks back over 26 weeks.** The
other three numbers keep to 13. The rate of 5 alarms per 100 rows and year, the equal shares and the
tuning year stay as they were.

**Why it was mute.** There is a most that `empty` can reach: a shelf that sold out in every week of the
look back. In the tuning year, too many shelves got there with 13 weeks of 13. They alone would have
raised 10 alarms with the trees and 28 with the moving average. 30 are allowed for all four numbers, so
one side of one number gets fewer than these. Its level had to lie above the most that a shelf can reach.
Over a longer look back, a shelf that stays empty goes on to stand out, and few get to the most.

This is the tuning year of the real sales, with the three starts taken together. *Filled* says how often
a watched row had been open for the whole look back. *At the most* are the alarms that the highest value
alone would raise. `empty` *goes off after* so many sold-out weeks in a row, from a row's first week on.
A row that sold out less often before needs more of them.

| Look back | Filled | Trees: at the most | Goes off after | All four | Moving average: at the most | Goes off after | All four |
|---|---|---|---|---|---|---|---|
| 13 weeks | 94% | 10 alarms | never | | 28 alarms | never | |
| 18 weeks | 74% | 0 | 16 weeks | 29 alarms | 6 | 18 weeks | 23 alarms |
| 20 weeks | 66% | 0 | 16 weeks | 30 | 3 | 18 weeks | 22 |
| **26 weeks** | 42% | 0 | **18 weeks** | 29 | 1 | **21 weeks** | 24 |
| 39 weeks | 2% | 0 | 18 weeks | 30 | 0 | 23 weeks | 25 |
| 52 weeks | 0% | 0 | 18 weeks | 30 | 0 | 23 weeks | 25 |

And these are **simulated** shelves, which sell out as planned for half a year and more often in the next
one, and 12 **made-up** shops, each with levels from its own tuning year. Alarms are per 100 watched rows
and year:

| Look back | Forecasts | Simulated shelves noticed within a year, if 80% of the weeks sell out | If 90% do | Made-up shops: `empty` in the tuning year | In the year after | All four in the year after |
|---|---|---|---|---|---|---|
| 18 weeks | Trees | 15% | 62% | 0.8 | 0.6 | 5.8 |
| | Moving average | 9% | 44% | 1.0 | 0.7 | 4.4 |
| 20 weeks | Trees | 36% | 87% | 0.9 | 0.8 | 5.9 |
| | Moving average | 10% | 50% | 0.9 | 0.7 | 4.4 |
| **26 weeks** | Trees | 46% | 94% | 1.0 | 1.4 | 6.2 |
| | Moving average | 23% | 78% | 1.1 | 0.9 | 4.4 |
| 39 weeks | Trees | 85% | 100% | 1.0 | 4.4 | 8.7 |
| | Moving average | 49% | 96% | 1.1 | 0.9 | 4.6 |
| 52 weeks | Trees | 94% | 100% | 1.0 | 4.8 | 8.9 |
| | Moving average | 76% | 100% | 1.1 | 0.8 | 4.6 |

With 13 weeks, a number was mute in 5 of the 12 shops with the trees, and in 1 with the moving average.

**Why 26 weeks.** This was chosen after a look at these trials. Over 18 or 20 weeks, fewer of the shelves
that sell out nearly always are noticed. Over 39 or 52 weeks more are, but the tuning year is too short
for that. Hardly any row fills such a look back there, so the level comes from shorter ones. With the
trees, `empty` then goes off more than four times as often in the year after as in the tuning year.

Two other ways were dropped. If 13 weeks of 13 could raise an alarm, the moving average would have two
alarms left for the other three numbers. For the trees alone that way fits, with 29 of the 30 alarms, and
a shelf that is always empty would be noticed after 13 weeks instead of 18 to 23. But both follow one
rule, and with the trees, 26 weeks notice more of the simulated shelves that sell out in 80% or 90% of the
weeks: 46% and 94% within a year, against 34% and 79%. Without `empty`, nothing goes off at a shelf that
sells out every week, once the forecast has learned its low sales.

**What it still can't do:**

- **It is slow.** With the trees, a shelf has to sell out for 18 weeks in a row from its first one on, or
  in 23 of the last 26. With the moving average, it is 21, or 24 of 26.
- **Its level rests on few long look backs**, as the 42% say. On the made-up shops with the trees,
  `empty` went off more often in the year after, and all four numbers more often than the 5 allowed. The
  latter held for 18 and 20 weeks too.
- **Small forecasts of the moving average.** `empty` now takes its share of the alarms, so the levels of
  `sales` and `in-stock` for too few sales moved from −3.4 to −4.05: for 69% of its forecasts in the
  tuning year, those under 4.1 units in three weeks, not even 13 weeks without a sale raise an alarm by
  these two any more (before: 28% and 27%). `censored` still raises one for all but 27%, and the levels of
  the trees hardly moved.
- **How little these alarms notice** was measured with the older levels. Nothing here shows that the new
  ones do better. What the rule above says about alarms and refits in made-up shops was found with the
  older look back too, so `tests/support/rehearsal.py` gives other figures now.

**The levels** were then set in a run of its own. `empty` goes off above 6.37 with the trees, where a
shelf can reach 7.737, and above 6.898 with the moving average, where it can reach 7.864. `eval/alarms.py`
now refuses to set levels if no row of the tuning year passes the level of some side, and
[a test](../tests/unit/test_monitor.py) asks the same of the levels that ship. Here are the
[counts behind them](results/shipped-levels/alarms.json) and the
[record of that run](results/shipped-levels/tuning-year.json). The trials above were made by
[`look_back.py`](../tests/support/look_back.py). Here is
[what came of them](results/shipped-levels/look-back.json) and
[their record](results/shipped-levels/look-back-run.json).
