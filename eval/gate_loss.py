"""Do trees whose loss knows what an empty shelf means earn their place?

Usage: uv run python eval/gate_loss.py [--results FOLDER]

It reads the finished cells of the grid, for a lost sale at 10, and runs no planner.

Judged are the count trees with the view "censored" against the trees with the view "floor", both
with the tuner "share", from three starting levels.

- They beat "floor" if they cost at least 3% less from every start, and both intervals of the
  difference, by product and by store, lie below zero from every start.
- "floor" is enough if it recovers at least 90% of the damage from every start. The damage is what
  the trees cost more with their own sales as they are than with all sales shown.
- If they don't beat "floor", and "floor" is enough, they are dropped.
- If they don't beat "floor", and "floor" is not enough, the rule orders no drop, but nothing is
  claimed for them either.

The rest of the printout decides nothing. docs/censored-loss.md says what was known beforehand.
"""

import argparse
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import Cell, read_cells, read_truth
from eval.gate_loop import (
    JUDGE,
    LOST,
    SHOWN,
    STUDY,
    CantJudge,
    Gap,
    Results,
    check,
    compare,
    cost,
    parts,
    ranges,
    read,
)
from eval.grid import RESULTS
from shelffog.level import STARTS
from shelffog.roster import FORECASTERS, views_of

Arm = tuple[str, str]  # a forecaster and its view
NEW: Arm = ("count-trees", "censored")
OLD: Arm = ("trees", "floor")
BELIEVES: Arm = ("trees", "none")
YARDSTICK: Arm = ("trees", SHOWN)
NEEDED, ENOUGH = 0.03, 0.90
ADAPTIVE = "adaptive"
# Three things differ in the judged pair: the loss, what an empty shelf is taken for, and the share
# of empty shelves that the tuner aims at, which each kind of trees learned for itself. The count
# trees have one target, so only the comparisons among them are about the marks alone.
APART: tuple[tuple[str, Arm, Arm], ...] = (
    ("reading the marks, against believing every record", NEW, ("count-trees", "none")),
    ('reading the marks, against "floor" with the same loss', NEW, ("count-trees", "floor")),
    ("reading the marks, against the YARDSTICK all-sales", NEW, ("count-trees", SHOWN)),
    ("the loss and its target, both believing every record", ("count-trees", "none"), BELIEVES),
    ('the loss and its target, both with "floor"', ("count-trees", "floor"), OLD),
)


def cells() -> list[Cell]:
    """Every cell of the weekly sales with a lost sale at 10."""
    return [cell for cell in read_cells() if cell.study == STUDY and cell.lost == LOST]


def find(results: Results, arm: Arm, tuner: str, start: float | None) -> Mapping[str, Any]:
    return results[Cell(STUDY, *arm, tuner, LOST, start)]


def beats(gap: Gap) -> bool:
    return gap.share <= -NEEDED and all(part.high < 0 for part in gap.intervals)


def recovered(believes: int, floor: int, shown: int) -> float | None:
    """The part of the damage that "floor" takes away. None if there is no damage."""
    return (believes - floor) / (believes - shown) if believes > shown else None


def enough(part: float | None) -> bool:
    return part is None or part >= ENOUGH


def starts_of(holds: Iterable[bool]) -> str:
    found = [f"{start:g}" for start, one in zip(STARTS, holds, strict=True) if one]
    return ", ".join(found) or "none"


def decide(pairs: list[Gap], shares: list[float | None]) -> str:
    """The rule. Nothing else in the printout goes into it."""
    if all(map(beats, pairs)):
        return (
            f"IT EARNS ITS PLACE: from every start it costs at least {NEEDED:.0%} less than "
            '"floor", and surely less'
        )
    fails = f'it doesn\'t beat "floor" by {NEEDED:.0%} from every start'
    if all(map(enough, shares)):
        return f'DROPPED: {fails}, and "floor" recovers at least {ENOUGH:.0%} of the damage'
    short = starts_of(not enough(share) for share in shares)
    return (
        f'NOT SHOWN TO HELP: {fails}. The rule orders no drop, because "floor" recovers less than '
        f"{ENOUGH:.0%} of the damage from {short}. Nothing is claimed for it"
    )


def against(name: str, one: Mapping[str, Any], other: Mapping[str, Any]) -> tuple[Gap, list[str]]:
    gap, costs = compare(one, other), (sum(one["cost"]), sum(other["cost"]))
    return gap, [
        f"   {name}: {cost(costs[0])} against {cost(costs[1])}: {gap.share:+.1%}, {ranges(gap)}",
        f"   {name}: extra {parts(gap)}",
    ]


