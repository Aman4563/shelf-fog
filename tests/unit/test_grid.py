"""The grid can stop and go on, and gives the same files in one go or in parts."""

import hashlib
import json
from pathlib import Path

import pytest
from support.fresh import run_apart
from support.studies import made_up, short_run, use_test_settings

from eval.arms import Cell, MissingLevel, read_cells
from eval.grid import plan, run_all
from eval.periods import VALIDATE
from shelffog.level import LEVELS
from shelffog.roster import ROSTER

NAMES = [
    "average/floor/share",
    "tsb/drop/replay",
    "trees/none/share",
    "YARDSTICK average/all-sales/replay",
]
TODO = [
    (f"cell-{i}", short_run(name, lost))
    for i, (name, lost) in enumerate(zip(NAMES, (10, 4, 2, 10), strict=True))
]


def part_of_the_grid(folder: str, numbers: list[int]) -> list[str]:
    """For a new process. Returns what was done, not what was there."""
    done: list[str] = []
    with pytest.MonkeyPatch.context() as patch:
        use_test_settings(patch)
        patch.setattr("eval.measure.commit", lambda: "made-up")
        run_all([TODO[i] for i in numbers], lambda name: made_up(), Path(folder), say=done.append)
    return [line.rpartition(" ")[2] for line in done]


def contents(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_in_one_go_or_in_parts_the_files_are_the_same(tmp_path: Path) -> None:
    whole, split = tmp_path / "whole", tmp_path / "split"
    assert run_apart(part_of_the_grid, str(whole), [0, 1, 2, 3]) == [f"cell-{i}" for i in range(4)]
    # Another order, a process each, and one cell asked for twice.
    assert run_apart(part_of_the_grid, str(split), [3, 1]) == ["cell-3", "cell-1"]
    assert run_apart(part_of_the_grid, str(split), [0, 1, 2, 3]) == ["cell-0", "cell-2"]
    assert contents(whole) == contents(split)
    assert len([name for name in contents(whole) if name.startswith("cell-")]) == 4


@pytest.fixture
def ready(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.measure.commit", lambda: "made-up")
    return monkeypatch


def test_each_cell_is_saved_before_the_next_one_starts(
    ready: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from eval import grid

    honest = grid.measure

    def fails_on_the_second(run, study, registry):  # type: ignore[no-untyped-def]
        if run == TODO[1][1]:
            raise KeyboardInterrupt
        return honest(run, study, registry)

    ready.setattr("eval.grid.measure", fails_on_the_second)
    with pytest.raises(KeyboardInterrupt):
        run_all(TODO, lambda name: made_up(), tmp_path)
    assert [path.name for path in tmp_path.glob("*.json")] == ["cell-0.json"]
    ready.setattr("eval.grid.measure", honest)
    done: list[str] = []
    assert run_all(TODO, lambda name: made_up(), tmp_path, say=done.append) == 0
    assert len(done) == 3


def test_a_broken_or_outdated_file_is_made_again(ready: pytest.MonkeyPatch, tmp_path: Path) -> None:
    done: list[str] = []
    todo = TODO[:1]
    run_all(todo, lambda name: made_up(), tmp_path, say=done.append)
    whole = (tmp_path / "cell-0.json").read_text()
    (tmp_path / "cell-0.json").write_text(whole[:100])
    run_all(todo, lambda name: made_up(), tmp_path, say=done.append)
    assert (tmp_path / "cell-0.json").read_text() == whole
    run_all(todo, lambda name: made_up(), tmp_path, say=done.append)
    assert len(done) == 2
    run_all(todo, lambda name: made_up(seed=8), tmp_path, say=done.append)
    assert len(done) == 3
    assert (tmp_path / "cell-0.json").read_text() != whole


def test_no_new_cell_after_the_time_is_up(ready: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert run_all(TODO, lambda name: made_up(), tmp_path, minutes=0) == 4
    assert not list(tmp_path.glob("*.json"))


def test_the_runner_never_says_what_a_cell_costs(ready: pytest.MonkeyPatch, tmp_path: Path) -> None:
    said: list[str] = []
    run_all(TODO[:1], lambda name: made_up(), tmp_path, say=said.append)
    result = json.loads((tmp_path / "cell-0.json").read_text())
    assert len(said) == 1 and said[0].endswith(" s: cell-0")
    assert str(sum(result["cost"])) not in said[0]


def test_every_version_is_in_the_registry(ready: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run_all(TODO[:2], lambda name: made_up(), tmp_path)
    versions = {json.loads(path.read_text())["version"] for path in tmp_path.glob("cell-*.json")}
    assert {path.stem for path in (tmp_path / "versions").iterdir()} == versions
    assert len(versions) == 2


# The list of cells.


def test_the_cells() -> None:
    cells = read_cells()
    main = [cell for cell in cells if cell.study == "vn2"]
    assert len(main) == 3 * 4 * 3 * 3
    assert {cell.study for cell in cells} == {"vn2", "vn2-zeros"}
    assert len({cell.key for cell in cells}) == len(cells)
    for cell in cells:
        assert cell.key.startswith("YARDSTICK.") is cell.yardstick


def test_a_cell_runs_the_planner_of_the_same_name(ready: pytest.MonkeyPatch) -> None:
    truth = {"trees": {"floor": {"10": 1.25, "4": None}}}
    assert Cell("vn2", "trees", "floor", "share", 4).planner({}) == "trees/floor/share"
    best = Cell("vn2", "trees", "floor", "truth", 10)
    assert best.planner(truth) == "YARDSTICK trees/floor/truth@1.250"
    with pytest.raises(MissingLevel, match="edge"):
        Cell("vn2", "trees", "floor", "truth", 4).planner(truth)
    with pytest.raises(MissingLevel, match="yet"):
        Cell("vn2", "trees", "floor", "truth", 2).planner(truth)
    names = {
        cell.planner({cell.forecaster: {cell.view: {str(cell.lost): LEVELS[3]}}})
        for cell in read_cells()
    }
    assert names <= set(ROSTER)


def test_a_cell_without_settings_is_refused_and_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eval.grid.ROSTER", {"average/none/replay": None})
    cells = [Cell("vn2", "average", "none", tuner, 10) for tuner in ("share", "replay", "truth")]
    todo, refused = plan(cells, {})
    assert [run.planner for _, run in todo] == ["average/none/replay"]
    assert todo[0][1].span is VALIDATE
    assert [reason.split(":")[0] for reason in refused] == [
        "vn2.average.none.share.lost-10",
        "YARDSTICK.vn2.average.none.truth.lost-10",
    ]


@pytest.mark.parametrize(
    "change",
    [
        ("views: [none]", "views: [non]"),
        ("lost: [10]", "lost: [7]"),
        ("lost: [10]", "lost: []"),
        ("tuners: [share]", "tuner: [share]"),
        ("[vn2]", "[lt]"),
    ],
)
def test_a_typo_in_the_list_is_refused(tmp_path: Path, change: tuple[str, str]) -> None:
    text = "a:\n  studies: [vn2]\n  forecasters: [tsb]\n  views: [none]\n  tuners: [share]\n"
    text += "  lost: [10]\n"
    path = tmp_path / "arms.yaml"
    path.write_text(text)
    assert read_cells(path) == [Cell("vn2", "tsb", "none", "share", 10)]
    path.write_text(text.replace(*change))
    with pytest.raises(ValueError, match=r"choice|expected"):
        read_cells(path)
