"""Twenty made-up rows, played by each kind of planner. Any change in cost fails.

If a change is intended, copy the new numbers from the failure and say why in the commit.
"""

import platform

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
    f"{'YARDSTICK ' if view == 'all-sales' else ''}vn2/{name}/{view}/{tuner}"
    for name in roster.FORECASTERS
    for view in roster.VIEWS
    for tuner in ("share", "replay")
]
COSTS = {
    "vn2/average/none/share": 19562,
    "vn2/average/none/replay": 17872,
    "vn2/average/drop/share": 20988,
    "vn2/average/drop/replay": 23676,
    "vn2/average/floor/share": 18338,
    "vn2/average/floor/replay": 15756,
    "YARDSTICK vn2/average/all-sales/share": 18320,
    "YARDSTICK vn2/average/all-sales/replay": 15458,
    "vn2/tsb/none/share": 23314,
    "vn2/tsb/none/replay": 23422,
    "vn2/tsb/drop/share": 22124,
    "vn2/tsb/drop/replay": 27560,
    "vn2/tsb/floor/share": 21186,
    "vn2/tsb/floor/replay": 18460,
    "YARDSTICK vn2/tsb/all-sales/share": 21752,
    "YARDSTICK vn2/tsb/all-sales/replay": 17458,
}
# The sums inside the trees may be rounded differently elsewhere.
TREES = {
    "Darwin arm64": {
        "vn2/trees/none/share": 26328,
        "vn2/trees/none/replay": 29792,
        "vn2/trees/drop/share": 23086,
        "vn2/trees/drop/replay": 31704,
        "vn2/trees/floor/share": 21738,
        "vn2/trees/floor/replay": 22942,
        "YARDSTICK vn2/trees/all-sales/share": 20144,
        "YARDSTICK vn2/trees/all-sales/replay": 18334,
    }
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
    joined = one_by_one(wanted, hidden, 0, 13, VN2)
    shop = Shop(demand(wanted, hidden, MONDAY), VN2, joined.stock, joined.opens)
    entry = dict(entries({"vn2": SETTINGS}))[name]
    # Settings chosen later on real sales must not change this test.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(roster._roster, name, entry)
        replay(shop, name, open_log(shop, all_sales_shown=entry.all_sales_shown))
    return int(shop.ledger().cost.sum())


def test_the_costs_are_the_same_on_every_system() -> None:
    names = [name for name in NAMES if "/trees/" not in name]
    assert {name: fixed_cost(name) for name in names} == COSTS


def tree_costs() -> dict[str, int]:
    return {name: fixed_cost(name) for name in NAMES if "/trees/" in name}


def test_the_costs_with_trees_are_the_same_on_each_kind_of_machine() -> None:
    found = run_apart(tree_costs)
    assert found == tree_costs()
    kind = f"{platform.system()} {platform.machine()}"
    assert kind in TREES, f"no costs are written down for {kind}: {found}"
    assert found == TREES[kind]
