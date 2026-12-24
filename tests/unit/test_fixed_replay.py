"""Twenty made-up rows, played by each kind of planner. Any change in cost fails.

If a change is intended, copy the new numbers from the failure and say why in the commit.
"""

import numpy as np
import pytest
from support.build import MONDAY, demand, open_log
from support.fresh import run_apart
from support.planners import SETTINGS

from eval.opening import one_by_one
from shelffog import roster
from shelffog.roster import entries
from shelffog.rules import VN2
from shelffog.shop import Shop, replay

NAMES = [
    f"{'YARDSTICK ' if view == 'all-sales' else ''}{name}/{view}/{tuner}/from-1.0"
    for name in roster.FORECASTERS
    for view in roster.views_of(name)
    for tuner in ("share", "adaptive", "replay")
]
COSTS = {
    "average/none/share/from-1.0": 19562,
    "average/none/replay/from-1.0": 17872,
    "average/drop/share/from-1.0": 20988,
    "average/drop/replay/from-1.0": 23676,
    "average/floor/share/from-1.0": 18338,
    "average/floor/replay/from-1.0": 15756,
    "YARDSTICK average/all-sales/share/from-1.0": 18320,
    "YARDSTICK average/all-sales/replay/from-1.0": 15458,
    "tsb/none/share/from-1.0": 23314,
    "tsb/none/replay/from-1.0": 23422,
    "tsb/drop/share/from-1.0": 22124,
    "tsb/drop/replay/from-1.0": 27560,
    "tsb/floor/share/from-1.0": 21186,
    "tsb/floor/replay/from-1.0": 18460,
    "YARDSTICK tsb/all-sales/share/from-1.0": 21752,
    "YARDSTICK tsb/all-sales/replay/from-1.0": 17458,
    "average/none/adaptive/from-1.0": 19878,
    "average/drop/adaptive/from-1.0": 21884,
    "average/floor/adaptive/from-1.0": 19262,
    "YARDSTICK average/all-sales/adaptive/from-1.0": 18634,
    "tsb/none/adaptive/from-1.0": 21980,
    "tsb/drop/adaptive/from-1.0": 25238,
    "tsb/floor/adaptive/from-1.0": 19914,
    "YARDSTICK tsb/all-sales/adaptive/from-1.0": 19382,
}
# The sums inside the trees may be rounded differently on other machines. Here, a Mac with Apple's
# processor and Linux on x86-64 agree.
TREES = {
    "trees/none/share/from-1.0": 26328,
    "trees/none/replay/from-1.0": 29792,
    "trees/drop/share/from-1.0": 23086,
    "trees/drop/replay/from-1.0": 31704,
    "trees/floor/share/from-1.0": 21738,
    "trees/floor/replay/from-1.0": 22942,
    "YARDSTICK trees/all-sales/share/from-1.0": 20144,
    "YARDSTICK trees/all-sales/replay/from-1.0": 18334,
    "trees/none/adaptive/from-1.0": 21790,
    "trees/drop/adaptive/from-1.0": 25210,
    "trees/floor/adaptive/from-1.0": 20098,
    "YARDSTICK trees/all-sales/adaptive/from-1.0": 18686,
    "count-trees/none/share/from-1.0": 23300,
    "count-trees/none/adaptive/from-1.0": 22818,
    "count-trees/none/replay/from-1.0": 30730,
    "count-trees/floor/share/from-1.0": 21854,
    "count-trees/floor/adaptive/from-1.0": 20904,
    "count-trees/floor/replay/from-1.0": 21710,
    "count-trees/censored/share/from-1.0": 22118,
    "count-trees/censored/adaptive/from-1.0": 19594,
    "count-trees/censored/replay/from-1.0": 20496,
    "YARDSTICK count-trees/all-sales/share/from-1.0": 19848,
    "YARDSTICK count-trees/all-sales/adaptive/from-1.0": 18500,
    "YARDSTICK count-trees/all-sales/replay/from-1.0": 18024,
}


def fixed_cost(name: str) -> int:
    """The cost of 90 weeks, more than a year, so that the season plays its part too."""
    rng = np.random.default_rng(20)
    level = rng.uniform(0.3, 9, (20, 1))
    wave = 1 + 0.4 * np.sin(np.arange(90) * 2 * np.pi / 52)
    wanted = rng.poisson(level * wave)
    for row in range(6):
        wanted[row, : 7 * row] = 0
    hidden = rng.random(wanted.shape) < 0.03
    wanted[hidden] = 0
    joined = one_by_one(wanted, hidden, 0, VN2)
    shop = Shop(demand(wanted, hidden, MONDAY), VN2, joined.stock, joined.opens)
    entry = dict(entries(SETTINGS))[name]
    # Settings chosen later on real sales must not change this test.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(roster._roster, name, entry)
        replay(shop, name, open_log(shop, all_sales_shown=entry.all_sales_shown))
    return int(shop.ledger().cost.sum())


def test_the_costs_are_the_same_on_every_system() -> None:
    names = [name for name in NAMES if "trees/" not in name]
    assert {name: fixed_cost(name) for name in names} == COSTS


def tree_costs() -> dict[str, int]:
    return {name: fixed_cost(name) for name in NAMES if "trees/" in name}


def test_the_costs_with_trees_are_the_same_in_every_process() -> None:
    assert run_apart(tree_costs) == tree_costs() == TREES
