"""What a heavy run may publish. All results here are made up."""

import json
from pathlib import Path
from typing import Any

import pytest

from eval import pack
from eval.pack import (
    CLOSED,
    OPEN,
    PACKED,
    SCORED,
    Refused,
    alarms_files,
    check,
    final_files,
    grid_files,
    look_back_files,
    put,
    refits_files,
    rehearsal_files,
    rounds_files,
    tune_files,
)
from eval.rule import read_rule

CELL = {
    "stamp": "made-up",
    "study": "vn2",
    "sales": OPEN["vn2"],
    "span": "validate",
    "scored_from": "2022-04-18",
    "scored_to": "2023-04-10",
    "planner": "average/none/share/from-1.0",
    "commit": "abc",
    "cost": [10, 20],
    "lost_units": [1, 0],
    "emptied": [3, 4],
    "judged": [50, 51],
}
RUN = CELL | {"span": "tune", "scored_from": "2021-10-18", "scored_to": "2022-04-11"}


@pytest.fixture(autouse=True)
def committed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eval.pack.commit", lambda: "abc")


def save(path: Path, content: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content))
    return path


def test_a_folder_can_be_held_against_a_record_of_its_own(tmp_path: Path) -> None:
    """The manifest in a folder may have been changed together with its files."""
    save(tmp_path / "in" / "cell.json", CELL)
    put(tmp_path / "out", "grid", grid_files(tmp_path / "in"))
    record = tmp_path / "record.json"
    record.write_text((tmp_path / "out" / "manifest.json").read_text())
    assert check(tmp_path / "out", record) == check(tmp_path / "out")
    save(tmp_path / "in" / "cell.json", CELL | {"cost": [10, 21]})
    put(tmp_path / "out", "grid", grid_files(tmp_path / "in"))
    assert check(tmp_path / "out")["files"]
    with pytest.raises(Refused, match=r"cell\.json"):
        check(tmp_path / "out", record)


def test_the_open_dates_are_written_out_here_too() -> None:
    """Not taken from periods.py: a slip there must not open this lock as well."""
    from eval.periods import TUNE, VALIDATE

    early, late = {"rounds", "tune", "look-back", "alarms"}, {"grid", "refits", "rehearsal"}
    assert set(SCORED) == early | late | {"final"}
    for step in early | late:
        span = TUNE if step in early else VALIDATE
        assert SCORED[step] == (span.name, str(span.score_from), str(span.end))
    assert max(SCORED[step][2] for step in early | late) == "2023-04-10"
    assert SCORED["final"] == ("final", "2023-04-17", "2024-04-08")
    assert not set(OPEN.values()) & set(CLOSED.values())


def test_the_cells_of_a_grid_get_out_unchanged(tmp_path: Path) -> None:
    folder, out = tmp_path / "grid", tmp_path / "out"
    zeros = CELL | {"study": "vn2-zeros", "sales": OPEN["vn2-zeros"]}
    save(folder / "one.json", CELL)
    save(folder / "two.json", zeros)
    save(folder / "versions" / "abc.json", {"not": "a result"})
    put(out, "grid", grid_files(folder))
    assert sorted(path.name for path in out.iterdir()) == ["manifest.json", "one.json", "two.json"]
    assert (out / "one.json").read_bytes() == (folder / "one.json").read_bytes()
    manifest = check(out)
    assert manifest["step"] == "grid" and set(manifest["files"]) == {"one.json", "two.json"}
    for fact in ("commit", "machine", "system", "image", "run", "python", "libraries", "locks"):
        assert fact in manifest
    # The numbers are worked out from somebody's sales, and the files are open to everyone.
    assert "SupChains" in manifest["data"]["source"] and manifest["data"]["licence"] == "CC-BY-4.0"


