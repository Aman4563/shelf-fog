"""The judge of the final test, on made-up runs. No number here comes from real sales."""

import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from support.final import PRODUCTS, ROWS, STORES, Costs, flat, made_up_runs

from eval.gate_final import (
    Gap,
    answers,
    chance,
    check,
    fixed_gap,
    gaps,
    holm,
    judged,
    p_value,
    read,
    report,
)
from eval.gate_loop import CantJudge, interval
from eval.rule import OUTCOMES, RULE, Arm, Cell, read_rule

LEARNED = replace(read_rule(), draws=4000)  # enough here, and quicker than what the rule asks for
OWN, SHOWN = "trees/none/share", "YARDSTICK trees/all-sales/share"
MIDDLE, AVERAGE = "trees/floor/share", "average/floor/share"
FASTER, REPLAY = "trees/floor/share/every-4", "trees/floor/replay"
Runs = dict[Cell, dict[str, Any]]


def runs(cost: Costs, **door: Any) -> Runs:
    return made_up_runs(LEARNED, cost, **door)


def outcomes(cost: Costs) -> list[str]:
    return [answer.outcome for answer in answers(runs(cost), LEARNED)]


def but(costs: Costs, changes: Callable[[Cell], bool], to: int) -> Costs:
    """The same costs, but others in the runs that ``changes`` picks."""
    return lambda cell: [to] * ROWS if changes(cell) else costs(cell)


# What is worked out.


def test_five_p_values_by_hand() -> None:
    """Holm's method: times 5, 4, 3, 2 and 1, and never less than the one before."""
    given = [0.005, 0.011, 0.02, 0.04, 0.3]
    wanted = [0.025, 0.044, 0.06, 0.08, 0.3]
    assert holm(given) == pytest.approx(wanted)
    for order in ([4, 2, 0, 3, 1], [1, 0, 4, 3, 2], [3, 4, 1, 2, 0]):
        found = holm([given[i] for i in order])
        assert found == pytest.approx([wanted[i] for i in order])


def test_a_later_p_value_never_ends_up_smaller_and_none_above_one() -> None:
    assert holm([0.01, 0.011, 0.012]) == pytest.approx([0.03, 0.03, 0.03])
    assert holm([0.02, 0.9, 0.9]) == pytest.approx([0.06, 1, 1])
    assert holm([0.4, 0.4]) == pytest.approx([0.8, 0.8])


@pytest.mark.parametrize(
    ("below", "zero", "above", "wanted"),
    [(0, 0, 99, 2 / 100), (99, 0, 0, 2 / 100), (1, 0, 98, 4 / 100), (3, 2, 94, 12 / 100)],
)
def test_p_counts_both_sides_and_one_draw_more(
    below: int, zero: int, above: int, wanted: float
) -> None:
    shares = np.array([-1.0] * below + [0.0] * zero + [1.0] * above)
    assert p_value(shares) == pytest.approx(wanted)


def test_p_is_never_above_one() -> None:
    assert p_value(np.array([-1.0, 0.0, 1.0])) == p_value(np.zeros(9)) == 1


def noisy(seed: int, size: float = 200) -> Costs:
    """Rows of one product have something in common, and so have those of one store."""

    def cost(cell: Cell) -> Any:
        rng = np.random.default_rng([seed, len(str(cell.arm)), int(4 * cell.level), cell.weeks])
        products, stores = rng.normal(0, size, 20), rng.normal(0, size, 6)
        rows = 2000 + products[PRODUCTS] + stores[STORES] + rng.normal(0, 50, ROWS)
        return rows.round().astype(int)

    return cost


def test_the_intervals_are_those_of_the_judges_before() -> None:
    """Costs are added up over the calendars first. Whole products are drawn, and whole stores."""
    found = runs(noisy(1))
    for one in gaps(found, LEARNED, LEARNED.questions[0]):
        cells = [
            [found[Cell("vn2", Arm.read(name), one.level, weeks)]["cost"] for weeks in (0, 3, 6, 9)]
            for name in ("trees/none/share", "trees/all-sales/share")
        ]
        mine, its = (np.sum(costs, axis=0) for costs in cells)
        for kind, clusters in (("product", PRODUCTS), ("store", STORES)):
            wanted, by_row = (interval(kind, mine, its, by) for by in (clusters, range(ROWS)))
            low, high = one.interval(kind)
            assert (low, high) == pytest.approx((wanted.low, wanted.high))
            assert high - low > 1.1 * (by_row.high - by_row.low)


