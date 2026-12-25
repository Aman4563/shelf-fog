"""The door to the year of the final test. No number here comes from real sales.

Without the door every other way to that year stays shut as well. tests/unit/test_periods.py tries
spans, test_studies.py sales, test_check_wall.py imports, test_runs.py the heavy runs and
test_pack.py what they may publish.
"""

import json
import os
import pickle
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from support.final import flat, made_up_runs
from support.studies import made_up, use_test_settings

from eval import final, pack
from eval.final import (
    APART,
    BRANCHES,
    DEPENDS,
    PUBLISHED,
    WORKFLOW,
    Facts,
    Shut,
    code_digest,
    enter,
    judge,
    look,
    play,
    runs_before,
)
from eval.gate_final import judged
from eval.gate_loop import CantJudge
from eval.periods import VALIDATE, Key
from eval.rule import RULE, Rule, digest, read_rule

ROOT = Path(__file__).resolve().parents[2]
LEARNED = read_rule()
OTHER = "run 7 on runs/final-1, 2026-12-26T01:00:00Z, cancelled"
GOOD = Facts("abc", True, False, (), (), LEARNED.digest, (), True)


# What it decides.


def test_it_opens_if_nothing_speaks_against_it() -> None:
    year = enter("final", LEARNED, "", GOOD)
    span = year.span
    assert (span.name, span.play_from, span.score_from, span.end) == (
        "final",
        date(2021, 4, 12),
        date(2023, 4, 17),
        date(2024, 4, 8),
    )
    assert (span.periods, span.scored) == (157, slice(105, 157))
    assert year.door == {
        "kind": "final",
        "label": LEARNED.label,
        "rule": digest(RULE.read_bytes()),
        "door": digest((ROOT / "eval/final.py").read_bytes()),
        "digest": LEARNED.digest,
        "main": "abc",
        "merged": True,
        "reason": "",
        "earlier": [],
    }


@pytest.mark.parametrize(
    ("facts", "why"),
    [
        (replace(GOOD, merged=False), "this commit is not on main"),
        (replace(GOOD, changed=True), "changes that are in no commit"),
        (replace(GOOD, strays=("eval/numpy.py",)), r"git ignores eval/numpy\.py"),
        (replace(GOOD, strange=("eval/final.yaml",)), r"eval/final\.yaml is not the one on main"),
        (replace(GOOD, strange=("eval/final.py",)), r"eval/final\.py is not the one on main"),
        (replace(GOOD, digest="0" * 64), "another digest than that of this code, 0000"),
    ],
)
@pytest.mark.parametrize("reason", ["", "the machine died, and nobody saw a cost"])
def test_no_reason_opens_it_with_other_files(facts: Facts, why: str, reason: str) -> None:
    if reason:
        facts = replace(facts, earlier=(OTHER,))
    with pytest.raises(Shut, match=why):
        enter("final", LEARNED, reason, facts)


def test_a_second_run_takes_a_reason() -> None:
    facts = replace(GOOD, earlier=(OTHER,))
    with pytest.raises(Shut, match="it takes a reason to play"):
        enter("final", LEARNED, "", facts)
    door = enter("final", LEARNED, "the machine died, and nobody saw a cost", facts).door
    assert door["reason"] == "the machine died, and nobody saw a cost"
    assert door["earlier"] == [OTHER]


@pytest.mark.parametrize("reason", ["", "just a look"])
@pytest.mark.parametrize("earlier", [(), (OTHER,)], ids=["first", "again"])
def test_no_reason_opens_it_where_nobody_can_see_the_run(
    earlier: tuple[str, ...], reason: str
) -> None:
    """Or the year could be seen without a trace, and the next run would pass as the first."""
    with pytest.raises(Shut, match="played in public alone"):
        enter("final", LEARNED, reason, replace(GOOD, public=False, earlier=earlier))


