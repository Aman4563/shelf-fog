"""Should a planner learn anew when alarms go off, and which number should a shop watch?

Usage: uv run python eval/gate_trigger.py [--results FOLDER]

It reads the finished runs of eval/refits.py and plays nothing. The published ones are known by
their hashes, because the code and the alarm levels have changed since. Any others have to come from
the code and the settings of today. docs/method.md holds the rule, which was written down before any
of these runs existed:

- Judged are, on the real sales, the trees with "floor" under "share" that learn anew by alarms,
  against the same ones that learn every 13 weeks. The trigger ships only if from every starting
  level it costs at least 3% less and both intervals of the difference, by product and by store, lie
  below zero.
- If it learned anew fewer than twice in time to change a cost, from any start, the alarm hardly
  went off. Then the comparison says nothing about refitting on alarms, whatever the costs are.
- If it doesn't ship, a gain of 3% is ruled out if both intervals lie above -3% from every start.
  Otherwise it is only not shown.
- What refits every 4 weeks cost beside the trigger stands in the same sentence, unless the alarm
  hardly went off.
- A number is worth watching only if it follows the true extra cost of all four planners, from every
  start, with all three intervals of the rank correlation above zero.

The rest decides nothing, nor does the plain score behind the fourth number: it is shown because it
is a trap. Real and SIMULATED results never share a table, and every cost has the number of refits
beside it.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval import pack
from eval.alarms import TUNER, VIEW, WATCHED
from eval.changes import DRAWS, KINDS, Change
from eval.follow import Follow, by_weeks, follow, rank_correlation
from eval.gate_loop import CantJudge, Gap, Interval, compare, cost, interval
from eval.gate_loss import starts_of
from eval.measure import ROOT, code_digest, read_result, settings_of
from eval.periods import VALIDATE
from eval.refits import FASTER, RESULTS, SOON, YARDSTICKS, real_runs
from shelffog.level import STARTS
from shelffog.monitor import CENSORED, EMPTY, IN_STOCK, SALES, SCORE
from shelffog.roster import CALENDARS, REFITTED, name_of
from shelffog.rules import VN2
from shelffog.settings import LOST, read_settings

NEEDED = 0.03
FEWEST = 2  # refits of the trigger, or the comparison is not about alarms
# An order arrives after the lead time. So a refit in a later week can't change a scored cost.
IN_TIME = VALIDATE.scored.stop - 1 - VN2.lead
USUAL, TRIGGER, ALWAYS = "", "on-alarms", "at-every-alarm"
WORDS = {
    USUAL: "every 13 weeks",
    FASTER: "every 4 weeks",
    TRIGGER: "by alarms",
    ALWAYS: "at every alarm",
}
NUMBERS = (SALES, IN_STOCK, EMPTY, CENSORED)
TOGETHER = "together"
PLANNERS = [(forecaster, view) for forecaster in WATCHED for view in ("none", VIEW)]
SUSPECTED = {
    "demand_fell": "demand fell",
    "demand_rose": "demand rose",
    "shelf_hides": "the shelf hides demand",
}
RIGHT = {"thinned": "demand_fell", "raised": "demand_rose"}
# The hashes of all results of the published run. The code and the alarm levels have changed since.
PUBLISHED = ROOT / "docs/results/alarms/comparing-year.json"
Result = Mapping[str, Any]
Real = Mapping[str, Result]  # by the planner's name


# What is read.


def read(
    folder: Path, draws: int = DRAWS
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """The results on the real sales by planner, and the SIMULATED ones.

    They must be those of today's code and settings, or the published ones.
    """
    known = published(folder)

    def current(result: Result, settings: Mapping[str, Any]) -> bool:
        return known or (result["code"], result["settings"]) == (code_digest(), settings)

    real = {}
    for key, run in real_runs():
        result = there(folder, key)
        if result["planner"] != run.planner or not current(result, settings_of(run)):
            raise CantJudge(f"{key} is out of date: play the runs again")
        real[run.planner] = result
    changed, settings = [], json.loads(json.dumps(asdict(read_settings())))
    for draw in range(draws):
        for kind in KINDS:
            change = Change(kind, draw)
            result = there(folder, change.key)
            found = tuple(result["change"][name] for name in ("kind", "draw", "week"))
            if found != (kind, draw, change.week) or not current(result, settings):
                raise CantJudge(f"{change.key} is out of date: play the runs again")
            changed.append(result)
    return real, changed


def published(folder: Path) -> bool:
    """Whether these are the files of the published run and no others, each one by its hash."""
    try:
        pack.check(folder, PUBLISHED)
    except (pack.Refused, OSError):
        return False
    return True


def there(folder: Path, key: str) -> dict[str, Any]:
    result = read_result(folder / f"{key}.json")
    if result is None:
        raise CantJudge(f"no result for {key}")
    return result


def check(real: Real, changed: Sequence[Result]) -> None:
    """All about the same rows and weeks, from one commit and machine, with the right labels."""
    for name, result in real.items():
        yardstick = name in YARDSTICKS
        labels = (
            result["what"].startswith("YARDSTICK"),
            result["all_sales_shown"],
            result["truth_tuned"],
        )
        if labels != (yardstick, yardstick, False):
            raise CantJudge(f"{name} holds the result of something else")
    for result in changed:
        if not result["what"].startswith("SIMULATED"):
            raise CantJudge(f"{result['change']} is not labelled as SIMULATED")
    one = real[name_of(*REFITTED, STARTS[0])]
    known = {"study": "vn2", "span": VALIDATE.name, "lost_sale": LOST[0]}
    known |= {"scored_from": str(VALIDATE.score_from), "scored_to": str(VALIDATE.end)}
    known |= {name: one[name] for name in ("sales", "code", "commit", "libraries", "machine")}
    if one["commit"].endswith("-changed"):
        raise CantJudge("the runs were made with changes that are in no commit")
    rows = {name: one[name] for name in ("rows", "products", "stores", "opened")}
    for name, result in [*real.items(), *((str(one["change"]), one) for one in changed)]:
        facts = known if "change" in result else known | rows
        differs = [fact for fact, value in facts.items() if result[fact] != value]
        if differs == ["commit"] and result["commit"].endswith("-changed"):
            raise CantJudge(f"{name} was made with changes that are in no commit")
        if differs:
            raise CantJudge(f"{name} differs from the others in: {', '.join(differs)}")


# The judged pair.


def beats(gap: Gap) -> bool:
    return gap.share <= -NEEDED and all(part.high < 0 for part in gap.intervals)


def ruled_out(gap: Gap) -> bool:
    """A gain of 3% lies outside of both intervals."""
    return all(part.low > -NEEDED for part in gap.intervals)


def decide(pairs: Sequence[Gap], beside: Sequence[int], refits: Sequence[int]) -> str:
    """The rule, in one sentence. Nothing else in the printout goes into it.

    ``beside``: what refits every 4 weeks cost more than the trigger, from each start. ``refits``:
    how often the trigger learned anew in time to change a cost, from each start.
    """
    few = [
        f"start {start:g} ({count})"
        for start, count in zip(STARTS, refits, strict=True)
        if count < FEWEST
    ]
    if few:
        return (
            "THE ALARM HARDLY WENT OFF, SO THIS SAYS NOTHING ABOUT REFITTING ON ALARMS: the "
            f"trigger learned anew fewer than {FEWEST} times in time to change a cost, from "
            f"{' and '.join(few)}; nothing ships as a trigger, and nothing is claimed about fixed "
            "dates either"
        )
    if all(map(beats, pairs)):
        found = (
            f"THE TRIGGER SHIPS: from every start it costs at least {NEEDED:.0%} less than refits "
            "every 13 weeks, and surely less"
        )
    else:
        ends = [(part, s) for s, gap in zip(STARTS, pairs, strict=True) for part in gap.intervals]
        part, start = min(ends, key=lambda one: one[0].low)
        decides = f"the lowest end is {part.low:+.1%}, by {part.by} from start {start:g}"
        if all(map(ruled_out, pairs)):
            why = f"is ruled out, because from every start both intervals lie above {-NEEDED:.0%}"
        else:
            reaching = starts_of(not ruled_out(gap) for gap in pairs)
            why = (
                f"is not shown, and not ruled out either, because from {reaching} an interval "
                f"reaches {-NEEDED:.0%}"
            )
        found = (
            "NOTHING SHIPS AS A TRIGGER, and refits every 13 weeks are enough by this rule: a gain "
            f"of {NEEDED:.0%} {why} ({decides})"
        )
    return f"{found}; {often([more <= 0 for more in beside])}"


def often(no_more: Sequence[bool]) -> str:
    if all(no_more):
        return (
            "refits every 4 weeks cost no more than the trigger from every start, so whoever can "
            "refit often needs no alarm"
        )
    if not any(no_more):
        return "refits every 4 weeks cost more than the trigger from every start"
    return (
        f"refits every 4 weeks cost no more than the trigger from {starts_of(no_more)}, and more "
        f"from {starts_of(not one for one in no_more)}"
    )


def ranges(intervals: Iterable[Interval]) -> str:
    return ", ".join(f"by {part.by} {part.low:+.1%} to {part.high:+.1%}" for part in intervals)


def refits_of(result: Result, until: int = VALIDATE.scored.stop - 1) -> int:
    """In the scored weeks. Before them, all ways learn at the same times."""
    return sum(VALIDATE.scored.start <= week <= until for week in result["refits"])


def against(real: Real, start: float, way: str, other: str) -> tuple[Gap, str]:
    """How much more one way costs than another."""
    one, two = (real[name_of(*REFITTED, start, name)] for name in (way, other))
    gap = compare(one, two)
    return gap, (
        f"{ranges(gap.intervals)}; measured {gap.share:+.1%}: {cost(sum(one['cost']))} with "
        f"{refits_of(one)} refits against {cost(sum(two['cost']))} with {refits_of(two)}; of the "
        f"difference, holding {cost(gap.holding)} and lost sales {cost(gap.lost_sales)}"
    )


def judged(real: Real) -> tuple[list[Gap], list[int], list[str]]:
    """The judged pairs, how often the trigger learned anew in time, and what is printed."""
    pairs, refits, lines = [], [], []
    for start in STARTS:
        gap, said = against(real, start, TRIGGER, USUAL)
        pairs.append(gap)
        refits.append(refits_of(real[name_of(*REFITTED, start, TRIGGER)], IN_TIME))
        lines.append(f"   start {start:g}: {said}")
    cheaper, surely = (g.share <= -NEEDED for g in pairs), map(beats, pairs)
    dearer = (all(part.low > 0 for part in gap.intervals) for gap in pairs)
    return (
        pairs,
        refits,
        [
            *lines,
            f"   at least {NEEDED:.0%} cheaper: from {starts_of(cheaper)}",
            f"   at least {NEEDED:.0%} cheaper, and surely cheaper: from {starts_of(surely)}",
            f"   surely dearer: from {starts_of(dearer)}",
            f"   a gain of {NEEDED:.0%} ruled out: from {starts_of(map(ruled_out, pairs))}",
            f"   refits of the trigger in time to change a cost: {', '.join(map(str, refits))}",
        ],
    )


def frequent(real: Real) -> tuple[list[int], list[str]]:
    """The calendar of 4 weeks beside both. The numbers are what it costs more than the trigger."""
    lines = [
        f"   against every 13 weeks, start {start:g}: {against(real, start, FASTER, USUAL)[1]}"
        for start in STARTS
    ]
    more = []
    for start in STARTS:
        gap, said = against(real, start, FASTER, TRIGGER)
        more.append(gap.holding + gap.lost_sales)
        lines.append(f"   against the trigger, start {start:g}: {said}")
    no_more = starts_of(one <= 0 for one in more)
    return more, [*lines, f"   costs no more than the trigger: from {no_more}"]


def other_dates(real: Real) -> list[str]:
    """How much the choice of the dates alone matters."""
    lines = []
    for start in STARTS:
        ways = [USUAL, *(way for way in CALENDARS if way != FASTER)]
        found = [real[name_of(*REFITTED, start, way)] for way in ways]
        costs = [sum(one["cost"]) for one in found]
        trigger = sum(real[name_of(*REFITTED, start, TRIGGER)]["cost"])
        low, high = min(costs[1:]), max(costs[1:])
        counts = sorted({refits_of(one) for one in found[1:]})
        lines.append(
            f"   every 13 weeks, begun 1 to 12 weeks later, start {start:g}: "
            f"{low / costs[0] - 1:+.1%} to {high / costs[0] - 1:+.1%} against the usual dates: "
            f"{cost(low)} to {cost(high)} with {' or '.join(map(str, counts))} refits; the trigger "
            f"costs less than {sum(trigger < one for one in costs)} of these 13 calendars"
        )
    return lines


# Which number follows the true extra cost?


def followed(real: Real) -> list[str]:
    lines: list[str] = []
    fails: dict[str, dict[str, list[float]]] = {number: {} for number in NUMBERS}
    for forecaster, view in PLANNERS:
        for number in NUMBERS:
            fails[number][f"{forecaster}/{view}"] = []
        for start in STARTS:
            found = follows(real, forecaster, view, start)
            for number in NUMBERS:
                if not found[number].follows:
                    fails[number][f"{forecaster}/{view}"].append(start)
                lines.append(
                    f"   {forecaster}/{view}, start {start:g}, {number}: {linked(found[number])}; "
                    f"follows: {'yes' if found[number].follows else 'not shown'}"
                )
            lines.append(
                f"   {forecaster}/{view}, start {start:g}, {SCORE}, NOT JUDGED: "
                f"{linked(found[SCORE])}; {trap(real, forecaster, view, start)}"
            )
    for number, planners in fails.items():
        good = ", ".join(name for name, starts in planners.items() if not starts) or "no planner"
        bad = ", ".join(
            f"{name} (fails from {', '.join(f'{start:g}' for start in starts)})"
            for name, starts in planners.items()
            if starts
        )
        lines.append(
            f"   {number} follows the extra cost of {good}"
            + (f"; not shown for {bad}" if bad else "")
        )
    worth = [number for number, planners in fails.items() if not any(planners.values())]
    if worth:
        return [*lines, f"   WORTH WATCHING, in no order: {', '.join(worth)}"]
    return [
        *lines,
        "   NO NUMBER IS SHOWN TO BE WORTH WATCHING: none follows the extra cost of all four "
        "planners from every start",
    ]


def linked(one: Follow) -> str:
    ends = ", ".join(f"by {part.by} {part.low:+.2f} to {part.high:+.2f}" for part in one.intervals)
    return f"{ends}; measured {one.rank:+.2f}; worth {one.intervals[-1].clusters} separate weeks"


def trap(real: Real, forecaster: str, view: str, start: float) -> str:
    """How the plain score moves with the share of empty shelves. A lower score looks better."""
    numbers = real[name_of(forecaster, view, TUNER, start)]["weekly"]["numbers"]
    score, empty = (
        np.sum(numbers[name]["above"], axis=0) / np.sum(numbers[name]["below"], axis=0)
        for name in (SCORE, EMPTY)
    )
    part = by_weeks(score, empty)
    return (
        f"against the share of empty shelves by week {part.low:+.2f} to {part.high:+.2f}, "
        f"measured {rank_correlation(score, empty):+.2f}"
    )


def follows(real: Real, forecaster: str, view: str, start: float) -> dict[str, Follow]:
    mine = real[name_of(forecaster, view, TUNER, start)]
    shown = real[name_of(forecaster, "all-sales", TUNER, start)]
    extra = np.subtract(mine["weekly"]["cost"], shown["weekly"]["cost"]).astype(np.float64)
    # What the same three weeks cost more that a number judges.
    three = np.lib.stride_tricks.sliding_window_view(extra, VN2.lead + 1, axis=1).sum(axis=-1)
    return {
        number: follow(
            np.array(parts["above"], np.float64),
            np.array(parts["below"], np.float64),
            three,
            mine["products"],
            mine["stores"],
        )
        for number, parts in mine["weekly"]["numbers"].items()
    }


def went_off(real: Real) -> list[str]:
    lines = []
    for forecaster in WATCHED:
        for start in STARTS:
            result = real[name_of(forecaster, VIEW, TUNER, start)]
            for what in (*NUMBERS, TOGETHER):
                alarms = result["alarms"][what]
                kinds = Counter(kind for _, _, kind in alarms)
                words = ", ".join(f"{said} {kinds[kind]}" for kind, said in SUSPECTED.items())
                rate = 100 * len(alarms) / result["watched_row_years"]
                lines.append(
                    f"   {forecaster}, start {start:g}, {what}: {rate:.1f} alarms per 100 rows and "
                    f"year ({words})"
                )
    return lines


# SIMULATED changes.


def three_intervals(real: Real, mine: Any, base: Any) -> list[Interval]:
    """By draw, by product and by store. Both are [draw, row]."""
    one = real[name_of(*REFITTED, STARTS[0])]
    return [
        interval("draw", mine.sum(axis=1), base.sum(axis=1), range(len(mine))),
        interval("product", mine.sum(axis=0), base.sum(axis=0), one["products"]),
        interval("store", mine.sum(axis=0), base.sum(axis=0), one["stores"]),
    ]


def simulated_costs(real: Real, changed: Sequence[Result]) -> list[str]:
    lines = []
    for kind in KINDS:
        some = [result for result in changed if result["change"]["kind"] == kind]
        for way in (TRIGGER, FASTER, ALWAYS):
            for start in STARTS:
                names = [name_of(*REFITTED, start, one) for one in (way, USUAL)]
                mine, base = (np.array([one["cost"][name] for one in some]) for name in names)
                counts, waits = zip(*(after(some, name) for name in names), strict=True)
                each = [int(part.sum() / len(some)) for part in (mine, base)]
                lines.append(
                    f"   SIMULATED, {kind}, {WORDS[way]}, start {start:g}: "
                    f"{ranges(three_intervals(real, mine, base))}; measured "
                    f"{mine.sum() / base.sum() - 1:+.1%}: {cost(each[0])} with {counts[0]:.1f} "
                    f"refits against {cost(each[1])} with {counts[1]:.1f}; the next refit comes "
                    f"after {waits[0]:.1f} weeks against {waits[1]:.1f}"
                )
    return lines


def after(some: Sequence[Result], name: str) -> tuple[float, float]:
    """Refits after the change, and the weeks until the next one. Both are means over the draws."""
    counts, waits = [], []
    for result in some:
        week = result["change"]["week"]
        later = [one for one in result["refits"][name] if one > week]
        counts.append(len(later))
        waits.append(min(later, default=VALIDATE.periods) - week)
    return float(np.mean(counts)), float(np.mean(waits))


def simulated_alarms(real: Real, changed: Sequence[Result]) -> list[str]:
    lines = []
    for kind in KINDS:
        some = [result for result in changed if result["change"]["kind"] == kind]
        for forecaster in WATCHED:
            for start in STARTS:
                name = name_of(forecaster, VIEW, TUNER, start)
                found = [result["alarms"][name] for result in some]
                for what in (*NUMBERS, TOGETHER):
                    lines.append(
                        f"   SIMULATED, {kind}, {forecaster}, start {start:g}, {what}: "
                        + noticed(real, kind, found, what)
                    )
    return lines


def noticed(real: Real, kind: str, found: Sequence[Result], what: str) -> str:
    count = len(real[name_of(*REFITTED, STARTS[0])]["rows"])

    def marks(lists: Iterable[Sequence[int]]) -> Any:
        return np.array([np.bincount(rows, minlength=count) for rows in lists], np.float64)

    parts = [one["numbers"][what] for one in found]
    watched = marks(one["rows"] for one in found)
    with_, without = (marks(part[name] for part in parts) for name in ("noticed", "without"))
    whole = watched.sum()
    # As a share of the watched rows: (watched + more) / watched - 1.
    ends = three_intervals(real, watched + with_ - without, watched)
    units = [float(np.mean([part[name] for part in parts])) for name in ("units", "units_without")]
    kinds = sum((Counter(part["kinds"]) for part in parts), Counter[str]())
    return (
        f"{ranges(ends)}; measured {(with_ - without).sum() / whole:+.1%} "
        f"({with_.sum() / whole:.1%} of the rows with the change, {without.sum() / whole:.1%} "
        f"without); they hold {units[0]:.1%} of the units sold, against {units[1]:.1%}; "
        f"{SUSPECTED[RIGHT[kind]]}: {kinds[RIGHT[kind]]} of {kinds.total()} suspicions"
    )


# The whole printout.


def report(real: Real, changed: Sequence[Result]) -> str:
    check(real, changed)
    pairs, refits, pair_lines = judged(real)
    beside, frequent_lines = frequent(real)
    one = real[name_of(*REFITTED, STARTS[0])]
    clusters = " and ".join(f"{part.clusters} {part.by}s" for part in pairs[0].intervals)
    name = "/".join(REFITTED)
    lines = [
        "Dataset: the weekly sales of VN2 alone. Recorded sales stand in for demand.",
        f"Scored: {one['scored_from']} to {one['scored_to']}, {len(one['rows'])} rows, "
        f"lost sale at {cost(LOST[0])}. Intervals draw {clusters} again.",
        "The year is one draw: no interval shows how another would differ. It had been played "
        "before for other questions, and what refits every 13 weeks cost was known.",
        "Refits are counted in the scored weeks. Before them, all ways learn at the same times.",
        "",
        f"1. REAL SALES, JUDGED: {name} that learns anew by alarms, against every 13 weeks",
        *pair_lines,
        "",
        "2. REAL SALES, beside the trigger and not judged: every 4 weeks",
        *frequent_lines,
        "",
        f"3. VERDICT: {decide(pairs, beside, refits)}.",
        "",
        "4. REAL SALES, NOT JUDGED: a refit at every alarm, and the same calendar on other dates",
    ]
    lines += [
        f"   at every alarm, start {start:g}: {against(real, start, ALWAYS, USUAL)[1]}"
        for start in STARTS
    ]
    lines += [
        *other_dates(real),
        "",
        "5. REAL SALES: does a number follow the true extra cost of the same three weeks? Rank "
        "correlation",
        *followed(real),
        "",
        "6. REAL SALES, NOT JUDGED: alarms in the scored year. The levels allowed 5 per 100 rows "
        "and year on the tuning year",
        *went_off(real),
        "",
        f"7. SIMULATED CHANGES, NOT JUDGED: what the weeks after a change cost, against every 13 "
        f"weeks, in {len(changed) // len(KINDS)} draws of each kind",
        *simulated_costs(real, changed),
        "",
        f"8. SIMULATED CHANGES, NOT JUDGED: watched rows with an alarm within {SOON} weeks, beyond "
        "those that raise one without a change",
        *simulated_alarms(real, changed),
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Judge the refits on the finished runs.")
    parser.add_argument("--results", type=Path, default=RESULTS)
    asked = parser.parse_args()
    try:
        print(report(*read(asked.results)))
    except CantJudge as error:
        print(f"CAN'T JUDGE: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
