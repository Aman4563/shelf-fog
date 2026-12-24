import json
import math
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from support.studies import SHORT, made_up, use_test_settings

from eval import tune
from eval.arms import read_cells, read_truth
from eval.periods import TUNE
from eval.tune import (
    ROUNDS,
    SPREADS,
    Cheapest,
    candidates,
    cheapest,
    choose_rounds,
    choose_spread,
    cost_at,
    learn,
    sweep,
    tree_trials,
)
from shelffog.forecast import CountTrees, MovingAverage, Trees
from shelffog.level import LEVELS
from shelffog.roster import FORECASTERS, VIEWS, views_of
from shelffog.settings import LOST, read_settings


def test_the_cheapest_level() -> None:
    costs = {0.5: 9, 0.625: 4, 0.75: 4, 0.875: 7}
    assert cheapest(costs) == Cheapest(0.625, at_edge=False)


def test_only_the_highest_level_is_an_edge() -> None:
    """Below 0 there is nothing to order, so 0 is an answer like any other."""
    assert cheapest({0.0: 9, 0.125: 4, 0.25: 3}).at_edge
    assert cheapest({0.0: 3, 0.125: 4, 0.25: 9}) == Cheapest(0.0, at_edge=False)


def test_the_same_orders_at_another_cost_of_a_lost_sale() -> None:
    run = {"cost": [30, 12], "lost_units": [2, 1], "lost_sale": 10}
    assert [cost_at(run, lost) for lost in (10, 4, 2)] == [42, 24, 18]


def results_with_the_best_at(best: dict[str, float]) -> Any:
    """Made-up results: the cost grows with the distance from the best level of each view."""
    best = {"censored": 1.0} | best

    def results(name: str) -> dict[str, Any]:
        view, level = name.split("/")[1], float(name.partition("@")[2])
        return {
            "cost": [100 + int(80 * abs(level - best[view]))],
            "lost_units": [0],
            "lost_sale": 10,
            "emptied": [int(100 * (6 - level)), 0],
            "judged": [500, 500],
        }

    return results


def test_the_target_is_the_share_at_the_cheapest_level_with_all_sales_shown() -> None:
    best = {"none": 1.5, "drop": 1.0, "floor": 0.75, "all-sales": 2.0}
    targets, levels, edges = learn(results_with_the_best_at(best))
    assert not edges
    assert targets["trees"] == {"10": 0.4, "4": 0.4, "2": 0.4}
    assert levels["tsb"] == {view: {str(lost): best[view] for lost in LOST} for view in best}
    assert set(targets) == set(levels) == set(FORECASTERS)
    assert set(levels["count-trees"]) == {"none", "floor", "censored", "all-sales"}


def test_a_level_at_the_edge_teaches_nothing() -> None:
    best = {"none": 6.0, "drop": 1.0, "floor": 1.0, "all-sales": 6.0}
    targets, levels, edges = learn(results_with_the_best_at(best))
    assert targets == {}
    assert (
        levels["average"]["none"]
        == levels["average"]["all-sales"]
        == dict.fromkeys(("10", "4", "2"))
    )
    assert len(edges) == 4 * 2 * 3
    assert "average/none, lost sale at 10" in edges


def test_an_edge_at_one_cost_leaves_the_targets_of_the_others() -> None:
    """The dearer a lost sale, the higher the cheapest level."""

    def results(name: str) -> dict[str, Any]:
        level = float(name.partition("@")[2])
        # At a cost of 10 the lost units outweigh the rest up to the top. At 4 and 2 they don't.
        held, lost = int(100 * level**2), int(100 * (20 - 2 * level))
        if name.startswith("YARDSTICK tsb"):
            held = 0
        return {
            "cost": [held + 10 * lost],
            "lost_units": [lost],
            "lost_sale": 10,
            "emptied": [int(10 * (6 - level))],
            "judged": [100],
        }

    targets, levels, edges = learn(results)
    assert targets == {name: {"4": 0.2, "2": 0.4} for name in ("average", "trees", "count-trees")}
    assert levels["average"]["none"] == {"10": None, "4": 4.0, "2": 2.0}
    assert "average/all-sales, lost sale at 10" in edges


def test_nothing_to_judge_gives_no_target() -> None:
    honest = results_with_the_best_at(dict.fromkeys(VIEWS, 0.0))

    def results(name: str) -> dict[str, Any]:
        found: dict[str, Any] = honest(name)
        return found | {"judged": [0, 0], "emptied": [0, 0]}

    targets, levels, edges = learn(results)
    assert targets == {} and not edges
    assert levels["trees"]["none"]["10"] == 0.0


