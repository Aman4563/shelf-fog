# Shelf Fog

What does an empty shelf hide from a shop?

When a product sells out, the shop records what it sold, not what people wanted. A stock planner that learns from those records orders less, sells out again and learns less again. This project measures what that costs and which fix is worth paying for, on real sales.

> **Status:** in development. Two results are published so far. A [training loss that knows what an empty shelf means](docs/censored-loss.md) was not shown to help, in two runs. Whether a model should [learn anew when an alarm goes off](docs/alarms.md) stays open, because the alarm hardly went off. And none of four numbers that a shop could watch was shown to follow what a planner loses by not seeing all sales.

## What is here today

The project can download the real sales, check every file and read them. It also has a simulated shop
that replays them, and a shop log that shows a planner only what a shop can know. Four forecasters,
four ways to treat an empty shelf and three ways to tune an order level can run that shop. How the new
training loss would be judged was [written down](docs/censored-loss.md#what-counts-as-better) before it
ran on the real sales.

```sh
uv sync
uv run python scripts/link_openmp.py  # on a Mac: lets LightGBM find OpenMP, in this environment only
uv run shelffog fetch vn2
uv run pytest
```

```python
from pathlib import Path
from shelffog.data import load_vn2

shop = load_vn2(Path(".cache"))
shop.sales  # units sold, one line per product in a store, one column per week
shop.in_stock  # False when the shelf was empty at the end of the week
```

The files have limits that matter for this question: see
[what they can't show](docs/DATA_TERMS.md#what-the-files-cant-show).

A second set, daily fresh-food sales with a mark for every empty hour, can be downloaded and read too.
Too few of its rows are complete enough to build results on: see the
[data profile](docs/data-profile.md).

[How the shop works](docs/method.md) explains the rules, what a planner may see and how that is
checked.

## One week after another

A weekly job can call a planner on a shop's own log. No real shop's log is here. So the first line writes
the log of a **simulated** shop, where people want what was recorded as sold. The second one orders from
it:

```sh
uv run python eval/shop_log.py
uv run shelffog run --until 2022-06-06
```

There is one file per week in `.cache/shop/weeks/`. It says what to order, whether the trees have learned
anew, which rows raise an alarm and what the alarm suspects, and which version wrote it. A second call
gives the same files again. If one would come out differently, the command stops and overwrites nothing.
So a log with a new product needs a new folder. Only the form of a log is checked, not whether its weeks
and units add up.

The trees learn every 13 weeks. Alarms are for a person to read and change no order. One of the four
numbers behind them is mute: `empty`, the share of weeks that sold out, can't raise an alarm here,
because its level lies just out of reach. [Their page](docs/alarms.md) says why, and how little these
alarms notice. With `--planner trees/floor/share/from-1.0/on-alarms`, the trees learn anew by alarms
instead, which wasn't shown to be better.

## In the browser

There is a page on which you run one shelf for half a year, on real sales, and see only what the
shop sees. The shop and three of the planners run [in your browser](docs/method.md#the-shop-in-the-browser),
and every number equals Python's. It is not online yet:

```sh
cd web && npm ci && npm run dev
```

There is also a [browser check](web/model-check/README.md) of whether a small forecasting model runs
well enough on a visitor's own device.

## Data and licence

The sales come from the [VN2 Inventory Planning Challenge](https://supchains.com/vn2-inventory-competition/)
by Nicolas Vandeput (SupChains), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The
fresh-food sales are [FreshRetailNet-LT](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT)
by Dingdong-Inc, under the same licence. See the [data terms](docs/DATA_TERMS.md). The code is under [Apache-2.0](LICENSE).
