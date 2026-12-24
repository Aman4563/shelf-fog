"""Choose the settings on the tuning period. Run the steps in this order.

Usage: uv run python eval/tune.py time
       uv run python eval/tune.py forecasts [--minutes N]
       uv run python eval/tune.py rounds [--minutes N]
       uv run python eval/tune.py spread [--minutes N]
       uv run python eval/tune.py levels [--minutes N] [--only TEXT]

``time`` measures how long the largest trees take and estimates the whole grid. It shows no result.

``forecasts`` chooses the window, the two numbers of TSB and the settings of the trees. All are
judged by the error of their forecasts of recorded sales, with all sales shown and no shop involved.
So every view of the empty shelf gets the same settings. They go into the package's settings.

``rounds`` chooses how many rounds the count trees learn for, by the same error as ``forecasts``.
Their loss climbs more slowly than that of the trees, whose other settings they share. It needs a
spread, and takes the one in the settings, so the first time ``spread`` comes before it and after
it. If the highest number of rounds is the best one, it is refused.

``spread`` chooses the other number that belongs to the count trees: how widely one week's demand
spreads around its mean. It is the one that gives the weeks after each
morning the best chance, again with all sales shown. A shop couldn't learn it that way, because it
doesn't see all sales. If the best one is at the end of the list, it is refused.

``levels`` runs every fixed level with the true cost, to learn two things. The share of empty
shelves at the cheapest level with all sales shown becomes the target of the share tuner. The
cheapest level of each planner goes into eval/truth.json, for the yardsticks tuned with the truth.
If the cheapest level is the highest there is, it is never used: a cheaper one may lie beyond. Each
cost of a lost sale has its own target, and a missing one stops only the planners that need it.

Finished trials and runs are kept, so each step can stop and go on. Commit both files afterwards:
the no-peeking tests then go through the planners with the settings that were chosen.
"""

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import TRUTH, read_cells
from eval.grid import CACHE, Todo, loader, run_all
from eval.measure import Run, code_digest, libraries, machine, read_result, save_result
from eval.opening import live
from eval.periods import TUNE, VALIDATE, WEEK, Span
from eval.studies import Study, StudyError
from shelffog.data import DataError
from shelffog.forecast import (
    CensoredTrees,
    CountTrees,
    Forecaster,
    MovingAverage,
    Trees,
    TreeSettings,
    Tsb,
)
from shelffog.level import LEVELS, WEEKLY
from shelffog.loss import loss
from shelffog.registry import write_whole
from shelffog.repair import Floats, History
from shelffog.roster import AIMING, FORECASTERS, ROSTER, name_of, views_of
from shelffog.rules import Flags, Units
from shelffog.settings import FILE, LOST, read_settings

RESULTS = CACHE / "tune"
TRIALS = 50
SEED = 1
POWER = 1.5  # of the Tweedie deviance that judges all forecasts, whatever the trees' own loss
SMOOTHING = (0.05, 0.1, 0.2, 0.3)
ROUNDS = (100, 150, 200, 300, 450, 700)  # of the count trees
SPREADS = (0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.65, 0.8, 1.0, 1.25, 1.6, 2.0, 2.5, 3.2)
LARGEST = TreeSettings(
    rounds=200, leaves=31, rate=0.05, least_in_leaf=20, power=1.3, columns=1.0, l2=0.0
)


@dataclass(frozen=True, eq=False)
class Mornings:
    """All mornings of the scored tuning period, with the sales that followed.

    ``after``, [row, morning], is what was sold until the next order could arrive. ``counts`` is
    false where a period is without a record or a row isn't live yet.
    """

    histories: list[History]
    after: Units
    counts: Flags


