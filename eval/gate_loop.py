"""Does a planner that learns from its own sales do real damage, and would a dashboard notice?

Usage: uv run python eval/gate_loop.py [--results FOLDER]

It reads the finished cells of the grid, for a lost sale at 10, and runs no planner.

Damage is the cost with own sales as they are, divided by the cost with all sales shown, minus 1.
The dashboard picks the view with the lowest forecast error on its own sales. It is right if no view
has a lower true cost. All sales shown is a yardstick, so it can't be picked.

The intervals resample whole products, then whole stores, 4,000 times. Each time, both costs come
from the same products or stores.
"""

import argparse
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import Cell
from eval.grid import RESULTS
from eval.measure import Run, code_digest, read_result, settings_of
from eval.periods import VALIDATE

STUDY = "vn2"
SCOPE = (
    'Dataset: the weekly sales of VN2 alone. "On every dataset" means this one: of the daily\n'
    "dataset, 198 rows qualified where 300 were required beforehand."
)
MODELS = ("trees", "average")
JUDGE, CHECK = "share", "replay"
VIEWS = ("none", "drop", "floor")
SHOWN = "all-sales"
LOST = 10
SMALL = 0.10
RESAMPLES, SEED = 4000, 1
Results = Mapping[Cell, Mapping[str, Any]]


class CantJudge(Exception):
    """The results are not complete, or don't belong together."""


@dataclass(frozen=True)
class Interval:
    by: str
    clusters: int
    low: float
    high: float

    @property
    def width(self) -> float:
        return self.high - self.low


@dataclass(frozen=True)
class Verdict:
    """What one model shows under one tuner. ``errors`` and ``costs`` are by view."""

    model: str
    tuner: str
    damage: float
    intervals: tuple[Interval, Interval]
    errors: dict[str, float]
    costs: dict[str, int]

    @property
    def wider(self) -> Interval:
        return max(self.intervals, key=lambda interval: interval.width)

    @property
    def small(self) -> bool:
        return self.wider.high < SMALL

    @property
    def pick(self) -> str:
        return min(self.errors, key=lambda view: self.errors[view])

    @property
    def cheapest(self) -> str:
        return min(self.costs, key=lambda view: self.costs[view])

    @property
    def right(self) -> bool:
        return self.costs[self.pick] == self.costs[self.cheapest]


def cells() -> list[Cell]:
    return [
        Cell(STUDY, model, view, tuner, LOST)
        for model in MODELS
        for tuner in (JUDGE, CHECK)
        for view in (*VIEWS, SHOWN)
    ]


def read(folder: Path) -> dict[Cell, dict[str, Any]]:
    found = {}
    for cell in cells():
        result = read_result(folder / f"{cell.key}.json")
        if result is None:
            raise CantJudge(f"no result for {cell.key}")
        run = Run(STUDY, VALIDATE, cell.planner({}), LOST)
        if (result["code"], result["settings"]) != (code_digest(), settings_of(run)):
            raise CantJudge(f"{cell.key} is out of date: run the grid again")
        found[cell] = result
    return found


def check(results: Results) -> None:
    """All cells there, all about the same rows and weeks, and each one labelled as what it is."""
    same = ("code", "sales", "span", "scored_from", "scored_to", "rows", "products", "stores")
    one = None
    for cell in cells():
        if cell not in results:
            raise CantJudge(f"no result for {cell.key}")
        result = results[cell]
        named = cell.planner({})
        labels = (result["all_sales_shown"], result["truth_tuned"], result["planner"])
        if labels != (cell.view == SHOWN, False, named) or result["lost_sale"] != LOST:
            raise CantJudge(f"{cell.key} holds the result of something else")
        if result["study"] != STUDY or result["span"] != "validate":
            raise CantJudge(f"{cell.key} is not about the validation year")
        one = one or result
        differs = [name for name in same if result[name] != one[name]]
        if differs:
            raise CantJudge(f"{cell.key} differs from the other cells in: {', '.join(differs)}")


def interval(by: str, own: Any, shown: Any, clusters: Any) -> Interval:
    """The middle 95% of the damage, with whole clusters drawn again and again."""
    names, member = np.unique(np.asarray(clusters), return_inverse=True)
    totals = np.stack([np.bincount(member, np.asarray(cost)) for cost in (own, shown)])
    draws = np.random.default_rng(SEED).integers(0, len(names), (RESAMPLES, len(names)))
    mine, base = totals[:, draws].sum(axis=2)
    if not (base > 0).all():
        raise CantJudge(f"by {by}: the cost with all sales shown is zero in a resample")
    low, high = np.percentile(mine / base - 1, [2.5, 97.5])
    return Interval(by, len(names), float(low), float(high))


