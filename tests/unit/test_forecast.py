from dataclasses import replace

import numpy as np
import pytest
from support.build import MONDAY, WEEK, cut_off_sales, rows
from support.fresh import run_apart

from shelffog.forecast import (
    CensoredTrees,
    CountTrees,
    Forecaster,
    MovingAverage,
    Trees,
    TreeSettings,
    Tsb,
    features,
    season,
)
from shelffog.repair import Floats, History

SMALL = TreeSettings(rounds=30, leaves=8, rate=0.1, least_in_leaf=5, power=1.3, columns=0.8, l2=1.0)


def history(
    value: np.ndarray,
    weight: np.ndarray | None = None,
    at_least: np.ndarray | None = None,
) -> History:
    value = np.asarray(value, np.float64)
    weight = np.ones(value.shape) if weight is None else np.asarray(weight, np.float64)
    marks = np.zeros(value.shape, np.bool_) if at_least is None else at_least
    return History(rows(len(value)), MONDAY, WEEK, value, weight, marks)


def all_trees() -> tuple[Trees, ...]:
    return Trees(SMALL, 3), CountTrees(SMALL, 0.5, 3), CensoredTrees(SMALL, 0.5, 3)


def forecast(trees: Forecaster, past: History) -> Floats:
    trees.fit(past, past.now)
    return trees.total(past, past.now, 3)


def test_the_mean_of_the_last_periods_times_the_periods_ahead() -> None:
    past = history([[50, 1, 2, 6], [9, 9, 0, 0]])
    assert MovingAverage(3).total(past, 4, 3).tolist() == [9, 9]


def test_periods_that_do_not_count_are_skipped_not_read_as_zero() -> None:
    past = history([[8, 2, 99, 4]], [[1, 1, 0, 1]])
    assert MovingAverage(2).total(past, 4, 1).tolist() == [3]


def test_a_row_without_history_gets_nothing() -> None:
    past = history([[7, 7], [0, 0]], [[1, 1], [0, 0]])
    for forecaster in (MovingAverage(2), Tsb(0.2, 0.1), *all_trees()):
        forecaster.fit(past, 2)
        assert forecaster.total(past, 2, 3)[1] == 0


def test_no_week_factor_before_a_full_year() -> None:
    wave = 10 + 5 * np.sin(np.arange(110) * 2 * np.pi / 52)
    assert (season(history(wave[None, :51])) == 1).all()
    assert (season(history(wave[None, :52])) != 1).sum() > 40


def test_the_week_factor_follows_the_year() -> None:
    weeks = np.arange(104)
    wave = np.where(weeks % 52 < 26, 30.0, 10.0)
    past = history(np.stack([wave[:78], 2 * wave[:78]]))
    # Week 79 is the start of a quiet half-year after a busy one, as it was a year before.
    total = MovingAverage(13).total(past, 78, 3)
    assert total == pytest.approx([30, 60], rel=0.01)


def test_tsb_by_hand() -> None:
    value = [[2.0] * 13 + [0.0, 6.0]]
    # The chance goes 1, 0.9, 0.91 and the size 2, 2, 4.
    assert Tsb(0.5, 0.1).total(history(value), 15, 3) == pytest.approx([3 * 0.91 * 4])


def test_tsb_fades_when_sales_stop_and_a_missing_record_changes_nothing() -> None:
    value = np.concatenate([np.full(20, 3.0), np.zeros(20)])[None, :]
    weight = np.ones((1, 40))
    known = Tsb(0.2, 0.1).total(history(value), 40, 3)
    weight[0, 20:] = 0
    assert known[0] < 1.2 < 9 == pytest.approx(Tsb(0.2, 0.1).total(history(value, weight), 40, 3))


@pytest.mark.parametrize(("alpha", "beta"), [(0, 0.1), (0.1, 1.1), (-1, 0.5)])
def test_tsb_refuses_odd_settings(alpha: float, beta: float) -> None:
    with pytest.raises(ValueError, match="alpha"):
        Tsb(alpha, beta)