def mornings(study: Study, span: Span, cover: int) -> Mornings:
    """Sales are shown in full, so there is no empty shelf to repair."""
    past = study.past(span)
    end = past + span.periods
    # Cut before anything else: nothing after the span is ever looked at.
    sold, hidden = study.sold[:, :end], study.not_observed[:, :end]
    seen = live(sold, hidden)
    times = range(past + span.scored.start, end - cover + 1)
    after = [sold[:, t : t + cover].sum(axis=1) for t in times]
    counts = [~hidden[:, t : t + cover].any(axis=1) & seen[:, :t].any(axis=1) for t in times]
    value, weight, never = sold.astype(np.float64), seen.astype(np.float64), np.zeros_like(seen)
    histories = [
        History(study.rows, study.start, WEEK, value[:, :t], weight[:, :t], never[:, :t])
        for t in times
    ]
    return Mornings(histories, np.stack(after, axis=1), np.stack(counts, axis=1))


def deviance(found: Mornings, forecast: Floats) -> float:
    """The mean Tweedie deviance. A forecast near zero counts as a hundredth of the mean sale."""
    after = found.after[found.counts].astype(np.float64)
    expected = np.maximum(forecast[found.counts], after.mean() / 100)
    a, b = 1 - POWER, 2 - POWER
    parts = after**b / (a * b) - after * expected**a / a + expected**b / b
    return float(2 * parts.mean())


def error_of(make: Callable[[], Forecaster], found: Mornings, refit: int, cover: int) -> float:
    forecaster, totals = make(), []
    for i, history in enumerate(found.histories):
        if i % refit == 0:
            forecaster.fit(history, history.now)
        totals.append(forecaster.total(history, history.now, cover))
    return deviance(found, np.stack(totals, axis=1))


def tree_trials(count: int = TRIALS) -> list[TreeSettings]:
    """The same draws every time."""
    rng = np.random.default_rng(SEED)
    return [
        TreeSettings(
            rounds=int(rng.choice([50, 100, 200])),
            leaves=int(rng.choice([7, 15, 31])),
            rate=round(float(np.exp(rng.uniform(np.log(0.03), np.log(0.2)))), 4),
            least_in_leaf=int(rng.choice([20, 50, 100, 200])),
            power=round(float(rng.uniform(1.1, 1.7)), 2),
            columns=round(float(rng.uniform(0.5, 1)), 2),
            l2=float(rng.choice([0, 1, 10])),
        )
        for _ in range(count)
    ]


def candidates() -> list[dict[str, Any]]:
    """Every setting that is tried, as it would stand in the package's settings."""
    found: list[dict[str, Any]] = [{"window": window} for window in (13, 26)]
    found += [{"alpha": alpha, "beta": beta} for alpha in SMOOTHING for beta in SMOOTHING]
    return found + [{"trees": asdict(settings)} for settings in tree_trials()]


def forecaster_of(candidate: dict[str, Any], cover: int) -> Forecaster:
    if "rounds" in candidate:
        trees = replace(TreeSettings(**candidate["trees"]), rounds=candidate["rounds"])
        return CountTrees(trees, candidate["spread"], cover)
    if "window" in candidate:
        return MovingAverage(candidate["window"])
    if "trees" in candidate:
        return Trees(TreeSettings(**candidate["trees"]), cover)
    return Tsb(candidate["alpha"], candidate["beta"])


def trial_stamp(candidate: dict[str, Any], study: Study, span: Span) -> str:
    parts = [candidate, study.digest, repr(span), code_digest(), libraries(), machine()]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def errors_of(
    tried: Sequence[dict[str, Any]],
    error: Callable[[dict[str, Any]], float],
    study: Study,
    span: Span,
    folder: Path,
    minutes: float | None,
) -> list[float] | None:
    """The error of each candidate, or None if the time was up before all were tried.

    Each one is kept on file with what it was made from, so nothing is worked out twice.
    """
    began, errors = time.monotonic(), []
    for candidate in tried:
        stamp = trial_stamp(candidate, study, span)
        path = folder / "forecasts" / f"{stamp[:16]}.json"
        kept = read_result(path)
        if kept is None or kept["stamp"] != stamp:
            if minutes is not None and time.monotonic() - began > minutes * 60:
                return None
            kept = {
                "stamp": stamp,
                "tried": candidate,
                "error": error(candidate),
                "study": study.name,
                "sales": study.digest,
                "span": span.name,
                "scored_from": str(span.score_from),
                "scored_to": str(span.end),
            }
            save_result(path, kept)
        errors.append(float(kept["error"]))
    return errors


