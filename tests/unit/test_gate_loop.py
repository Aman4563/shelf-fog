"""Three made-up cases. None of these numbers comes from real sales."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eval import gate_loop
from eval.arms import Cell
from eval.gate_loop import CantJudge, cells, interval, read, report
from eval.measure import Run, code_digest, save_result, settings_of
from eval.periods import VALIDATE

ROOT = Path(__file__).resolve().parents[2]
ROWS = 60
Case = dict[Cell, dict[str, Any]]


def case(own_cost: float, errors: dict[str, float], costs: dict[str, float]) -> Case:
    """``own_cost`` and ``costs`` are multiples of the yardstick's cost."""
    rng = np.random.default_rng(2)
    base = rng.integers(400, 600, ROWS)
    times = {"none": own_cost, "all-sales": 1.0, **costs}
    return {
        cell: {
            "all_sales_shown": cell.view == "all-sales",
            "truth_tuned": False,
            "study": "vn2",
            "span": "validate",
            "scored_from": "2022-04-18",
            "scored_to": "2023-04-10",
            "planner": cell.planner({}),
            "lost_sale": 10,
            "commit": "made-up",
            "code": code_digest(),
            "sales": "made-up",
            "settings": settings_of(Run("vn2", VALIDATE, cell.planner({}), 10)),
            "stamp": "made-up",
            "rows": [f"row {i}" for i in range(ROWS)],
            "products": [i % 20 for i in range(ROWS)],
            "stores": [i % 6 for i in range(ROWS)],
            "cost": [int(c * times[cell.view]) for c in base + rng.integers(-9, 10, ROWS)],
            "own_sales": [100] * ROWS,
            "forecast_error": [100 * errors.get(cell.view, 0.0)] * ROWS,
            "dead": [cell.view == "none" and i < 4 for i in range(ROWS)],
            "dead_but_wanted": [cell.view == "none" and i < 3 for i in range(ROWS)],
            "periods": 52,
            "periods_at_lowest_level": 0,
            "periods_at_highest_level": 7 if cell.view == "drop" else 0,
        }
        for cell in cells()
    }


def small_and_noticed() -> Case:
    return case(1.03, {"none": 0.3, "drop": 0.4, "floor": 0.5}, {"drop": 1.2, "floor": 1.1})


def large_and_missed() -> Case:
    return case(1.4, {"none": 0.3, "drop": 0.4, "floor": 0.5}, {"drop": 1.2, "floor": 1.1})


def large_but_noticed() -> Case:
    return case(1.4, {"none": 0.5, "drop": 0.4, "floor": 0.3}, {"drop": 1.2, "floor": 1.1})


def test_small_damage_and_an_honest_dashboard_stop_the_project() -> None:
    text = report(small_and_noticed())
    assert "6. STOP CONDITIONS MET" in text
    assert "Go on" not in text


def test_large_damage_and_a_misleading_dashboard_do_not() -> None:
    text = report(large_and_missed())
    assert "6. STOP CONDITIONS NOT MET" in text
    assert "below 10% for both models: no" in text
    assert "picks right for both models: no" in text
    assert "Go on" not in text


def test_one_part_alone_drops_one_claim() -> None:
    text = report(large_but_noticed())
    assert "6. STOP CONDITIONS NOT MET" in text
    assert "drop the claim that the dashboard misleads" in text
    assert "drop the claim that the damage is large" not in text


def test_the_order_and_the_content_of_the_printout() -> None:
    text = report(large_and_missed())
    lines = text.splitlines()
    assert lines[1].startswith("dataset, 198 rows qualified where 300 were required")
    heads = [line[:2] for line in lines if line[:1].isdigit()]
    assert heads == ["1.", "2.", "3.", "4.", "5.", "6."]
    assert "95% intervals (4,000 resamples, seed 1)" in text
    assert "by product (20): " in text and "by store (6): " in text
    assert "share, trees, none: 4 dead, 3 of them still wanted; 0 lowest, 0 highest of 52" in text
    assert "share, trees, drop: 0 dead, 0 of them still wanted; 0 lowest, 7 highest of 52" in text
    # Every line about all sales shown carries the label, and it is never a pick.
    for line in lines:
        if "all-sales" in line:
            assert "YARDSTICK" in line and "picked" not in line


