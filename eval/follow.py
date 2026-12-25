"""How well does a number follow what a planner costs too much, week by week?

On every morning a number judges the three weeks that have just ended. Beside it stands the true
extra cost of the same three weeks: what the planner cost more than the same planner shown all
sales. Both are taken for the whole shop, and compared by their ranks, because they come in
different units and needn't move in a straight line.

Three intervals show how much of that could be chance. All are 1.96 standard deviations to each
side on Fisher's scale (the inverse hyperbolic tangent):

- by product and by store, the standard deviation is that of 4,000 shops with whole products or
  stores drawn again. The weeks stay the same. The middle 95% of these shops would not do: drawing
  adds noise, which makes every link look weaker than it is. On made-up shops, 88% to 93% of these
  intervals hold the usual value, not quite 95%.
- by week, the rows stay the same. Neighbouring values share two of three weeks, and what goes wrong
  in one week often lasts. So 50 mornings are worth far fewer separate ones. How many is worked out
  from how slowly both series change (Pyper and Peterman, 1998, their modified Chelton method).
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from eval.gate_loop import RESAMPLES, SEED, Interval
from shelffog.repair import Floats

FEWEST = 4.0  # weeks. With 3 or fewer there would be no interval.


@dataclass(frozen=True)
class Follow:
    rank: float
    intervals: tuple[Interval, ...]

    @property
    def follows(self) -> bool:
        """False too if there is nothing to compare."""
        return all(part.low > 0 for part in self.intervals)


def ranks(values: Floats) -> Floats:
    """Along the last axis, from 0. Equal values share their mean rank."""
    one, other = values[..., :, None], values[..., None, :]
    found: Floats = (one > other).sum(axis=-1) + ((one == other).sum(axis=-1) - 1) / 2
    return found


def rank_correlation(one: Floats, other: Floats) -> Floats:
    """Spearman's, along the last axis. NaN if either never moves."""
    one, other = (ranks(part) for part in (one, other))
    one, other = (part - part.mean(axis=-1, keepdims=True) for part in (one, other))
    size = np.sqrt((one**2).sum(axis=-1) * (other**2).sum(axis=-1))
    together = (one * other).sum(axis=-1)
    found: Floats = np.divide(together, size, out=np.full(size.shape, np.nan), where=size > 0)
    return found


def weeks_worth(one: Floats, other: Floats) -> float:
    """How many separate weeks these are worth when their ranks are compared."""
    count = len(one)
    series = [part - part.mean() for part in (ranks(one), ranks(other))]
    if any(not part.any() for part in series):
        return float(count)
    shared = 0.0
    for lag in range(1, count // 5 + 1):
        # How much a value still says about the one so many weeks later.
        links = [
            (part[lag:] * part[:-lag]).sum() / (part**2).sum() * count / (count - lag)
            for part in series
        ]
        shared += (count - lag) / count * links[0] * links[1]
    return float(np.clip(count / max(1 + 2 * shared, 1e-9), FEWEST, count))


def _scaled(rank: Floats) -> Floats:
    """On Fisher's scale, where the distance to a neighbour means the same everywhere."""
    found: Floats = np.arctanh(np.clip(rank, -0.9999, 0.9999))
    return found


def _around(by: str, clusters: int, rank: Floats, deviation: float) -> Interval:
    middle = _scaled(rank)
    low, high = np.tanh([middle - 1.96 * deviation, middle + 1.96 * deviation])
    return Interval(by, clusters, float(low), float(high))


def by_weeks(one: Floats, other: Floats) -> Interval:
    worth = weeks_worth(one, other)
    return _around("week", round(worth), rank_correlation(one, other), 1 / np.sqrt(worth - 3))


def by_clusters(
    by: str, above: Floats, below: Floats, extra: Floats, clusters: Sequence[int]
) -> Interval:
    """With whole clusters drawn again and again, for the same weeks."""
    names, member = np.unique(np.asarray(clusters), return_inverse=True)
    size = len(names)
    sums = []
    for part in (above, below, extra):
        total = np.zeros((size, part.shape[1]))
        np.add.at(total, member, part)
        sums.append(total)
    times = np.random.default_rng(SEED).multinomial(size, np.full(size, 1 / size), RESAMPLES)
    drawn = [times.astype(np.float64) @ total for total in sums]
    # A very small shop may have nothing to divide by in some draw. Such a draw says nothing.
    good = (drawn[1] > 0).all(axis=1)
    found = rank_correlation(drawn[0][good] / drawn[1][good], drawn[2][good])
    whole = [total.sum(axis=0) for total in sums]
    rank = rank_correlation(whole[0] / whole[1], whole[2])
    return _around(by, size, rank, float(_scaled(found).std()))


def follow(
    above: Floats, below: Floats, extra: Floats, products: Sequence[int], stores: Sequence[int]
) -> Follow:
    """All are [row, morning]. The number is the sum of ``above`` by that of ``below``."""
    number, cost = above.sum(axis=0) / below.sum(axis=0), extra.sum(axis=0)
    return Follow(
        float(rank_correlation(number, cost)),
        (
            by_clusters("product", above, below, extra, products),
            by_clusters("store", above, below, extra, stores),
            by_weeks(number, cost),
        ),
    )