def score_of(study: Study, span: Span) -> Callable[[dict[str, Any]], float]:
    """The error that every forecast setting is chosen by, whatever the loss of the forecaster."""
    cover = study.rules(LOST[0]).lead + 1
    found: list[Mornings] = []

    def error(candidate: dict[str, Any]) -> float:
        if not found:
            found.append(mornings(study, span, cover))
        return error_of(lambda: forecaster_of(candidate, cover), found[0], WEEKLY.refit, cover)

    return error


def choose_forecasts(
    study: Study, span: Span, folder: Path, tried: Sequence[dict[str, Any]], minutes: float | None
) -> dict[str, Any] | None:
    """The best candidate of each kind, or None if the time was up before all were tried."""
    errors = errors_of(tried, score_of(study, span), study, span, folder, minutes)
    if errors is None:
        return None
    chosen: dict[str, Any] = {}
    for kind in ("window", "alpha", "trees"):
        tries = [(e, i) for i, e in enumerate(errors) if kind in tried[i]]
        chosen |= tried[min(tries)[1]] if tries else {}
    return chosen


def choose_rounds(
    study: Study,
    span: Span,
    folder: Path,
    trees: TreeSettings,
    spread: float,
    minutes: float | None,
) -> int | None:
    """The best of ``ROUNDS``, or None if the time was up before all were tried."""
    tried = [{"rounds": rounds, "spread": spread, "trees": asdict(trees)} for rounds in ROUNDS]
    errors = errors_of(tried, score_of(study, span), study, span, folder, minutes)
    if errors is None:
        return None
    best = ROUNDS[errors.index(min(errors))]
    if best == ROUNDS[-1]:
        raise StudyError(f"the best number of rounds, {best}, is the highest of those tried")
    return best


def loss_of_spread(study: Study, span: Span, trees: TreeSettings, spread: float) -> float:
    """The mean loss of the single weeks that follow each scored morning, with all sales shown.

    Nothing was cut off then, so each week counts with the chance of exactly its sales. As for the
    deviance, a forecast near zero counts as a hundredth of the mean sale.
    """
    cover = study.rules(LOST[0]).lead + 1
    found, forecaster = mornings(study, span, cover), CountTrees(trees, spread, cover)
    least = found.after[found.counts].mean() / cover / 100
    losses = []
    for i, history in enumerate(found.histories):
        t, rows = history.now, found.counts[:, i]
        if i % WEEKLY.refit == 0:
            forecaster.fit(history, t)
        mean = np.maximum(forecaster.total(history, t, cover)[rows, None] / cover, least)
        weeks = study.sold[rows, t : t + cover].astype(np.float64)
        losses.append(loss(weeks, np.zeros(weeks.shape, np.bool_), mean, spread))
    return float(np.concatenate(losses).mean())


def choose_spread(
    study: Study, span: Span, folder: Path, trees: TreeSettings, minutes: float | None
) -> float | None:
    """The best of ``SPREADS``, or None if the time was up before all were tried."""
    tried = [{"spread": spread, "trees": asdict(trees)} for spread in SPREADS]

    def error(candidate: dict[str, Any]) -> float:
        return loss_of_spread(study, span, trees, candidate["spread"])

    errors = errors_of(tried, error, study, span, folder, minutes)
    if errors is None:
        return None
    best = SPREADS[errors.index(min(errors))]
    if best in (SPREADS[0], SPREADS[-1]):
        raise StudyError(f"the best spread, {best}, is at the end of the list of those tried")
    return best


def update(path: Path, part: dict[str, Any]) -> None:
    """Replace some settings and keep the others."""
    found = json.loads(path.read_text(encoding="utf-8")) | part
    write_whole(path, json.dumps(found, indent=2) + "\n")


@dataclass(frozen=True)
class Cheapest:
    level: float
    at_edge: bool


def cheapest(costs: dict[float, int]) -> Cheapest:
    """Between equals, the lowest level. Only the highest is an edge: 0 orders nothing."""
    level = min(costs, key=lambda level: (costs[level], level))
    return Cheapest(level, level == max(costs))