def test_the_p_of_a_question_is_the_largest_of_its_six() -> None:
    """From one level, and only by store, it could be luck: the first store alone made the gap."""

    def cost(cell: Cell) -> Any:
        costs = np.full(ROWS, 1000)
        if str(cell.arm) == FASTER:
            costs -= 60
        if str(cell.arm) == FASTER and cell.level == 1.5:
            costs = 1000 - 360 * (np.array(STORES) == 0)
        return costs

    found = answers(runs(cost), LEARNED)[3]
    each = {
        (one.level, kind): p_value(shares)
        for one in found.gaps
        for kind, shares in one.drawn.items()
    }
    assert found.p == max(each.values()) == each[1.5, "store"] > 0.3
    assert sorted(each.values())[-2] < 0.1
    assert found.large and found.alike and not found.sure
    assert found.outcome == "not_shown"


# What is said.


@pytest.mark.parametrize(
    ("costs", "wanted"),
    [
        ({}, ["not_shown"] * 5),
        ({OWN: 1100}, ["dearer", "cheaper", "not_shown", "not_shown", "not_shown"]),
        ({OWN: 900}, ["cheaper", "dearer", "not_shown", "not_shown", "not_shown"]),
        ({SHOWN: 900}, ["dearer", "not_shown", "not_shown", "not_shown", "not_shown"]),
        ({AVERAGE: 1100}, ["not_shown", "not_shown", "cheaper", "not_shown", "not_shown"]),
        ({AVERAGE: 900}, ["not_shown", "not_shown", "dearer", "not_shown", "not_shown"]),
        ({FASTER: 900}, ["not_shown", "not_shown", "not_shown", "cheaper", "not_shown"]),
        ({REPLAY: 1100}, ["not_shown", "not_shown", "not_shown", "not_shown", "dearer"]),
        ({MIDDLE: 1100}, ["not_shown", "dearer", "dearer", "cheaper", "cheaper"]),
    ],
)
def test_each_question_asks_what_its_first_planner_costs(
    costs: dict[str, float], wanted: list[str]
) -> None:
    assert outcomes(flat(costs)) == wanted


def test_three_percent_counts_and_a_bit_less_does_not() -> None:
    assert outcomes(flat({REPLAY: 1030}))[4] == "dearer"
    assert outcomes(flat({REPLAY: 1029}))[4] == "not_shown"
    assert outcomes(flat({REPLAY: 970}))[4] == "cheaper"
    assert outcomes(flat({REPLAY: 971}))[4] == "not_shown"
    # 2.975% is printed as 3.0%, but it is less.
    for usual, last in ((1030, 1029), (970, 971)):
        cost = but(
            flat({REPLAY: usual}), lambda cell: str(cell.arm) == REPLAY and cell.weeks == 9, last
        )
        assert outcomes(cost)[4] == "not_shown"
    # Not from every level.
    less = but(flat({REPLAY: 1200}), lambda cell: (str(cell.arm), cell.level) == (REPLAY, 2), 1029)
    assert outcomes(less)[4] == "not_shown"


def test_one_calendar_of_twelve_that_says_otherwise_is_enough() -> None:
    dearer = flat({FASTER: 1100})
    assert outcomes(dearer)[3] == "dearer"
    for level, weeks, cost in ((1, 9, 999), (1.5, 0, 1000), (2, 3, 990)):
        picked = Cell("vn2", Arm.read(FASTER), level, weeks)
        found = answers(runs(but(dearer, picked.__eq__, cost)), LEARNED)[3]
        assert found.sure and found.large and not found.alike
        assert found.signs == (11, 0 if cost == 1000 else 1) and found.outcome == "not_shown"


def test_both_planners_of_a_pair_are_on_the_same_calendar() -> None:
    """What only the calendar makes dear is no difference between them."""

    def cost(cell: Cell) -> Any:
        return [1000 + 37 * cell.weeks] * ROWS

    for answer in answers(runs(cost), LEARNED):
        assert answer.signs == (0, 0)
        assert all(
            one.by_calendar == [(0, 60 * (1000 + 37 * k)) for k in (0, 3, 6, 9)]
            for one in answer.gaps
        )


def test_every_calendar_counts_once() -> None:
    """One of the four costs 1,000 more a row. That is 250 more on average, whichever it is."""
    for weeks in (0, 3, 6, 9):
        cost = but(flat({}), lambda cell, k=weeks: (str(cell.arm), cell.weeks) == (REPLAY, k), 2000)
        for one in answers(runs(cost), LEARNED)[4].gaps:
            assert one.share == pytest.approx(0.25)
            assert one.costs == (60 * 5000, 60 * 4000)


