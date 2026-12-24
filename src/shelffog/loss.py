"""A loss for sales that an empty shelf may have cut off.

What people want in one period is taken as negative binomial: whole units, with mean m and variance
m + spread x m². A period that left goods on the shelf counts with the chance of exactly its sales,
P(D = x). One that ended empty counts with the chance of that many or more, P(D >= x). The loss is
minus the logarithm of the chance.

All arguments are arrays that fit together. ``units`` is what was sold, ``mean`` is above 0.
"""

import numpy as np

from shelffog.repair import Floats
from shelffog.rules import Flags

CLOSE, MOST_ROUNDS = 1e-13, 10_000


def loss(units: Floats, at_least: Flags, mean: Floats, spread: float) -> Floats:
    """The loss of each period."""
    units, at_least, mean = np.broadcast_arrays(units, at_least, mean)
    found: Floats = -_log_chance(units, mean, spread)
    # "At least 0" says nothing.
    found[at_least] = 0.0
    cut = at_least & (units > 0)
    if cut.any():
        found[cut] = -_tail(units[cut], mean[cut], spread)[0]
    return found


def slopes(units: Floats, at_least: Flags, mean: Floats, spread: float) -> tuple[Floats, Floats]:
    """How each loss changes with the logarithm of the mean: its gradient and its curvature.

    The gradient of an empty shelf is that of an exact record of E[D | D >= x] units, the number to
    be expected behind it. The curvature is the Hessian of that record too, as in the EM algorithm.
    The true Hessian is smaller. It fades as fast as the gradient once the mean has passed the
    sales, so where every shelf emptied, steps would never get shorter and the mean would run away.
    """
    units, at_least, mean = np.broadcast_arrays(units, at_least, mean)
    near = 1 / (1 + spread * mean)
    gradient: Floats = (mean - units) * near
    curvature: Floats = mean * near**2 * (1 + spread * units)
    gradient[at_least] = curvature[at_least] = 0.0
    cut = at_least & (units > 0)
    if cut.any():
        pull = units[cut] * _tail(units[cut], mean[cut], spread)[1]
        gradient[cut] = -pull
        curvature[cut] = mean[cut] * near[cut] * (1 + spread * pull)
    return gradient, curvature


def _log_chance(units: Floats, mean: Floats, spread: float) -> Floats:
    """The logarithm of P(D = x), for whole x."""
    whole = units.astype(np.int64)
    if (whole != units).any() or (whole < 0).any():
        raise ValueError("only whole units, 0 or more, have a chance")
    size = 1 / spread
    before = np.arange(whole.max(initial=0))
    # The logarithm of the number of ways, as a running sum: gamma(x + size) / (gamma(size) x!).
    ways = np.concatenate([[0.0], np.cumsum(np.log((size + before) / (1 + before)))])[whole]
    none = np.log1p(spread * mean)
    found: Floats = ways + units * (np.log(spread * mean) - none) - size * none
    return found


def _tail(units: Floats, mean: Floats, spread: float) -> tuple[Floats, Floats]:
    """The logarithm of P(D >= x), and P(D = x) as a share of it. For whole x of 1 or more.

    P(D >= x) is an incomplete beta function. Its continued fraction converges fast on one side of
    the mean, so on the other side the chance of fewer than x is worked out instead.
    """
    size, chance = 1 / spread, _log_chance(units, mean, spread)
    p = mean / (mean + size)
    log_tail, share = np.empty(units.shape), np.empty(units.shape)
    far = p < (units + 1) / (units + size + 2)
    ratio = _fraction(units[far], np.full(int(far.sum()), size), p[far])
    log_tail[far], share[far] = chance[far] + np.log(ratio), 1 / ratio
    near = ~far
    exact, x = np.exp(chance[near]), units[near]
    fewer = exact * x / size * _fraction(np.full(len(x), size), x, 1 - p[near])
    log_tail[near], share[near] = np.log1p(-fewer), exact / (1 - fewer)
    return log_tail, share


def _fraction(a: Floats, b: Floats, z: Floats) -> Floats:
    """The continued fraction of the incomplete beta function of (a, b) at z, by Lentz's method."""
    above, below = np.ones(z.shape), 1 / (1 - (a + b) * z / (a + 1))
    found: Floats = below.copy()
    for m in range(1, MOST_ROUNDS):
        for part in (
            m * (b - m) * z / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * z / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            below, above = 1 / (1 + part * below), 1 + part / above
            change = above * below
            found *= change
        if (np.abs(change - 1) < CLOSE).all():
            return found
    raise ArithmeticError("the chance of an empty shelf can't be worked out")
