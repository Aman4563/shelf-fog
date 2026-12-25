"""The judge of the refits, on made-up results. None of these numbers comes from real sales."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from support.planners import SETTINGS
from support.refits import DRAWS, NUMBERS, PRODUCTS, ROWS, STORES, Files, real, simulated, way_of
from support.studies import use_test_settings

from eval import changes, gate_trigger
from eval.changes import KINDS, Change
from eval.gate_loop import CantJudge, Gap, Interval
from eval.gate_trigger import beats, decide, read, report, ruled_out
from eval.measure import save_result
from eval.pack import digest
from eval.refits import key_of, real_runs
from shelffog.level import STARTS
from shelffog.monitor import Usual

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.gate_trigger.read_settings", lambda: SETTINGS)
    # Enough for made-up rows that are all alike.
    for module in ("gate_loop", "follow"):
        monkeypatch.setattr(f"eval.{module}.RESAMPLES", 200)


def set_cost(found: Files, cost: list[int], way: str, start: float) -> Files:
    """The same results, with other costs for one way from one start."""
    name = f"trees/floor/share/from-{start:.1f}/{way}"
    return found | {name: found[name] | {"cost": cost}}


def verdict(found: Files, changed: list[dict[str, Any]] | None = None) -> str:
    text = report(found, changed or simulated())
    (line,) = [line for line in text.splitlines() if line.startswith("3. ")]
    return line


def gap(share: float, product: tuple[float, float], store: tuple[float, float]) -> Gap:
    two = (Interval("product", 20, *product), Interval("store", 6, *store))
    return Gap(share, two, 0, 0, (0, 0))


def test_the_numbers_of_the_rule() -> None:
    assert (gate_trigger.NEEDED, gate_trigger.FEWEST) == (0.03, 2)
    assert STARTS == (1.0, 1.5, 2.0)


def test_both_intervals_must_lie_below_zero() -> None:
    assert beats(gap(-0.03, (-0.05, -0.01), (-0.04, -0.001)))
    assert not beats(gap(-0.029, (-0.05, -0.01), (-0.04, -0.001)))
    assert not beats(gap(-0.05, (-0.05, 0.0), (-0.04, -0.001)))
    assert not beats(gap(-0.05, (-0.05, -0.01), (-0.04, 0.001)))


def test_a_gain_is_ruled_out_only_if_both_intervals_lie_above_it() -> None:
    assert ruled_out(gap(0.01, (-0.029, 0.03), (-0.01, 0.02)))
    assert not ruled_out(gap(0.01, (-0.031, 0.03), (-0.01, 0.02)))
    assert not ruled_out(gap(0.01, (-0.01, 0.03), (-0.03, 0.02)))


GAIN, UNSURE, NOTHING = (
    gap(-0.05, (-0.08, -0.02), (-0.07, -0.03)),
    gap(-0.05, (-0.12, 0.01), (-0.07, -0.03)),
    gap(0.0, (-0.01, 0.01), (-0.01, 0.01)),
)
OFTEN = [2, 3, 4]  # refits of the trigger, from each start
FAILS = {
    "too little": gap(-0.029, (-0.04, -0.01), (-0.04, -0.01)),
    "unsure by product": UNSURE,
    "unsure by store": gap(-0.05, (-0.08, -0.02), (-0.12, 0.01)),
    "dearer": gap(0.05, (0.01, 0.09), (0.02, 0.08)),
}


@pytest.mark.parametrize("failing", FAILS)
@pytest.mark.parametrize("start", range(3))
def test_one_start_or_one_interval_alone_means_not_shown(failing: str, start: int) -> None:
    """All the others show a clear gain."""
    pairs = [GAIN, GAIN, GAIN]
    assert decide(pairs, [1, 1, 1], OFTEN).startswith("THE TRIGGER SHIPS: ")
    pairs[start] = FAILS[failing]
    said = decide(pairs, [1, 1, 1], OFTEN)
    assert said.startswith("NOTHING SHIPS AS A TRIGGER, and refits every 13 weeks are enough")
    assert "is not shown, and not ruled out either" in said
    # The starts that keep the question open are named.
    others = [f"{one:g}" for k, one in enumerate(STARTS) if k != start or failing != "dearer"]
    assert f"from {', '.join(others)} an interval reaches -3%" in said


def test_a_gain_is_ruled_out_from_every_start_or_not_at_all() -> None:
    said = decide([NOTHING, NOTHING, NOTHING], [1, 1, 1], OFTEN)
    assert said.startswith("NOTHING SHIPS AS A TRIGGER, and refits every 13 weeks are enough")
    assert "a gain of 3% is ruled out" in said and "not shown" not in said
    for start in range(3):
        pairs = [NOTHING, NOTHING, NOTHING]
        pairs[start] = UNSURE
        said = decide(pairs, [1, 1, 1], OFTEN)
        assert "is not shown, and not ruled out either" in said
        assert f"from {STARTS[start]:g} an interval reaches -3%" in said
        # The interval that decides it is named, with its lowest end.
        assert f"the lowest end is -12.0%, by product from start {STARTS[start]:g}" in said


def test_frequent_refits_stand_in_the_same_sentence() -> None:
    """``beside``: what refits every 4 weeks cost more than the trigger, from each start."""
    for pairs in ([GAIN] * 3, [NOTHING] * 3):
        for beside in ([0, 0, 0], [-5, 0, -1]):
            said = decide(pairs, beside, OFTEN)
            assert "whoever can refit often needs no alarm" in said and ". " not in said
        said = decide(pairs, [0, 3, -2], OFTEN)
        assert "cost no more than the trigger from 1, 2, and more from 1.5" in said
        assert "whoever" not in said
        said = decide(pairs, [1, 2, 3], OFTEN)
        assert "cost more than the trigger from every start" in said and "whoever" not in said


@pytest.mark.parametrize("pairs", [[GAIN] * 3, [NOTHING] * 3, [GAIN, UNSURE, NOTHING]])
@pytest.mark.parametrize("few", [0, 1])
@pytest.mark.parametrize("start", range(3))
def test_a_trigger_that_hardly_went_off_says_nothing_about_alarms(
    pairs: list[Gap], few: int, start: int
) -> None:
    """Neither that they are worth it, nor that fixed dates are enough."""
    refits = [2, 5, 9]
    refits[start] = few
    said = decide(pairs, [-1, -1, -1], refits)
    assert said.startswith(
        "THE ALARM HARDLY WENT OFF, SO THIS SAYS NOTHING ABOUT REFITTING ON ALARMS: "
    )
    assert f"from start {STARTS[start]:g} ({few})" in said
    assert "nothing ships as a trigger" in said and ". " not in said
    for claim in ("enough", "ruled out", "not shown", "needs no alarm", "SHIPS:"):
        assert claim not in said, claim


def test_every_start_that_hardly_went_off_is_named() -> None:
    said = decide([NOTHING] * 3, [1, 1, 1], [0, 4, 1])
    assert "from start 1 (0) and start 2 (1)" in said


def test_a_refit_that_comes_too_late_to_change_a_cost_does_not_count() -> None:
    """An order takes two weeks, so the last one that arrives in the year is that of week 102."""

    def with_refits(weeks: list[int]) -> Files:
        found = real({"on-alarms": 970})
        name = "trees/floor/share/from-1.5/on-alarms"
        return found | {name: found[name] | {"refits": [0, 13, 26, 39, 52, *weeks]}}

    assert "THE TRIGGER SHIPS" in verdict(with_refits([60, 102]))
    said = verdict(with_refits([60, 103, 104]))
    assert "HARDLY WENT OFF" in said and "from start 1.5 (1)" in said
    # Beside the cost stand all refits of the year.
    assert "with 3 refits against" in report(with_refits([60, 103, 104]), simulated())


def test_the_whole_way_from_the_results_to_the_verdict() -> None:
    assert "THE TRIGGER SHIPS" in verdict(real({"on-alarms": 970}))
    said = verdict(real({"on-alarms": 971}))
    assert "NOTHING SHIPS" in said and "ruled out" in said and "not shown" not in said
    for start in STARTS:
        found = set_cost(real({"on-alarms": 900}), [971] * ROWS, "on-alarms", start)
        assert "not shown, and not ruled out" in verdict(found)
    # Every 4 weeks costs the same.
    assert "whoever can refit often" in verdict(real({"on-alarms": 970, "every-4": 970}))
    assert "whoever" not in verdict(real({"on-alarms": 970, "every-4": 971}))


@pytest.mark.parametrize("clusters", [PRODUCTS, STORES], ids=["product", "store"])
def test_a_gain_that_a_few_carry_is_not_shown(clusters: list[int]) -> None:
    """It costs 5% less in all, but only because of one product, or of one store."""
    size = clusters.count(0)
    cost = [1000 - 50 * ROWS // size if one == 0 else 1000 for one in clusters]
    assert sum(cost) == 950 * ROWS
    found = real({"on-alarms": cost})
    assert "not shown, and not ruled out" in verdict(found)
    text = report(found, simulated())
    assert "   at least 3% cheaper: from 1, 1.5, 2\n" in text
    assert "   at least 3% cheaper, and surely cheaper: from none\n" in text


def test_nothing_but_the_real_costs_of_the_trigger_decides() -> None:
    found = real({"on-alarms": 970}, follows=NUMBERS)
    for name in found:
        if way_of(name).startswith("shifted") or way_of(name) == "at-every-alarm":
            found[name] = found[name] | {"cost": [10] * ROWS}
    before = verdict(found)
    assert "THE TRIGGER SHIPS" in before
    for costs in ({"on-alarms": 5000}, {"on-alarms": 10}, {"every-4": 10}):
        assert verdict(found, simulated(costs, noticed=0)) == before


def heads(text: str) -> list[str]:
    return [line for line in text.splitlines() if line[:1].isdigit()]


def test_real_and_simulated_results_never_share_a_table() -> None:
    text = report(real(), simulated())
    found = heads(text)
    assert [head[:2] for head in found] == [f"{k}." for k in range(1, 9)]
    assert ["REAL SALES" in head for head in found] == [True] * 2 + [False] + [True] * 3 + [
        False
    ] * 2
    assert ["SIMULATED" in head for head in found] == [False] * 6 + [True] * 2
    assert "VERDICT" in found[2]
    # The words stand in every line of a simulated part, so that none can be quoted without them.
    started = False
    for line in text.splitlines():
        started = started or line.startswith("7. ")
        if line.startswith("   "):
            assert line.startswith("   SIMULATED") is started, line


def test_every_cost_has_its_refits_beside_it_and_its_intervals_before_it() -> None:
    lines = report(real(), simulated()).splitlines()
    costs = [line for line in lines if "€" in line and "lost sale at" not in line]
    assert len(costs) > 20
    assert all("refits" in line for line in costs), costs
    measured = [line for line in lines if "measured" in line]
    assert len(measured) > 100
    for line in measured:
        assert " to " in line.partition("measured")[0], line
    text = "\n".join(lines)
    # Those of the scored weeks, 53 to 104.
    assert "€6,000.0 with 3 refits against €6,000.0 with 4" in text
    assert "€6,000.0 with 13 refits against €6,000.0 with 3" in text
    assert "€6,000.0 with 52 refits against €6,000.0 with 4" in text


def test_a_simulated_change_counts_the_refits_that_come_after_it() -> None:
    text = report(real(), simulated({"on-alarms": 900}))
    after = [
        sum(week > Change("thinned", draw).week for week in (60, 71, 88)) for draw in range(DRAWS)
    ]
    mean = sum(after) / DRAWS
    lines = [line for line in text.splitlines() if "SIMULATED, thinned, by alarms" in line]
    assert len(lines) == 3
    assert all(
        f"with {mean:.1f} refits against" in line and "measured -10.0%" in line for line in lines
    )


def test_what_was_noticed_is_shown_beyond_what_goes_off_anyway() -> None:
    """6 of 50 watched rows raise an alarm, and 2 of them would have without the change."""
    text = report(real(), simulated())
    line = next(line for line in text.splitlines() if "raised, trees, start 1.5, together" in line)
    assert "measured +8.0% (12.0% of the rows with the change, 4.0% without)" in line
    assert [f"by {by}" in line for by in ("draw", "product", "store")] == [True] * 3
    assert "demand rose: 24 of 24 suspicions" in line


def test_a_number_is_worth_watching_only_if_it_follows_for_every_planner() -> None:
    def conclusion(found: Files) -> str:
        lines = report(found, simulated()).splitlines()
        (line,) = [line for line in lines if "WORTH WATCHING" in line]
        return line

    assert "NO NUMBER IS SHOWN TO BE WORTH WATCHING" in conclusion(real())
    line = conclusion(real(follows=("sales", "censored")))
    assert line.strip() == "WORTH WATCHING, in no order: sales, censored"
    # For one planner, from one start, it doesn't.
    found, other = real(follows=("sales",)), real()
    name = "average/none/share/from-2.0"
    text = report(found | {name: other[name]}, simulated())
    assert "NO NUMBER IS SHOWN TO BE WORTH WATCHING" in text
    assert (
        "   sales follows the extra cost of trees/none, trees/floor, average/floor; "
        "not shown for average/none (fails from 2)" in text
    )


def test_the_plain_score_is_shown_as_a_trap_and_never_judged() -> None:
    text = report(real(follows=("score",)), simulated())
    assert "NO NUMBER IS SHOWN TO BE WORTH WATCHING" in text
    lines = [line for line in text.splitlines() if ", score, NOT JUDGED: " in line]
    assert len(lines) == 4 * 3
    for line in lines:
        assert [f"by {by}" in line for by in ("product", "store", "week")] == [True] * 3
        assert "follows" not in line
        # It looks best when the shelves are emptiest.
        said = line.partition("against the share of empty shelves by week ")[2]
        assert said.startswith("-") and "measured -0." in said
    assert "score follows" not in text and "watching, in no order: score" not in text.lower()


def test_the_alarms_of_the_year_are_counted_by_what_they_suspect() -> None:
    text = report(real(), simulated())
    assert (
        "   trees, start 1, together: 4.0 alarms per 100 rows and year "
        "(demand fell 1, demand rose 1, the shelf hides demand 0)" in text
    )


# What is read.


def saved(folder: Path, found: Files, changed: list[dict[str, Any]]) -> None:
    for name, result in found.items():
        save_result(folder / f"{key_of(name)}.json", result)
    for result in changed:
        what = result["change"]
        save_result(folder / f"{Change(what['kind'], what['draw']).key}.json", result)


def test_it_reads_what_the_runs_saved(tmp_path: Path) -> None:
    found, changed = real(), simulated()
    assert [key_of(name) for name in found] == [key for key, _ in real_runs()]
    saved(tmp_path, found, changed)
    one, two = read(tmp_path, DRAWS)
    assert one == json.loads(json.dumps(found)) and two == json.loads(json.dumps(changed))


@pytest.mark.parametrize(
    ("name", "change", "words"),
    [
        ("trees/floor/share/from-1.0", None, "no result"),
        ("trees/floor/share/from-1.0/on-alarms", {"code": "older"}, "out of date"),
        ("trees/floor/share/from-1.0/on-alarms", {"settings": {}}, "out of date"),
        ("average/floor/share/from-1.0", {"planner": "average/none/share/from-1.0"}, "out of date"),
        ("average/floor/share/from-1.0", {"commit": "made-up-changed"}, "no commit"),
        ("average/floor/share/from-1.0", {"machine": "another"}, "machine"),
        ("average/floor/share/from-1.0", {"sales": "others"}, "sales"),
        ("average/floor/share/from-1.0", {"span": "tune"}, "span"),
        ("average/floor/share/from-1.0", {"lost_sale": 20}, "lost_sale"),
        ("YARDSTICK trees/all-sales/share/from-1.0", {"all_sales_shown": False}, "something else"),
    ],
)
def test_results_that_don_t_belong_together_are_not_judged(
    tmp_path: Path, name: str, change: dict[str, Any] | None, words: str
) -> None:
    found = real()
    if change is None:
        del found[name]
    else:
        found[name] = found[name] | change
    saved(tmp_path, found, simulated())
    with pytest.raises(CantJudge, match=words):
        report(*read(tmp_path, DRAWS))


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (None, "no result"),
        ({"what": "planner"}, "SIMULATED"),
        ({"code": "older"}, "out of date"),
        ({"settings": {}}, "out of date"),
        ({"machine": "another"}, "machine"),
        ({"change": {"kind": "thinned", "draw": 1, "week": 1, "sales": "other"}}, "out of date"),
    ],
)
def test_simulated_results_are_checked_too(
    tmp_path: Path, change: dict[str, Any] | None, words: str
) -> None:
    changed = simulated()
    place = next(k for k, one in enumerate(changed) if one["change"]["draw"] == 1)
    if change is None:
        del changed[place]
    else:
        changed[place] = changed[place] | change
    saved(tmp_path, real(), changed)
    with pytest.raises(CantJudge, match=words):
        report(*read(tmp_path, DRAWS))


def code_and_levels_move_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate_trigger, "code_digest", lambda: "newer")
    levels = replace(SETTINGS.alarms["trees"], usual=Usual(0.1, 0.1))
    newer = replace(SETTINGS, alarms={name: levels for name in SETTINGS.alarms})
    for module in ("measure", "gate_trigger"):
        monkeypatch.setattr(f"eval.{module}.read_settings", lambda: newer)


@pytest.fixture
def published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Results with a record of their hashes, like the one in this repository."""
    folder, record = tmp_path / "results", tmp_path / "record.json"
    saved(folder, real(), simulated())
    hashes = {path.name: digest(path.read_text()) for path in folder.iterdir()}
    record.write_text(json.dumps({"files": hashes}))
    monkeypatch.setattr(gate_trigger, "PUBLISHED", record)
    return folder