def test_five_questions_are_held_together_and_nothing_beside_them() -> None:
    """The average's own answers were seen before. However clear they are, they change nothing."""
    usual = flat({REPLAY: 1040})
    seen = flat({REPLAY: 1040, "average/none/share": 5000, "trees/none/adaptive": 9000})
    before, after = (answers(runs(cost), LEARNED) for cost in (usual, seen))
    assert len(before) == len(after) == 5
    assert [one.held for one in before] == [one.held for one in after]
    assert before[4].held == pytest.approx(5 * before[4].p) == pytest.approx(5 * 2 / 4001)


def costs_apart(one: int, base: int, lost: tuple[int, int]) -> Gap:
    rows = np.ones((4, ROWS), dtype=int)
    return Gap(1.0, one * rows, base * rows, lost, {"product": PRODUCTS, "store": STORES}, LEARNED)


def test_extra_cost_is_holding_cost_or_lost_sales() -> None:
    one = costs_apart(1100, 1000, (900, 500))
    assert (one.more, one.lost_sales, one.holding) == (24000, 4000, 20000)
    assert one.mostly_holding and not costs_apart(1100, 1000, (2000, 500)).mostly_holding


CAUSES = {
    "ordering_too_much": "holding cost (from level 1.5): these trees kept more stock.",
    "hidden_demand": "So not seeing hidden demand cost money there too",
    "swinging_tuner": "So no cause is shown: it may be the tuner, which keeps moving the level.",
    "none_named": "No cause is named, because no extra cost is claimed.",
}


@pytest.mark.parametrize("cause", CAUSES)
def test_the_cause_as_the_method_finds_it(cause: str) -> None:
    fixed = 1100 if cause in ("hidden_demand", "none_named") else 1000
    costs = {OWN: 1000 if cause == "none_named" else 1100, "YARDSTICK trees/none/truth": fixed}
    found = runs(flat(costs))
    for cell, result in found.items():
        mostly_held = cause == "ordering_too_much" and cell.level == 1.5
        if str(cell.arm) == OWN and not mostly_held:  # 10 units a row are the whole difference
            result["lost_units"] = [50] * ROWS
    text = report(found, LEARNED)
    assert CAUSES[cause] in " ".join(text.split())
    assert sum(words in " ".join(text.split()) for words in CAUSES.values()) == 1


@pytest.mark.parametrize(("luck", "member"), [("product", PRODUCTS), ("store", STORES)])
def test_one_interval_above_zero_shows_nothing_at_fixed_levels(
    luck: str, member: list[int]
) -> None:
    """One store alone, or one product, made the extra cost there, so it may be luck by that."""

    def cost(cell: Cell) -> Any:
        if str(cell.arm) == "YARDSTICK trees/none/truth":
            return 1000 + 900 * (np.array(member) == 0)
        return [1100 if str(cell.arm) == OWN else 1000] * ROWS

    found = runs(cost)
    for cell, result in found.items():
        if str(cell.arm) == OWN:
            result["lost_units"] = [50] * ROWS
    fixed = fixed_gap(found, LEARNED)
    assert [kind for kind in ("product", "store") if fixed.interval(kind)[0] <= 0] == [luck]
    assert CAUSES["swinging_tuner"] in " ".join(report(found, LEARNED).split())


def test_the_cause_is_asked_at_the_two_fixed_levels() -> None:
    found = fixed_gap(runs(flat({"YARDSTICK trees/none/truth": 1500})), LEARNED)
    assert found.share == pytest.approx(0.5) and found.level == 1.375


def measured(noise: Any, *calendars: int) -> Any:
    """7% from every level, with this noise in both kinds of draws, and on each calendar so many."""
    drawn = {kind: 0.07 + noise for kind in ("product", "store")}
    by_calendar = [(share, 100) for share in calendars or (7, 7, 7, 7)]
    return [SimpleNamespace(drawn=drawn, share=0.07, by_calendar=by_calendar)] * 3


