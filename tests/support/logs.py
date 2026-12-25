"""The log of a made-up shop, as its planner left it."""

from shelffog.batch import PLANNER
from shelffog.shop import Replayed, replay_with_notes
from support.studies import SHORT, made_up


def played(size: int = 24, seed: int = 6) -> Replayed:
    """A made-up shop that a planner of the roster has run for 26 weeks."""
    study = made_up(size=size, seed=seed)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    return replay_with_notes(shop, PLANNER, log)