def verdict(results: Results, model: str, tuner: str) -> Verdict:
    found = {view: results[Cell(STUDY, model, view, tuner, LOST)] for view in (*VIEWS, SHOWN)}
    own, shown = found["none"]["cost"], found[SHOWN]["cost"]
    if sum(shown) == 0:
        raise CantJudge("the cost with all sales shown is zero")
    errors = {}
    for view in VIEWS:
        sales = sum(found[view]["own_sales"])
        errors[view] = sum(found[view]["forecast_error"]) / sales if sales else float("inf")
    return Verdict(
        model,
        tuner,
        sum(own) / sum(shown) - 1,
        (
            interval("product", own, shown, found["none"]["products"]),
            interval("store", own, shown, found["none"]["stores"]),
        ),
        errors,
        {view: sum(found[view]["cost"]) for view in VIEWS},
    )


def yes(value: bool) -> str:
    return "yes" if value else "no"


def report(results: Results) -> str:
    """The whole printout. Its order is fixed: how sure we are comes before how much it is."""
    check(results)
    pairs = [(tuner, model) for tuner in (JUDGE, CHECK) for model in MODELS]
    verdicts = {pair: verdict(results, pair[1], pair[0]) for pair in pairs}
    judged = [verdicts[JUDGE, model] for model in MODELS]
    some = results[cells()[0]]
    lines = [
        SCOPE,
        f"Scored: {some['scored_from']} to {some['scored_to']}, {len(some['rows'])} rows, "
        f"lost sale at {LOST}.",
        f"Judged on the tuner '{JUDGE}'. '{CHECK}' is a cross-check.",
        f"YARDSTICK: '{SHOWN}' is no planner that a shop could run.",
        "",
        f"1. Damage, 95% intervals ({RESAMPLES:,} resamples, seed {SEED})",
    ]
    for (tuner, model), found in verdicts.items():
        lines += [
            f"   {tuner}, {model}, by {part.by} ({part.clusters}): "
            f"{part.low:+.1%} to {part.high:+.1%}" + (" (wider)" if part is found.wider else "")
            for part in found.intervals
        ]
    lines += ["", "2. Damage"]
    for (tuner, model), found in verdicts.items():
        lines.append(f"   {tuner}, {model}: {found.damage:+.1%}")
    lines += ["", "3. The dashboard's pick, by forecast error on own sales, with the true cost"]
    for (tuner, model), found in verdicts.items():
        lines += [
            f"   {tuner}, {model}, {view}: error {found.errors[view]:.1%}, true cost {cost(costs)}"
            + (" <- picked" if view == found.pick else "")
            + (" <- cheapest" if view == found.cheapest else "")
            for view, costs in found.costs.items()
        ]
        lines.append(f"   {tuner}, {model}: the pick is a cheapest one: {yes(found.right)}")
    lines += ["", "4. Dead rows, and weeks at the lowest and highest level"]
    for tuner, model in pairs:
        for view in (*VIEWS, SHOWN):
            result = results[Cell(STUDY, model, view, tuner, LOST)]
            label = "YARDSTICK " if view == SHOWN else ""
            lines.append(
                f"   {tuner}, {model}, {label}{view}: {sum(result['dead'])} dead, "
                f"{sum(result['dead_but_wanted'])} of them still wanted; "
                f"{result['periods_at_lowest_level']} lowest, "
                f"{result['periods_at_highest_level']} highest of {result['periods']}"
            )
    lines += ["", "5. Do the two tuners agree?"]
    for model in MODELS:
        one, two = verdicts[JUDGE, model], verdicts[CHECK, model]
        lines += [
            f"   {model}: damage surely below {SMALL:.0%}: {yes(one.small)} and {yes(two.small)}, "
            f"{'agree' if one.small == two.small else 'DISAGREE'}",
            f"   {model}: the dashboard picks right: {yes(one.right)} and {yes(two.right)}, "
            f"{'agree' if one.right == two.right else 'DISAGREE'}",
        ]
    small, right = all(found.small for found in judged), all(found.right for found in judged)
    lines += [
        "",
        f"6. STOP CONDITIONS {'MET' if small and right else 'NOT MET'}",
        f"   damage surely below {SMALL:.0%} for both models: {yes(small)}",
        f"   the dashboard picks right for both models: {yes(right)}",
    ]
    if small and not right:
        lines.append("   Go on, and drop the claim that the damage is large.")
    if right and not small:
        lines.append("   Go on, and drop the claim that the dashboard misleads.")
    return "\n".join(lines)


def cost(value: int) -> str:
    """Costs are kept in tenths of a euro."""
    return f"€{value / 10:,.1f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Judge the loop on the finished grid.")
    parser.add_argument("--results", type=Path, default=RESULTS)
    asked = parser.parse_args()
    try:
        print(report(read(asked.results)))
    except CantJudge as error:
        print(f"CAN'T JUDGE: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
