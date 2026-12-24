"""The loss against sums over the chances themselves, one number of units at a time."""

import math
from collections.abc import Callable
from itertools import product

import numpy as np
import pytest
from support.build import carried_sales, cut_off_sales

from shelffog.loss import loss, slopes
from shelffog.repair import Floats
from shelffog.rules import Flags

UNITS = (0, 1, 7, 50)
MEANS = (0.4, 6.0, 45.0)
SPREADS = (0.1, 0.5, 2.0)
CASES = list(product(UNITS, MEANS, SPREADS))


def chance(units: int, mean: float, spread: float) -> float:
    """The textbook formula of the negative binomial."""
    size = 1 / spread
    ways = math.lgamma(units + size) - math.lgamma(size) - math.lgamma(units + 1)
    return math.exp(
        ways + size * math.log(size / (size + mean)) + units * math.log(mean / (size + mean))
    )


def tail(units: int, mean: float, spread: float) -> list[tuple[int, float]]:
    """That many units or more, each with its chance. Added up from here on, never as 1 minus."""
    found, count = [], units
    while count < mean or not found or found[-1][1] > 1e-18 * found[0][1]:
        found.append((count, chance(count, mean, spread)))
        count += 1
    return found


def one(units: float, at_least: bool, mean: float, spread: float) -> tuple[float, float, float]:
    """The loss, the gradient and the curvature of one period."""
    given = np.array([float(units)]), np.array([at_least]), np.array([mean]), spread
    gradient, curvature = slopes(*given)
    return float(loss(*given)[0]), float(gradient[0]), float(curvature[0])


def hessian(units: int, at_least: bool, mean: float, spread: float) -> float:
    """The true one, from two gradients close to each other."""
    step = 1e-5
    up, down = (one(units, at_least, mean * math.exp(by), spread)[1] for by in (step, -step))
    return (up - down) / (2 * step)


def test_the_chances_add_up_to_one() -> None:
    """So the reference is right before anything is compared with it."""
    for mean, spread in product(MEANS, SPREADS):
        every = tail(0, mean, spread)
        assert math.fsum(p for _, p in every) == pytest.approx(1, rel=1e-9)
        assert math.fsum(k * p for k, p in every) == pytest.approx(mean, rel=1e-9)
        variance = math.fsum((k - mean) ** 2 * p for k, p in every)
        assert variance == pytest.approx(mean + spread * mean**2, rel=1e-9)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES)
def test_the_loss_of_an_exact_record(units: int, mean: float, spread: float) -> None:
    assert one(units, False, mean, spread)[0] == pytest.approx(
        -math.log(chance(units, mean, spread)), rel=1e-6
    )


@pytest.mark.parametrize(("units", "mean", "spread"), CASES)
def test_the_loss_of_an_empty_shelf_is_about_that_many_or_more(
    units: int, mean: float, spread: float
) -> None:
    wanted = -math.log(math.fsum(p for _, p in tail(units, mean, spread))) if units else 0.0
    assert one(units, True, mean, spread)[0] == pytest.approx(wanted, rel=1e-6, abs=1e-12)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES)
def test_the_gradient_of_an_exact_record(units: int, mean: float, spread: float) -> None:
    step = 1e-4
    up, down = (-math.log(chance(units, mean * math.exp(by), spread)) for by in (step, -step))
    found = one(units, False, mean, spread)[1]
    assert found == pytest.approx((up - down) / (2 * step), rel=1e-6, abs=1e-8)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES)
def test_the_gradient_of_an_empty_shelf(units: int, mean: float, spread: float) -> None:
    """It is the mean gradient over all that may have been wanted, weighted by the chances."""
    possible = tail(units, mean, spread)
    total = math.fsum(p for _, p in possible)
    wanted = math.fsum(p * one(k, False, mean, spread)[1] for k, p in possible) / total
    assert one(units, True, mean, spread)[1] == pytest.approx(wanted, rel=1e-6, abs=1e-9)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES[len(CASES) // 4 :])
def test_tiny_losses_and_gradients_are_as_exact_as_large_ones(
    units: int, mean: float, spread: float
) -> None:
    """In relative terms alone: a shelf that emptied far below the mean has very small ones."""
    behind = tail(units, mean, spread)
    total = math.fsum(p for _, p in behind)
    if units > mean:
        wanted, gap = -math.log(total), -math.fsum(p * (k - mean) for k, p in behind)
    else:  # All chances add up to 1 and their gaps to 0, so the counts below tell the same.
        below = [(k, chance(k, mean, spread)) for k in range(units)]
        wanted = -math.log1p(-math.fsum(p for _, p in below))
        gap = math.fsum(p * (k - mean) for k, p in below)
    found = one(units, True, mean, spread)[:2]
    assert found == pytest.approx((wanted, gap / total / (1 + spread * mean)), rel=1e-6, abs=0)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES)