def test_only_share_decides() -> None:
    """The cross-check says stop, the judge doesn't."""
    calm, wild = small_and_noticed(), large_and_missed()
    mixed = {cell: (wild if cell.tuner == "share" else calm)[cell] for cell in calm}
    assert "STOP CONDITIONS NOT MET" in report(mixed)
    assert "DISAGREE" in report(mixed)
    mixed = {cell: (calm if cell.tuner == "share" else wild)[cell] for cell in calm}
    assert "STOP CONDITIONS MET" in report(mixed)
    assert "DISAGREE" not in report(calm)


def test_one_model_alone_can_keep_the_project_going() -> None:
    calm, wild = small_and_noticed(), large_and_missed()
    mixed = {cell: (wild if cell.forecaster == "average" else calm)[cell] for cell in calm}
    assert "STOP CONDITIONS NOT MET" in report(mixed)


def test_the_upper_end_decides_and_not_the_estimate() -> None:
    """The damage is below 10%, but two of the six stores alone carry it."""
    found = small_and_noticed()
    for cell, result in found.items():
        if cell.view == "none":
            shown = found[Cell("vn2", cell.forecaster, "all-sales", cell.tuner, 10)]["cost"]
            result["cost"] = [
                int(cost * 1.25) if i % 6 < 2 else cost for i, cost in enumerate(shown)
            ]
    text = report(found)
    assert "share, trees: +8" in text
    assert "below 10% for both models: no" in text


def test_an_interval_against_a_plain_loop() -> None:
    rng = np.random.default_rng(7)
    own, shown = rng.integers(1, 90, 30), rng.integers(1, 90, 30)
    clusters = rng.integers(0, 8, 30)
    found = interval("store", own, shown, clusters)
    names = sorted(set(clusters.tolist()))
    draws = np.random.default_rng(1).integers(0, len(names), (4000, len(names)))
    ratios = []
    for draw in draws:
        rows = [row for i in draw for row in np.flatnonzero(clusters == names[i])]
        ratios.append(own[rows].sum() / shown[rows].sum() - 1)
    assert found.clusters == len(names)
    assert (found.low, found.high) == pytest.approx(tuple(np.percentile(ratios, [2.5, 97.5])))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("truth_tuned", True),
        ("all_sales_shown", True),
        ("planner", "average/floor/share"),
        ("span", "tune"),
        ("lost_sale", 4),
        ("sales", "another"),
        ("rows", ["other"] * ROWS),
    ],
)
def test_a_cell_that_is_not_what_it_should_be_is_refused(field: str, value: object) -> None:
    found = small_and_noticed()
    found[Cell("vn2", "average", "none", "share", 10)][field] = value
    with pytest.raises(CantJudge):
        report(found)


def test_it_reads_the_files_of_the_grid(tmp_path: Path) -> None:
    found = large_but_noticed()
    for cell, result in found.items():
        save_result(tmp_path / f"{cell.key}.json", result)
    assert report(read(tmp_path)) == report(found)
    script = ROOT / "eval" / "gate_loop.py"
    command = [sys.executable, script, "--results", tmp_path]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout) == (0, report(found) + "\n")
    next(tmp_path.glob("*average.floor*")).unlink()
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "CAN'T JUDGE" in done.stderr and not done.stdout


@pytest.mark.parametrize(("field", "value"), [("code", "old"), ("settings", {"window": 99})])
def test_an_outdated_file_is_refused(tmp_path: Path, field: str, value: object) -> None:
    for cell, result in small_and_noticed().items():
        save_result(tmp_path / f"{cell.key}.json", result | {field: value})
    with pytest.raises(CantJudge, match="run the grid again"):
        read(tmp_path)


def test_what_the_judgement_rests_on() -> None:
    assert (gate_loop.RESAMPLES, gate_loop.SEED, gate_loop.SMALL) == (4000, 1, 0.10)
    assert gate_loop.JUDGE == "share"
    assert not any(cell.tuner == "truth" for cell in cells())
