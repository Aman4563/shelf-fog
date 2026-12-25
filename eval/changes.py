"""SIMULATED changes of demand: real sales that the computer changed from one week on.

Nobody knows when demand really changed in the sales of a shop. So to see what an alarm notices, a
change is made: from a drawn week on, each unit that was wanted stays with a chance of 70%
("thinned"), or brings another one with a chance of 30% ("raised"). That holds for all rows from
the same week on. Whatever is worked out from such sales is called SIMULATED.
"""

from dataclasses import dataclass, replace

import numpy as np

from eval.periods import VALIDATE
from eval.studies import Study

KEPT, MORE = 0.7, 0.3
KINDS = ("thinned", "raised")
# The weeks of the replay in which a change may begin. Half a year follows the last one.
MORNINGS = range(VALIDATE.scored.start, VALIDATE.periods - 26)
SEED = 20221
DRAWS = 100


@dataclass(frozen=True)
class Change:
    """Both kinds with the same ``draw`` begin in the same week."""

    kind: str
    draw: int

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"no change is called {self.kind!r}")

    @property
    def week(self) -> int:
        """The first changed week, counted from the first played one."""
        return int(np.random.default_rng([SEED, self.draw]).choice(MORNINGS))

    @property
    def key(self) -> str:
        """The name of its file."""
        return f"SIMULATED.{self.kind}.draw-{self.draw:03d}"

    def applied(self, study: Study) -> Study:
        """The sales with this change in them."""
        rng = np.random.default_rng([SEED, self.draw, KINDS.index(self.kind)])
        sold, first = study.sold.copy(), study.past(VALIDATE) + self.week
        after = sold[:, first:]
        if self.kind == "thinned":
            sold[:, first:] = rng.binomial(after, KEPT)
        else:
            sold[:, first:] = after + rng.binomial(after, MORE)
        return replace(
            study, name=f"{study.name}, SIMULATED: {self.kind}, draw {self.draw}", sold=sold
        )
