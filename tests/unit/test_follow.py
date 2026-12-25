"""Does a number follow the extra cost? All series here are made up."""

import numpy as np
import pytest

from eval.follow import (
    Follow,
    by_clusters,
    by_weeks,
    follow,
    rank_correlation,
    weeks_worth,
)

WEEKS = 50


def test_the_rank_correlation_by_hand() -> None:
    one, other = np.array([1.0, 2, 3, 4, 5]), np.array([20.0, 10, 40, 30, 50])
    # Four places are off by one: 1 - 6 x 4 / (5 x 24).
    assert rank_correlation(one, other) == pytest.approx(0.8)
    assert rank_correlation(one, -other) == pytest.approx(-0.8)
    # Equal values share their mean rank: 0.5, 0.5 and 2 against 0, 1 and 2.
    assert rank_correlation(np.array([1.0, 1, 2]), np.array([1.0, 2, 3])) == pytest.approx(
        1.5 / np.sqrt(1.5 * 2)
    )
    # Many at once.
    many = rank_correlation(np.stack([one, one]), np.stack([other, -other]))
    assert many == pytest.approx([0.8, -0.8])
    assert np.isnan(rank_correlation(one, np.ones(5)))


def wandering(
    rng: np.random.Generator, keeps: float, common: np.ndarray | None = None, share: float = 0.0
) -> np.ndarray:
    """Totals of three weeks, one for every week, of something that drifts.

    ``share`` of what moves it can be ``common`` to it and another one.
    """
    week, noise = 0.0, rng.normal(size=WEEKS + 102)
    if common is not None:
        noise = np.sqrt(share) * common + np.sqrt(1 - share) * noise
    found = []
    for shock in noise:
        week = keeps * week + shock
        found.append(week)
    last = np.array(found[100:])
    return last[:-2] + last[1:-1] + last[2:]


@pytest.mark.parametrize(("keeps", "most"), [(0.0, 32), (0.5, 24), (0.8, 16)])
def test_series_that_have_nothing_in_common_seldom_follow_each_other(
    keeps: float, most: int
) -> None:
    """The interval should lie above zero in 2.5% of the cases. Taking the 50 weeks for 50 separate
    ones, it would in far more."""
    rng = np.random.default_rng(4)
    above = naive = 0
    worth = []
    for _ in range(1500):
        one, other = wandering(rng, keeps), wandering(rng, keeps)
        above += by_weeks(one, other).low > 0
        rank = rank_correlation(one, other)
        naive += np.arctanh(rank) > 1.96 / np.sqrt(WEEKS - 3)
        worth.append(weeks_worth(one, other))
    assert 0.01 < above / 1500 < 0.04
    assert naive > 2 * above
    # So 50 overlapping totals are worth far fewer separate ones.
    assert 5 < np.median(worth) < most


@pytest.mark.parametrize(
    ("share", "usual", "seldom", "often"),
    [(0.0, 0.0, 0.025, 0.025), (0.3, 0.28, 0.15, 0.29), (0.6, 0.56, 0.53, 0.89)],
)
def test_how_often_a_true_link_is_seen(
    share: float, usual: float, seldom: float, often: float
) -> None:
    """So "not shown" doesn't mean that there is none. docs/method.md quotes these figures."""
    rng = np.random.default_rng(2)
    for keeps, seen in ((0.8, seldom), (0.0, often)):
        ranks, above = [], 0
        for _ in range(2000):
            common = rng.normal(size=WEEKS + 102)
            one, other = (wandering(rng, keeps, common, share) for _ in range(2))
            ranks.append(rank_correlation(one, other))
            above += by_weeks(one, other).low > 0
        assert np.mean(ranks) == pytest.approx(usual, abs=0.02)
        assert above / 2000 == pytest.approx(seen, abs=0.03)


def test_no_series_is_worth_more_than_its_weeks() -> None:
    swinging = np.tile([1.0, -1.0], 25) + np.linspace(0, 0.1, 50)
    assert weeks_worth(swinging, swinging) <= 50
    assert weeks_worth(np.arange(50.0), np.arange(50.0)) >= 4