def test_a_reason_without_an_earlier_run_is_refused() -> None:
    """Or its results would say that they are not from the only run."""
    with pytest.raises(Shut, match="no earlier run"):
        enter("final", LEARNED, "to be sure", GOOD)


@pytest.mark.parametrize("kind", ["", "Final", "validate"])
def test_it_opens_for_no_other_word(kind: str) -> None:
    with pytest.raises(Shut):
        enter(kind, LEARNED, "", GOOD)


def test_a_rehearsal_gets_no_key(capsys: pytest.CaptureFixture[str]) -> None:
    """It says what would have kept the door shut, and plays the comparing year."""
    facts = replace(GOOD, merged=False, strange=APART, earlier=(OTHER,), digest="0" * 64)
    year = enter("rehearsal", LEARNED, "", facts)
    assert year.span is VALIDATE and year.key is None and year.door["kind"] == "rehearsal"
    said = capsys.readouterr().out
    assert said.count("this would have kept the door shut: ") == 5 and OTHER in said
    assert "this commit is not on main" in said
    with pytest.raises(Shut, match="commit your changes"):
        enter("rehearsal", LEARNED, "", replace(facts, changed=True))


def test_another_process_can_play_the_year_once_the_door_is_open() -> None:
    year = pickle.loads(pickle.dumps(enter("final", LEARNED, "", GOOD)))  # noqa: S301
    shop, _ = made_up(weeks=157).open(year.span, 10, all_sales_shown=False)
    assert shop.ledger().cost.shape == (12, 0)
    assert isinstance(year.key, Key)


# What it looks at, in a small repository of its own.


