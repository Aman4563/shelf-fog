"""Choose the settings on the tuning period. Run the steps in this order.

Usage: uv run python eval/tune.py time
       uv run python eval/tune.py forecasts [--minutes N]
       uv run python eval/tune.py levels [--minutes N] [--only TEXT]

``time`` measures how long the largest trees take and estimates the whole grid. It shows no result.

``forecasts`` chooses the window, the two numbers of TSB and the settings of the trees. All are
judged by the error of their forecasts of recorded sales, with all sales shown and no shop involved.
So every view of the empty shelf gets the same settings. They go into the package's settings.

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
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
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
from shelffog.forecast import Forecaster, MovingAverage, Trees, TreeSettings, Tsb
from shelffog.level import LEVELS, WEEKLY
from shelffog.registry import write_whole
from shelffog.repair import Floats, History
from shelffog.roster import FORECASTERS, ROSTER, VIEWS, name_of
from shelffog.rules import Flags, Units
from shelffog.settings import FILE, LOST

RESULTS = CACHE / "tune"
TRIALS = 50
SEED = 1
POWER = 1.5  # of the Tweedie deviance that judges all forecasts, whatever the trees' own loss
SMOOTHING = (0.05, 0.1, 0.2, 0.3)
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
    if "window" in candidate:
        return MovingAverage(candidate["window"])
    if "trees" in candidate:
        return Trees(TreeSettings(**candidate["trees"]), cover)
    return Tsb(candidate["alpha"], candidate["beta"])


def trial_stamp(candidate: dict[str, Any], study: Study, span: Span) -> str:
    parts = [candidate, study.digest, repr(span), code_digest(), libraries(), machine()]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def choose_forecasts(
    study: Study, span: Span, folder: Path, tried: Sequence[dict[str, Any]], minutes: float | None
) -> dict[str, Any] | None:
    """The best candidate of each kind, or None if the time was up before all were tried."""
    began, cover = time.monotonic(), study.rules(LOST[0]).lead + 1
    found: Mornings | None = None
    errors = []
    for candidate in tried:
        stamp = trial_stamp(candidate, study, span)
        path = folder / "forecasts" / f"{stamp[:16]}.json"
        kept = read_result(path)
        if kept is None or kept["stamp"] != stamp:
            if minutes is not None and time.monotonic() - began > minutes * 60:
                return None
            found = found or mornings(study, span, cover)
            refit = WEEKLY.refit

            def make(candidate: dict[str, Any] = candidate) -> Forecaster:
                return forecaster_of(candidate, cover)

            kept = {"stamp": stamp, "error": error_of(make, found, refit, cover)}
            save_result(path, kept)
        errors.append(float(kept["error"]))
    chosen: dict[str, Any] = {}
    for kind in ("window", "alpha", "trees"):
        tries = [(e, i) for i, e in enumerate(errors) if kind in tried[i]]
        chosen |= tried[min(tries)[1]] if tries else {}
    return chosen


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
        for view in VIEWS
        for level in LEVELS
    ]
    return [
        (name.replace("/", ".").replace(" ", "."), Run("vn2", TUNE, name, LOST[0]))
        for name in names
        if only in name
    ]


def learn(results: Callable[[str], dict[str, Any]]) -> tuple[Any, Any, list[str]]:
    """Targets for the share tuner, levels for the yardsticks, and each cheapest level at the edge.

    ``results`` gives the result of a planner by its name in the roster.
    """
    targets: dict[str, dict[str, float]] = {}
    levels: dict[str, dict[str, dict[str, float | None]]] = {}
    edges = []
    for forecaster in FORECASTERS:
        levels[forecaster] = {}
        for view in VIEWS:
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


def cost_at(result: dict[str, Any], lost: int) -> int:
    """The same orders, with another cost of a lost sale."""
    change = lost - int(result["lost_sale"])
    return sum(result["cost"]) + change * sum(result["lost_units"])


def estimate(study: Study) -> dict[str, float]:
    """Seconds for the largest trees on real sales, and for the parts of the grid that follow."""
    span, cover = TUNE, study.rules(LOST[0]).lead + 1
    found = mornings(study, span, cover)
    history = found.histories[-1]
    trees = Trees(LARGEST, cover)
    began = time.monotonic()
    trees.fit(history, history.now)
    fitted = time.monotonic()
    for _ in range(5):
        trees.total(history, history.now, cover)
    fit, order = fitted - began, (time.monotonic() - fitted) / 5
    refit = WEEKLY.refit

    def run(periods: int) -> float:
        return (periods // refit + 1) * fit + periods * order

    cells = [cell for cell in read_cells() if cell.forecaster == "trees"]
    return {
        "one fit": fit,
        "one forecast": order,
        f"{TRIALS} trials": TRIALS * run(len(found.histories)),
        f"{len(VIEWS) * len(LEVELS)} fixed levels": len(VIEWS) * len(LEVELS) * run(span.periods),
        f"{len(cells)} cells": len(cells) * run(VALIDATE.periods),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Choose settings on the tuning period.")
    parser.add_argument("what", choices=["time", "forecasts", "levels"])
    parser.add_argument("--minutes", type=float, help="start nothing new after this time")
    parser.add_argument("--only", default="", help="levels: only planners with this in their name")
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
        return levels_step(study_of, asked.results, asked.only, asked.minutes)
    except (DataError, StudyError) as error:
        print(f"tune: {error}", file=sys.stderr)
        return 2


def levels_step(
    study_of: Callable[[str], Study],
    folder: Path,
    only: str = "",
    minutes: float | None = None,
    settings: Path = FILE,
    truth: Path = TRUTH,
) -> int:
    todo = sweep(only)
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
    lacking = [
        f"{name}, lost sale at {lost}"
        for name in FORECASTERS
        for lost in LOST
        if str(lost) not in targets.get(name, {})
    ]
    for one in lacking:
        print(f"no target, so the planners that need it can't run: {one}")
    return 1 if lacking else 0


if __name__ == "__main__":
    sys.exit(main())