def test_how_often_a_true_difference_would_be_claimed() -> None:
    """Noise of 1% on whole products from every level, by hand with the normal distribution."""
    some = measured(np.random.default_rng(5).normal(0, 0.01, 40_000))
    for true, wanted in ((3, 0.5), (4, 0.841), (5, 0.977), (10, 1.0)):
        for sign in (1, -1):
            found = chance(some, sign * true / 100, 0.05, 0.03)
            assert found == pytest.approx(wanted, abs=0.01)
    # At 1% an interval reaches 2.58 of these to each side, which is less than 3%.
    assert chance(some, 0.04, 0.01, 0.03) == pytest.approx(0.841, abs=0.01)
    assert chance(some, 0.02, 0.05, 0.0) == pytest.approx(0.516, abs=0.02)


def test_that_chance_is_another_one_for_a_cheaper_planner() -> None:
    """An exponential noise of 2% reaches 2 points down and far up.

    So 5% more is always measured above 3%, and the interval ends before zero. For 5% less, the
    interval reaches 5.38 points towards zero. Fewer than 0.38 points less are measured in
    1 - exp(-0.81) of all years.
    """
    some = measured(np.random.default_rng(6).exponential(0.02, 40_000) - 0.02)
    assert chance(some, 0.05, 0.05, 0.03) == 1
    assert chance(some, -0.05, 0.05, 0.03) == pytest.approx(0.555, abs=0.01)


def test_that_chance_needs_one_sign_on_all_calendars() -> None:
    """One calendar lies 6 points below the others' mean of 7%, which 5% more must make up for."""
    noise = np.random.default_rng(7).normal(0, 0.01, 40_000)
    some = measured(noise, 1, 9, 9, 9)
    assert chance(some, 0.05, 0.05, 0.03) == pytest.approx(0.159, abs=0.01)
    assert chance(some, -0.05, 0.05, 0.03) == pytest.approx(0.977, abs=0.01)


# What is refused.


def test_all_runs_of_a_test_pass() -> None:
    check(runs(flat({})), LEARNED)


def broken(change: Callable[[dict[str, Any]], None], name: str, weeks: int = 0) -> Runs:
    found = runs(flat({}))
    change(found[Cell("vn2", Arm.read(name), 1.5, weeks)])
    return found


@pytest.mark.parametrize(
    ("what", "value"),
    [
        ("planner", "trees/floor/share/from-1.0"),
        ("study", "vn2-zeros"),
        ("sales", "other"),
        ("span", "validate"),
        ("scored_to", "2023-04-10"),
        ("lost_sale", 5),
        ("commit", "other"),
        ("code", "other"),
        ("machine", "other"),
        ("libraries", {"numpy": "2"}),
        ("rows", ["another row"] * ROWS),
        ("stores", [0] * ROWS),
        ("opened", [False] * ROWS),
        ("all_sales_shown", True),
        ("truth_tuned", True),
        ("refits", [0, 13, 26, 39, 52]),
        ("door", {"rule": LEARNED.sha, "kind": "final", "digest": LEARNED.digest}),
    ],
)
def test_one_run_that_is_something_else_is_refused(what: str, value: object) -> None:
    found = broken(lambda result: result.update({what: value}), MIDDLE)
    with pytest.raises(CantJudge, match=f"vn2.trees.floor.share.from-1.5 .* in: .*{what}"):
        check(found, LEARNED)


@pytest.mark.parametrize(("name", "weeks"), [(MIDDLE, 3), (REPLAY, 6), (FASTER, 9)])
@pytest.mark.parametrize("what", ["tuned", "refits"])
def test_dates_that_were_left_where_they_were_are_refused(name: str, weeks: int, what: str) -> None:
    """The name says a later calendar, but the trees or the tuner kept the usual one."""
    usual = runs(flat({}))[Cell("vn2", Arm.read(name), 1.5, 0)][what]
    found = broken(lambda result: result.update({what: usual}), name, weeks)
    with pytest.raises(CantJudge, match=f"late-{weeks} is not what it should be in: {what}$"):
        check(found, LEARNED)


def test_a_calendar_that_is_there_twice_is_refused() -> None:
    found = runs(flat({}))
    one, other = (Cell("vn2", Arm.read(MIDDLE), 1.0, weeks) for weeks in (0, 6))
    found[other] = found[one]
    with pytest.raises(CantJudge, match="planner, refits, tuned"):
        check(found, LEARNED)


def test_runs_under_another_rule_or_from_changed_files_are_refused(tmp_path: Path) -> None:
    found = runs(flat({}))
    for result in found.values():
        result["commit"] = "0123456789-changed"
    with pytest.raises(CantJudge, match="in no commit"):
        check(found, LEARNED)
    copy = tmp_path / "final.yaml"
    copy.write_text(RULE.read_text().replace("The Mondays.", "The Mondays!"))
    with pytest.raises(CantJudge, match="under another rule"):
        check(runs(flat({})), read_rule(copy))
    with pytest.raises(CantJudge, match="by other code than the rule names"):
        check(runs(flat({}), digest="0" * 64), LEARNED)


