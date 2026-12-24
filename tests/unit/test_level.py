import math
from dataclasses import replace

import numpy as np
import pytest
from support.build import FRESH, MONDAY, WEEK, no_history, rows, units

from shelffog.level import (
    LEVELS,
    STARTS,
    STEP,
    WEEKLY,
    AdaptiveLevel,
    FixedLevel,
    ReplayTuner,
    ShareTuner,
)
from shelffog.log import AllSalesLog, Observed, ShopLog
from shelffog.rules import VN2, Rules, Stock, Units, play


def run(
    wanted: Units,
    order: Units,
    rules: Rules = VN2,
    stock: Stock | None = None,
    kind: type[ShopLog] = ShopLog,
) -> ShopLog:
    """The log of a shop that places the same order every period."""
    size = len(wanted)
    if stock is None:
        shelf = np.zeros((size, rules.shelf_columns), np.int64)
        shelf[:, -1] = order
        stock = Stock(shelf, np.repeat(order[:, None], rules.lead, axis=1))
    is_open = np.ones(size, np.bool_)
    log = kind.opening(rows(size), MONDAY, WEEK, no_history(size), stock, is_open)
    for want in wanted.T:
        period = play(rules, log.stock, want, order)
        sold = want if log.all_sales_shown else period.sold
        seen = Observed(sold, period.sold_out, np.zeros(size, np.bool_), period.nothing_to_sell)
        log = log.append(order, seen, period.stock, is_open)
    return log


def constant(want: int, order: int, periods: int = 26, size: int = 3) -> ShopLog:
    return run(np.full((size, periods), want), np.full(size, order))


def test_the_levels() -> None:
    steps = np.diff(LEVELS)
    assert (LEVELS[0], LEVELS[-1], len(LEVELS)) == (0, 6, 37)
    assert (steps[:24] == 0.125).all() and LEVELS[24] == 3 and (steps[24:] == 0.25).all()
    assert STARTS == (1, 1.5, 2) and set(STARTS) <= set(LEVELS)


def test_the_cadence() -> None:
    assert (WEEKLY.refit, WEEKLY.share_every, WEEKLY.share_over, WEEKLY.replay_every) == (
        13,
        4,
        13,
        13,
    )


NONE = np.zeros((3, 26))


def test_share_moves_up_when_shelves_empty_too_often() -> None:
    log = constant(want=9, order=5)
    assert ShareTuner(0.2, 4, 13).next(log, 1.0, NONE, VN2) == 1.125


def test_share_moves_down_when_goods_are_always_left() -> None:
    log = constant(want=3, order=5)
    assert ShareTuner(0.2, 4, 13).next(log, 1.0, NONE, VN2) == 0.875


def test_share_stays_on_target_and_inside_the_levels() -> None:
    log = constant(want=9, order=5)
    assert ShareTuner(1.0, 4, 13).next(log, 1.0, NONE, VN2) == 1.0
    assert ShareTuner(0.2, 4, 13).next(log, 6.0, NONE, VN2) == 6.0
    assert ShareTuner(0.2, 4, 13).next(constant(3, 5), 0.0, NONE, VN2) == 0.0


def test_share_moves_one_level_where_they_are_further_apart() -> None:
    empty, full = constant(want=9, order=5), constant(want=3, order=5)
    assert ShareTuner(0.2, 4, 13).next(empty, 3.0, NONE, VN2) == 3.25
    assert ShareTuner(0.2, 4, 13).next(full, 3.25, NONE, VN2) == 3.0
    assert ShareTuner(0.2, 4, 13).next(full, 3.0, NONE, VN2) == 2.875


def test_share_looks_only_as_far_back_as_told() -> None:
    wanted = np.concatenate([np.full((3, 13), 9), np.full((3, 13), 1)], axis=1)
    log = run(wanted, np.full(3, 5))
    assert ShareTuner(0.2, 4, 13).next(log, 1.0, NONE, VN2) == 0.875
    assert ShareTuner(0.2, 4, 26).next(log, 1.0, NONE, VN2) == 1.125


