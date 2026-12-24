"""Does a planner that learns from its own sales do real damage, and would a dashboard notice?

Usage: uv run python eval/gate_loop.py [--results FOLDER]

It reads the finished cells of the grid, for a lost sale at 10, and runs no planner.

Damage is the cost with own sales as they are, divided by the cost with all sales shown, minus 1.
Where a tuner ends up depends on the level it began with, so everything is judged from three
starting levels. Damage is claimed only if both intervals lie above zero from every one of them.

The dashboard picks the view with the lowest forecast error on its own sales. It is right if no view
has a lower true cost. All sales shown is a yardstick, so it can't be picked.

The intervals resample whole products, then whole stores, 4,000 times. Each time, both costs come
from the same products or stores. The year is the same in all of them.
"""

import argparse
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import Cell, LevelAtEdge, MissingLevel, TruthLevels, read_truth
from eval.grid import RESULTS
from eval.measure import Run, code_digest, read_result, settings_of
from eval.periods import VALIDATE
from shelffog.level import STARTS

STUDY, ZEROS = "vn2", "vn2-zeros"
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
DEPENDS = "DEPENDS ON THE STARTING LEVEL"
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
class Gap:
    """How much more one planner costs than another, as a share and in tenths of a euro."""

    share: float
    intervals: tuple[Interval, Interval]
    holding: int
    lost_sales: int
    lost_units: tuple[int, int]

    @property
    def wider(self) -> Interval:
        return max(self.intervals, key=lambda interval: interval.width)

    @property
    def surely_above(self) -> float:
        """Both intervals lie above this."""
        return min(interval.low for interval in self.intervals)

    @property
    def small(self) -> bool:
        return self.wider.high < SMALL

    @property
    def mostly_holding(self) -> bool:
        return self.holding > self.lost_sales


@dataclass(frozen=True)
class Verdict:
    """What one model shows under one tuner from one starting level, by view where it says so."""

    start: float
    damage: Gap
    errors: dict[str, float]
    costs: dict[str, int]
    pick: str
    cheapest: str
    missed: Gap  # by the dashboard's pick

    @property
    def right(self) -> bool:
        return self.costs[self.pick] == self.costs[self.cheapest]


Verdicts = list[Verdict]  # one for each starting level


def tuned_cells(study: str) -> list[Cell]:
    return [
        Cell(study, model, view, tuner, LOST, start)
        for model in MODELS
        for tuner in (JUDGE, CHECK)
        for view in (*VIEWS, SHOWN)
        for start in STARTS
    ]


def fixed_cells() -> list[Cell]:
    """Each planner at its own cheapest level of the tuning period."""
    return [Cell(STUDY, model, view, "truth", LOST) for model in MODELS for view in ("none", SHOWN)]


def cells() -> list[Cell]:
    return tuned_cells(STUDY) + fixed_cells() + tuned_cells(ZEROS)


def read(
    folder: Path, truth: TruthLevels, needed: Sequence[Cell] = ()
) -> dict[Cell, dict[str, Any]]:
    """A fixed level is left out only if the cheapest one was the highest there is.

    ``needed`` are the cells that a judge reads. Without them, they are those of this one.
    """
    found = {}
    for cell in needed or cells():
        try:
            planner = cell.planner(truth)
        except LevelAtEdge:
            continue
        except MissingLevel as error:
            raise CantJudge(str(error)) from error
        result = read_result(folder / f"{cell.key}.json")
        if result is None:
            raise CantJudge(f"no result for {cell.key}")
        run = Run(cell.study, VALIDATE, planner, LOST)
        now = (planner, code_digest(), settings_of(run))
        if (result["planner"], result["code"], result["settings"]) != now:
            raise CantJudge(f"{cell.key} is out of date: run the grid again")
        found[cell] = result
    return found


def check(results: Results, needed: Sequence[Cell] = ()) -> None:
    """All cells there, all about the same rows and weeks, and each one labelled as what it is."""
    everywhere = (
        *("code", "commit", "libraries", "machine"),
        *("span", "scored_from", "scored_to", "rows", "products", "stores"),
    )
    in_a_study = ("sales", "opened", "opened_without_stock")
    first: dict[str, Mapping[str, Any]] = {}
    for cell in needed or cells():
        if cell not in results:
            if cell.tuner == "truth":
                continue
            raise CantJudge(f"no result for {cell.key}")
        result = results[cell]
        fixed = cell.tuner == "truth"
        named = result["planner"].partition("@")[0] if fixed else result["planner"]
        wanted = cell.planner({cell.forecaster: {cell.view: {str(LOST): 1.0}}}).partition("@")[0]
        labels = (result["all_sales_shown"], result["truth_tuned"], named)
        if labels != (cell.view == SHOWN, fixed, wanted) or result["lost_sale"] != LOST:
            raise CantJudge(f"{cell.key} holds the result of something else")
        if result["study"] != cell.study or result["span"] != "validate":
            raise CantJudge(f"{cell.key} is not about the validation year")
        if result["commit"].endswith("-changed"):
            raise CantJudge(f"{cell.key} was run with changes that are in no commit")
        one = first.setdefault(cell.study, result)
        differs = [name for name in in_a_study if result[name] != one[name]]
        differs += [name for name in everywhere if result[name] != first[STUDY][name]]
        if differs:
            raise CantJudge(f"{cell.key} differs from the other cells in: {', '.join(differs)}")


