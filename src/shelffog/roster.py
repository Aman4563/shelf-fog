"""Every planner that an evaluation may run, by name.

``shop.replay`` runs nothing else, and the no-peeking tests go through this whole list, so no
planner can be measured without being tested. A setting is part of the entry: the same class with
another setting is another entry.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from shelffog.log import Planner
from shelffog.rules import Rules


@dataclass(frozen=True)
class Entry:
    """How to make a fresh planner. ``all_sales_shown`` marks a yardstick, not a real planner."""

    make: Callable[[Rules], Planner]
    all_sales_shown: bool = False


_roster: dict[str, Entry] = {}

ROSTER: Mapping[str, Entry] = MappingProxyType(_roster)
