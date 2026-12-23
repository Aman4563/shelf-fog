import numpy as np
import pytest
from support.build import MONDAY, WEEK, rows
from support.fresh import run_apart

from shelffog.forecast import MovingAverage, Trees, TreeSettings, Tsb, features, season
from shelffog.repair import History

SMALL = TreeSettings(rounds=30, leaves=8, rate=0.1, least_in_leaf=5, power=1.3, columns=0.8, l2=1.0)


def history(
    value: np.ndarray,
    weight: np.ndarray | None = None,
) -> History:
    value = np.asarray(value, np.float64)
    weight = np.ones(value.shape) if weight is None else np.asarray(weight, np.float64)
    return History(rows(len(value)), MONDAY, WEEK, value, weight, np.zeros(value.shape, np.bool_))


def test_the_mean_of_the_last_periods_times_the_periods_ahead() -> None:
    past = history([[50, 1, 2, 6], [9, 9, 0, 0]])
    assert MovingAverage(3).total(past, 4, 3).tolist() == [9, 9]


def test_periods_that_do_not_count_are_skipped_not_read_as_zero() -> None:
    past = history([[8, 2, 99, 4]], [[1, 1, 0, 1]])
    assert MovingAverage(2).total(past, 4, 1).tolist() == [3]


def test_a_row_without_history_gets_nothing() -> None:
    past = history([[7, 7], [0, 0]], [[1, 1], [0, 0]])
    for forecaster in (MovingAverage(2), Tsb(0.2, 0.1), Trees(SMALL, 3)):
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


def test_trees_learn_which_rows_sell_more() -> None:
    past = busy()
    trees = Trees(SMALL, 3)
    trees.fit(past, 60)
    assert trees.fitted
    total = trees.total(past, 60, 3)
    assert np.corrcoef(total, 3 * np.linspace(1, 12, 40))[0, 1] > 0.95
    assert total.sum() == pytest.approx(3 * np.linspace(1, 12, 40).sum(), rel=0.1)


@pytest.mark.parametrize("value", [np.full((4, 9), 2), np.zeros((40, 60))])
def test_trees_without_enough_examples_or_sales_are_the_moving_average(value: np.ndarray) -> None:
    past = history(value)
    trees = Trees(SMALL, 3)
    trees.fit(past, past.now)
    assert not trees.fitted
    usual = MovingAverage(13).total(past, past.now, 3)
    assert np.array_equal(trees.total(past, past.now, 3), usual)


def test_a_total_with_a_missing_period_is_no_example() -> None:
    """Every third period is unknown, so no three in a row are known."""
    past = busy()
    weight = np.ones(past.value.shape)
    weight[:, ::3] = 0
    trees = Trees(SMALL, 3)
    trees.fit(history(past.value, weight), 60)
    assert not trees.fitted


def test_what_a_dropped_period_held_does_not_matter() -> None:
    past = busy()
    weight = (np.random.default_rng(1).random(past.value.shape) > 0.1).astype(float)
    other = np.where(weight > 0, past.value, 999)
    for forecaster in (MovingAverage(13), Tsb(0.2, 0.1), Trees(SMALL, 3)):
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


def tree_forecast(size: int) -> tuple[int, bytes]:
    """The threads used and the forecast."""
    import lightgbm

    used, honest = [], lightgbm.train

    def watched(parameters, *rest):  # type: ignore[no-untyped-def]
        used.append(parameters["num_threads"])
        return honest(parameters, *rest)

    past = busy(size=size)
    trees = Trees(SMALL, 3)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lightgbm, "train", watched)
        trees.fit(past, 60)
    return used[0], trees.total(past, 60, 3).tobytes()


@pytest.mark.parametrize(("size", "threads"), [(40, 1), (250, 2)])
def test_trees_are_the_same_in_another_process(size: int, threads: int) -> None:
    """Few examples take one thread. Many, as real sales give, take two."""
    one, two = run_apart(tree_forecast, size), run_apart(tree_forecast, size)
    assert one == two
    assert one[0] == threads