# The whole step.


def saved(found: Runs, folder: Path) -> Path:
    folder.mkdir()
    for cell, result in found.items():
        (folder / f"{cell.key}.json").write_text(json.dumps(result))
    return folder


@pytest.mark.parametrize(
    "gone",
    [
        lambda cell: str(cell.arm) == REPLAY,
        lambda cell: cell.level == 1.5,
        lambda cell: cell.weeks == 9,
        lambda cell: cell.study == "vn2-zeros",
        lambda cell: cell == Cell("vn2", Arm.read(AVERAGE), 2.0, 6),
    ],
)
def test_nothing_is_said_if_a_run_is_missing(gone: Callable[[Cell], bool], tmp_path: Path) -> None:
    found = runs(flat({}))
    kept = {cell: result for cell, result in found.items() if not gone(cell)}
    with pytest.raises(CantJudge, match="no result for"):
        judged(saved(kept, tmp_path / "some"), LEARNED)
    with pytest.raises(CantJudge, match="not the runs that the rule asks for"):
        check(kept, LEARNED)


def test_what_is_read_is_what_was_saved(tmp_path: Path) -> None:
    found = runs(noisy(2))
    folder = saved(found, tmp_path / "all")
    assert read(folder, LEARNED) == found
    assert judged(folder, LEARNED) == report(found, LEARNED)


def test_a_second_run_is_shown_with_the_one_before(tmp_path: Path) -> None:
    first = saved(runs(flat({REPLAY: 1200})), tmp_path / "first")
    second = saved(runs(flat({REPLAY: 1100}), reason="the machine died"), tmp_path / "second")
    with pytest.raises(CantJudge, match="give the earlier one"):
        judged(second, LEARNED)
    both = judged(second, LEARNED, [first])
    assert "NOT THE FIRST RUN. Why it was run once more: the machine died" in both
    assert both.index("+10.0%") < both.index("AN EARLIER RUN") < both.index("+20.0%")
    alone = judged(second, LEARNED, nothing=True)
    assert alone.endswith("The earlier run left no result.")
    for earlier, nothing in (([second], False), ([], True)):
        with pytest.raises(CantJudge, match="says that it is the first one"):
            judged(first, LEARNED, earlier, nothing)


def test_the_label_comes_first_and_every_part_says_what_it_is() -> None:
    text = report(runs(noisy(3)), LEARNED)
    lines = text.split("\n")
    assert lines[0] == LEARNED.label
    parts = [line for line in lines if line[:1].isdigit()]
    assert [line.partition(".")[0] for line in parts] == [str(i + 1) for i in range(12)]
    assert all("NOT CLAIMED" in line for line in parts[4:11])
    assert not any("NOT CLAIMED" in line for line in (*parts[:4], parts[11]))
    assert "SEEN BEFORE" in parts[6]
    marked = [line for line in lines if line.strip().startswith("average") and "it picks" in line]
    assert len(marked) == 3 and all("SEEN BEFORE" in line for line in marked)
    for name in ("trees/all-sales/share", "trees/none/truth"):
        assert all(f"YARDSTICK {name}" in line for line in lines if name in line)


def test_every_verdict_is_said_in_the_words_of_the_rule() -> None:
    text = report(runs(flat({OWN: 1100, AVERAGE: 900})), LEARNED)
    for question, outcome in zip(
        LEARNED.questions, ("dearer", "cheaper", "dearer", "not_shown", "not_shown"), strict=True
    ):
        own = {name: question.says[name].partition("{")[0] for name in OUTCOMES}
        part = text[text.index(f"{question.asks} {outcome.replace('_', ' ').upper()}") :]
        assert part.split("\n")[1].strip().startswith(own[outcome])
    assert "on the sales of the year from 17 April 2023, trees that take what a sold-out" in text
    assert "cost 10.0% to 10.0% more than the same trees shown all sales." in text
    assert "+0.0%, +0.0% and +0.0% (from the levels 1, 1.5 and 2)" in text