def shop(seed: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[int], list[int]]:
    """120 rows. In each of them the number rises and falls with the extra cost."""
    rng = np.random.default_rng(seed)
    wave = np.sin(np.arange(WEEKS) * 1.3)
    extra = 100 * (wave + rng.normal(0, 1, (120, WEEKS)))
    above = 10 + 2 * wave + rng.normal(0, 1, (120, WEEKS))
    products, stores = [i % 40 for i in range(120)], [i % 12 for i in range(120)]
    return above, np.full((120, WEEKS), 20.0), extra, products, stores


def test_a_number_that_follows() -> None:
    found = follow(*shop())
    assert found.rank > 0.9
    assert [part.by for part in found.intervals] == ["product", "store", "week"]
    assert [part.clusters for part in found.intervals][:2] == [40, 12]
    assert all(part.low <= found.rank <= part.high for part in found.intervals)
    assert found.follows and all(part.low > 0 for part in found.intervals)


def test_the_number_is_that_of_the_whole_shop() -> None:
    above, below, extra, products, stores = shop()
    below = below * np.linspace(1, 3, WEEKS)
    found = follow(above, below, extra, products, stores)
    assert found.rank == rank_correlation(above.sum(axis=0) / below.sum(axis=0), extra.sum(axis=0))


@pytest.mark.parametrize("link", [0.0, 0.5])
def test_other_products_would_give_a_similar_number(
    link: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same 50 weeks in 150 shops, each with 100 products of its own."""
    monkeypatch.setattr("eval.follow.RESAMPLES", 300)
    rng = np.random.default_rng(3)
    wave = np.convolve(rng.normal(size=WEEKS + 6), np.ones(7) / 7, "valid") * 2.6
    products, one = list(range(100)), np.ones((100, WEEKS))
    found = []
    for _ in range(150):
        size = np.exp(rng.normal(0, 0.5, (100, 1)))
        links = link + rng.normal(0, 0.3, (100, 1))
        above = size * (5 + links * wave + rng.normal(0, 3, (100, WEEKS)))
        extra = size * 3 * (links * wave + rng.normal(0, 3, (100, WEEKS)))
        rank = rank_correlation(above.sum(axis=0) / (size * one).sum(axis=0), extra.sum(axis=0))
        found.append((rank, by_clusters("product", above, size * one, extra, products)))
    usual = np.median([rank for rank, _ in found])
    inside = np.mean([part.low < usual < part.high for _, part in found])
    assert 0.8 < inside < 0.99


@pytest.mark.parametrize(("by", "members"), [("product", 40), ("store", 12)])
def test_one_that_only_a_few_rows_carry_is_not_shown_to_follow(by: str, members: int) -> None:
    """All of the link comes from one product, or from one store."""
    above, below, extra, products, stores = shop()
    cluster = np.array(products if by == "product" else stores)
    rng = np.random.default_rng(2)
    others = cluster != 0
    above[others] = 10 + rng.normal(0, 1, (int(others.sum()), WEEKS))
    extra[others] = rng.normal(0, 100, (int(others.sum()), WEEKS))
    above[~others] += 40 * np.sin(np.arange(WEEKS) * 1.3)
    extra[~others] *= 40
    found = follow(above, below, extra, products, stores)
    interval = {part.by: part for part in found.intervals}[by]
    assert found.rank > 0.5 and interval.low < 0.3
    assert interval.clusters == members


def test_one_that_goes_the_other_way_does_not_follow() -> None:
    above, below, extra, products, stores = shop()
    found = follow(above, below, -extra, products, stores)
    assert found.rank < -0.9 and not found.follows


def test_draws_with_nothing_to_divide_by_are_left_out() -> None:
    """Only two products sold anything in one of the weeks, so many draws miss both."""
    above, below, extra, products, _ = shop()
    thin = below.copy()
    thin[np.array(products) > 1, 7] = 0
    found = by_clusters("product", above, thin, extra, products)
    assert np.isfinite([found.low, found.high]).all() and found.low < found.high


def test_a_cost_that_never_moves_can_t_be_followed() -> None:
    above, below, extra, products, stores = shop()
    found = follow(above, below, np.zeros_like(extra), products, stores)
    assert isinstance(found, Follow) and np.isnan(found.rank) and not found.follows