def busy(seed: int = 5, size: int = 40, now: int = 60) -> History:
    rng = np.random.default_rng(seed)
    level = np.linspace(1, 12, size)
    return history(rng.poisson(level[:, None], (size, now)))


@pytest.mark.parametrize("trees", all_trees(), ids=lambda trees: type(trees).__name__)
def test_trees_learn_which_rows_sell_more(trees: Trees) -> None:
    past = busy()
    trees.fit(past, 60)
    assert trees.fitted
    total = trees.total(past, 60, 3)
    assert np.corrcoef(total, 3 * np.linspace(1, 12, 40))[0, 1] > 0.95
    assert total.sum() == pytest.approx(3 * np.linspace(1, 12, 40).sum(), rel=0.1)


@pytest.mark.parametrize("value", [np.full((4, 9), 2), np.zeros((40, 60))])
def test_trees_without_enough_examples_or_sales_are_the_moving_average(value: np.ndarray) -> None:
    past = history(value)
    usual = MovingAverage(13).total(past, past.now, 3)
    for trees in all_trees():
        trees.fit(past, past.now)
        assert not trees.fitted
        assert np.array_equal(trees.total(past, past.now, 3), usual)


def test_a_total_with_a_missing_period_is_no_example() -> None:
    """Every third period is unknown, so no three in a row are known."""
    past = busy()
    weight = np.ones(past.value.shape)
    weight[:, ::3] = 0
    for trees in all_trees():
        trees.fit(history(past.value, weight), 60)
        assert not trees.fitted


def test_what_a_dropped_period_held_does_not_matter() -> None:
    past = busy()
    weight = (np.random.default_rng(1).random(past.value.shape) > 0.1).astype(float)
    other = np.where(weight > 0, past.value, 999)
    for forecaster in (MovingAverage(13), Tsb(0.2, 0.1), *all_trees()):
        totals = []
        for value in (past.value, other):
            forecaster.fit(history(value, weight), 60)
            totals.append(forecaster.total(history(value, weight), 60, 3))
        assert np.array_equal(*totals)


def test_the_features_of_a_past_morning_ignore_what_came_later() -> None:
    """The examples that trees learn from must not hold their own answer."""
    past = busy()
    value = past.value.copy()
    value[:, 30:] = 777
    one, _ = features(history(past.value), np.array([30]))
    two, _ = features(history(value), np.array([30]))
    assert np.array_equal(one, two, equal_nan=True)


def test_trees_answer_only_for_the_periods_they_learned() -> None:
    with pytest.raises(ValueError, match="3 periods"):
        Trees(SMALL, 3).total(busy(), 60, 1)


def test_a_history_that_ends_elsewhere_is_refused() -> None:
    with pytest.raises(ValueError, match="ends before"):
        MovingAverage(3).total(busy(), 59, 3)


def tree_forecast(size: int, kind: str = "Trees") -> tuple[int, bytes]:
    """The threads used and the forecast."""
    import lightgbm

    used, honest = [], lightgbm.train

    def watched(parameters, *rest):  # type: ignore[no-untyped-def]
        used.append(parameters["num_threads"])
        return honest(parameters, *rest)

    past = busy(size=size)
    past = history(past.value, at_least=past.value % 3 == 2)
    trees = next(trees for trees in all_trees() if type(trees).__name__ == kind)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lightgbm, "train", watched)
        trees.fit(past, 60)
    return used[0], trees.total(past, 60, 3).tobytes()


@pytest.mark.parametrize("kind", ["Trees", "CensoredTrees"])
@pytest.mark.parametrize(("size", "threads"), [(40, 1), (250, 2)])
def test_trees_are_the_same_in_another_process(size: int, threads: int, kind: str) -> None:
    """Few examples take one thread. Many, as real sales give, take two."""
    one, two = run_apart(tree_forecast, size, kind), run_apart(tree_forecast, size, kind)
    assert one == two
    assert one[0] == threads


# Trees with a loss for whole units, and those that also know which shelves emptied.