@pytest.mark.parametrize(
    ("costs", "wanted"),
    [
        ((1200, 1050, 1100), "The trees cost 5.0% to 20.0% more than with a level"),
        ((950, 900, 800), "The trees cost 5.0% to 20.0% less than with a level"),
        ((1010, 980, 1005), "measured at +1.0%, -2.0% and +0.5% (from the levels 1, 1.5 and 2)"),
    ],
)
def test_the_numbers_of_a_sentence_stand_in_their_order(
    costs: tuple[int, int, int], wanted: str
) -> None:
    """The smallest before the largest, and all three as the levels are."""
    by_level = dict(zip((1, 1.5, 2), costs, strict=True))

    def cost(cell: Cell) -> Any:
        return [by_level[cell.level] if str(cell.arm) == REPLAY else 1000] * ROWS

    text = report(runs(cost), LEARNED)
    assert wanted in text[text.index(LEARNED.questions[4].asks) :].split("\n")[1]


def rehearsed(found: Runs) -> Runs:
    """The same runs as if the comparing year had been played: 105 weeks."""
    for result in found.values():
        result |= {"span": "validate", "scored_from": "2022-04-18", "scored_to": "2023-04-10"}
        for name in ("refits", "tuned"):
            result[name] = [week for week in result[name] if week < 105]
        result["door"] = result["door"] | {"kind": "rehearsal", "merged": False}
    return found


def test_a_rehearsal_says_that_it_is_one() -> None:
    text = report(rehearsed(runs(flat({OWN: 1100}))), LEARNED)
    assert text.startswith("REHEARSAL. It plays the comparing year once more")
    assert "nothing below is a finding" in text[:200]
    assert LEARNED.label not in text and "Commit made-up, not one of main" in text
    assert "17 April 2023" not in text and "the sales of the year from 18 April 2022" in text


def test_a_rehearsal_is_never_taken_for_the_test() -> None:
    """The dates in the results have to fit what the door says it was."""
    found = rehearsed(runs(flat({})))
    for result in found.values():
        result["door"] = result["door"] | {"kind": "final"}
    with pytest.raises(CantJudge, match="span, scored_from, scored_to"):
        check(found, LEARNED)


def test_the_numbers_beside_are_the_right_ones() -> None:
    costs = {OWN: 1500, MIDDLE: 1100, SHOWN: 1000, "trees/drop/share": 1050, AVERAGE: 1200}
    found = runs(flat(costs))
    for cell, result in found.items():
        if str(cell.arm) == OWN:
            result["forecast_error"] = [20.0] * ROWS
        if str(cell.arm) == MIDDLE:
            result["dead"] = [i < 8 for i in range(ROWS)]
        if cell.weeks == 9 and str(cell.arm) == FASTER:
            result["cost"] = [1100] * ROWS
    text = report(found, LEARNED)
    # 500 more than shown all sales without the repair, 100 more with it.
    assert "   trees, from the levels 1, 1.5 and 2: 80%, 80%, 80%" in text
    assert "it picks none, which costs +42.9% against the cheapest, drop" in text
    assert "   trees/floor/share, from the levels 1, 1.5 and 2: 8 and 1; 8 and 1; 8 and 1" in text
    assert "   trees/floor/share/every-4: at level 1 +0.0%, +0.0%, +10.0%; at level 1.5" in text


def test_the_chances_are_printed_for_both_directions() -> None:
    found, steps = runs(noisy(3, 60)), (LEARNED.error / 5, LEARNED.error)
    text = report(found, LEARNED)
    for number, answer in enumerate(answers(found, LEARNED), 1):
        for true in (3, 5, 10):
            said = [
                " to ".join(f"{chance(answer.gaps, sign * true / 100, p, 0.03):.0%}" for p in steps)
                for sign in (1, -1)
            ]
            assert (
                f"   {number}. if it is {true}%: dearer {said[0]}, cheaper {said[1]}\n"
                in f"{text}\n"
            )


def test_the_command_refuses_in_one_sentence(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    from eval import gate_final

    folder = saved(runs(flat({})), tmp_path / "all")
    monkeypatch.setattr("sys.argv", ["gate_final.py", str(folder)])
    assert gate_final.main() == 0 and capsys.readouterr().out.startswith(LEARNED.label)
    shutil.copy(folder / "vn2.trees.floor.share.from-1.0.json", tmp_path / "kept.json")
    (folder / "vn2.trees.floor.share.from-1.0.json").unlink()
    assert gate_final.main() == 2
    said = capsys.readouterr()
    assert (
        said.err == "CAN'T JUDGE: no result for vn2.trees.floor.share.from-1.0\n" and not said.out
    )