def test_the_published_files_are_judged_after_code_and_levels_moved_on(
    published: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = report(*read(published, DRAWS))
    code_and_levels_move_on(monkeypatch)
    assert report(*read(published, DRAWS)) == before
    # A download has the manifest of its run beside the results.
    (published / "manifest.json").write_text("{}")
    assert report(*read(published, DRAWS)) == before


@pytest.mark.parametrize("slip", ["a digit", "a file more", "a record of others", "no record"])
def test_other_files_have_to_be_of_today(
    published: Path, monkeypatch: pytest.MonkeyPatch, slip: str
) -> None:
    one, record = published / f"{Change('raised', 1).key}.json", published.parent / "record.json"
    if slip == "a digit":
        text = one.read_text()
        one.write_text(text.replace("1001", "1002", 1))
        assert one.read_text() != text
    elif slip == "a file more":
        (published / "another.json").write_text("{}")
    elif slip == "a record of others":
        record.write_text(record.read_text().replace(digest(one.read_text()), digest("")))
    else:
        record.unlink()
    assert report(*read(published, DRAWS))
    code_and_levels_move_on(monkeypatch)
    with pytest.raises(CantJudge, match="out of date"):
        read(published, DRAWS)


def test_the_record_of_the_published_run_names_every_file_that_is_judged() -> None:
    record = json.loads(gate_trigger.PUBLISHED.read_text())
    judged = [key for key, _ in real_runs()]
    judged += [Change(kind, draw).key for kind in KINDS for draw in range(changes.DRAWS)]
    assert set(record["files"]) == {f"{key}.json" for key in judged}
    assert record["commit"].startswith("2f3e8a1") and record["step"] == "refits"


def test_an_empty_folder_gives_no_verdict(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "eval/gate_trigger.py"), "--results", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 2 and done.stdout == ""
    assert done.stderr.startswith("CAN'T JUDGE: ")
