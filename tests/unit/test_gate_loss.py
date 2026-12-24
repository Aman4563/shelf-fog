"""Made-up cells. None of these numbers comes from real sales."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support.cells import ROWS, labels
from support.studies import use_test_settings

from eval import gate_loss
from eval.arms import Cell
from eval.gate_loop import CantJudge, Gap, Interval
from eval.gate_loss import beats, cells, read, report
from eval.measure import save_result
from shelffog.level import STARTS
from shelffog.roster import FORECASTERS, VIEWS

ROOT = Path(__file__).resolve().parents[2]
TRUTH = {name: {view: {"10": 1.5} for view in VIEWS} for name in FORECASTERS}
Case = dict[Cell, dict[str, Any]]
# What a row costs: the trees with own sales as they are, with "floor" and with all sales shown.
NONE, FLOOR, SHOWN = 1600, 1000, 900  # so "floor" recovers 600 of 700, which is 86%


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)


def case(new: int, none: int = NONE, floor: int = FLOOR, shown: int = SHOWN) -> Case:
    """``new`` is what a row costs with the trees that know what an empty shelf means."""
    costs = {"none": none, "drop": none, "floor": floor, "all-sales": shown, "censored": new}
    return {
        cell: labels(cell, TRUTH)
        | {
            "cost": [costs[cell.view]] * ROWS,
            "lost_units": [costs[cell.view] // 25] * ROWS,
            # Six rows sell most: 600 of 1,140 units.
            "own_sales": [100] * 6 + [10] * (ROWS - 6),
            "forecast_error": [50 if cell.forecaster == "count-trees" else 30] * 6
            + [5] * (ROWS - 6),
            "emptied": [13 if cell.tuner == "adaptive" else 26] * ROWS,
            "judged": [52] * ROWS,
            "levels": [1.0, 1.25, 1.5],
        }
        for cell in cells()
    }


def set_cost(found: Case, cost: list[int], **where: Any) -> Case:
    """The same cells, with another cost per row in those that match."""
    return {
        cell: result
        | ({"cost": cost} if all(getattr(cell, k) == v for k, v in where.items()) else {})
        for cell, result in found.items()
    }


NEW = {"forecaster": "count-trees", "view": "censored", "tuner": "share"}


def decision(found: Case) -> str:
    (line,) = [line for line in report(found).splitlines() if line.startswith("3. ")]
    return line.removeprefix("3. ").partition(":")[0]


def test_the_numbers_of_the_rule() -> None:
    assert (gate_loss.NEEDED, gate_loss.ENOUGH) == (0.03, 0.90)
    assert (gate_loss.JUDGE, gate_loss.LOST) == ("share", 10)
    assert (gate_loss.NEW, gate_loss.OLD) == (("count-trees", "censored"), ("trees", "floor"))


def test_both_intervals_must_lie_below_zero() -> None:
    """Also the narrower one. A cut of 5% is enough, one of 2.9% is not."""
    wide, sure = Interval("product", 20, -0.20, -0.01), Interval("store", 6, -0.05, -0.01)
    unsure = Interval("store", 6, -0.05, 0.01)
    for two, held in (((wide, sure), True), ((wide, unsure), False)):
        assert beats(Gap(-0.05, two, 0, 0, (0, 0))) is held
        assert beats(Gap(-0.05, (two[1], two[0]), 0, 0, (0, 0))) is held
    assert not beats(Gap(-0.029, (wide, sure), 0, 0, (0, 0)))


def test_three_percent_cheaper_from_every_start_earns_a_place() -> None:
    assert decision(case(new=970)) == "IT EARNS ITS PLACE"
    # Also if "floor" is enough.
    assert decision(case(new=970, shown=1000)) == "IT EARNS ITS PLACE"


def test_not_cheaper_while_floor_is_enough_is_dropped() -> None:
    # "floor" recovers 540 of 600, which is exactly 90%.
    assert decision(case(new=1000, none=1540, shown=940)) == "DROPPED"
    assert decision(case(new=971, none=1540, shown=940)) == "DROPPED"


def test_not_cheaper_while_floor_is_not_enough_is_neither() -> None:
    found = case(new=971)
    assert decision(found) == "NOT SHOWN TO HELP"
    text = report(found)
    assert (
        'it isn\'t both at least 3% cheaper than "floor" and surely cheaper from every start'
        in text
    )
    assert "lost sale at €1.0. " in text  # not at 10, which would be tenths of a euro
    assert 'The rule orders no drop, because "floor" recovers less than 90%' in text
    assert "Nothing is claimed for it" in text
    # One unit of cost less than exactly 90%.
    assert decision(case(new=1000, none=1539, shown=940)) == "NOT SHOWN TO HELP"


@pytest.mark.parametrize("start", STARTS)
def test_one_start_alone_takes_the_place_away(start: float) -> None:
    found = set_cost(case(new=900), [971] * ROWS, **NEW, start=start)
    assert decision(found) == "NOT SHOWN TO HELP"
    others = ", ".join(f"{one:g}" for one in STARTS if one != start)
    assert f"at least 3% cheaper, and surely cheaper: from {others}" in report(found)


@pytest.mark.parametrize("start", STARTS)
def test_one_start_alone_keeps_it_from_being_dropped(start: float) -> None:
    found = case(new=1000, none=1540, shown=940)
    assert decision(found) == "DROPPED"
    where = {"forecaster": "trees", "view": "floor", "tuner": "share", "start": start}
    assert decision(set_cost(found, [1001] * ROWS, **where)) == "NOT SHOWN TO HELP"


@pytest.mark.parametrize("by", ["products", "stores"])
def test_a_gain_that_a_few_carry_is_not_sure(by: str) -> None:
    """It costs 5% less in all, but only because of one product, or of one store."""
    found = case(new=1000)
    member = next(iter(found.values()))[by]
    size = member.count(0)
    cost = [1000 - 50 * ROWS // size if one == 0 else 1000 for one in member]
    assert sum(cost) == 950 * ROWS
    found = set_cost(found, cost, **NEW)
    assert decision(found) == "NOT SHOWN TO HELP"
    # The printout says that the plain 3% was met, so that the reason is plain too.
    assert "   at least 3% cheaper: from 1, 1.5, 2\n" in report(found)
    assert "   at least 3% cheaper, and surely cheaper: from none\n" in report(found)


def test_without_damage_there_is_nothing_to_recover() -> None:
    found = case(new=1000, none=900, floor=1000, shown=900)
    assert decision(found) == "DROPPED"
    assert "no damage to recover" in report(found)


def test_the_damage_is_that_of_the_older_trees() -> None:
    """The new ones may lose more or less by believing the record. That is another question."""
    found = case(new=1000, none=1540, shown=940)
    for view, cost in (("none", 5000), ("floor", 4000), ("all-sales", 100)):
        found = set_cost(found, [cost] * ROWS, forecaster="count-trees", view=view)
    assert decision(found) == "DROPPED"
    assert (
        decision(set_cost(found, [5000] * ROWS, forecaster="trees", view="all-sales")) == "DROPPED"
    )
    dear = set_cost(found, [1200] * ROWS, forecaster="trees", view="none")
    assert decision(dear) == "NOT SHOWN TO HELP"


def test_a_loss_that_costs_more_is_said_plainly() -> None:
    assert "surely dearer: from 1, 1.5, 2" in report(case(new=1100))
    assert "surely dearer: from none" in report(case(new=1000))


def test_only_the_judged_tuner_decides() -> None:
    found = case(new=970)
    for tuner in ("replay", "adaptive", "truth"):
        found = set_cost(found, [5000] * ROWS, **(NEW | {"tuner": tuner}))
    for forecaster, view in (
        ("count-trees", "none"),
        ("count-trees", "floor"),
        ("average", "floor"),
    ):
        found = set_cost(found, [10] * ROWS, forecaster=forecaster, view=view)
    assert decision(found) == "IT EARNS ITS PLACE"


def test_the_order_and_the_labels_of_the_printout() -> None:
    lines = report(case(new=960)).splitlines()
    heads = [line for line in lines if line[:1].isdigit()]
    assert [head[:2] for head in heads] == ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8."]
    assert all("NOT JUDGED" in head for head in heads[3:])
    assert all("added after the first run" in head for head in heads[6:])
    assert not any("NOT JUDGED" in head for head in heads[:3])
    assert "VN2 alone" in lines[0]
    for line in lines:
        if "all sales shown" in line or "all-sales" in line or "fixed level" in line:
            assert "YARDSTICK" in line, line
    assert any("moving average" in line and "says nothing" in line for line in lines)


def test_the_marks_are_compared_under_the_other_tuners_too() -> None:
    """Under one tuner alone, reading the marks may look better than it is."""
    found = case(new=950)
    for tuner in ("replay", "adaptive", "truth"):
        found = set_cost(found, [1100] * ROWS, **(NEW | {"tuner": tuner}))
        # The older trees are not what this part compares with.
        found = set_cost(found, [5000] * ROWS, forecaster="trees", view="floor", tuner=tuner)
    last = report(found).partition("\n7. ")[2].partition("\n8. ")[0].splitlines()[1:]
    assert len([line for line in last if "+10.0%" in line]) == 7
    for tuner in ("replay", "adaptive"):
        for start in STARTS:
            assert any(line.startswith(f"   {tuner}, start {start:g}: €6,600.0") for line in last)


def test_the_largest_rows_by_themselves() -> None:
    """The six that sell most carry all of the extra cost here."""
    found = set_cost(case(new=1000), [1500] * 6 + [990] * (ROWS - 6), **NEW)
    text = report(found).partition("\n8. ")[2]
    assert "52.6% of the units that the forecasts were to hit" in text
    assert "these rows: 50.0% against 30.0%" in text
    assert "the smaller 90%: 50.0% against 50.0%" in text
    # 6 rows cost 50 euros more each, and 54 cost one euro less.
    assert "share, start 1.5: €246.0 in all, €300.0 on these rows and -€54.0 on the others" in text
    assert "replay, start 1: €0.0 in all" in text
    assert "share, start 2, without these rows: €5,346.0 against €5,400.0: -1.0%" in text


def test_what_floor_recovers_and_where_the_damage_lies() -> None:
    text = report(case(new=960))
    assert (
        "start 1: €9,600.0 with own sales as they are, €6,000.0 with floor, €5,400.0 with "
        "YARDSTICK all-sales: 85.7% recovered" in text
    )
    # Of the 700 more that a row costs, 28 lost sales at 10 are 280.
    assert "start 1: the damage is holding €2,520.0, lost sales €1,680.0" in text
    assert "mostly ordering too much" in text


def test_the_level_that_adjusts_itself_says_what_it_aimed_at_and_got() -> None:
    found = set_cost(case(new=960), [1100] * ROWS, view="floor", tuner="adaptive")
    lines = [line for line in report(found).splitlines() if "aimed at" in line]
    dearer = [line for line in lines if "costs +10.0% against share" in line]
    assert len(dearer) == 4 * 3 and all(", floor, " in line for line in dearer)
    # Four forecasters with four views each, from three starts.
    assert len(lines) == 4 * 4 * 3
    assert all(
        "aimed at 15.0% empty shelves, measured 25.0%, levels 1.000 to 1.500" in line
        for line in lines
    )
    assert "No later share is promised" in report(case(new=960))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("commit", "another"),
        ("machine", "another"),
        ("commit", "made-up-changed"),
        ("lost_sale", 4),
    ],
)
def test_a_cell_that_is_not_what_it_should_be_is_refused(field: str, value: object) -> None:
    found = case(new=960)
    found[Cell("vn2", "count-trees", "floor", "adaptive", 10, 1.5)][field] = value
    with pytest.raises(CantJudge):
        report(found)


def test_it_judges_only_when_every_cell_is_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = case(new=960)
    monkeypatch.setattr(gate_loss, "read_truth", lambda: TRUTH)
    for cell, result in found.items():
        save_result(tmp_path / f"{cell.key}.json", result)
    assert report(read(tmp_path, TRUTH, cells())) == report(found)
    monkeypatch.setattr("sys.argv", ["gate_loss.py", "--results", str(tmp_path)])
    assert gate_loss.main() == 0
    assert capsys.readouterr().out == report(found) + "\n"
    (tmp_path / "vn2.tsb.drop.adaptive.lost-10.from-2.0.json").unlink()
    assert gate_loss.main() == 2
    said = capsys.readouterr()
    assert "CAN'T JUDGE" in said.err and not said.out


def test_the_script_runs_by_its_path(tmp_path: Path) -> None:
    script = ROOT / "eval" / "gate_loss.py"
    command = [sys.executable, script, "--results", tmp_path]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "CAN'T JUDGE" in done.stderr and not done.stdout