def test_only_a_target_that_the_grid_needs_is_missed() -> None:
    whole = {name: {"10": 0.1, "4": 0.2, "2": 0.3} for name in FORECASTERS}
    assert tune.lacking(whole) == []
    # The count trees run at one cost of a lost sale only.
    assert tune.lacking(whole | {"count-trees": {"10": 0.1}}) == []
    assert tune.lacking(whole | {"count-trees": {"4": 0.2}}) == ["count-trees, lost sale at 10"]
    short = ["tsb, lost sale at 2", "tsb, lost sale at 4"]
    assert tune.lacking(whole | {"tsb": {"10": 0.1}}) == short


def test_the_sweep_runs_every_level_on_the_tuning_period() -> None:
    runs = sweep()
    assert len(runs) == 4 * 4 * len(LEVELS)
    assert {run.span for _, run in runs} == {TUNE}
    assert all(run.planner.startswith("YARDSTICK ") for _, run in runs)
    assert all(key.startswith("YARDSTICK.") for key, _ in runs)
    assert len(sweep("tsb.drop")) == len(LEVELS)


def test_what_is_tried() -> None:
    tried = candidates()
    assert [found["window"] for found in tried if "window" in found] == [13, 26]
    assert sum("trees" in found for found in tried) == 50
    assert tree_trials() == tree_trials()
    assert len(set(tree_trials())) == 50


def test_the_deviance() -> None:
    """Against the textbook formula, and lowest where the forecast is right."""
    after = np.array([[3, 0, 6]])
    found = tune.Mornings([], after, np.array([[True, True, True]]))
    one = 4 * (np.sqrt(3) - np.sqrt(2)) ** 2 / np.sqrt(2)
    zero = 4 * np.sqrt(2.0)
    six = 4 * (np.sqrt(6) - np.sqrt(2)) ** 2 / np.sqrt(2)
    flat = np.full((1, 3), 2.0)
    assert tune.deviance(found, flat) == pytest.approx((one + zero + six) / 3)
    right = tune.Mornings([], after, np.array([[True, False, True]]))
    assert tune.deviance(right, after.astype(float)) == pytest.approx(0)


def test_mornings_hold_the_past_and_look_no_further_than_the_span() -> None:
    study = made_up(weeks=60)
    sold = study.sold.copy()
    sold[:, SHORT.periods :] = 999
    for changed in (study, replace(study, sold=sold)):
        found = tune.mornings(changed, SHORT, 3)
        assert [history.now for history in found.histories] == list(range(16, 24))
        assert found.after.max() < 100
        assert np.array_equal(found.after[:, 0], study.sold[:, 16:19].sum(axis=1))
        hidden = study.not_observed[:, 16:19].any(axis=1)
        assert not found.counts[hidden, 0].any()


def test_a_better_forecast_has_a_lower_error() -> None:
    found = tune.mornings(made_up(size=40), SHORT, 3)

    class Wrong(MovingAverage):
        def total(self, history, t, periods):  # type: ignore[no-untyped-def]
            return 3 * super().total(history, t, periods)

    errors = [
        tune.error_of(lambda kind=kind: kind(13), found, 13, 3) for kind in (MovingAverage, Wrong)
    ]
    assert errors[0] < errors[1]


def test_the_choice_can_stop_and_go_on(tmp_path: Path) -> None:
    study = made_up()
    tried = [{"window": 13}, {"window": 2}, {"alpha": 0.1, "beta": 0.2}, *candidates()[-2:]]
    assert tune.choose_forecasts(study, SHORT, tmp_path, tried, minutes=0) is None
    chosen = tune.choose_forecasts(study, SHORT, tmp_path, tried, minutes=None)
    assert chosen is not None and set(chosen) == {"window", "alpha", "beta", "trees"}
    # All is on file now, so no time is needed.
    assert tune.choose_forecasts(study, SHORT, tmp_path, tried, minutes=0) == chosen


