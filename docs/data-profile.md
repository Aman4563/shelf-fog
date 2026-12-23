# Profile of the fresh-food sales

Daily sales of fresh food, with a mark for every hour in which the shelf was empty:
[FreshRetailNet-LT](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT) by Dingdong-Inc,
CC BY 4.0. See the [data terms](DATA_TERMS.md) for the credit and the exact revision.

**In short:** 198 of 19,134 rows qualified, where 300 were required. We set that floor before we
opened the file, so no result of this project rests on these sales. Results come from the weekly sales
alone. Even the 198 rows get less complete later: 84.6% of their days are known up to 30 September
2024, but only 74.2% after it.

A row is one product in one store. All figures stop at 15 January 2025. Later days are held back for
a final test and are in no figure here.

## What the file holds

| What | Figure |
| --- | --- |
| Days | 2023-06-05 to 2025-01-15 (591) |
| Rows: a product in a store | 20,566 |
| Stores | 1,041 |
| Products | 522 |
| Recorded days, over all rows | 5,973,807 |
| Missing days between a row's first and last | 960,520 of 6,934,327 (13.9%) |
| Known days: no empty hour from 06:00 to 22:00 | 3,149,499 of 5,973,807 (52.7%) |
| Days empty for all 16 hours | 340,336 of 5,973,807 (5.7%) |
| Recorded days without a sale | 341,931 of 5,973,807 (5.7%) |
| Daily sales above zero that are whole tenths | 5,475,949 of 5,631,876 (97.2%) |
| Daily sales above zero that are whole hundredths | 5,628,697 of 5,631,876 (99.9%) |
| Daily sales above zero that are whole thousandths | 5,631,876 of 5,631,876 (100.0%) |

- **A known day** has no empty hour from 06:00 to 22:00, by the publisher's marks. Its sales are taken
  as demand.
- **Sales are kept in exact thousandths.** Nearly all are whole tenths, but some need three decimals.
  The publisher multiplied all sales by an undisclosed number, so these are not units.
- **A missing day** has no line in the file. It is neither known nor estimated.

## Demand on the other days is our estimate

Nobody recorded what people wanted while a shelf was empty. For those days we estimate it:

1. Take the sales in the hours that had stock.
2. Divide by the share of a day's sales that those hours usually make up. "Usually" means the last 90
   known days before that day, never a later one.
3. Cap the result at 3 times the average of those known days. It is never below what was sold.

If the hours with stock usually sell nothing, or there were none, we use the average itself. If no
known day came before, only the sales are kept. In the code the result is called
`estimated_demand`, and `basis` says for every day where its figure comes from. We have not measured
how close the estimates are to real demand.

## Which rows are complete enough

The rules look only at days to 30 September 2024, so the days after it can't influence the choice.

| Rows left after each rule, on days to 2024-09-30 | Rows |
| --- | --- |
| At least one recorded day | 19,134 |
| At least 180 recorded days | 11,070 |
| At least 80% of them known | 198 |
| Drawn, seed 7 | 198 |

A seeded draw of 1,000 rows was planned. With 198 left, all of them are taken. These rows are the
ones that rarely run out, so they don't stand for the whole file.

| Drawn rows, days used for the choice | Recorded days |
| --- | --- |
| Known: the sales as recorded | 61,729 of 72,980 (84.6%) |
| Our estimate from the hours with stock | 10,292 of 72,980 (14.1%) |
| Our estimate from the usual day | 880 of 72,980 (1.2%) |
| Sales only, nothing earlier to learn from | 79 of 72,980 (0.1%) |
| Without a sale | 1,264 of 72,980 (1.7%) |

Validation runs from 1 October 2024 to 15 January 2025:

| Drawn rows, days used for validation | Recorded days |
| --- | --- |
| Known: the sales as recorded | 9,503 of 12,807 (74.2%) |
| Our estimate from the hours with stock | 3,089 of 12,807 (24.1%) |
| Our estimate from the usual day | 215 of 12,807 (1.7%) |
| Sales only, nothing earlier to learn from | 0 of 12,807 (0.0%) |
| Without a sale | 231 of 12,807 (1.8%) |

## What the marks don't settle

| Hourly marks, 2024-03-28 to 2024-06-25 | Figure |
| --- | --- |
| Known days with an empty hour at night | 125,822 of 457,937 (27.5%) |
| Sales made at night, 22:00 to 06:00 | 4.4% |
| Hours marked empty that still have sales | 209,165 of 5,556,962 (3.8%) |

- **Nights:** a day counts as known even if the shelf was empty between 22:00 and 06:00. Few sales
  happen then, but such a day can hide a little demand.
- **Empty hours with sales:** the shelf probably ran out during the hour. We count those sales, but we
  don't use the hour to judge how fast the product was selling.

## Rows that were already public

An earlier set by the same publisher, FreshRetailNet-50K, covers 28 March to 25 June 2024. A model
trained on it may have seen the same sales. The two sets number stores and products differently, so
we compare the values: the 24 hourly sales and the 24 marks of each day. A row can be compared if it
has at least 10 days with sales in 6 or more hours, and counts as found if at least 90% of those days
are in one row of the other set.

| Held by FreshRetailNet-50K too, 2024-03-28 to 2024-06-25 | Could be compared | Found |
| --- | --- | --- |
| All rows | 10,066 of 20,566 | 3,908 of 10,066 (38.8%) |
| Rows that pass the rules | 137 of 198 | 0 of 137 (0.0%) |
| Drawn rows | 137 of 198 | 0 of 137 (0.0%) |

Rows that could not be compared may still be in both sets.

None of the 137 rows that pass the rules was found, against 38.8% of all rows compared. We looked for a mistake
in our own matching and found none:

- Matching on sales alone, without the marks, also finds none of the 137. So does matching on each
  hour's share of the day, which would still work if the two sets used different units.
- Matches turn up in all 18 cities, and in all but 4 of the 477 stores with 10 or more comparable rows.

Two patterns in the data account for most of it. Of the 137 rows, 118 are of products for which no
store has a match. And matches get rarer the less often a shelf was empty:

| Known days, 28 March to 25 June 2024 | Rows compared | Found |
| --- | --- | --- |
| Under 60% | 5,940 | 2,955 (49.7%) |
| 60% to 70% | 2,266 | 761 (33.6%) |
| 70% to 80% | 1,339 | 191 (14.3%) |
| 80% or more | 521 | 1 (0.2%) |

The publisher does not say how the rows of either set were chosen, so we can't say why.

## Reproduce it

```sh
uv run shelffog fetch fresh-lt
uv run shelffog fetch fresh-50k
uv run python scripts/profile_fresh.py
```

The downloads are 315 MB and 106 MB. The run takes a few minutes. The automatic checks of this
repository don't download these files: they test the code on small made-up ones.