def interval(by: str, own: Any, shown: Any, clusters: Any) -> Interval:
    """The middle 95% of the extra cost, with whole clusters drawn again and again."""
    names, member = np.unique(np.asarray(clusters), return_inverse=True)
    totals = np.stack([np.bincount(member, np.asarray(cost)) for cost in (own, shown)])
    draws = np.random.default_rng(SEED).integers(0, len(names), (RESAMPLES, len(names)))
    mine, base = totals[:, draws].sum(axis=2)
    if not (base > 0).all():
        raise CantJudge(f"by {by}: the cost to compare with is zero in a resample")
    low, high = np.percentile(mine / base - 1, [2.5, 97.5])
    return Interval(by, len(names), float(low), float(high))


def compare(one: Mapping[str, Any], other: Mapping[str, Any]) -> Gap:
    mine, base = one["cost"], other["cost"]
    if sum(base) == 0:
        raise CantJudge("the cost to compare with is zero")
    units = (sum(one["lost_units"]), sum(other["lost_units"]))
    lost_sales = LOST * (units[0] - units[1])
    return Gap(
        sum(mine) / sum(base) - 1,
        (
            interval("product", mine, base, one["products"]),
            interval("store", mine, base, one["stores"]),
        ),
        # The weekly goods never expire, so all the rest is holding cost.
        sum(mine) - sum(base) - lost_sales,
        lost_sales,
        units,
    )


def verdict(results: Results, study: str, model: str, tuner: str, start: float) -> Verdict:
    found = {
        view: results[Cell(study, model, view, tuner, LOST, start)] for view in (*VIEWS, SHOWN)
    }
    errors = {}
    for view in VIEWS:
        sales = sum(found[view]["own_sales"])
        errors[view] = sum(found[view]["forecast_error"]) / sales if sales else float("inf")
    costs = {view: sum(found[view]["cost"]) for view in VIEWS}
    pick, cheapest = min(VIEWS, key=errors.__getitem__), min(VIEWS, key=costs.__getitem__)
    return Verdict(
        start,
        compare(found["none"], found[SHOWN]),
        errors,
        costs,
        pick,
        cheapest,
        compare(found[pick], found[cheapest]),
    )


def yes(value: bool) -> str:
    return "yes" if value else "no"


def starts_of(found: Verdicts, holds: Callable[[Verdict], bool]) -> str:
    return ", ".join(f"{one.start:g}" for one in found if holds(one)) or "none"


def harmful(found: Verdicts) -> bool:
    return all(one.damage.surely_above > 0 for one in found)


def small(found: Verdicts) -> bool:
    return all(one.damage.small for one in found)


def right(found: Verdicts) -> bool:
    return all(one.right for one in found)


def misled(found: Verdicts) -> bool:
    return all(not one.right and one.missed.surely_above > 0 for one in found)


def judgement(found: Verdicts) -> str:
    """Never one figure for the three: which of them would be the right one?"""
    if harmful(found):
        also = f", and surely below {SMALL:.0%}" if small(found) else ""
        return f"DAMAGE from every start{also}"
    if small(found):
        return f"surely below {SMALL:.0%} from every start, and no damage is claimed"
    above = starts_of(found, lambda one: one.damage.surely_above > 0)
    below = starts_of(found, lambda one: one.damage.small)
    if above == below == "none":
        return f"{DEPENDS}, or the sales are too few: no start settles it, no damage is claimed"
    return (
        f"{DEPENDS}: surely above 0% from {above}, surely below {SMALL:.0%} from {below}; "
        "no damage is claimed"
    )


def cause(found: Verdicts, fixed: Gap | None) -> str:
    if not harmful(found):
        return "none named, because no damage is claimed"
    if any(one.damage.mostly_holding for one in found):
        where = starts_of(found, lambda one: one.damage.mostly_holding)
        return (
            "ORDERING TOO MUCH. Not shown to come from hidden demand: "
            f"most of the extra cost is holding cost (starts: {where})"
        )
    if fixed is None:
        return "not known, because there is no cheapest fixed level to compare with"
    if fixed.surely_above > 0:
        return "HIDDEN DEMAND IN THE FORECAST: the damage is there at fixed levels too"
    return "THE SWINGING TUNER: at fixed levels no damage is clear"


