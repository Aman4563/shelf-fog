"""The rule of the final test says what was agreed on beforehand, and all of it can be run."""

import re
from datetime import date
from itertools import product
from pathlib import Path

import pytest

from eval.arms import read_truth
from eval.rule import OUTCOMES, RULE, Arm, Cell, RuleError, digest, read_rule
from shelffog.roster import LATE, ROSTER

PAGE = Path(__file__).resolve().parents[2] / "docs" / "final-test.md"
LEARNED = read_rule()
FIVE = [
    ("trees/none/share", "YARDSTICK trees/all-sales/share"),
    ("trees/floor/share", "trees/none/share"),
    ("trees/floor/share", "average/floor/share"),
    ("trees/floor/share/every-4", "trees/floor/share"),
    ("trees/floor/replay", "trees/floor/share"),
]


def pairs(questions: object) -> list[tuple[str, str]]:
    return [(str(one.arm), str(one.against)) for one in questions]  # type: ignore[attr-defined]


def test_what_is_compared_and_what_counts() -> None:
    """Written out here as well, so that no slip in the file changes the test unseen."""
    rule = LEARNED
    assert pairs(rule.questions) == FIVE
    assert (rule.played_from, rule.scored_from, rule.scored_to) == (
        date(2021, 4, 12),
        date(2023, 4, 17),
        date(2024, 4, 8),
    )
    assert (rule.starts, rule.calendars) == ((1.0, 1.5, 2.0), (0, 3, 6, 9))
    assert (rule.draws, rule.error, rule.least, rule.lost_sale) == (4000, 0.05, 3, 10)
    assert rule.label == (
        "Exploratory. Part of this year was seen while the project was designed, and no second "
        "dataset has confirmed it."
    )
    assert [one.asks for one in rule.questions] == [
        "Does believing the record cost money?",
        "Does the simple repair pay?",
        "Are trees worth it?",
        "Does learning anew every 4 weeks pay?",
        "Does tuning by a replay of the shop's own log pay?",
    ]


def test_what_is_only_printed_beside() -> None:
    """What was seen before is no answer of the five, nor is any other tuner."""
    rule = LEARNED
    assert pairs(rule.seen_before) == [
        ("average/none/share", "YARDSTICK average/all-sales/share"),
        ("average/floor/share", "average/none/share"),
    ]
    assert pairs(rule.other_tuners) == [
        (one.replace("share", tuner), two.replace("share", tuner))
        for tuner in ("replay", "adaptive")
        for one, two in FIVE[:3]
    ]
    assert pairs(rule.flagged_weeks_as_zero) == FIVE
    assert not set(pairs(rule.questions)) & set(pairs((*rule.seen_before, *rule.other_tuners)))


def test_the_fixed_levels_are_the_cheapest_of_the_tuning_year() -> None:
    truth = read_truth()
    assert {str(arm): level for arm, level in LEARNED.fixed.items()} == {
        f"YARDSTICK trees/{view}/truth": truth["trees"][view]["10"]
        for view in ("none", "all-sales")
    }


# "Not shown" is no finding that nothing is there, and must not read like one.
SAME = re.compile(
    r"no difference|makes? no|no effect|doesn't matter|as cheap as|equally|just as (well|good)|"
    r"has no cost|costs the same|costs? nothing",
    re.IGNORECASE,
)


def test_there_is_a_sentence_for_every_outcome_of_every_question() -> None:
    numbers = {"range": "3.1% to 9.9%", "each": "+1.0%, -2.0% and +0.5%", "year": "17 April 2023"}
    said = set()
    for question, outcome in product(LEARNED.questions, OUTCOMES):
        sentence = question.says[outcome].format(**numbers)
        assert sentence.startswith("Exploratory") and sentence.endswith(".")
        assert "17 April 2023" in sentence and "{" not in sentence
        # It has to be true if somebody quotes it alone.
        assert "in a simulated shop, on the sales of the year from" in sentence.lower()
        assert numbers["each" if outcome == "not_shown" else "range"] in sentence
        said.add(sentence)
    assert len(said) == 15
    for question in LEARNED.questions:
        dearer, cheaper, not_shown = (question.says[outcome] for outcome in OUTCOMES)
        assert " more than " in dearer and " less than " not in dearer
        assert " less than " in cheaper and " more than " not in cheaper
        assert "not shown" in not_shown and "That is no finding that" in not_shown
        assert not SAME.search(not_shown.replace("no finding that it costs nothing", ""))


