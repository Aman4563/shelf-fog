"""Made-up cells. None of these numbers comes from real sales."""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eval import gate_loop
from eval.arms import Cell
from eval.gate_loop import CantJudge, cells, interval, read, report
from eval.measure import Run, code_digest, save_result, settings_of
from eval.periods import VALIDATE
from shelffog.level import STARTS

ROOT = Path(__file__).resolve().parents[2]
ROWS = 60
Case = dict[Cell, dict[str, Any]]
TRUTH = {model: {"none": {"10": 1.5}, "all-sales": {"10": 1.25}} for model in ("trees", "average")}


def case(own_cost: float, errors: dict[str, float], costs: dict[str, float]) -> Case:
    """``own_cost`` and ``costs`` are multiples of the yardstick's cost."""
    rng = np.random.default_rng(2)
    base = rng.integers(400, 600, ROWS)
    times = {"none": own_cost, "all-sales": 1.0, **costs}
    return {
        cell: {
            "all_sales_shown": cell.view == "all-sales",
            "truth_tuned": cell.tuner == "truth",
            "study": cell.study,
            "span": "validate",
            "scored_from": "2022-04-18",
            "scored_to": "2023-04-10",
            "planner": cell.planner(TRUTH),
            "lost_sale": 10,
            "commit": "made-up",
            "libraries": {"numpy": "1"},
            "machine": "made-up",
            "code": code_digest(),
            "sales": cell.study,
            "settings": settings_of(Run(cell.study, VALIDATE, cell.planner(TRUTH), 10)),
            "stamp": "made-up",
            "rows": [f"row {i}" for i in range(ROWS)],
            "products": [i % 20 for i in range(ROWS)],
            "stores": [i % 6 for i in range(ROWS)],
            "cost": [int(c * times[cell.view]) for c in base + rng.integers(-9, 10, ROWS)],
            "lost_units": [int(lost * times[cell.view]) for lost in base // 20],
            "opened": [True] * ROWS,
            "opened_without_stock": [i < 2 for i in range(ROWS)],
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


def change(found: Case, field: str, value: Any, **where: Any) -> Case:
    """The same cells, with one field changed in those that match."""
    return {
        cell: result
        | ({field: value} if all(getattr(cell, k) == v for k, v in where.items()) else {})
        for cell, result in found.items()
    }


def mix(one: Case, other: Case, **where: Any) -> Case:
    """The cells of ``other`` where they match, and else those of ``one``."""
    return {
        cell: (other if all(getattr(cell, k) == v for k, v in where.items()) else one)[cell]
        for cell in one
    }


def test_small_damage_and_an_honest_dashboard_stop_the_project() -> None:
    text = report(small_and_noticed())
    assert "6. STOP CONDITIONS MET" in text
    assert "Go on" not in text


def test_large_damage_and_a_misleading_dashboard_do_not() -> None:
    text = report(large_and_missed())
    assert "6. STOP CONDITIONS NOT MET" in text
    assert "below 10% for both models, from every start: no" in text
    assert "picks right for both models, from every start: no" in text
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
    assert heads == ["1.", "2.", "3.", "4.", "5.", "6.", "7."]
    assert "2 of 60 rows that opened" in text
    assert "for this year and these shops" in text
    assert "learned with all sales shown. That favours the YARDSTICK" in text
    assert "7. NOT JUDGED" in text
    assert "95% intervals (4,000 resamples, seed 1)" in text
    assert "20 products and 6 stores are drawn again" in text
    assert (
        "share, trees, none, start 1: 4 dead, 3 of them still wanted; 0 lowest, 0 highest of 52"
        in text
    )
    assert (
        "share, trees, drop, start 1.5: 0 dead, 0 of them still wanted; 0 lowest, 7 highest of 52"
        in text
    )
    # Every line about all sales shown or a fixed level carries the label, and it is never a pick.
    for line in lines:
        if "all-sales" in line or ("fixed level" in line and "cause" not in line):
            assert "YARDSTICK" in line and "picked" not in line


def test_only_share_decides() -> None:
    """The cross-check says stop, the judge doesn't."""
    calm, wild = small_and_noticed(), large_and_missed()
    mixed = mix(calm, wild, tuner="share")
    assert "STOP CONDITIONS NOT MET" in report(mixed)
    assert "DISAGREE" in report(mixed)
    mixed = mix(wild, calm, tuner="share")
    assert "STOP CONDITIONS MET" in report(mixed)
    assert "DISAGREE" not in report(calm)


def test_one_model_alone_can_keep_the_project_going() -> None:
    calm, wild = small_and_noticed(), large_and_missed()
    mixed = mix(calm, wild, forecaster="average")
    assert "STOP CONDITIONS NOT MET" in report(mixed)


def test_the_upper_end_decides_and_not_the_estimate() -> None:
    """The damage is below 10%, but two of the six stores alone carry it."""
    found = small_and_noticed()
    for cell, result in found.items():
        if cell.view == "none":
            shown = found[replace(cell, view="all-sales")]["cost"]
            result["cost"] = [
                int(cost * 1.25) if i % 6 < 2 else cost for i, cost in enumerate(shown)
            ]
    text = report(found)
    assert "share, trees, start 1: +8" in text
    assert "below 10% for both models, from every start: no" in text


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
        ("planner", "average/floor/share/from-1.0"),
        ("commit", "another"),
        ("commit", "made-up-changed"),
        ("machine", "another"),
        ("libraries", {"numpy": "2"}),
        ("opened_without_stock", [False] * ROWS),
        ("span", "tune"),
        ("lost_sale", 4),
        ("sales", "another"),
        ("rows", ["other"] * ROWS),
    ],
)
def test_a_cell_that_is_not_what_it_should_be_is_refused(field: str, value: object) -> None:
    found = small_and_noticed()
    found[Cell("vn2", "average", "none", "share", 10, 1.5)][field] = value
    with pytest.raises(CantJudge):
        report(found)


def test_it_reads_the_files_of_the_grid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = large_but_noticed()
    for cell, result in found.items():
        save_result(tmp_path / f"{cell.key}.json", result)
    assert report(read(tmp_path, TRUTH)) == report(found)
    monkeypatch.setattr("sys.argv", ["gate_loop.py", "--results", str(tmp_path)])
    monkeypatch.setattr(gate_loop, "read_truth", lambda: TRUTH)
    assert gate_loop.main() == 0
    assert capsys.readouterr().out == report(found) + "\n"
    next(tmp_path.glob("*average.floor*")).unlink()
    assert gate_loop.main() == 2
    said = capsys.readouterr()
    assert "CAN'T JUDGE" in said.err and not said.out


def test_the_script_runs_by_its_path(tmp_path: Path) -> None:
    script = ROOT / "eval" / "gate_loop.py"
    command = [sys.executable, script, "--results", tmp_path]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "CAN'T JUDGE" in done.stderr and not done.stdout


@pytest.mark.parametrize(("field", "value"), [("code", "old"), ("settings", {"window": 99})])
def test_an_outdated_file_is_refused(tmp_path: Path, field: str, value: object) -> None:
    for cell, result in small_and_noticed().items():
        save_result(tmp_path / f"{cell.key}.json", result | {field: value})
    with pytest.raises(CantJudge, match="run the grid again"):
        read(tmp_path, TRUTH)


def test_what_the_judgement_rests_on() -> None:
    assert (gate_loop.RESAMPLES, gate_loop.SEED, gate_loop.SMALL) == (4000, 1, 0.10)
    assert gate_loop.JUDGE == "share"
    assert STARTS == (1.0, 1.5, 2.0)


# The starting level.


@pytest.mark.parametrize("start", STARTS)
def test_one_start_alone_can_take_the_claim_away(start: float) -> None:
    others = ", ".join(f"{one:g}" for one in STARTS if one != start)
    calm = case(1.0, {"none": 0.3, "drop": 0.4, "floor": 0.5}, {"drop": 1.2, "floor": 1.1})
    text = report(mix(large_and_missed(), calm, start=start, forecaster="trees"))
    assert "share, average: DAMAGE from every start" in text
    assert (
        f"share, trees: DEPENDS ON THE STARTING LEVEL: surely above 0% from {others}, "
        f"surely below 10% from {start:g}; no damage is claimed"
    ) in text
    assert "STOP CONDITIONS NOT MET" in text
    assert "   trees: damage surely above 0% from every start: no; surely above 10%: no" in text
    assert "share, trees, cause: none named" in text


@pytest.mark.parametrize("start", STARTS)
def test_one_start_alone_can_keep_the_project_going(start: float) -> None:
    text = report(mix(small_and_noticed(), large_and_missed(), start=start, forecaster="trees"))
    assert "STOP CONDITIONS NOT MET" in text
    assert f"trees: the dashboard {gate_loop.DEPENDS}: right from " in text


def test_all_three_damages_are_shown_and_never_their_mean() -> None:
    found = large_and_missed()
    for start, times in zip(STARTS, (1.0, 1.2, 1.7), strict=True):
        for cell, result in found.items():
            if (cell.start, cell.view, cell.study) == (start, "none", "vn2"):
                shown = found[replace(cell, view="all-sales")]["cost"]
                result["cost"] = [round(cost * times) for cost in shown]
    text = report(found)
    for start, share in (("1", "+0.0%"), ("1.5", "+20.0%"), ("2", "+70.0%")):
        assert f"share, trees, start {start}: {share}. Extra" in text
    assert "+30.0%" not in text
    assert "share, trees: DEPENDS ON THE STARTING LEVEL" in text


def test_unclear_from_every_start_is_not_blamed_on_the_start() -> None:
    found = small_and_noticed()
    for cell, result in found.items():
        if cell.view == "none":
            shown = found[replace(cell, view="all-sales")]["cost"]
            times = [0.7, 1.0, 1.6]
            result["cost"] = [int(cost * times[i % 3]) for i, cost in enumerate(shown)]
            result["products"] = [i % 3 for i in range(ROWS)]
        else:
            result["products"] = [i % 3 for i in range(ROWS)]
    text = report(found)
    assert "or the sales are too few: no start settles it, no damage is claimed" in text


def test_not_met_is_no_proof() -> None:
    text = report(large_and_missed())
    assert "NOT MET is no proof of damage" in text
    assert "   trees: damage surely above 0% from every start: yes; surely above 10%: yes" in text
    some = {"none": 0.3, "drop": 0.4, "floor": 0.5}
    text = report(case(1.1, some, {"drop": 1.2, "floor": 1.2}))
    assert "   trees: damage surely above 0% from every start: yes; surely above 10%: no" in text
    assert "no proof" not in report(small_and_noticed())


# The cause.


def costs(found: Case, view: str, tuner: str, times: float, lost: float) -> None:
    """Set the cost, and the part of the extra cost that is lost sales."""
    for cell, result in found.items():
        if cell.view == view and (cell.tuner == "truth") is (tuner == "truth"):
            shown = found[replace(cell, view="all-sales")]
            extra = [int(cost * (times - 1)) for cost in shown["cost"]]
            result["cost"] = [a + b for a, b in zip(shown["cost"], extra, strict=True)]
            result["lost_units"] = [
                a + round(b * lost / 10) for a, b in zip(shown["lost_units"], extra, strict=True)
            ]


@pytest.mark.parametrize(
    ("lost", "fixed", "says"),
    [
        (0.9, 1.3, "HIDDEN DEMAND IN THE FORECAST"),
        (0.9, 1.0, "THE SWINGING TUNER"),
        (0.2, 1.3, "ORDERING TOO MUCH"),
        (0.2, 1.0, "ORDERING TOO MUCH"),
    ],
)
def test_the_cause(lost: float, fixed: float, says: str) -> None:
    found = large_and_missed()
    costs(found, "none", "share", 1.4, lost)
    costs(found, "none", "truth", fixed, 0.9)
    text = report(found)
    causes = ("HIDDEN DEMAND IN", "THE SWINGING TUNER", "ORDERING TOO MUCH")
    line = next(x for x in text.splitlines() if x.startswith("   share, trees, cause: "))
    assert says in line and sum(cause in line for cause in causes) == 1


def test_holding_and_lost_sales_are_shown_apart() -> None:
    found = large_and_missed()
    cell = Cell("vn2", "trees", "none", "share", 10, 1.0)
    shown = found[replace(cell, view="all-sales")]
    shown["cost"], shown["lost_units"] = [100] * ROWS, [5] * ROWS
    found[cell]["cost"], found[cell]["lost_units"] = [150] * ROWS, [8] * ROWS
    # 60 rows: 50 more each, 30 of them for 3 lost units. In tenths of a euro.
    assert (
        "share, trees, start 1: +50.0%. Extra holding €120.0, lost sales €180.0; "
        "lost units 480 against 300"
    ) in report(found)


def test_no_cheapest_level_leaves_the_cause_open(tmp_path: Path) -> None:
    found = large_and_missed()
    costs(found, "none", "share", 1.4, 0.9)
    for cell, result in found.items():
        save_result(tmp_path / f"{cell.key}.json", result)
    edge = TRUTH | {"trees": {"none": {"10": None}, "all-sales": {"10": 1.25}}}
    text = report(read(tmp_path, edge))
    assert "share, trees, cause: not known" in text
    assert "YARDSTICK trees, cheapest fixed levels of the tuning period: none" in text
    with pytest.raises(CantJudge, match="no level was picked yet"):
        read(tmp_path, {})


# The dashboard.


def test_a_dearer_pick_is_no_claim_unless_it_is_surely_dearer() -> None:
    text = report(large_and_missed())
    assert "It costs 27" in text and "average: the dashboard MISLEADS from every start" in text
    # The pick costs more in one store of six and less in none.
    found = large_and_missed()
    for cell, result in found.items():
        if cell.view in ("none", "floor"):
            shown = found[replace(cell, view="all-sales")]["cost"]
            result["cost"] = [
                int(cost * (1.5 if cell.view == "none" and i % 6 == 0 else 1))
                for i, cost in enumerate(shown)
            ]
    text = report(found)
    assert "This includes zero: NOTHING CLAIMED" in text
    assert "MISLEADS" not in text
    assert "picks a dearer one from every start, but not surely: nothing claimed" in text


def test_the_table_of_flagged_weeks_is_not_judged() -> None:
    calm, wild = small_and_noticed(), large_and_missed()
    text = report(mix(calm, wild, study="vn2-zeros"))
    assert "STOP CONDITIONS MET" in text
    judged, _, rest = text.partition("7. NOT JUDGED")
    assert "damage +4" in rest and judged == report(calm).partition("7. NOT JUDGED")[0]


def test_the_error_is_a_share_of_the_sales_that_the_view_itself_made() -> None:
    """``floor`` errs by more units than ``none``, on far more sales."""
    found = large_and_missed()
    found = change(found, "forecast_error", [40] * ROWS, view="floor")
    found = change(found, "own_sales", [200] * ROWS, view="floor")
    text = report(found)
    assert "share, trees, start 1, none: error 30.0%" in text
    floor = next(x for x in text.splitlines() if "share, trees, start 1, floor: error" in x)
    assert "error 20.0%" in floor and floor.endswith("<- picked <- cheapest")


def test_results_of_uncommitted_code_are_refused_even_if_they_agree() -> None:
    found = change(small_and_noticed(), "commit", "made-up-changed")
    with pytest.raises(CantJudge, match="in no commit"):
        report(found)