def test_a_dead_row_does_not_push_the_share_up() -> None:
    """Its shelf is bare all along, which is not a shelf that emptied."""
    log = run(np.full((2, 26), 3), units([5, 0])[0])
    assert log.nothing_to_sell[1].all()
    assert ShareTuner(0.2, 4, 13).next(log, 1.0, NONE, VN2) == 0.875


def test_share_stays_where_nothing_can_be_judged() -> None:
    log = constant(want=3, order=0)
    assert ShareTuner(0.2, 4, 13).next(log, 1.0, NONE, VN2) == 1.0


@pytest.mark.parametrize("target", [-0.1, 1.1])
def test_a_target_is_a_share(target: float) -> None:
    with pytest.raises(ValueError, match="share"):
        ShareTuner(target, 4, 13)
    with pytest.raises(ValueError, match="share"):
        AdaptiveLevel(target, 0.25)


# The level that adjusts itself.


def test_it_moves_by_a_part_of_the_gap() -> None:
    adaptive = AdaptiveLevel(target=0.3, step=0.25)
    assert adaptive.update(0.5) == pytest.approx(0.05)
    assert adaptive.update(0.3) == 0
    assert adaptive.update(0.0) == pytest.approx(-0.075)
    assert adaptive.every == 1


@pytest.mark.parametrize("step", [0.0, -0.1, float("nan")])
def test_a_step_is_above_zero(step: float) -> None:
    with pytest.raises(ValueError, match="step"):
        AdaptiveLevel(0.3, step)


def test_it_goes_by_the_last_week_and_all_rows_together() -> None:
    """Every shelf emptied until the last week. Then two of four did."""
    wanted = np.full((4, 26), 9)
    wanted[:2, -1] = 1
    log = run(wanted, np.full(4, 5))
    assert log.ended_empty.mean() > 0.9
    level = AdaptiveLevel(0.3, 0.25).next(log, 1.0, NONE, VN2)
    assert level == pytest.approx(1 + 0.25 * (0.5 - 0.3))


def test_it_stays_inside_the_levels() -> None:
    empty, full = constant(want=9, order=5), constant(want=3, order=5)
    adaptive = AdaptiveLevel(0.5, 0.25)
    assert adaptive.next(empty, 5.99, NONE, VN2) == 6
    assert adaptive.next(full, 0.01, NONE, VN2) == 0


def test_it_stays_where_nothing_can_be_judged_and_leaves_out_dead_rows() -> None:
    adaptive = AdaptiveLevel(0.3, 0.25)
    assert adaptive.next(constant(want=3, order=0), 1.0, NONE, VN2) == 1.0
    log = run(np.full((2, 26), 3), units([5, 0])[0])
    assert log.nothing_to_sell[1].all()
    assert adaptive.next(log, 1.0, NONE, VN2) == pytest.approx(1 - 0.25 * 0.3)


@pytest.mark.parametrize("start", [0.0, *STARTS, 6.0])
def test_it_settles_at_its_target_though_orders_take_time(start: float) -> None:
    """A made-up shop where a higher level leaves fewer shelves empty, but two weeks later.

    A step that is too long for such a delay would swing for ever.
    """
    adaptive, levels, shares = AdaptiveLevel(0.3, STEP), [start] * 3, []
    for _ in range(208):
        shares.append(math.exp(-1.2 * levels[-3]))
        levels.append(levels[-1] + adaptive.update(shares[-1]))
    # A year is played before the scored one. From 6, which no planner starts at, it takes longer.
    settled = 52 if start in (0, *STARTS) else 104
    assert shares[settled:] == pytest.approx([0.3] * (208 - settled), abs=0.01)
    # It comes in from one side, and passes its goal by next to nothing.
    goal = math.log(0.3) / -1.2
    beyond = [(goal - level) * np.sign(start - goal) for level in levels]
    assert max(beyond) < 0.02


def replay_tuner(how: str = "none", cover: int = 3) -> ReplayTuner:
    return ReplayTuner(how, cover, 13, 26, 13)