def judged(results: Results) -> tuple[list[Gap], list[str]]:
    pairs, lines = [], []
    for start in STARTS:
        two = (find(results, arm, JUDGE, start) for arm in (NEW, OLD))
        gap, said = against(f"start {start:g}", *two)
        pairs.append(gap)
        lines += said
    cheaper = starts_of(map(beats, pairs))
    dearer = starts_of(all(part.low > 0 for part in gap.intervals) for gap in pairs)
    return pairs, [
        *lines,
        f"   at least {NEEDED:.0%} cheaper, and surely cheaper: from {cheaper}",
        f"   surely dearer: from {dearer}",
    ]


def damage(results: Results) -> tuple[list[float | None], list[str]]:
    shares, lines = [], []
    for start in STARTS:
        three = [find(results, arm, JUDGE, start) for arm in (BELIEVES, OLD, YARDSTICK)]
        believes, floor, shown = (sum(one["cost"]) for one in three)
        share, gap = recovered(believes, floor, shown), compare(three[0], three[2])
        shares.append(share)
        lines.append(
            f"   start {start:g}: {cost(believes)} with own sales as they are, {cost(floor)} with "
            f"floor, {cost(shown)} with YARDSTICK {SHOWN}: "
            + ("no damage to recover" if share is None else f"{share:.1%} recovered")
        )
        mostly = "ordering too much" if gap.mostly_holding else "lost sales"
        lines.append(f"   start {start:g}: the damage is {parts(gap)}: mostly {mostly}")
    lines.append(f"   at least {ENOUGH:.0%} recovered: from {starts_of(map(enough, shares))}")
    return shares, lines


def other_tuners(results: Results) -> list[str]:
    lines = []
    for tuner in ("replay", ADAPTIVE):
        for start in STARTS:
            two = (find(results, arm, tuner, start) for arm in (NEW, OLD))
            lines += against(f"{tuner}, start {start:g}", *two)[1]
    name = "YARDSTICK, each at its cheapest fixed level of the tuning period"
    fixed = [Cell(STUDY, *arm, "truth", LOST) for arm in (NEW, OLD)]
    if any(cell not in results for cell in fixed):
        return [*lines, f"   {name}: none, because a cheapest level was the highest there is"]
    return lines + against(name, *(results[cell] for cell in fixed))[1]


def adjusting(results: Results) -> list[str]:
    lines = []
    for forecaster in FORECASTERS:
        for view in views_of(forecaster):
            for start in STARTS:
                one, other = (
                    find(results, (forecaster, view), tuner, start) for tuner in (ADAPTIVE, JUDGE)
                )
                gap, seen = compare(one, other), sum(one["judged"])
                measured = f"{sum(one['emptied']) / seen:.1%}" if seen else "nothing"
                label = "YARDSTICK " if view == SHOWN else ""
                lines.append(
                    f"   {forecaster}, {label}{view}, start {start:g}: aimed at "
                    f"{one['settings']['target']:.1%} empty shelves, measured {measured}, "
                    f"levels {min(one['levels']):.3f} to {max(one['levels']):.3f}; costs "
                    f"{gap.share:+.1%} against {JUDGE}, {ranges(gap)}"
                )
    return lines


def report(results: Results) -> str:
    check(results, cells())
    pairs, pair_lines = judged(results)
    shares, damage_lines = damage(results)
    some = next(iter(results.values()))
    lines = [
        "Dataset: the weekly sales of VN2 alone, for boosted trees. "
        "It says nothing about the moving average.",
        f"Scored: {some['scored_from']} to {some['scored_to']}, {len(some['rows'])} rows, "
        f"lost sale at {LOST}. The year is one draw: no interval shows how another would differ.",
        "",
        f'1. {" with ".join(NEW)} against {" with ".join(OLD)}, tuner "{JUDGE}"',
        *pair_lines,
        "",
        '2. How much of the damage to the trees "floor" recovers',
        *damage_lines,
        "",
        f"3. {decide(pairs, shares)}.",
        "",
        f'4. NOT JUDGED: where a difference comes from, tuner "{JUDGE}"',
    ]
    for words, one, other in APART:
        for start in STARTS:
            two = (find(results, arm, JUDGE, start) for arm in (one, other))
            lines += against(f"{words}, start {start:g}", *two)[1]
    lines += ["", "5. NOT JUDGED: the judged pair with the other tuners", *other_tuners(results)]
    lines += [
        "",
        "6. NOT JUDGED: the level that adjusts itself. No later share is promised",
        *adjusting(results),
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Judge the new loss on the finished grid.")
    parser.add_argument("--results", type=Path, default=RESULTS)
    asked = parser.parse_args()
    try:
        print(report(read(asked.results, read_truth(), cells())))
    except CantJudge as error:
        print(f"CAN'T JUDGE: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
