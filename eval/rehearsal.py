"""How many SIMULATED changes are needed? Worked out on a made-up shop, before any other is made.

Usage: uv run python eval/rehearsal.py [--draws 12] [--results FOLDER]

It goes through the whole step of eval/refits.py and its judge with a few draws. Then it prints how
many draws would bring the interval by draw down to half a point on either side, for what a way to
learn anew costs and for the rows that raise an alarm. No number of it comes from real sales.
"""

import argparse
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.alarms import TUNER, VIEW, WATCHED
from eval.changes import KINDS
from eval.gate_trigger import NUMBERS, TOGETHER, USUAL, read, report
from eval.grid import CACHE
from eval.periods import VALIDATE
from eval.refits import COMPARED, play_all
from eval.studies import Study
from shelffog.data import Row
from shelffog.level import STARTS
from shelffog.repair import Floats
from shelffog.roster import REFITTED, name_of

WANTED = 0.005
ROWS, PRODUCTS, STORES = 599, 297, 67


def shop(seed: int = 1, size: int = ROWS) -> Study:
    """A MADE UP shop with as many rows, products, stores and weeks as the real one.

    Rows sell 2 units a week in the middle and far more at the top. Demand has a season, wanders a
    little from week to week, and is negative binomial around that, with a spread of 0.3. One row in
    ten begins to sell later, and 3% of the weeks have no record.
    """
    rng, weeks = np.random.default_rng(seed), VALIDATE.periods
    division = np.arange(size) % PRODUCTS % 5
    usual = np.minimum(rng.lognormal(np.log(2), 1.1, size), 80)
    turn = 2 * np.pi * (np.arange(weeks) / 52 + division[:, None] / 5)
    wander = np.cumsum(rng.normal(0, 0.04, (size, weeks)), axis=1)
    mean = usual[:, None] * (1 + 0.25 * np.sin(turn)) * np.exp(wander)
    sold = rng.poisson(mean * rng.gamma(1 / 0.3, 0.3, (size, weeks)))
    late = np.where(rng.random(size) < 0.1, rng.integers(1, weeks // 2, size), 0)
    hidden = rng.random((size, weeks)) < 0.03
    sold[hidden | (np.arange(weeks) < late[:, None])] = 0
    rows = tuple(
        Row(f"{(7 * i + i // PRODUCTS) % STORES}-{i % PRODUCTS}", (7 * i + i // PRODUCTS) % STORES,
            i % PRODUCTS, {"Division": int(division[i])})
        for i in range(size)
    )  # fmt: skip
    return Study("vn2", rows, VALIDATE.play_from, sold, hidden, hidden)


def rehearse(
    study: Study, folder: Path, draws: int
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    play_all(study, folder, draws)
    return read(folder, draws)


def draws_for(values: Floats) -> int:
    """How many draws give a mean of such values with an interval of ``WANTED`` to either side."""
    return max(math.ceil((1.96 * float(values.std(ddof=1)) / WANTED) ** 2), 1)


def needed(changed: Sequence[dict[str, Any]]) -> dict[str, int]:
    """The most draws that any figure of its kind needs."""
    costs, noticed = [], []
    for kind in KINDS:
        some = [one for one in changed if one["change"]["kind"] == kind]
        for start in STARTS:
            cost = {
                way: np.array([sum(one["cost"][name_of(*REFITTED, start, way)]) for one in some])
                for way in COMPARED
            }
            usual = cost.pop(USUAL)
            costs += [draws_for((mine - usual) / usual.mean()) for mine in cost.values()]
            for forecaster in WATCHED:
                found = [one["alarms"][name_of(forecaster, VIEW, TUNER, start)] for one in some]
                for what in (*NUMBERS, TOGETHER):
                    parts = [(one["numbers"][what], len(one["rows"])) for one in found]
                    more = [(len(p["noticed"]) - len(p["without"])) / rows for p, rows in parts]
                    noticed.append(draws_for(np.array(more)))
    return {"cost": max(costs), "noticed": max(noticed)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Rehearse the refits on a made-up shop.")
    parser.add_argument("--draws", type=int, default=12)
    parser.add_argument("--results", type=Path, default=CACHE / "rehearsal")
    asked = parser.parse_args()
    real, changed = rehearse(shop(), asked.results, asked.draws)
    print("\n".join(f"MADE UP | {line}" for line in report(real, changed).splitlines()))
    found = needed(changed)
    print(
        f"MADE UP | For +-{100 * WANTED:g} points, by {asked.draws} draws of each kind: "
        f"{found['cost']} draws for what a way costs, {found['noticed']} for the rows that are "
        "noticed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