def test_a_kept_trial_is_reused_for_the_same_sales_and_libraries_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tried: list[dict[str, Any]] = [{"window": 13}, {"window": 2}]
    runs = []
    honest = tune.error_of
    monkeypatch.setattr(tune, "error_of", lambda *a: runs.append(1) or honest(*a))

    def choose(seed: int = 6) -> None:
        tune.choose_forecasts(made_up(seed=seed), SHORT, tmp_path, tried, minutes=None)
        runs.append(0)

    choose()
    choose()
    assert runs == [1, 1, 0, 0]
    choose(seed=7)
    assert runs == [1, 1, 0, 0, 1, 1, 0]
    monkeypatch.setattr(tune, "libraries", lambda: {"numpy": "0"})
    choose()
    monkeypatch.setattr(tune, "machine", lambda: "another kind")
    choose()
    assert runs[7:] == [1, 1, 0, 1, 1, 0]


def test_the_levels_are_learned_and_written_down(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.measure.commit", lambda: "made-up")
    settings, truth = tmp_path / "settings.json", tmp_path / "truth.json"
    settings.write_text('{"window": 9}')

    def few(only: str = "") -> Any:
        return [(key, replace(run, span=SHORT)) for key, run in sweep("average") if only in key]

    monkeypatch.setattr(tune, "sweep", few)
    monkeypatch.setattr(tune, "FORECASTERS", ("average",))
    cells = [cell for cell in read_cells() if cell.forecaster == "average"]
    monkeypatch.setattr(tune, "read_cells", lambda: cells)
    study = made_up(size=9)
    assert tune.levels_step(lambda name: study, tmp_path, settings=settings, truth=truth) == 0
    levels = read_truth(truth)
    assert set(levels["average"]) == set(views_of("average"))
    found = read_settings(settings)
    assert found.window == 9
    assert set(found.targets["average"]) == set(LOST)
    shares = [found.targets["average"][lost] for lost in LOST]
    # The cheaper a lost sale, the more often the shelf may empty.
    assert shares == sorted(shares) and 0 < shares[0] < shares[-1] < 1


def test_levels_need_the_forecasts_first(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(tune, "ROSTER", {})
    assert tune.levels_step(lambda name: made_up(), tmp_path) == 1
    assert "'forecasts'" in capsys.readouterr().out


# The spread of the count trees.


def wide(spread: float, size: int = 60) -> Any:
    """Made-up sales with a known spread around steady means."""
    study = made_up(size=size)
    rng = np.random.default_rng(9)
    mean = np.linspace(2, 9, size)[:, None]
    sold = rng.negative_binomial(1 / spread, 1 / (1 + spread * mean), study.sold.shape)
    return replace(study, sold=np.where(study.not_observed, 0, sold))


@pytest.mark.parametrize("spread", [0.3, 1.0])
def test_the_spread_that_fits_best_is_found(tmp_path: Path, spread: float) -> None:
    """The one that gives the coming weeks the best chance, each week by itself."""
    trees = tree_trials()[0]
    found = choose_spread(wide(spread), SHORT, tmp_path, trees, minutes=None)
    assert found is not None and SPREADS.index(found) - SPREADS.index(spread) in (-1, 0, 1)


def test_the_loss_of_a_spread_counts_only_weeks_with_a_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """By a plain loop over the weeks that follow each morning."""
    study, seen = wide(0.5, size=20), []

    class Flat(CountTrees):
        def fit(self, history, t):  # type: ignore[no-untyped-def]
            seen.append(t)

        def total(self, history, t, periods):  # type: ignore[no-untyped-def]
            return np.full(20, 12.0)

    monkeypatch.setattr(tune, "CountTrees", Flat)
    found = tune.loss_of_spread(study, SHORT, tree_trials()[0], 0.5)
    losses = []
    for t in range(16, 24):
        for row in range(20):
            weeks = range(t, t + 3)
            sold_before = study.sold[row, :t].any()
            if sold_before and not study.not_observed[row, weeks].any():
                for week in weeks:
                    size, units = 2.0, int(study.sold[row, week])
                    chance = math.comb(units + 1, units) * (1 / 3) ** size * (2 / 3) ** units
                    losses.append(-math.log(chance))
    assert found == pytest.approx(np.mean(losses))
    assert seen == [16]


def test_a_best_spread_at_the_end_of_the_list_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A still better one may lie beyond."""
    monkeypatch.setattr(tune, "loss_of_spread", lambda study, span, trees, spread: spread)
    with pytest.raises(tune.StudyError, match="end of the list"):
        choose_spread(made_up(), SHORT, tmp_path, tree_trials()[0], minutes=None)


def test_the_search_for_a_spread_can_stop_and_go_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tried: list[float] = []

    def loss(study: Any, span: Any, trees: Any, spread: float) -> float:
        tried.append(spread)
        return abs(spread - 0.4)

    monkeypatch.setattr(tune, "loss_of_spread", loss)
    study, trees = made_up(), tree_trials()[0]
    assert choose_spread(study, SHORT, tmp_path, trees, minutes=0) is None
    assert choose_spread(study, SHORT, tmp_path, trees, minutes=None) == 0.4
    assert tried == list(SPREADS)
    assert choose_spread(study, SHORT, tmp_path, trees, minutes=0) == 0.4
    files = [json.loads(path.read_text()) for path in (tmp_path / "forecasts").iterdir()]
    assert {one["tried"]["spread"] for one in files} == set(SPREADS)
    for one in files:
        assert (one["study"], one["sales"], one["span"]) == ("vn2", study.digest, "short")
        assert (one["scored_from"], one["scored_to"]) == ("2021-08-02", "2021-10-04")
    # Other trees need another search.
    choose_spread(study, SHORT, tmp_path, tree_trials()[1], minutes=None)
    assert len(tried) == 2 * len(SPREADS)


def test_the_spread_is_chosen_without_a_look_past_the_tuning_period() -> None:
    study, trees = wide(0.5, size=30), tree_trials()[0]
    later = replace(study, sold=study.sold.copy())
    later.sold[:, SHORT.periods :] = 999
    assert study.sold.shape[1] > SHORT.periods
    one, two = (tune.loss_of_spread(some, SHORT, trees, 0.5) for some in (study, later))
    assert one == two


def test_the_spread_joins_the_other_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"window": 9}')
    assert tune.spread_step(made_up(), tmp_path, settings=path) == 1
    assert "'forecasts'" in capsys.readouterr().out
    chosen = {"window": 9, "trees": asdict(tree_trials()[0])}
    path.write_text(json.dumps(chosen))
    monkeypatch.setattr(tune, "loss_of_spread", lambda study, span, trees, spread: -spread % 1.6)
    assert tune.spread_step(made_up(), tmp_path, minutes=0, settings=path) == 1
    assert json.loads(path.read_text()) == chosen
    assert tune.spread_step(made_up(), tmp_path, settings=path) == 0
    assert json.loads(path.read_text()) == chosen | {"spread": 1.6}
    assert read_settings(path).spread == 1.6


def test_the_spread_is_chosen_with_the_rounds_of_the_count_trees(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With those of the older trees only as long as they have none of their own."""
    path, seen, trees = tmp_path / "settings.json", [], tree_trials()[0]

    def loss(study: Any, span: Any, used: Any, spread: float) -> float:
        seen.append(used)
        return abs(spread - 0.4)

    monkeypatch.setattr(tune, "loss_of_spread", loss)
    for part, rounds in (({}, trees.rounds), ({"count_rounds": 7}, 7)):
        path.write_text(json.dumps({"trees": asdict(trees)} | part))
        assert tune.spread_step(made_up(), tmp_path, settings=path) == 0
        assert set(seen) == {replace(trees, rounds=rounds)}
        seen.clear()


# The rounds of the count trees.


def rounds_with(errors: dict[int, float], monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Give each number of rounds an error, and note which ones are tried."""
    tried: list[int] = []

    def score_of(study: Any, span: Any) -> Any:
        return lambda candidate: tried.append(candidate["rounds"]) or errors[candidate["rounds"]]

    monkeypatch.setattr(tune, "score_of", score_of)
    return tried


def test_the_numbers_of_rounds_that_are_tried() -> None:
    assert ROUNDS == (100, 150, 200, 300, 450, 700)


def kept(folder: Path) -> list[dict[str, Any]]:
    return [json.loads(path.read_text()) for path in (folder / "forecasts").iterdir()]


def test_the_rounds_are_scored_as_the_settings_of_the_older_trees_were(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """By the error of the forecasts. The count trees that are tried differ in their rounds only."""
    study, trees = made_up(size=30), tree_trials()[0]
    mornings = tune.mornings(study, SHORT, 3)

    def by_hand(make: Any) -> float:
        return tune.error_of(make, mornings, 13, 3)

    older = by_hand(lambda: Trees(trees, 3))
    assert tune.score_of(study, SHORT)({"trees": asdict(trees)}) == older
    few, many = (
        by_hand(lambda rounds=rounds: CountTrees(replace(trees, rounds=rounds), 0.5, 3))
        for rounds in (3, 40)
    )
    assert many < few
    # The last one is refused if it is the best, so it is one that can't be.
    monkeypatch.setattr(tune, "ROUNDS", (3, 40, 1))
    assert choose_rounds(study, SHORT, tmp_path, trees, 0.5, minutes=None) == 40
    errors = {one["tried"]["rounds"]: one["error"] for one in kept(tmp_path)}
    assert (errors[3], errors[40]) == (few, many)


def test_one_function_scores_them_all(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    study, trees = made_up(), tree_trials()[0]
    monkeypatch.setattr(tune, "score_of", lambda study, span: lambda candidate: 42.0)
    # Between equals, the lowest number of rounds.
    assert choose_rounds(study, SHORT, tmp_path / "a", trees, 0.5, minutes=None) == ROUNDS[0]
    tune.choose_forecasts(study, SHORT, tmp_path / "b", [{"trees": asdict(trees)}], minutes=None)
    for folder, count in (("a", len(ROUNDS)), ("b", 1)):
        assert [one["error"] for one in kept(tmp_path / folder)] == [42.0] * count


@pytest.mark.parametrize("best", ROUNDS[:-1])
def test_the_rounds_with_the_lowest_error_are_taken(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, best: int
) -> None:
    """100 may win: that is what the first run had."""
    errors = {rounds: 1.0 + abs(rounds - best) for rounds in ROUNDS}
    tried = rounds_with(errors, monkeypatch)
    study, trees = made_up(), tree_trials()[0]
    assert choose_rounds(study, SHORT, tmp_path, trees, 0.5, minutes=0) is None
    assert choose_rounds(study, SHORT, tmp_path, trees, 0.5, minutes=None) == best
    assert tried == list(ROUNDS)
    # All is on file now. Another spread needs another search.
    assert choose_rounds(study, SHORT, tmp_path, trees, 0.5, minutes=0) == best
    assert choose_rounds(study, SHORT, tmp_path, trees, 0.6, minutes=0) is None


def test_the_highest_number_of_rounds_stops_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """More might be better still. Then nothing is chosen, and the settings stay as they were."""
    rounds_with({rounds: 1 / rounds for rounds in ROUNDS}, monkeypatch)
    path = tmp_path / "settings.json"
    chosen = {"trees": asdict(tree_trials()[0]), "count_rounds": 100, "spread": 0.65}
    path.write_text(json.dumps(chosen))
    with pytest.raises(tune.StudyError, match="700, is the highest"):
        tune.rounds_step(made_up(), tmp_path, settings=path)
    assert json.loads(path.read_text()) == chosen


def test_the_rounds_join_the_other_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "settings.json"
    trees = {"trees": asdict(tree_trials()[0])}
    for some in ({"spread": 0.5}, trees):
        path.write_text(json.dumps(some))
        assert tune.rounds_step(made_up(), tmp_path, settings=path) == 1
        assert "'spread'" in capsys.readouterr().out
        assert json.loads(path.read_text()) == some
    chosen = trees | {"spread": 0.5, "targets": {"average": {"10": 0.1}}}
    path.write_text(json.dumps(chosen))
    rounds_with({rounds: abs(rounds - 300) for rounds in ROUNDS}, monkeypatch)
    assert tune.rounds_step(made_up(), tmp_path, minutes=0, settings=path) == 1
    assert json.loads(path.read_text()) == chosen
    capsys.readouterr()
    assert tune.rounds_step(made_up(), tmp_path, settings=path) == 0
    assert json.loads(path.read_text()) == chosen | {"count_rounds": 300}
    # The log of a heavy run is open to everyone, and shows no choice.
    assert "300" not in capsys.readouterr().out


def test_the_time_is_estimated_for_both_kinds_of_trees(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tune, "LARGEST", replace(tree_trials()[0], rounds=5))
    monkeypatch.setattr(tune, "ROUNDS", (2, 4, 6, 8, 10, 12))
    parts = tune.estimate(made_up())
    for name, tried, levels, cells in (("trees", 50, 148, 120), ("count-trees", 20, 148, 40)):
        for part in ("one fit", "one forecast", f"{tried} trials", f"{levels} fixed levels"):
            assert parts[f"{name}, {part}"] > 0
        assert parts[f"{name}, {cells} cells"] > 0
    assert len(parts) == 2 * 5


def test_a_part_without_a_planner_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Else a slip in its name would look like a part that is done."""
    assert tune.levels_step(lambda name: made_up(), tmp_path, only="average/none") == 2
    assert "no planner" in capsys.readouterr().err
    assert not list(tmp_path.rglob("*.json"))