def test_no_cause_says_more_than_was_measured() -> None:
    causes = LEARNED.causes
    assert all(len(cause) > 40 and "the cause is" not in cause for cause in causes.values())
    assert "{levels}" in causes["ordering_too_much"]
    # Where nothing is shown at fixed levels, that is no evidence against the tuner either.
    assert causes["swinging_tuner"] == (
        "At fixed order levels no extra cost is shown. So no cause is shown: it may be the tuner, "
        "which keeps moving the level."
    )


def test_every_run_that_the_judge_needs_is_there_once() -> None:
    cells = LEARNED.cells()
    keys = [cell.key for cell in cells]
    assert len(set(keys)) == len(keys) == 284
    every = (
        *LEARNED.questions,
        *LEARNED.other_tuners,
        *LEARNED.seen_before,
        *(LEARNED.flagged_weeks_as_zero),
    )
    for one, start, weeks in product(every, (1.0, 1.5, 2.0), (0, 3, 6, 9)):
        for arm in (one.arm, one.against):
            assert Cell("vn2", arm, start, weeks) in cells
    zeros = {cell for cell in cells if cell.study == "vn2-zeros"}
    assert {str(cell.arm) for cell in zeros} == {name for pair in FIVE for name in pair}
    assert len(zeros) == 6 * 3 * 4
    for name, view in product(("trees", "average"), ("none", "drop", "floor")):
        assert Cell("vn2", Arm(name, view, "share"), 1.0, 9) in cells


def test_every_run_is_in_the_roster_and_none_is_there_for_nothing() -> None:
    played = {cell.planner for cell in LEARNED.cells()}
    assert played <= set(ROSTER)
    assert all(10 in ROSTER[name].lost for name in played)
    later = {name for name in ROSTER if name.rpartition("/")[2] in LATE and "truth" not in name}
    assert later <= played


def test_a_file_is_named_after_its_run() -> None:
    floor = Arm.read("trees/floor/share/every-4")
    assert Cell("vn2", floor, 1.5, 9).key == "vn2.trees.floor.share.from-1.5.every-4-late-9"
    shown = Arm.read("trees/all-sales/share")
    assert Cell("vn2-zeros", shown, 2.0, 0).key == (
        "YARDSTICK.vn2-zeros.trees.all-sales.share.from-2.0"
    )
    fixed = Arm.read("trees/none/truth")
    assert Cell("vn2", fixed, 1.375, 3).planner == "YARDSTICK trees/none/truth@1.375/late-3"


def test_the_page_asks_the_same() -> None:
    page = PAGE.read_text(encoding="utf-8")
    plain = " ".join(page.replace("\n> ", " ").split())
    assert LEARNED.label in plain and "17 April 2023 to 8 April 2024" in plain
    rows = [line.split(" | ") for line in page.splitlines() if re.match(r"\| \d \| ", line)]
    assert [row[1] for row in rows[:5]] == [question.asks for question in LEARNED.questions]
    assert len(page.splitlines()) <= 100


def test_the_page_gives_the_numbers_of_the_rehearsal() -> None:
    printout = PAGE.with_name("results") / "rehearsal" / "judge.txt"
    behind = printout.read_text(encoding="utf-8").split("\n\n2. ")[1].split("\n\n")[0]
    measured = re.findall(r"measured ([+-][\d.]+%)", behind)
    rows = [line for line in PAGE.read_text("utf-8").splitlines() if re.match(r"\| \d \| ", line)]
    told = [row.replace("\u2212", "-").split(" | ")[4].rstrip(" |") for row in rows]
    assert told == [", ".join(measured[i : i + 3]) for i in range(0, 15, 3)]


def test_its_hash_changes_with_one_letter(tmp_path: Path) -> None:
    copy = tmp_path / "final.yaml"
    copy.write_text(RULE.read_text().replace("the trees were worth it", "the trees were worth it!"))
    assert LEARNED.sha == digest(RULE.read_bytes()) != read_rule(copy).sha


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("least: 3 ", "leats: 3 "),
        ("    against: trees/none/share\n", ""),
        ("  none_named: >-", "  nobody_named: >-"),
        ("arm: trees/floor/replay", "arm: trees/floor"),
        ("arm: trees/floor/share/every-4", "arm: trees/floor/share/every-5"),
        ("  dashboard: [trees, average]", "  dashboards: [trees, average]"),
    ],
)
def test_a_file_that_says_something_else_is_refused(old: str, new: str, tmp_path: Path) -> None:
    text = RULE.read_text()
    assert old in text
    copy = tmp_path / "final.yaml"
    copy.write_text(text.replace(old, new, 1))
    with pytest.raises(RuleError):
        read_rule(copy)