def run_git(folder: Path, *words: str) -> str:
    known = {"PATH": os.environ["PATH"], "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1"}
    who = ("-c", "user.name=nobody", "-c", "user.email=nobody@example.org")
    done = subprocess.run(
        ["git", *who, *words],
        cwd=folder,
        env=known,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def put(folder: Path, name: str, text: str) -> None:
    (folder / name).parent.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


FILES = {
    "eval/final.yaml": "the rule",
    "eval/final.py": "the door",
    "eval/gate_final.py": "the judge",
    "src/shelffog/planner.py": "a planner",
    "uv.lock": "libraries",
    "data.lock": "hashes",
    ".python-version": "3.12",
    "pyproject.toml": "a project",
    ".github/workflows/runs.yml": "steps",
    ".gitignore": ".cache/\n.venv/\n",
    "README.md": "words",
}


@pytest.fixture
def main(tmp_path: Path) -> Path:
    folder = tmp_path / "main"
    folder.mkdir()
    run_git(folder, "init", "--quiet", "--initial-branch=main")
    for name, text in FILES.items():
        put(folder, name, text)
    run_git(folder, "add", "--all")
    run_git(folder, "commit", "--quiet", "--message=One")
    return folder


@pytest.fixture
def here(main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The checkout of a run on GitHub, on a branch that begins at main."""
    folder = tmp_path / "here"
    run_git(tmp_path, "clone", "--quiet", str(main), str(folder))
    run_git(folder, "switch", "--quiet", "--create", "runs/final-2")
    monkeypatch.setattr(final, "ROOT", folder)
    monkeypatch.setattr(final, "CACHE", folder / ".cache")
    monkeypatch.setenv("GITHUB_REPOSITORY", "somebody/shelf-fog")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    ref = f"somebody/shelf-fog/{WORKFLOW}@refs/heads/runs/final-2"
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", ref)
    return folder


def run_of(number: int, branch: str, conclusion: str | None = "success") -> dict[str, Any]:
    known = {"id": number, "head_branch": branch, "status": "completed", "conclusion": conclusion}
    return known | {"created_at": "2026-12-26T01:00:00Z"}


MINE = run_of(42, "runs/final-2", None)


def github(*runs: dict[str, Any], count: int | None = None) -> Callable[[str], Any]:
    """The public list of runs, in pages of 100."""

    def ask(address: str) -> Any:
        start = "https://api.github.com/repos/somebody/shelf-fog/actions/workflows/runs.yml/runs?"
        assert address.startswith(f"{start}per_page=100&page=")
        page = int(address.rpartition("=")[2])
        shown = runs[100 * (page - 1) : 100 * page]
        return {"total_count": len(runs) if count is None else count, "workflow_runs": shown}

    return ask


def test_it_finds_nothing_strange_in_a_copy_of_main(main: Path, here: Path) -> None:
    facts = look(github(MINE, run_of(3, "runs/grid-1"), run_of(4, "runs/rehearsal-1")))
    commit = run_git(main, "rev-parse", "HEAD")
    assert facts == Facts(commit, True, False, (), (), code_digest(), (), True)


def test_a_commit_that_is_not_on_main_is_noticed(main: Path, here: Path) -> None:
    """Even if it changes no file that a cost depends on, and rule and door are as on main."""
    put(here, "tests/conftest.py", "import something")
    run_git(here, "add", "--all")
    run_git(here, "commit", "--quiet", "--message=Two")
    facts = look(github(MINE))
    assert not facts.merged
    assert replace(facts, merged=True) == Facts(
        run_git(main, "rev-parse", "HEAD"), True, False, (), (), code_digest(), (), True
    )
    # Merged into main, it may run, also if main has gone on since.
    run_git(main, "pull", "--quiet", "--no-rebase", str(here), "runs/final-2")
    put(main, "README.md", "more words")
    run_git(main, "commit", "--quiet", "--all", "--message=Three")
    assert look(github(MINE)).merged


def test_a_checkout_without_history_knows_its_place_on_main(
    main: Path, here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub's machine gets the last commit alone."""
    shallow = here.with_name("shallow")
    run_git(here.parent, "clone", "--quiet", "--depth=1", main.as_uri(), str(shallow))
    monkeypatch.setattr(final, "ROOT", shallow)
    assert run_git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    assert look(github(MINE)).merged
    put(main, "README.md", "more words")
    run_git(main, "commit", "--quiet", "--all", "--message=Two")
    assert look(github(MINE)).merged
    put(shallow, "README.md", "other words")
    run_git(shallow, "commit", "--quiet", "--all", "--message=Mine")
    assert not look(github(MINE)).merged


@pytest.mark.parametrize("name", ["eval/numpy.py", "src/shelffog/__pycache__/planner.pyc", ".env"])
def test_a_stray_file_that_git_ignores_is_noticed(here: Path, name: str) -> None:
    """Python would take ``eval/numpy.py`` for the library, and git calls the tree clean."""
    (here / ".git/info/exclude").write_text("eval/numpy.py\n__pycache__/\n.env\n")
    put(here, ".venv/lib/numpy.py", "the environment")
    put(here, ".cache/vn2/sales.csv", "what was downloaded")
    assert look(github(MINE)).strays == ()
    put(here, name, "something else")
    facts = look(github(MINE))
    assert not facts.changed and len(facts.strays) == 1
    assert name.startswith(facts.strays[0])


@pytest.mark.parametrize("name", APART)
def test_one_letter_in_the_rule_or_the_door_is_noticed(main: Path, here: Path, name: str) -> None:
    put(here, name, FILES[name] + "s")
    run_git(here, "commit", "--quiet", "--all", "--message=Two")
    facts = look(github(MINE))
    assert facts.strange == (name,) and not facts.changed
    # Merged into main, it is the rule.
    put(main, name, FILES[name] + "s")
    run_git(main, "commit", "--quiet", "--all", "--message=Two")
    assert look(github(MINE)).strange == ()


@pytest.mark.parametrize("name", APART)
def test_before_they_are_on_main_nothing_is_the_rule(main: Path, here: Path, name: str) -> None:
    run_git(main, "rm", "--quiet", name)
    run_git(main, "commit", "--quiet", "--message=Two")
    assert look(github(MINE)).strange == (name,)


@pytest.mark.parametrize("name", ["src/shelffog/planner.py", "eval/new.py", "README.md"])
def test_a_change_without_a_commit_is_noticed(here: Path, name: str) -> None:
    put(here, name, "something else")
    assert look(github(MINE)).changed


@pytest.mark.parametrize("name", [name for name in FILES if name.startswith(DEPENDS)])
def test_the_digest_covers_all_that_matters_but_rule_and_door(here: Path, name: str) -> None:
    before = code_digest()
    put(here, name, FILES[name] + "s")
    assert (code_digest() == before) is (name in APART)


def test_a_new_file_changes_the_digest_and_the_readme_does_not(here: Path) -> None:
    before = code_digest()
    put(here, "README.md", "other words")
    assert code_digest() == before
    put(here, "eval/another.py", "a step")
    run_git(here, "add", "--all")
    assert code_digest() != before


def test_the_digest_can_be_checked_without_this_code(here: Path) -> None:
    """It is the hash of what sha256sum prints for these files, in git's order."""
    names = run_git(here, "ls-files", *DEPENDS).split("\n")
    assert len(names) == 9
    said = "".join(f"{digest((here / n).read_bytes())}  {n}\n" for n in names if n not in APART)
    assert code_digest() == digest(said.encode())


def test_results_that_are_there_are_noticed(main: Path, here: Path) -> None:
    put(main, f"{PUBLISHED}/manifest.json", "{}")
    run_git(main, "add", "--all")
    run_git(main, "commit", "--quiet", "--message=Results")
    assert look(github(MINE)).earlier == (f"results in {PUBLISHED}",)
    run_git(main, "reset", "--quiet", "--hard", "HEAD~1")
    assert look(github(MINE)).earlier == ()
    put(here, f"{PUBLISHED}/manifest.json", "{}")
    assert look(github(MINE)).earlier == (f"results in {PUBLISHED}",)


def test_results_on_this_machine_are_noticed(here: Path) -> None:
    put(here, ".cache/rehearsal/one.json", "{}")
    assert look(github(MINE)).earlier == ()
    put(here, ".cache/final/one.json", "{}")
    assert look(github(MINE)).earlier == ("results on this machine",)


def test_any_earlier_run_is_noticed(here: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever became of it, and also if it was started from the same branch.

    GitHub's ``startsWith`` takes capital letters for small ones, so the step runs there as well.
    """
    for one in (
        run_of(7, "runs/final-1", "cancelled"),
        run_of(7, "runs/final-2", "failure"),
        run_of(7, "runs/FINAL-1", "success"),
        run_of(7, "Runs/Final-1", "success"),
    ):
        (found,) = look(github(MINE, one)).earlier
        assert found == (
            f"run 7 on {one['head_branch']}, 2026-12-26T01:00:00Z, {one['conclusion']}"
        )
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert look(github(MINE)).earlier == ("this is attempt 2 of the same run",)


def test_an_earlier_run_on_a_later_page_is_noticed(here: Path) -> None:
    others = [run_of(100 + i, "runs/grid-1") for i in range(150)]
    assert len(runs_before(github(MINE, *others, run_of(7, "runs/final-1")))) == 1
    assert runs_before(github(MINE, *others[:99])) == []


def test_a_list_that_is_not_complete_keeps_it_shut(here: Path) -> None:
    for ask in (github(), github(run_of(3, "runs/grid-1")), github(MINE, count=2)):
        with pytest.raises(Shut, match="not complete"):
            look(ask)


@pytest.mark.parametrize(
    "ref",
    [
        "",
        f"somebody/shelf-fog/{WORKFLOW}@refs/heads/main",
        f"somebody/shelf-fog/{WORKFLOW}@refs/heads/runs/rehearsal-1",
        f"somebody/shelf-fog/{WORKFLOW}@refs/heads/runs/FINAL-1",
        "somebody/shelf-fog/.github/workflows/ci.yml@refs/heads/runs/final-1",
    ],
)
def test_a_run_elsewhere_is_not_public(
    here: Path, monkeypatch: pytest.MonkeyPatch, ref: str
) -> None:
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", ref)
    assert not look(github(MINE)).public


def test_it_stays_shut_if_main_or_github_cannot_be_asked(
    main: Path, here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_: Any, **__: Any) -> Any:
        raise OSError("no network")

    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)
    monkeypatch.setattr("urllib.request.urlopen", down)
    with pytest.raises(Shut, match="list of runs can't be read: no network"):
        look()
    assert [wait for wait in waits if wait >= 1] == [5, 20]  # subprocess takes short naps itself
    main.rename(main.with_name("gone"))
    with pytest.raises(Shut, match="git fetch failed"):
        look(github(MINE))


def test_github_may_be_busy_twice(here: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    busy = [Shut("busy"), Shut("busy")]

    def ask(address: str) -> Any:
        if busy:
            raise busy.pop()
        return github(MINE)(address)

    monkeypatch.setattr("time.sleep", lambda _: None)
    assert runs_before(ask) == [] and busy == []


# Its judge: the one of the commit that played.


BEFORE = "b" * 40  # the commit of an earlier run


def of_the_small_repository(here: Path) -> tuple[Rule, str]:
    """A rule that names its code, with fewer draws, and its commit."""
    rule = replace(LEARNED, digest=code_digest(), draws=200)
    return rule, run_git(here, "rev-parse", "HEAD")


def results(folder: Path, rule: Rule, commit: str, cost: float = 1100, /, **door: Any) -> Path:
    """Made-up results of one commit, as they are downloaded."""
    folder.mkdir()
    own = {"door": digest((ROOT / "eval/final.py").read_bytes())}
    for cell, result in made_up_runs(rule, flat({"trees/floor/replay": cost})).items():
        said = result | {"commit": commit, "door": result["door"] | own | door}
        put(folder, f"{cell.key}.json", json.dumps(said))
    return folder


def test_only_the_commit_that_played_judges(here: Path, tmp_path: Path) -> None:
    rule, commit = of_the_small_repository(here)
    out = results(tmp_path / "out", rule, commit)
    put(here, "docs/judge.txt", "a printout may be written into the checkout")
    said = judge(out, rule)
    assert said.startswith(judged(out, rule))
    assert said.splitlines()[-2] == f"Judged from commit {commit}, the one that played."
    # Its digest doesn't cover rule and door, so these two are looked at as well.
    for name in ("rule", "door"):
        with pytest.raises(CantJudge, match=f"another {name}$"):
            judge(results(tmp_path / name, rule, commit, **{name: "0" * 64}), rule)
    put(here, "eval/gate_final.py", "a judge with narrower intervals")
    with pytest.raises(CantJudge, match=r"another digest$"):
        judge(out, rule)
    put(here, "eval/gate_final.py", FILES["eval/gate_final.py"])
    run_git(here, "add", "--all")
    run_git(here, "commit", "--quiet", "--message=Two")
    with pytest.raises(CantJudge, match=f"commit {commit} played this"):
        judge(out, rule)


def test_results_of_two_commits_are_not_one_run(here: Path, tmp_path: Path) -> None:
    rule, commit = of_the_small_repository(here)
    out = results(tmp_path / "out", rule, commit)
    path = out / f"{rule.cells()[-1].key}.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"commit": BEFORE}))
    put(tmp_path, "grid/cell.json", json.dumps({"stamp": "made-up", "commit": commit}))
    for folder in (out, tmp_path / "grid", tmp_path / "empty"):
        with pytest.raises(CantJudge, match="not the results of one run"):
            judge(folder, rule)


@pytest.mark.parametrize("repaired", ["rule", "door", "digest"])
def test_what_other_code_played_is_left_to_its_own_judge(
    here: Path, tmp_path: Path, repaired: str
) -> None:
    rule, commit = of_the_small_repository(here)
    first = results(tmp_path / "first", rule, BEFORE, 1200, **{repaired: "0" * 64})
    again = {"reason": "a fault in the code", "earlier": [OTHER]}
    second = results(tmp_path / "second", rule, commit, 1100, **again)
    with pytest.raises(CantJudge, match=f"commit {BEFORE} played .*use the judge of that commit"):
        judge(second, rule, earlier=[first])
    said = judge(second, rule, by_other_code=[first])
    assert said.startswith(LEARNED.label) and "+10.0%" in said and "+20.0%" not in said
    assert f"AN EARLIER RUN was played by commit {BEFORE}, by another rule or other code." in said
    assert "nothing is claimed for it" in said and "left no result" not in said
    with pytest.raises(CantJudge, match="says that it is the first one"):
        judge(results(tmp_path / "alone", rule, commit), rule, by_other_code=[first])


def test_nothing_false_can_be_said_of_an_earlier_run(here: Path, tmp_path: Path) -> None:
    rule, commit = of_the_small_repository(here)
    first = results(tmp_path / "first", rule, BEFORE, 1200)
    again = {"reason": "the machine died"}
    second = results(tmp_path / "second", rule, commit, 1100, **again, earlier=[OTHER])
    with pytest.raises(CantJudge, match="give the earlier one"):
        judge(second, rule)
    both = judge(second, rule, earlier=[first])
    assert "+20.0%" in both.partition("AN EARLIER RUN")[2] and "nothing is claimed for it" in both
    with pytest.raises(CantJudge, match="the same rule and code played"):
        judge(second, rule, by_other_code=[first])
    assert "The earlier run left no result." in judge(second, rule, left_nothing=True)
    with pytest.raises(CantJudge, match=r"an earlier run left results: .*first"):
        judge(second, rule, earlier=[first], left_nothing=True)
    # The traces that the door finds, in its own words.
    put(here, ".cache/final/one.json", "{}")
    put(here, f"{PUBLISHED}/manifest.json", "{}")
    traces = look(github(MINE, run_of(7, "runs/final-1", "success"))).earlier
    assert len(traces) == 3
    for number, trace in enumerate(traces):
        third = results(tmp_path / f"{number}", rule, commit, **again, earlier=[OTHER, trace])
        with pytest.raises(CantJudge, match=f"an earlier run left results: {trace}"):
            judge(third, rule, left_nothing=True)


# The command.


@pytest.fixture
def played(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    found: list[Any] = []

    def play_all(year: Any, cache: Path, folder: Path) -> int:
        found.append((year.span.name, folder.name))
        return 5

    monkeypatch.setattr(final, "play_all", play_all)
    yield found


def command(monkeypatch: pytest.MonkeyPatch, facts: Facts | Exception, *words: str) -> int:
    def looked() -> Facts:
        if isinstance(facts, Exception):
            raise facts
        return facts

    monkeypatch.setattr(final, "look", looked)
    monkeypatch.setattr("sys.argv", ["final.py", *words])
    return final.main()


def test_the_command_plays_nothing_behind_a_shut_door(
    monkeypatch: pytest.MonkeyPatch, played: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    for facts, words in (
        (replace(GOOD, changed=True), ("final",)),
        (replace(GOOD, earlier=(OTHER,)), ("final",)),
        (replace(GOOD, earlier=(OTHER,)), ("final", "--reason", "  ")),
        (Shut("no network"), ("final",)),
        (Shut("no network"), ("rehearsal",)),
    ):
        assert command(monkeypatch, facts, *words) == 2
        assert capsys.readouterr().err.startswith("final: ")
    assert played == []


def test_the_command_plays_what_was_asked_for(
    monkeypatch: pytest.MonkeyPatch, played: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    assert command(monkeypatch, GOOD, "final", "--reason", "") == 0
    assert command(monkeypatch, replace(GOOD, strange=APART), "rehearsal") == 0
    assert played == [("final", "final"), ("validate", "rehearsal")]
    assert "5 runs are there, for 2023-04-17 to 2024-04-08" in capsys.readouterr().out


def test_the_command_judges_and_never_asks_the_door(
    here: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    rule, commit = of_the_small_repository(here)
    first = results(tmp_path / "first", rule, BEFORE, digest="0" * 64)
    second = results(tmp_path / "second", rule, commit, reason="a fault", earlier=[OTHER])
    monkeypatch.setattr(final, "read_rule", lambda: rule)
    asked = ("judge", str(second), "--earlier-by-other-code", str(first))
    assert command(monkeypatch, AssertionError("the door"), *asked) == 0
    assert f"Judged from commit {commit}" in capsys.readouterr().out
    assert command(monkeypatch, AssertionError("the door"), *asked[:2]) == 2
    assert capsys.readouterr().err.startswith("CAN'T JUDGE: ")


# The whole way on made-up sales: through the door, 157 weeks, out of the folder, to the judge.


def smaller(path: Path) -> Rule:
    """The rule with fewer levels, calendars and draws. It asks for 96 runs, not 284."""
    text = RULE.read_text()
    for old, new in (
        ("starts: [1, 1.5, 2]", "starts: [1, 2]"),
        ("calendars: [0, 3, 6, 9]", "calendars: [0, 9]"),
        (f"draws: {LEARNED.draws}", "draws: 200"),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    path.write_text(text)
    return read_rule(path)


def test_the_whole_way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    rule = smaller(tmp_path / "final.yaml")
    sales = {name: made_up(weeks=157, name=name) for name in ("vn2", "vn2-zeros")}
    for module in ("measure", "pack"):
        monkeypatch.setattr(f"eval.{module}.commit", lambda: "made-up")
    monkeypatch.setattr(pack, "CLOSED", {name: study.digest for name, study in sales.items()})
    monkeypatch.setattr(pack, "read_rule", lambda: rule)
    monkeypatch.setattr(pack, "RESULTS", {"final": tmp_path / "in"})
    monkeypatch.setattr("builtins.print", lambda *_, **__: None)
    year = enter("final", rule, "", replace(GOOD, digest=rule.digest))
    counts = [play(year, sales.__getitem__, tmp_path / "in", f"{k}/2") for k in (1, 2)]
    assert counts == [48, 48]
    pack.put(tmp_path / "out", "final", pack.final_files(tmp_path / "in"))
    manifest = pack.check(tmp_path / "out")
    assert manifest["step"] == "final" and len(manifest["files"]) == 96
    one = json.loads((tmp_path / "out/vn2.trees.floor.replay.from-2.0.late-9.json").read_text())
    assert one["refits"] == [0, 13, 26, 39, 52, 61, 74, 87, 100, 113, 126, 139, 152]
    assert one["tuned"] == one["refits"][1:] and one["door"] == year.door
    # The judge works out by itself when each planner has to act, and finds these runs as they are.
    said = judged(tmp_path / "out", rule)
    assert said.startswith(rule.label) and "Scored: 2023-04-17 to 2024-04-08, 12 rows" in said
    assert all(f"   {i}. {one.asks} " in said for i, one in enumerate(rule.questions, 1))
    # The same results get out by no other step.
    for step in pack.SCORED:
        if step != "final":
            assert pack.refusal(one, step)


def test_the_rule_names_this_code() -> None:
    """Until the year was played. After that the code may go on, and the results say what it was."""
    if (ROOT / PUBLISHED).exists():
        pytest.skip("the final test is over")
    assert code_digest() == LEARNED.digest
    assert BRANCHES == "runs/final-"
