"""A judge written from docs/final-test.md, eval/final.yaml and docs/method.md alone.

Data: cost[(planner, start, calendar)] = whole numbers per row (tenths of a euro). Fixed levels have start None.
The part that makes p and the part that decides are apart, so that each can be compared by itself.
"""

from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

STARTS = (1.0, 1.5, 2.0)
CALENDARS = (0, 3, 6, 9)
DRAWS = 4000
ERROR = Fraction(5, 100)
LEAST = Fraction(3, 100)
QUESTIONS = (
    ("trees/none/share", "trees/all-sales/share"),
    ("trees/floor/share", "trees/none/share"),
    ("trees/floor/share", "average/floor/share"),
    ("trees/floor/share/every-4", "trees/floor/share"),
    ("trees/floor/replay", "trees/floor/share"),
)


class Missing(Exception):
    pass


@dataclass
class Answer:
    outcome: str
    p: float
    ps: dict
    measured: list  # exact fractions, one per start
    pairs: dict  # exact fractions
    why_not: list = field(default_factory=list)


def total(cost, planner, start, calendar):
    try:
        return cost[(planner, start, calendar)]
    except KeyError as error:
        raise Missing(f"{planner} from {start} on calendar {calendar}") from error


def exact(above, below):
    """above / below - 1, without rounding."""
    return Fraction(int(above), int(below)) - 1


def summed(cost, planner, start):
    """Per row, over the four calendars. A mean is this over 4, which no ratio can see."""
    return sum(np.asarray(total(cost, planner, start, c), np.int64) for c in CALENDARS)


def drawn(labels, one, other, rng, draws=DRAWS):
    """Whole groups drawn again, as many as there are. Gives cost of one minus the other, each draw."""
    names, where = np.unique(np.asarray(labels), return_inverse=True)
    n = len(names)
    a = np.bincount(where, one, n)
    b = np.bincount(where, other, n)
    times = rng.multinomial(n, np.full(n, 1 / n), size=draws)
    return times @ a, times @ b


def two_sided(above, below):
    """Twice the smaller share of draws on or beyond zero, at most 1."""
    d = above - below
    return min(1.0, 2 * min(np.mean(d <= 0), np.mean(d >= 0)))


def holm(ps, error=float(ERROR)):
    """True for each question that Holm's method takes."""
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    taken = [False] * len(ps)
    for place, i in enumerate(order):
        if ps[i] > error / (len(ps) - place) + 1e-12:
            break
        taken[i] = True
    return taken


def decide(measured, pairs, by_holm):
    """The outcome of one question from its three differences, its twelve pairs and Holm's word."""
    why = []
    if not by_holm:
        why.append("holm")
    if min(abs(d) for d in measured) < LEAST:
        why.append("least")
    signs = {(d > 0) - (d < 0) for d in pairs}
    if len(signs) != 1 or 0 in signs:
        why.append("signs")
    if why:
        return "not_shown", why
    return ("dearer" if measured[0] > 0 else "cheaper"), why


def judge(cost, products, stores, seed=1, draws=DRAWS, questions=QUESTIONS):
    parts = []
    for arm, against in questions:
        measured, pairs, ps = [], {}, {}
        for start in STARTS:
            one, other = summed(cost, arm, start), summed(cost, against, start)
            measured.append(exact(one.sum(), other.sum()))
            for c in CALENDARS:
                pairs[(start, c)] = exact(
                    np.sum(total(cost, arm, start, c)), np.sum(total(cost, against, start, c))
                )
            for kind, labels in (("product", products), ("store", stores)):
                rng = np.random.default_rng(seed)
                ps[(start, kind)] = two_sided(*drawn(labels, one, other, rng, draws))
        parts.append((measured, pairs, ps))
    largest = [max(ps.values()) for _, _, ps in parts]
    found = []
    for (measured, pairs, ps), p, by_holm in zip(parts, largest, holm(largest), strict=True):
        outcome, why = decide(measured, pairs.values(), by_holm)
        found.append(Answer(outcome, p, ps, measured, pairs, why))
    return found


def cause(outcome, holding, extra, fixed_low):
    """holding and extra: per start, the extra holding cost and the whole extra cost of question 1.

    fixed_low: the lower ends of the two 95% intervals (by product, by store) at fixed levels.
    """
    if outcome != "dearer":
        return "none_named", []
    most = [s for s, h, e in zip(STARTS, holding, extra, strict=True) if 2 * h > e]
    if most:
        return "ordering_too_much", most
    if min(fixed_low) > 0:
        return "hidden_demand", []
    return "swinging_tuner", []
