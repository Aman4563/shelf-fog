"""When a planner learns anew. All sales here are made up."""

from dataclasses import replace

import numpy as np
import pytest
from support.build import demand, open_log, recorded
from support.planners import SETTINGS

from shelffog.level import WEEKLY, FixedLevel
from shelffog.log import ShopLog
from shelffog.monitor import (
    CENSORED,
    EMPTY,
    FALSE_ALARMS,
    IN_STOCK,
    SALES,
    Alarm,
    EmptyShare,
    Watch,
)
from shelffog.planner import LevelPlanner
from shelffog.repair import History
from shelffog.roster import entries
from shelffog.rules import VN2, Stock
from shelffog.shop import Shop
from shelffog.trigger import Calendar, Refits, Trigger

NOTHING = np.zeros((1, 0))
FIRST_YEAR = [0, 13, 26, 39, 52]


def a_shop(wanted: np.ndarray, units: int) -> Shop:
    """One that begins with so many units on the shelf and in each delivery on its way."""
    size = len(wanted)
    return Shop(demand(wanted), VN2, Stock(np.full((size, 1), units), np.full((size, 2), units)))


LOG = open_log(a_shop(np.ones((1, 1), np.int64), 0))


class Scripted(Watch):
    """Says how many alarms went off on each morning, and that so many rows are watched."""

    def __init__(self, alarms: dict[int, int], rows: int) -> None:
        super().__init__([EmptyShare(3, 0.3)], {EMPTY: (None, 5.0)})
        self.script, self.rows, self.asked = alarms, rows, -1

    def look(self, log: ShopLog, issued: np.ndarray) -> list[Alarm]:
        self.asked += 1
        return [Alarm(i, "demand_fell", self.asked) for i in range(self.script.get(self.asked, 0))]


def mornings(refits: Refits, weeks: int = 105) -> list[int]:
    return [asked for asked in range(weeks) if refits.due(LOG, NOTHING, asked)]


def test_the_usual_calendar_is_every_13_weeks() -> None:
    assert mornings(Calendar(13)) == [*FIRST_YEAR, 65, 78, 91, 104]


def test_every_way_keeps_to_the_usual_calendar_for_a_year() -> None:
    """So they start from the same planner and the same stock, and differ in nothing else."""
    ways: list[Refits] = [Calendar(4), *(Calendar(13, shift) for shift in range(13))]
    ways += [Trigger(Scripted(dict.fromkeys(range(53), 50), 599), weeks) for weeks in (13, 0)]
    for way in ways:
        assert [asked for asked in mornings(way) if asked <= 52] == FIRST_YEAR


def test_a_calendar_of_four_weeks() -> None:
    assert mornings(Calendar(4)) == [*FIRST_YEAR, *range(56, 105, 4)]


def test_a_shifted_calendar_refits_as_often_on_other_dates() -> None:
    assert mornings(Calendar(13, 1)) == [*FIRST_YEAR, 53, 66, 79, 92]
    assert mornings(Calendar(13, 12)) == [*FIRST_YEAR, 64, 77, 90, 103]
    ways = [mornings(Calendar(13, shift)) for shift in range(13)]
    assert {len(way) for way in ways} == {9}
    assert len({way[5] for way in ways}) == 13


@pytest.mark.parametrize(("every", "shift"), [(0, 0), (13, 13), (4, -1)])
def test_a_calendar_that_makes_no_sense(every: int, shift: int) -> None:
    with pytest.raises(ValueError, match="calendar"):
        Calendar(every, shift)


def test_a_refit_needs_as_many_alarms_as_13_quiet_weeks_bring() -> None:
    """With 599 rows, 5 false alarms in 100 rows and a year are 7.5 in a quarter of a year."""
    assert pytest.approx(7.4875) == FALSE_ALARMS * 599 / 4
    assert mornings(Trigger(Scripted({60: 7}, 599), 13)) == FIRST_YEAR
    assert mornings(Trigger(Scripted({60: 8}, 599), 13)) == [*FIRST_YEAR, 60]
    # They may come in one by one.
    single = dict.fromkeys(range(60, 68), 1)
    assert mornings(Trigger(Scripted(single, 599), 13)) == [*FIRST_YEAR, 67]
    # A smaller shop needs fewer, but always one.
    assert mornings(Trigger(Scripted({60: 2, 70: 1}, 200), 13)) == [*FIRST_YEAR, 70]
    assert mornings(Trigger(Scripted({}, 1), 13)) == FIRST_YEAR