def sweep(only: str = "") -> Todo:
    """Every fixed level of every planner. The orders don't depend on the cost of a lost sale."""
    names = [
        name_of(forecaster, view, "truth", level)
        for forecaster in FORECASTERS
        for view in views_of(forecaster)
        for level in LEVELS
    ]
    runs = [
        (name.replace("/", ".").replace(" ", "."), Run("vn2", TUNE, name, LOST[0]))
        for name in names
    ]
    return [(key, run) for key, run in runs if only in key]


def learn(results: Callable[[str], dict[str, Any]]) -> tuple[Any, Any, list[str]]:
    """Targets for the share tuner, levels for the yardsticks, and each cheapest level at the edge.

    ``results`` gives the result of a planner by its name in the roster.
    """
    targets: dict[str, dict[str, float]] = {}
    levels: dict[str, dict[str, dict[str, float | None]]] = {}
    edges = []
    for forecaster in FORECASTERS:
        levels[forecaster] = {}
        for view in views_of(forecaster):
            runs = {level: results(name_of(forecaster, view, "truth", level)) for level in LEVELS}
            levels[forecaster][view] = {}
            for lost in LOST:
                costs = {level: cost_at(run, lost) for level, run in runs.items()}
                best = cheapest(costs)
                levels[forecaster][view][str(lost)] = None if best.at_edge else best.level
                if best.at_edge:
                    edges.append(f"{forecaster}/{view}, lost sale at {lost}")
                elif view == "all-sales":
                    run = runs[best.level]
                    # At level 0 there may be no shelf left to judge, and so nothing to aim at.
                    if sum(run["judged"]):
                        share = sum(run["emptied"]) / sum(run["judged"])
                        targets.setdefault(forecaster, {})[str(lost)] = share
    return targets, levels, edges


def lacking(targets: Mapping[str, Mapping[str, float]]) -> list[str]:
    """The targets that a cell of the grid needs, and that couldn't be learned."""
    needed = {(cell.forecaster, cell.lost) for cell in read_cells() if cell.tuner in AIMING}
    return [
        f"{name}, lost sale at {lost}"
        for name, lost in sorted(needed)
        if str(lost) not in targets.get(name, {})
    ]


def cost_at(result: dict[str, Any], lost: int) -> int:
    """The same orders, with another cost of a lost sale."""
    change = lost - int(result["lost_sale"])
    return sum(result["cost"]) + change * sum(result["lost_units"])