def in_words(gap: Gap) -> str:
    return (
        f"surely above 0%: {yes(gap.surely_above > 0)}, "
        f"surely above {SMALL:.0%}: {yes(gap.surely_above > SMALL)}"
    )


def ranges(gap: Gap) -> str:
    return ", ".join(f"by {part.by} {part.low:+.1%} to {part.high:+.1%}" for part in gap.intervals)


def parts(gap: Gap) -> str:
    return (
        f"holding {cost(gap.holding)}, lost sales {cost(gap.lost_sales)}; "
        f"lost units {gap.lost_units[0]:,} against {gap.lost_units[1]:,}"
    )


def fixed_gaps(results: Results) -> dict[str, tuple[str, Gap] | None]:
    """By model: the two levels in words, and the damage there."""
    found: dict[str, tuple[str, Gap] | None] = {}
    for model in MODELS:
        own, shown = (Cell(STUDY, model, view, "truth", LOST) for view in ("none", SHOWN))
        if own not in results or shown not in results:
            found[model] = None
            continue
        levels = [results[cell]["planner"].partition("@")[2] for cell in (own, shown)]
        words = f"own sales at {levels[0]}, all sales at {levels[1]}"
        found[model] = (words, compare(results[own], results[shown]))
    return found


def report(results: Results) -> str:
    """The whole printout. Its order is fixed: how sure we are comes before how much it is."""
    check(results)
    pairs = [(tuner, model) for tuner in (JUDGE, CHECK) for model in MODELS]

    def all_verdicts(study: str) -> dict[tuple[str, str], Verdicts]:
        return {
            (tuner, model): [verdict(results, study, model, tuner, start) for start in STARTS]
            for tuner, model in pairs
        }

    verdicts, fixed = all_verdicts(STUDY), fixed_gaps(results)
    some = results[cells()[0]]
    each = [(pair, one) for pair, found in verdicts.items() for one in found]
    clusters = verdicts[pairs[0]][0].damage.intervals
    lines = [
        SCOPE,
        f"Scored: {some['scored_from']} to {some['scored_to']}, {len(some['rows'])} rows, "
        f"lost sale at {LOST}.",
        f"Opened without any stock: {sum(some['opened_without_stock'])} of {sum(some['opened'])} "
        "rows that opened.",
        f"Judged on the tuner '{JUDGE}'. '{CHECK}' is a cross-check. Each one starts from the "
        f"levels {', '.join(f'{start:g}' for start in STARTS)}.",
        f"YARDSTICK: '{SHOWN}' and fixed levels are no planners that a shop could run.",
        f"The forecast settings and the target of '{JUDGE}' were learned with all sales shown. "
        "That favours the YARDSTICK.",
        "",
        f"1. Damage, 95% intervals ({RESAMPLES:,} resamples, seed {SEED}), for this year and "
        "these shops",
        f"   {clusters[0].clusters} products and {clusters[1].clusters} stores are drawn again. "
        "The year is one draw, and no interval shows how another year would differ.",
    ]
    for (tuner, model), one in each:
        lines += [
            f"   {tuner}, {model}, start {one.start:g}, by {part.by}: "
            f"{part.low:+.1%} to {part.high:+.1%}"
            + (" (wider)" if part is one.damage.wider else "")
            for part in one.damage.intervals
        ]
        lines.append(f"   {tuner}, {model}, start {one.start:g}, {in_words(one.damage)}")
    lines += ["", "2. Damage, where the extra cost lies, and its cause"]
    for (tuner, model), found in verdicts.items():
        lines += [
            f"   {tuner}, {model}, start {one.start:g}: {one.damage.share:+.1%}. "
            f"Extra {parts(one.damage)}"
            for one in found
        ]
        gap = fixed[model]
        lines += [
            f"   {tuner}, {model}: {judgement(found)}",
            f"   {tuner}, {model}, cause: {cause(found, gap and gap[1])}",
        ]
    for model, there in fixed.items():
        name = f"   YARDSTICK {model}, cheapest fixed levels of the tuning period"
        if there is None:
            lines.append(f"{name}: none, because the cheapest was the highest there is")
            continue
        words, gap_there = there
        lines += [
            f"{name}: {words}",
            f"{name}: {gap_there.share:+.1%}, {ranges(gap_there)}; {in_words(gap_there)}",
            f"{name}: extra {parts(gap_there)}",
        ]
    lines += ["", "3. The dashboard's pick, by forecast error on own sales, with the true cost"]
    for (tuner, model), one in each:
        name = f"   {tuner}, {model}, start {one.start:g}"
        lines += [
            f"{name}, {view}: error {one.errors[view]:.1%}, true cost {cost(costs)}"
            + (" <- picked" if view == one.pick else "")
            + (" <- cheapest" if view == one.cheapest else "")
            for view, costs in one.costs.items()
        ]
        if one.right:
            lines.append(f"{name}: the pick is a cheapest one: yes")
            continue
        claim = "" if one.missed.surely_above > 0 else ". This includes zero: NOTHING CLAIMED"
        lines.append(
            f"{name}: the pick is a cheapest one: no. It costs {one.missed.share:.1%} more, "
            f"{ranges(one.missed)}{claim}"
        )
    for (tuner, model), found in verdicts.items():
        lines.append(f"   {tuner}, {model}: the dashboard {dashboard(found)}")
    lines += ["", "4. Dead rows, and weeks at the lowest and highest level"]
    for tuner, model in pairs:
        for view in (*VIEWS, SHOWN):
            for start in STARTS:
                result = results[Cell(STUDY, model, view, tuner, LOST, start)]
                label = "YARDSTICK " if view == SHOWN else ""
                lines.append(
                    f"   {tuner}, {model}, {label}{view}, start {start:g}: "
                    f"{sum(result['dead'])} dead, "
                    f"{sum(result['dead_but_wanted'])} of them still wanted; "
                    f"{result['periods_at_lowest_level']} lowest, "
                    f"{result['periods_at_highest_level']} highest of {result['periods']}"
                )
    lines += ["", "5. Do the two tuners agree, from every start?"]
    questions = (
        ("damage surely above 0%", harmful),
        (f"damage surely below {SMALL:.0%}", small),
        ("the dashboard picks right", right),
    )
    for model in MODELS:
        for words, holds in questions:
            one_says, two_says = holds(verdicts[JUDGE, model]), holds(verdicts[CHECK, model])
            lines.append(
                f"   {model}: {words}: {yes(one_says)} and {yes(two_says)}, "
                f"{'agree' if one_says == two_says else 'DISAGREE'}"
            )
    lines += ["", *conclusion([verdicts[JUDGE, model] for model in MODELS])]
    lines += ["", "7. NOT JUDGED: the same with weeks marked as out of stock as zero demand"]
    for (tuner, model), found in all_verdicts(ZEROS).items():
        lines += [
            f"   {tuner}, {model}, start {one.start:g}: damage {one.damage.share:+.1%}, "
            f"{ranges(one.damage)}; pick {one.pick}, cheapest {one.cheapest}"
            for one in found
        ]
    return "\n".join(lines)


