"""The heavy runs on GitHub's machines can't reach what is kept for the final test.

Their logs and files are open to everyone. So a run that asks for the closed year of the weekly
sales, or for the closed days of the fresh-food sales, has to fail by itself.
"""

import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from support.studies import made_up, use_test_settings

from eval import pack
from eval.arms import read_cells
from eval.grid import run_all
from eval.measure import Run
from eval.pack import OPEN, Refused, grid_files, put
from eval.periods import ClosedError, Span
from eval.refits import real_runs, share_of
from eval.studies import StudyError, load_study
from eval.tune import sweep
from shelffog.data import DataError, load_lt

ROOT = Path(__file__).resolve().parents[2]
PLAY_FROM, CLOSED, END = date(2021, 4, 12), date(2023, 4, 17), date(2024, 4, 8)
PLANNER = "average/none/replay/from-1.0"


def forged() -> Span:
    """The closed year under the name of the open one, made behind the back of the class."""
    span = object.__new__(Span)
    for name, value in (("name", "validate"), ("play_from", PLAY_FROM), ("score_from", CLOSED)):
        object.__setattr__(span, name, value)
    object.__setattr__(span, "end", END)
    return span


@pytest.fixture
def ready(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    use_test_settings(monkeypatch)
    for module in ("measure", "pack"):
        monkeypatch.setattr(f"eval.{module}.commit", lambda: "made-up")
    return monkeypatch


def test_a_run_on_the_closed_year_is_refused(ready: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(ClosedError, match="2023-04-17"):
        Span("validate", PLAY_FROM, CLOSED, END)
    # Nor does a forged span help, however many weeks of sales somebody has.
    run = Run("vn2", forged(), PLANNER, 10)
    for weeks in (105, 157):
        known = {"vn2": made_up(weeks=weeks)}
        with pytest.raises(ClosedError, match="2024-04-08"):
            run_all([("cell", run)], known.__getitem__, tmp_path)
    assert not list(tmp_path.glob("*.json"))


def test_with_the_dates_moved_its_results_still_do_not_get_out(
    ready: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The second lock knows the open sales by their hash, and doesn't ask the first one."""
    ready.setattr("eval.periods.LAST_OPEN", END)
    longer = made_up(weeks=157)
    span = Span("validate", PLAY_FROM, CLOSED, END)
    run_all([("cell", Run("vn2", span, PLANNER, 10))], lambda name: longer, tmp_path / "grid")
    assert (tmp_path / "grid" / "cell.json").exists()
    with pytest.raises(Refused, match="open sales"):
        put(tmp_path / "out", "grid", grid_files(tmp_path / "grid"))
    ready.setattr(pack, "OPEN", {"vn2": longer.digest})
    with pytest.raises(Refused, match="2023-04-17 to 2024-04-08"):
        put(tmp_path / "out", "grid", grid_files(tmp_path / "grid"))
    assert not (tmp_path / "out").exists()


def test_a_run_on_the_closed_days_of_the_fresh_food_sales_is_refused(tmp_path: Path) -> None:
    for day in (date(2025, 1, 16), date(2025, 7, 13)):
        with pytest.raises(DataError, match="held back"):
            load_lt(tmp_path, until=day)
    # No heavy run can ask for these sales at all, not even for their open days.
    for name in ("fresh-lt", "fresh-50k", "lt"):
        with pytest.raises(StudyError, match="no study"):
            load_study(name, tmp_path)
        assert name not in OPEN


# The workflow.

WORKFLOW: dict[Any, Any] = yaml.safe_load((ROOT / ".github/workflows/runs.yml").read_text())
(JOB,) = WORKFLOW["jobs"].values()
STARTS = "startsWith(github.ref_name, 'runs/{}-')"
COMMANDS = [
    line.strip()
    for step in JOB["steps"]
    for line in step.get("run", "").splitlines()
    if line.strip()
]


KINDS = ("rounds", "tune", "grid", "look-back", "alarms", "refits")


def test_it_starts_from_six_kinds_of_branches_only() -> None:
    # YAML reads the word "on" as true.
    assert WORKFLOW[True] == {"push": {"branches": [f"runs/{kind}-*" for kind in KINDS]}}
    # Each kind has its own step, and packs what belongs to it.
    for kind in KINDS:
        (step,) = [one for one in JOB["steps"] if one.get("if") == STARTS.format(kind)]
        assert (
            step["run"].splitlines()[-1] == f'uv run python eval/pack.py {kind} "$RUNNER_TEMP/out"'
        )
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert WORKFLOW["concurrency"] == {"group": "runs", "cancel-in-progress": False}


def test_all_that_is_compared_runs_on_one_free_machine() -> None:
    assert JOB["runs-on"] == "ubuntu-24.04-arm" and "strategy" not in JOB
    assert JOB["timeout-minutes"] <= 300


def test_it_runs_these_commands_and_no_others() -> None:
    known = [
        r"uv sync --locked",
        r"uv run shelffog fetch vn2",
        r"uv run python scripts/check_wall\.py",
        r"uv run pytest -q( tests/\S+\.py)+",
        r"uv run python eval/tune\.py (time|rounds|spread|levels)",
        r"uv run python eval/grid\.py",
        r"echo \$PARTS \| xargs -n 1 -P 3 uv run python eval/(tune\.py levels|grid\.py) --only",
        r"uv run python tests/support/look_back\.py",
        r"uv run python eval/(alarms|refits)\.py",
        r"echo 1/3 2/3 3/3 \| xargs -n 1 -P 3 uv run python eval/refits\.py --part",
        rf'uv run python eval/pack\.py ({"|".join(KINDS)}) "\$RUNNER_TEMP/out"',
    ]
    strange = [line for line in COMMANDS if not any(re.fullmatch(one, line) for one in known)]
    assert strange == []


def test_the_locks_are_checked_before_anything_runs() -> None:
    first = next(i for i, line in enumerate(COMMANDS) if "eval/" in line)
    before = " ".join(COMMANDS[:first])
    assert "check_wall.py" in before
    for name in ("test_periods", "test_studies", "test_lt", "test_pack", "test_runs"):
        assert f"tests/unit/{name}.py" in before and (ROOT / f"tests/unit/{name}.py").exists()
    assert "tests/data/test_open_sales.py" in before


def test_only_what_was_packed_is_kept_and_for_two_weeks() -> None:
    uploads = [step for step in JOB["steps"] if "upload-artifact" in step.get("uses", "")]
    (upload,) = uploads
    assert JOB["steps"][-1] is upload and "if" not in upload
    assert upload["with"] == {
        "name": "results",
        "path": "${{ runner.temp }}/out",
        "retention-days": 14,
        "if-no-files-found": "error",
    }


def test_its_actions_are_pinned_and_keep_no_login() -> None:
    used = [step for step in JOB["steps"] if "uses" in step]
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step["uses"]) for step in used)
    (checkout,) = [step for step in used if step["uses"].startswith("actions/checkout@")]
    assert checkout["with"] == {"persist-credentials": False}


def test_the_three_parts_of_the_refits_cover_every_run_once() -> None:
    jobs = list(range(len(real_runs())))
    (line,) = [line for line in COMMANDS if line.startswith("echo 1/3")]
    parts = line.partition(" | ")[0].split()[1:]
    found = [job for part in parts for job in share_of(jobs, part)]
    assert sorted(found) == jobs
    # Then one process goes through all of them, and does what is missing.
    assert COMMANDS[COMMANDS.index(line) + 1] == "uv run python eval/refits.py"


def test_its_parts_cover_every_run_once() -> None:
    parts = WORKFLOW["env"]["PARTS"].split()
    assert {sum(part in cell.key for part in parts) for cell in read_cells()} == {1}
    found = [run for part in parts for run in sweep(part)]
    assert len(found) == len(sweep()) and set(found) == set(sweep())
    assert all(sweep(part) for part in parts)