def estimate(study: Study) -> dict[str, float]:
    """Seconds for the largest trees on real sales, and for the parts of the grid that follow."""
    span, cover, refit = TUNE, study.rules(LOST[0]).lead + 1, WEEKLY.refit
    found = mornings(study, span, cover)
    plain = found.histories[-1]
    # As if every third week had ended empty. The count trees work longer on those.
    third = np.broadcast_to(np.arange(plain.now) % 3 == 0, plain.value.shape)
    marked = replace(plain, at_least=third)
    parts: dict[str, float] = {}
    longest = replace(LARGEST, rounds=ROUNDS[-2])  # with one more step, the run stops
    for name, trees, history in (
        ("trees", Trees(LARGEST, cover), plain),
        ("count-trees", CensoredTrees(longest, 1.0, cover), marked),
    ):
        began = time.monotonic()
        trees.fit(history, history.now)
        fitted = time.monotonic()
        for _ in range(5):
            trees.total(history, history.now, cover)
        fit, order = fitted - began, (time.monotonic() - fitted) / 5

        def run(periods: int, fit: float = fit, order: float = order) -> float:
            return (periods // refit + 1) * fit + periods * order

        cells = [cell for cell in read_cells() if cell.forecaster == name]
        levels = len(views_of(name)) * len(LEVELS)
        tried = TRIALS if name == "trees" else len(ROUNDS) + len(SPREADS)
        parts |= {
            f"{name}, one fit": fit,
            f"{name}, one forecast": order,
            f"{name}, {tried} trials": tried * run(len(found.histories)),
            f"{name}, {levels} fixed levels": levels * run(span.periods),
            f"{name}, {len(cells)} cells": len(cells) * run(VALIDATE.periods),
        }
    return parts


def main() -> int:
    parser = argparse.ArgumentParser(description="Choose settings on the tuning period.")
    parser.add_argument("what", choices=["time", "forecasts", "rounds", "spread", "levels"])
    parser.add_argument("--minutes", type=float, help="start nothing new after this time")
    parser.add_argument("--only", default="", help="levels: only runs with this in their file name")
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--cache", type=Path, default=CACHE)
    asked = parser.parse_args()
    study_of = loader(asked.cache)
    try:
        study = study_of("vn2")
        if asked.what == "time":
            print("Trees only, the largest settings:")
            for part, seconds in estimate(study).items():
                print(f"{part}: {seconds:.2f} s")
            return 0
        if asked.what == "forecasts":
            chosen = choose_forecasts(study, TUNE, asked.results, candidates(), asked.minutes)
            if chosen is None:
                print("the time is up: run this again to go on")
                return 1
            update(FILE, chosen)
            print(f"the chosen settings are in {FILE.name}")
            return 0
        if asked.what == "rounds":
            return rounds_step(study, asked.results, asked.minutes)
        if asked.what == "spread":
            return spread_step(study, asked.results, asked.minutes)
        return levels_step(study_of, asked.results, asked.only, asked.minutes)
    except (DataError, StudyError) as error:
        print(f"tune: {error}", file=sys.stderr)
        return 2


def rounds_step(
    study: Study, folder: Path, minutes: float | None = None, settings: Path = FILE
) -> int:
    known = read_settings(settings)
    if known.trees is None or known.spread is None:
        print("settings of the trees or a spread are missing: run 'forecasts' and 'spread'")
        return 1
    rounds = choose_rounds(study, TUNE, folder, known.trees, known.spread, minutes)
    if rounds is None:
        print("the time is up: run this again to go on")
        return 1
    update(settings, {"count_rounds": rounds})
    print(f"the rounds of the count trees are in {settings.name}")
    return 0


def spread_step(
    study: Study, folder: Path, minutes: float | None = None, settings: Path = FILE
) -> int:
    known = read_settings(settings)
    trees = known.count_trees or known.trees
    if trees is None:
        print("the trees have no settings yet: run the step 'forecasts'")
        return 1
    spread = choose_spread(study, TUNE, folder, trees, minutes)
    if spread is None:
        print("the time is up: run this again to go on")
        return 1
    update(settings, {"spread": spread})
    print(f"the spread is in {settings.name}")
    return 0


def levels_step(
    study_of: Callable[[str], Study],
    folder: Path,
    only: str = "",
    minutes: float | None = None,
    settings: Path = FILE,
    truth: Path = TRUTH,
) -> int:
    todo = sweep(only)
    if not todo:
        print(f"no planner has {only!r} in the name of its file", file=sys.stderr)
        return 2
    missing = [run.planner for _, run in todo if run.planner not in ROSTER]
    if missing:
        print(f"{len(missing)} planners have no settings yet: run the step 'forecasts'")
        return 1
    if run_all(todo, study_of, folder / "levels", minutes):
        print("the time is up: run this again to go on")
        return 1
    if only:
        print("this part is done: run the step without --only to learn from all of it")
        return 0
    files = {run.planner: folder / "levels" / f"{key}.json" for key, run in todo}

    def results(name: str) -> dict[str, Any]:
        found = read_result(files[name])
        if found is None:
            raise StudyError(f"the result of {name} can't be read")
        return found

    targets, levels, edges = learn(results)
    write_whole(truth, json.dumps(levels, indent=2) + "\n")
    for edge in edges:
        print(f"the cheapest level is the highest there is, so it is not used: {edge}")
    update(settings, {"targets": targets})
    print(f"the targets are in {settings.name} and the yardsticks' levels in {truth.name}")
    missed = lacking(targets)
    for one in missed:
        print(f"no target, so the planners that need it can't run: {one}")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