def test_only_alarms_since_the_last_refit_count() -> None:
    # Those of the first year led to the refit of week 52, or came too early to matter.
    assert mornings(Trigger(Scripted({40: 30, 52: 30, 60: 7}, 599), 13)) == FIRST_YEAR
    assert mornings(Trigger(Scripted({60: 100, 61: 7, 99: 1}, 599), 13)) == [*FIRST_YEAR, 60, 99]


def test_at_every_alarm() -> None:
    assert mornings(Trigger(Scripted({30: 1, 60: 1, 61: 3}, 599), 0)) == [*FIRST_YEAR, 60, 61]


def test_a_trigger_keeps_the_alarms_it_saw() -> None:
    trigger = Trigger(Scripted({20: 1, 60: 2}, 599), 13)
    mornings(trigger)
    assert [(alarm.row, alarm.since) for alarm in trigger.alarms] == [(0, 20), (0, 60), (1, 60)]


# In a planner.


class Learns:
    """Forecasts 3 units and notes when it learns."""

    def __init__(self) -> None:
        self.learned: list[int] = []

    def fit(self, history: History, t: int) -> None:
        self.learned.append(t)

    def total(self, history: History, t: int, periods: int) -> np.ndarray:
        return np.full(len(history.rows), 3.0)


@pytest.mark.parametrize(
    ("refits", "weeks"),
    [
        (None, [0, 13, 26, 39, 52, 65]),
        (Calendar(4), [*FIRST_YEAR, 56, 60, 64, 68]),
        (Trigger(Scripted({58: 1}, 1), 13), [*FIRST_YEAR, 58]),
    ],
)
def test_a_planner_learns_when_it_is_due(refits: Refits | None, weeks: list[int]) -> None:
    learner, past = Learns(), np.ones((1, 5), np.int64)
    planner = LevelPlanner(learner, "none", FixedLevel(), VN2, WEEKLY, 1.0, refits=refits)
    shop = a_shop(np.ones((1, 70), np.int64), 1)
    play(planner, shop, open_log(shop, recorded(past)))
    assert planner.refitted == weeks
    assert learner.learned == [5 + week for week in weeks]


def play(planner: LevelPlanner, shop: Shop, log: ShopLog) -> None:
    while shop.periods_left:
        order = planner.order(log, log.now)
        log = log.append(order, shop.step(order), shop.stock, shop.open_now)


def test_alarms_lead_to_a_refit_in_a_shop() -> None:
    """Everybody wants three times as much from week 54 on. The trigger doesn't wait for week 65."""
    rng = np.random.default_rng(1)
    wanted = rng.poisson(rng.uniform(3, 9, (40, 1)), (40, 90))
    wanted[:, 54:] = rng.poisson(3 * wanted[:, :54].mean(axis=1, keepdims=True), (40, 36))
    # Levels that no row reaches as long as nothing changes.
    far = {SALES: (-6.0, 6.0), IN_STOCK: (-6.0, 6.0), EMPTY: (None, 6.0), CENSORED: (-6.0, 6.0)}
    alarms = {"trees": replace(SETTINGS.alarms["trees"], together=far)}
    made = dict(entries(replace(SETTINGS, alarms=alarms)))
    planners = []
    for name in ("trees/floor/share/from-1.0", "trees/floor/share/from-1.0/on-alarms"):
        planner, shop = made[name].make(VN2), a_shop(wanted, 6)
        assert isinstance(planner, LevelPlanner)
        play(planner, shop, open_log(shop))
        planners.append(planner)
    usual, early = planners
    assert usual.refitted == [*FIRST_YEAR, 65, 78]
    assert early.refitted[:5] == FIRST_YEAR and 54 < early.refitted[5] < 65
    # A shop that sells out can't see how much more is wanted, and the alarms say so.
    assert isinstance(early.refits, Trigger)
    later = [alarm for alarm in early.refits.alarms if alarm.since > 54]
    assert later[0].since == early.refitted[5]
    assert sum(alarm.kind == "shelf_hides" for alarm in later) > len(later) / 2