@pytest.mark.parametrize(
    ("forecast", "best"), [(30, 1.0), (15, 2.0), (45, 0.625), (60, 0.5), (6, 5.0)]
)
def test_replay_finds_the_level_that_covers_a_constant_series(forecast: int, best: float) -> None:
    """10 a week for three weeks is 30, so a forecast of 15 needs level 2."""
    log = run(np.full((3, 26), 10), np.full(3, 10))
    issued = np.full((3, 26), float(forecast))
    level = replay_tuner().next(log, 1.5, issued, VN2)
    assert level == best


def test_replay_reads_the_repaired_log() -> None:
    """10 are wanted and 5 are there. The record says that 5 are enough, the floor says 10."""
    log = constant(want=10, order=5)
    issued = np.full((3, 26), 30.0)
    assert replay_tuner("none").next(log, 1.0, issued, VN2) == 0.5
    assert replay_tuner("floor").next(log, 0.5, issued, VN2) == 1.0


def test_replay_counts_no_cost_where_the_repair_left_a_period_out() -> None:
    log = constant(want=10, order=5)
    assert replay_tuner("drop").costs(log, np.full((3, 26), 30.0), VN2) == [0] * 37
    # All levels cost the same, so it stays.
    assert replay_tuner("drop").next(log, 1.75, np.full((3, 26), 30.0), VN2) == 1.75


def test_replay_costs_against_a_plain_loop() -> None:
    rng = np.random.default_rng(3)
    for rules in (VN2, FRESH):
        log = run(rng.poisson(4, (4, 20)), units([5, 4, 3, 6])[0], rules)
        issued = rng.uniform(2, 9, (4, 20)) * (rules.lead + 1) / 3
        found = replay_tuner(cover=rules.lead + 1).costs(log, issued, rules)
        for level, cost in zip(LEVELS, found, strict=True):
            stock, paid = Stock(log.shelf[:, 0], log.transit[:, 0]), 0
            for i in range(20):
                order = np.maximum(np.rint(level * issued[:, i] - stock.total), 0).astype(int)
                period = play(rules, stock, log.sold[:, i], order)
                stock = period.stock
                paid += (
                    rules.hold * stock.shelf.sum()
                    + rules.lost * period.lost.sum()
                    + rules.expired * period.expired.sum()
                )
            assert cost == 1000 * paid


def test_replay_counts_parts_of_a_unit() -> None:
    """Rows that want 0.4 a week would vanish if the replay rounded what they want."""
    log = run(np.zeros((3, 26), np.int64) + np.tile([1, 0], 13), np.full(3, 1))
    small = replay_tuner("floor").costs(log, np.full((3, 26), 1.2), VN2)
    assert len(set(small)) > 1


def test_replay_goes_back_to_the_first_order_only() -> None:
    log = constant(want=10, order=10)
    issued = np.full((3, 26), 30.0)
    issued[:, :20] = np.nan
    costs = replay_tuner().costs(log, issued, VN2)
    assert costs is not None and min(costs) == costs[LEVELS.index(1.0)]
    assert replay_tuner().next(log, 1.25, np.full((3, 26), np.nan), VN2) == 1.25


def test_replay_leaves_out_rows_that_opened_later() -> None:
    log = constant(want=10, order=10)
    late = log.open.copy()
    late[1, :10] = False
    issued = np.full((3, 26), 30.0)
    one = replay_tuner().costs(log, issued, VN2)
    two = replay_tuner().costs(replace(log, open=late), issued, VN2)
    assert one is not None and two is not None
    assert [cost * 2 // 3 for cost in one] == two


def test_replay_knows_the_truth_only_in_a_log_that_shows_it() -> None:
    wanted, order = np.full((3, 26), 10), np.full(3, 5)
    shown = run(wanted, order, kind=AllSalesLog)
    assert replay_tuner().next(shown, 0.5, np.full((3, 26), 30.0), VN2) == 1.0


def test_large_numbers_are_not_cut_into_thousandths() -> None:
    log = run(np.full((2, 26), 2_000_000), np.full(2, 2_000_000))
    costs = replay_tuner().costs(log, np.full((2, 26), 6e6), VN2)
    assert costs is not None and costs.index(min(costs)) == LEVELS.index(1.0)


def test_a_fixed_level_never_moves() -> None:
    assert FixedLevel().next(constant(9, 5), 0.75, NONE, VN2) == 0.75