def test_with_hardly_any_spread_they_are_lightgbms_own_poisson_trees() -> None:
    """LightGBM works that loss out by itself, so this checks the start, the order and the sums.

    With all columns to choose from. Otherwise near ties between two splits fall either way.
    """
    import lightgbm

    past, mornings, settings = busy(), np.arange(1, 58), replace(SMALL, columns=1.0)
    columns, groups = features(past, mornings)
    total = np.stack([past.value[:, t : t + 3].sum(axis=1) for t in mornings], axis=1).ravel()
    parameters = {
        "objective": "poisson",
        "poisson_max_delta_step": 1e-9,
        "num_leaves": SMALL.leaves,
        "learning_rate": SMALL.rate,
        "min_data_in_leaf": SMALL.least_in_leaf,
        "lambda_l2": SMALL.l2,
        "seed": 1,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 1,
        "verbosity": -1,
    }
    examples = lightgbm.Dataset(columns, total, categorical_feature=groups)
    model = lightgbm.train(parameters, examples, SMALL.rounds)
    now, _ = features(past, np.array([60]))
    found = forecast(CountTrees(settings, 1e-9, 3), past)
    assert found == pytest.approx(np.asarray(model.predict(now)), rel=1e-6)


def test_without_an_empty_shelf_the_marks_change_nothing() -> None:
    past = busy()
    one, two = CountTrees(SMALL, 0.5, 3), CensoredTrees(SMALL, 0.5, 3)
    assert np.array_equal(forecast(one, past), forecast(two, past))


def test_the_count_trees_believe_every_record() -> None:
    past = busy()
    marked = history(past.value, at_least=past.value > 4)
    trees = CountTrees(SMALL, 0.5, 3)
    believed = forecast(trees, marked)
    assert np.array_equal(forecast(trees, past), believed)
    often = marked.at_least.mean(axis=1) > 0.5
    assert often.sum() > 20
    assert (forecast(CensoredTrees(SMALL, 0.5, 3), marked) > believed)[often].all()


@pytest.mark.parametrize("spread", [0.1, 0.5, 1.0, 2.0])
def test_the_mean_is_found_though_four_weeks_in_ten_were_cut_off(spread: float) -> None:
    sold, empty = cut_off_sales(spread)
    past = history(sold, at_least=empty)
    assert empty.mean() == pytest.approx(0.4, abs=0.01)
    assert forecast(CensoredTrees(SMALL, spread, 3), past).mean() / 3 == pytest.approx(6, rel=0.05)
    # Trees that believe the record miss it by far.
    assert forecast(CountTrees(SMALL, spread, 3), past).mean() / 3 < 6 * 0.85


def test_rows_that_sell_the_same_differ_if_the_shelves_of_some_emptied() -> None:
    """Both halves sold the same. The trees can tell them apart by a code, not by the marks."""
    past = busy(size=20)
    value = np.repeat(past.value, 2, axis=0)
    second = np.arange(40) % 2 == 1
    marks = second[:, None] & (np.random.default_rng(1).random(value.shape) < 0.5)
    found = forecast(CensoredTrees(SMALL, 0.5, 3), history(value, at_least=marks))
    assert (found[1::2] > 1.1 * found[::2]).all()


@pytest.mark.parametrize("spread", [0.1, 0.5, 2.0])
def test_where_every_shelf_emptied_the_forecast_stays_in_reach(spread: float) -> None:
    """Then no mean is too high for the loss. The trees take small steps and stop after a while."""
    past = busy()
    long = TreeSettings(200, 15, 0.05, 20, 1.3, 0.8, 0.0)
    found = forecast(CensoredTrees(long, spread, 3), history(past.value, at_least=past.value >= 0))
    sold = forecast(CountTrees(long, spread, 3), past)
    assert np.isfinite(found).all()
    assert (found > sold).all() and (found < 100 * sold.mean()).all()


@pytest.mark.parametrize("spread", [0.0, -1.0, float("nan")])
def test_a_spread_is_above_zero(spread: float) -> None:
    with pytest.raises(ValueError, match="spread"):
        CountTrees(SMALL, spread, 3)
