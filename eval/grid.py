"""Run the grid on the validation year and save each cell as soon as it is done.

Usage: uv run python eval/grid.py [--only TEXT] [--minutes N] [--results FOLDER] [--list]

A cell that is already there is skipped, unless the sales, the code or its settings have changed.
So the grid can stop at any time, and gives the same files whether it runs in one go or in parts.
It prints which cells are done and never what they cost.
"""

import argparse
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import Cell, MissingLevel, TruthLevels, read_cells, read_truth
from eval.measure import Run, commit, measure, read_result, save_result, stamp
from eval.periods import VALIDATE
from eval.studies import Study, StudyError, load_study
from shelffog.data import DataError
from shelffog.registry import Registry
from shelffog.roster import ROSTER

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
RESULTS = CACHE / "grid"
Todo = list[tuple[str, Run]]


def run_all(
    todo: Iterable[tuple[str, Run]],
    study_of: Callable[[str], Study],
    folder: Path,
    minutes: float | None = None,
    say: Callable[[str], None] = print,
    play: Callable[[Run, Study, Registry], dict[str, Any]] | None = None,
) -> int:
    """Do what isn't done yet, and return how many runs are left because the time was up.

    ``play`` makes the result of a run. By default, that is ``measure``.
    """
    began, left = time.monotonic(), 0
    registry = Registry(folder / "versions")
    for key, run in todo:
        study = study_of(run.study)
        path = folder / f"{key}.json"
        found = read_result(path)
        if found is not None and found["stamp"] == stamp(run, study):
            continue
        if minutes is not None and time.monotonic() - began > minutes * 60:
            left += 1
            continue
        start = time.monotonic()
        save_result(path, (play or measure)(run, study, registry))
        say(f"done in {time.monotonic() - start:.1f} s: {key}")
    return left


def loader(cache: Path, key: object = None) -> Callable[[str], Study]:
    """Reads each study once. Only the final test has a ``key``."""
    known: dict[str, Study] = {}

    def study_of(name: str) -> Study:
        if name not in known:
            known[name] = load_study(name, cache, key)
        return known[name]

    return study_of


def plan(cells: Iterable[Cell], truth: TruthLevels) -> tuple[Todo, list[str]]:
    """The runs of the cells, and why the others can't run."""
    todo: Todo = []
    refused = []
    for cell in cells:
        try:
            planner = cell.planner(truth)
        except MissingLevel as error:
            refused.append(str(error))
            continue
        if planner not in ROSTER or cell.lost not in ROSTER[planner].lost:
            refused.append(f"{cell.key}: its settings were not chosen yet")
            continue
        todo.append((cell.key, Run(cell.study, VALIDATE, planner, cell.lost)))
    return todo, refused


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the grid, cell by cell.")
    parser.add_argument("--only", default="", help="only cells with this text in their name")
    parser.add_argument("--minutes", type=float, help="start no new cell after this time")
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--list", action="store_true", help="only show the names of the cells")
    asked = parser.parse_args()
    cells = [cell for cell in read_cells() if asked.only in cell.key]
    if not cells:
        parser.error(f"no cell has {asked.only!r} in its name")
    if asked.list:
        print("\n".join(cell.key for cell in cells))
        return 0
    if commit().endswith("-changed"):
        print("grid: commit your changes, or the results can't be traced", file=sys.stderr)
        return 2
    todo, refused = plan(cells, read_truth())
    for reason in refused:
        print(f"can't run: {reason}", file=sys.stderr)
    try:
        left = run_all(todo, loader(asked.cache), asked.results, asked.minutes)
    except (DataError, StudyError) as error:
        print(f"grid: {error}", file=sys.stderr)
        return 2
    print(f"{len(todo) - left} cells there, {left} left for the next run, {len(refused)} refused")
    return 1 if left or refused else 0


if __name__ == "__main__":
    sys.exit(main())