@pytest.mark.parametrize(
    "change",
    [
        {"scored_to": "2023-04-17"},
        {"scored_from": "2023-04-17", "scored_to": "2024-04-08"},
        {"span": "test"},
        {"span": "tune", "scored_from": "2021-10-18", "scored_to": "2022-04-11"},
        {"sales": "0" * 64},
        {"sales": OPEN["vn2-zeros"]},
        {"sales": None, "study": "fresh-lt"},
        {"study": "fresh-lt"},
        {"commit": "abc-changed"},
        {"commit": "def"},
    ],
)
def test_one_result_that_may_not_get_out_stops_them_all(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    save(tmp_path / "grid" / "one.json", CELL)
    save(tmp_path / "grid" / "two.json", CELL | change)
    with pytest.raises(Refused, match=r"^two\.json"):
        put(tmp_path / "out", "grid", grid_files(tmp_path / "grid"))
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("missing", ["study", "sales", "span", "scored_from", "scored_to"])
def test_a_file_that_doesnt_say_what_it_is_stays_inside(tmp_path: Path, missing: str) -> None:
    save(tmp_path / "one.json", {name: CELL[name] for name in CELL if name != missing})
    with pytest.raises(Refused, match=r"^one\.json"):
        grid_files(tmp_path)


def test_nothing_to_publish_is_refused_too(tmp_path: Path) -> None:
    with pytest.raises(Refused, match="nothing"):
        put(tmp_path / "out", "grid", grid_files(tmp_path))


def trials(folder: Path, run: dict[str, Any] = RUN) -> None:
    """Of the spread and of the rounds, which are tried at one spread."""
    trial = {name: run[name] for name in ("stamp", "study", "sales", "span")}
    trial |= {"scored_from": run["scored_from"], "scored_to": run["scored_to"]}
    for spread, error in ((0.5, 1.2), (1.0, 1.1)):
        found = trial | {"tried": {"spread": spread, "trees": {}}, "error": error}
        save(folder / "forecasts" / f"{spread}.json", found)
    for rounds, error in ((300, 2.1), (150, 2.2)):
        tried = {"rounds": rounds, "spread": 0.5, "trees": {}}
        save(folder / "forecasts" / f"{rounds}.json", trial | {"tried": tried, "error": error})


def test_the_step_for_the_rounds_publishes_them_and_the_scores_behind_them(tmp_path: Path) -> None:
    trials(tmp_path)
    settings = save(tmp_path / "settings.json", {"count_rounds": 300})
    files = rounds_files(tmp_path, settings)
    assert list(json.loads(files["rounds.json"]).items()) == [("150", 2.2), ("300", 2.1)]
    assert json.loads(files["settings.json"]) == {"count_rounds": 300}
    assert set(files) == {"rounds.json", "settings.json"}
    trials(tmp_path, CELL)
    with pytest.raises(Refused, match="2023-04-10"):
        rounds_files(tmp_path, settings)


def chosen(folder: Path, run: dict[str, Any] = RUN) -> dict[str, str]:
    trials(folder)
    save(folder / "levels" / "a.json", run)
    settings = save(folder / "settings.json", {"window": 13, "spread": 1.0})
    truth = save(folder / "truth.json", {"average": {"none": {"10": 1.5}}})
    return tune_files(folder, settings, truth)


def test_a_tuning_run_publishes_what_was_chosen_and_the_totals_behind_it(tmp_path: Path) -> None:
    files = {name: json.loads(text) for name, text in chosen(tmp_path).items()}
    assert files == {
        "settings.json": {"window": 13, "spread": 1.0},
        "truth.json": {"average": {"none": {"10": 1.5}}},
        "spreads.json": {"0.5": 1.2, "1.0": 1.1},
        "levels.json": {
            "average/none/share/from-1.0": {
                "cost": 30,
                "lost_units": 1,
                "emptied": 7,
                "judged": 101,
            }
        },
    }


def test_a_tuning_run_publishes_nothing_about_a_later_year(tmp_path: Path) -> None:
    with pytest.raises(Refused, match=r"^a\.json"):
        chosen(tmp_path, CELL)


LEVELS = {name: RUN[name] for name in ("study", "sales", "span", "scored_from", "scored_to")}


def test_the_step_for_the_alarms_publishes_their_levels_and_how_they_were_found(
    tmp_path: Path,
) -> None:
    settings = save(tmp_path / "settings.json", {"alarms": {"trees": 1}})
    folder = tmp_path / "alarms"
    save(folder / "alarms.json", LEVELS | {"found": 2})
    files = alarms_files(folder, settings)
    assert set(files) == {"alarms.json", "settings.json"}
    assert json.loads(files["settings.json"]) == {"alarms": {"trees": 1}}
    assert json.loads(files["alarms.json"])["found"] == 2
    # Levels from the comparing year would know its answer.
    save(folder / "alarms.json", LEVELS | {"span": "validate", "scored_to": "2023-04-10"})
    with pytest.raises(Refused, match=r"^alarms\.json"):
        alarms_files(folder, settings)
    with pytest.raises(Refused, match="nothing"):
        alarms_files(tmp_path / "empty", settings)


def test_the_step_for_the_look_back_publishes_trials_on_the_tuning_year_only(
    tmp_path: Path,
) -> None:
    save(tmp_path / "look-back.json", LEVELS | {"tuning_year": [1]})
    (name,) = files = look_back_files(tmp_path)
    assert name == "look-back.json" and json.loads(files[name])["tuning_year"] == [1]
    save(tmp_path / "look-back.json", LEVELS | {"span": "validate", "scored_to": "2023-04-10"})
    with pytest.raises(Refused, match=r"^look-back\.json"):
        look_back_files(tmp_path)
    with pytest.raises(Refused, match="nothing"):
        look_back_files(tmp_path / "empty")


SIMULATED = {name: CELL[name] for name in CELL if name not in ("planner", "cost")} | {
    "what": "SIMULATED: made-up",
    "change": {"kind": "thinned", "draw": 1, "week": 60, "sales": "other"},
}


def test_the_step_for_the_refits_publishes_both_kinds_of_results(tmp_path: Path) -> None:
    save(tmp_path / "trees.json", CELL | {"what": "planner"})
    save(tmp_path / "SIMULATED.thinned.draw-001.json", SIMULATED)
    assert set(refits_files(tmp_path)) == {"trees.json", "SIMULATED.thinned.draw-001.json"}


@pytest.mark.parametrize(
    ("name", "result", "why"),
    [
        # A simulated result must say so, in its name and inside, or it could pass for a real one.
        ("trees.json", SIMULATED, "SIMULATED"),
        ("SIMULATED.one.json", CELL | {"what": "planner"}, "SIMULATED"),
        ("SIMULATED.one.json", SIMULATED | {"sales": "changed"}, "open sales"),
        ("SIMULATED.one.json", SIMULATED | {"scored_to": "2023-04-17"}, "2023-04-17"),
        ("SIMULATED.one.json", SIMULATED | {"commit": "def"}, "commit"),
        ("trees.json", RUN | {"what": "planner"}, "tune"),
    ],
)
def test_a_refit_result_that_may_not_get_out(
    tmp_path: Path, name: str, result: dict[str, Any], why: str
) -> None:
    save(tmp_path / name, result)
    with pytest.raises(Refused, match=why):
        refits_files(tmp_path)


LATER = CELL | {
    "sales": CLOSED["vn2"],
    "span": "final",
    "scored_from": "2023-04-17",
    "scored_to": "2024-04-08",
}


@pytest.mark.parametrize("step", [step for step in SCORED if step != "final"])
def test_no_other_step_lets_out_a_result_of_the_final_test(step: str, tmp_path: Path) -> None:
    """Neither as it is, nor if only its sales or only its weeks look like the open ones."""
    for change in ({}, {"sales": OPEN["vn2"]}, {n: CELL[n] for n in ("scored_from", "scored_to")}):
        assert pack.refusal(LATER | change, step)
    assert PACKED[step] is not final_files
    assert pack.refusal(LATER, "final") is None


def through_the_door(folder: Path, step: str) -> None:
    """Every run that the rule asks for, made up."""
    rule = read_rule()
    for cell in rule.cells():
        known = {"rehearsal": OPEN, "final": CLOSED}[step][cell.study]
        result = (LATER if step == "final" else CELL) | {"study": cell.study, "sales": known}
        save(folder / f"{cell.key}.json", result | {"door": {"kind": step, "rule": rule.sha}})


STEPS = {"rehearsal": rehearsal_files, "final": final_files}


@pytest.mark.parametrize("step", STEPS)
def test_the_final_test_gets_out_whole_or_not_at_all(step: str, tmp_path: Path) -> None:
    through_the_door(tmp_path, step)
    name = "vn2.trees.floor.replay.from-2.0.late-9.json"
    whole = json.loads((tmp_path / name).read_text())
    assert len(STEPS[step](tmp_path)) == len(read_rule().cells())
    (other,) = set(STEPS) - {step}
    with pytest.raises(Refused, match="stays inside: it was "):
        STEPS[other](tmp_path)
    for door in ({}, {"kind": other}, {"rule": "another"}):
        changed = whole | {"door": whole["door"] | door if door else {}}
        save(tmp_path / name, changed)
        with pytest.raises(Refused, match=f"{name} stays inside: it didn't come through the door"):
            STEPS[step](tmp_path)
    save(tmp_path / name, whole)
    save(tmp_path / "one-more.json", whole)
    with pytest.raises(
        Refused, match=r"1 runs are missing or too many, one of them one-more\.json"
    ):
        STEPS[step](tmp_path)
    (tmp_path / "one-more.json").unlink()
    (tmp_path / name).unlink()
    with pytest.raises(Refused, match=f"1 runs are missing or too many, one of them {name}"):
        STEPS[step](tmp_path)


def test_a_folder_that_was_touched_after_the_run_is_noticed(tmp_path: Path) -> None:
    out = tmp_path / "out"
    save(tmp_path / "grid" / "one.json", CELL)
    save(tmp_path / "grid" / "two.json", CELL)
    put(out, "grid", grid_files(tmp_path / "grid"))
    whole = (out / "one.json").read_text()
    check(out)
    (out / "one.json").write_text(whole.replace("10", "11"))
    with pytest.raises(Refused, match=r"one\.json"):
        check(out)
    (out / "one.json").unlink()
    with pytest.raises(Refused, match=r"one\.json"):
        check(out)
    (out / "one.json").write_text(whole)
    check(out)
    (out / "three.json").write_text(whole)
    with pytest.raises(Refused, match=r"three\.json"):
        check(out)


def test_too_much_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save(tmp_path / "grid" / "one.json", CELL)
    monkeypatch.setattr(pack, "MOST_BYTES", 50)
    with pytest.raises(Refused, match="bytes"):
        put(tmp_path / "out", "grid", grid_files(tmp_path / "grid"))
    assert not (tmp_path / "out").exists()


def test_the_printout_shows_no_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Too long to be part of a run's number, which is in the printout, by chance.
    cost, lost = [7_654_321_098_765, 3_210_987_654_321], 9_876_543_210_987
    save(tmp_path / "grid" / "one.json", CELL | {"cost": cost, "lost_units": [lost, 0]})
    out = tmp_path / "out"
    monkeypatch.setattr(pack, "RESULTS", {"grid": tmp_path / "grid"})
    for words in (["grid", str(out)], ["check", str(out)]):
        monkeypatch.setattr("sys.argv", ["pack.py", *words])
        assert pack.main() == 0
    said = capsys.readouterr().out
    assert "1 file" in said
    assert not any(str(number) in said for number in (*cost, sum(cost), lost))