def test_the_curvature_of_an_exact_record_is_the_hessian(
    units: int, mean: float, spread: float
) -> None:
    found = one(units, False, mean, spread)[2]
    assert found == pytest.approx(hessian(units, False, mean, spread), rel=1e-6)


@pytest.mark.parametrize(("units", "mean", "spread"), CASES[len(CASES) // 4 :])
def test_the_curvature_of_an_empty_shelf_is_that_of_the_record_expected_behind_it(
    units: int, mean: float, spread: float
) -> None:
    possible = tail(units, mean, spread)
    behind = math.fsum(k * p for k, p in possible) / math.fsum(p for _, p in possible)
    _, gradient, curvature = one(units, True, mean, spread)
    exact = slopes(np.array([behind]), np.array([False]), np.array([mean]), spread)
    assert (gradient, curvature) == pytest.approx(tuple(float(x[0]) for x in exact), rel=1e-6)
    # So a step is never longer than with the true Hessian, which fades along with the gradient.
    assert curvature > hessian(units, True, mean, spread) > 0


def test_at_least_nothing_says_nothing() -> None:
    """A shelf that was bare all along teaches no more than a missing record."""
    for mean, spread in product((1e-6, *MEANS, 1e6), SPREADS):
        assert one(0, True, mean, spread) == (0, 0, 0)


def test_an_empty_shelf_only_ever_pulls_the_mean_up() -> None:
    units = np.arange(1.0, 200)
    for mean, spread in product(MEANS, SPREADS):
        gradient, _ = slopes(units, np.ones(199, np.bool_), np.full(199, mean), spread)
        assert (gradient < 0).all()
        # And the less, the more the mean already exceeds what was sold.
        assert (np.diff(gradient) < 0).all()


def test_far_from_the_sales_all_stays_finite_and_no_curvature_is_negative() -> None:
    """Trees may pass through such means while they learn."""
    units, mean = np.meshgrid([1.0, 2, 30, 700, 9000], np.logspace(-12, 12, 49))
    for spread, at_least in product((1e-3, 0.05, 1.0, 20.0), (False, True)):
        marks = np.full(units.shape, at_least)
        found = loss(units, marks, mean, spread)
        gradient, curvature = slopes(units, marks, mean, spread)
        assert np.isfinite(found).all() and (found >= 0).all()
        assert np.isfinite(gradient).all() and np.isfinite(curvature).all()
        assert (curvature > 0).all()


def longest_run(spread: float) -> float:
    """Where every shelf emptied, 10 sold each: the mean after 200 steps of 5%, by the sales."""
    units, marks, score = np.full((9, 3), 10.0), np.ones((9, 3), np.bool_), math.log(10)
    for _ in range(200):
        gradient, curvature = slopes(units, marks, np.full((9, 1), math.exp(score)), spread)
        score -= 0.05 * gradient.sum() / curvature.sum()
    return math.exp(score) / 10


def test_where_every_shelf_emptied_the_mean_does_not_run_away() -> None:
    """There no mean is too high for the loss. With the true Hessian it was over 100 million."""
    assert [round(longest_run(spread)) for spread in SPREADS] == [2, 5, 22]


@pytest.mark.parametrize("spread", SPREADS)
def test_without_an_empty_week_it_is_the_plain_loss_of_the_total(spread: float) -> None:
    """Three weeks of one mean add up to a total whose spread is a third.

    So the gradient and the curvature are the same, and the loss differs by a number that doesn't
    depend on the mean.
    """
    rng = np.random.default_rng(1)
    weeks = rng.poisson(5, (300, 3)).astype(np.float64)
    never, total = np.zeros(weeks.shape, np.bool_), weeks.sum(axis=1)
    apart = []
    for mean in (0.5, 4.0, 60.0):
        by_week = slopes(weeks, never, np.full((300, 1), mean / 3), spread)
        whole = slopes(total, never[:, 0], np.full(300, mean), spread / 3)
        for one_way, other in zip(by_week, whole, strict=True):
            assert one_way.sum(axis=1) == pytest.approx(other, rel=1e-12)
        apart.append(
            loss(weeks, never, np.full((300, 1), mean / 3), spread).sum(axis=1)
            - loss(total, never[:, 0], np.full(300, mean), spread / 3)
        )
    assert apart[0] == pytest.approx(apart[1], abs=1e-10)
    assert apart[0] == pytest.approx(apart[2], abs=1e-10)


def best_mean(units: Floats, marks: Flags, spread: float) -> float:
    """The single mean that fits best, for each line of periods together."""
    score = math.log(units.sum(axis=1).mean())
    for _ in range(100):
        mean = np.full((len(units), 1), math.exp(score) / units.shape[1])
        gradient, curvature = slopes(units, marks, mean, spread)
        score -= gradient.sum() / curvature.sum()
    return math.exp(score)


def three_weeks(spread: float) -> tuple[Floats, Flags]:
    """Totals of three weeks in which 18 units are wanted, week by week."""
    sold, empty = cut_off_sales(spread, size=600)
    return sold.reshape(-1, 3).astype(np.float64), empty.reshape(-1, 3)


@pytest.mark.parametrize("spread", [0.1, 0.5, 1.0, 2.0])
def test_judged_week_by_week_the_mean_is_right(spread: float) -> None:
    units, marks = three_weeks(spread)
    assert marks.mean() == pytest.approx(0.4, abs=0.01)
    assert best_mean(units, marks, spread) == pytest.approx(18, rel=0.02)


@pytest.mark.parametrize("spread", [0.1, 0.5, 1.0, 2.0])
def test_a_total_called_at_least_as_a_whole_overshoots(spread: float) -> None:
    """The simpler rule: "at least" as soon as one of the weeks ended empty. Not used, for this.

    Then four totals in five are lower limits, and nothing says which weeks were cut off.
    """
    units, marks = three_weeks(spread)
    whole, any_week = units.sum(axis=1, keepdims=True), marks.any(axis=1, keepdims=True)
    assert any_week.mean() > 0.75
    # A total of three weeks has a third of their spread, so this is its own right one.
    assert best_mean(whole, any_week, spread / 3) > 1.1 * 18


@pytest.mark.parametrize(("spread", "up_to"), [(0.5, 16), (1.0, 14)])
def test_both_hold_in_a_shop_that_carries_its_stock_over(spread: float, up_to: int) -> None:
    """There the rule for whole totals overshoots less, but still by more than 5%."""
    sold, empty = carried_sales(spread, up_to)
    assert empty.mean() == pytest.approx(0.4, abs=0.03)
    units, marks = sold.reshape(-1, 3).astype(np.float64), empty.reshape(-1, 3)
    assert units.sum(axis=1).mean() < 0.75 * 18
    assert best_mean(units, marks, spread) == pytest.approx(18, rel=0.02)
    whole, any_week = units.sum(axis=1, keepdims=True), marks.any(axis=1, keepdims=True)
    assert best_mean(whole, any_week, spread / 3) > 1.05 * 18


@pytest.mark.parametrize(("times", "low", "high"), [(0.5, 0.88, 0.94), (2.0, 1.12, 1.22)])
def test_a_wrong_spread_moves_the_mean(times: float, low: float, high: float) -> None:
    """How much weight an empty shelf gets depends on it. Here the right one is 0.5."""
    assert low * 18 < best_mean(*three_weeks(0.5), 0.5 * times) < high * 18


def test_it_climbs_more_slowly_to_a_big_seller_than_the_loss_of_the_older_trees() -> None:
    """A row that sells 66 a week, in a leaf of its own, with the older trees' rounds and rate.

    Each round goes a small part of the way that the gradient and the curvature ask for. All start
    at the mean of the rows they learn from, about 3.4 a week. docs/censored-loss.md gives the
    first two numbers.
    """
    rate, power, total = 0.0367, 1.33, 3 * 66.0

    def count(score: float) -> tuple[float, float]:
        mean = np.full(3, math.exp(score) / 3)
        gradient, curvature = slopes(np.full(3, 66.0), np.zeros(3, np.bool_), mean, 0.65)
        return float(gradient.sum()), float(curvature.sum())

    def tweedie(score: float) -> tuple[float, float]:
        sold, all_ = total * math.exp((1 - power) * score), math.exp((2 - power) * score)
        return all_ - sold, (2 - power) * all_ - (1 - power) * sold

    def reached(slope: Callable[[float], tuple[float, float]], rounds: int) -> float:
        score = math.log(3 * 3.4)
        for _ in range(rounds):
            gradient, curvature = slope(score)
            score -= rate * gradient / curvature
        return math.exp(score) / total

    assert reached(count, 100) == pytest.approx(0.76, abs=0.005)
    assert reached(tweedie, 100) == pytest.approx(0.94, abs=0.005)
    assert reached(count, 200) > 0.98


def test_marks_and_records_may_be_mixed() -> None:
    units, marks = np.array([[3.0, 0, 8], [2, 5, 0]]), np.array([[1, 0, 0], [0, 1, 1]], np.bool_)
    found = loss(units, marks, np.array([[4.0], [2.0]]), 0.5)
    gradient, curvature = slopes(units, marks, np.array([[4.0], [2.0]]), 0.5)
    for row, week in product(range(2), range(3)):
        alone = one(units[row, week], bool(marks[row, week]), (4.0, 2.0)[row], 0.5)
        together = (found[row, week], gradient[row, week], curvature[row, week])
        assert together == pytest.approx(alone, rel=1e-12)


def test_only_whole_units_can_be_cut_off() -> None:
    """A repaired number is no record. An exact one may be any number, as after a repair."""
    marks, mean = np.array([True]), np.array([3.0])
    with pytest.raises(ValueError, match="whole"):
        slopes(np.array([2.5]), marks, mean, 0.5)
    assert slopes(np.array([2.5]), ~marks, mean, 0.5)[0] == pytest.approx([0.5 / 2.5])