def dashboard(found: Verdicts) -> str:
    if right(found):
        return "picks a cheapest one from every start"
    if misled(found):
        return "MISLEADS from every start"
    if any(one.right for one in found) and not all(one.right for one in found):
        return f"{DEPENDS}: right from {starts_of(found, lambda one: one.right)}; nothing claimed"
    return "picks a dearer one from every start, but not surely: nothing claimed"


def conclusion(judged: list[Verdicts]) -> list[str]:
    all_small, all_right = all(map(small, judged)), all(map(right, judged))
    lines = [
        f"6. STOP CONDITIONS {'MET' if all_small and all_right else 'NOT MET'}",
        f"   damage surely below {SMALL:.0%} for both models, from every start: {yes(all_small)}",
        f"   the dashboard picks right for both models, from every start: {yes(all_right)}",
    ]
    if not (all_small and all_right):
        lines.append("   NOT MET is no proof of damage, nor of a misleading dashboard.")
    for model, found in zip(MODELS, judged, strict=True):
        above = [all(one.damage.surely_above > least for one in found) for least in (0, SMALL)]
        lines += [
            f"   {model}: damage surely above 0% from every start: {yes(above[0])}; "
            f"surely above {SMALL:.0%}: {yes(above[1])}",
            f"   {model}: {judgement(found)}",
            f"   {model}: the dashboard {dashboard(found)}",
        ]
    if all_small and not all_right:
        lines.append("   Go on, and drop the claim that the damage is large.")
    if all_right and not all_small:
        lines.append("   Go on, and drop the claim that the dashboard misleads.")
    return lines


def cost(value: int) -> str:
    """Costs are kept in tenths of a euro."""
    return f"{'-' if value < 0 else ''}€{abs(value) / 10:,.1f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Judge the loop on the finished grid.")
    parser.add_argument("--results", type=Path, default=RESULTS)
    asked = parser.parse_args()
    try:
        print(report(read(asked.results, read_truth())))
    except CantJudge as error:
        print(f"CAN'T JUDGE: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
