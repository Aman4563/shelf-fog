"""The one door to the year of the final test.

Usage: uv run python eval/final.py final [--reason TEXT]    play that year
       uv run python eval/final.py rehearsal                play the comparing year in its place
       uv run python eval/final.py digest                   print what final.yaml has to name

final.yaml says what is played, docs/final-test.md why. No other module may take the ``Key`` or
import this one (scripts/check_wall.py). The door opens only if

- the commit is one of main, and nothing lies in the checkout that is not in it: no change without
  a commit, and no file that git ignores, but for the environment and the downloads;
- final.yaml and this file are as on main now, and everything else that a cost or a verdict depends
  on has the digest that final.yaml names;
- there is no trace of an earlier run of that year: no results in the repository or on this machine,
  and nothing in GitHub's public list of runs.

If that year was played before, or if the run is not one that everybody can see, it takes a reason.
The reason goes into every result, and gate_final.py then wants to show the earlier results as well.
If something can't be looked up, the door stays shut.

A rehearsal can run from any commit. It looks up the same things and says what would have kept the
door shut. The log shows which runs are done and never what they cost.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import Any

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.grid import CACHE, loader, run_all
from eval.measure import ROOT, Run, measure
from eval.periods import VALIDATE, ClosedError, Key, Span
from eval.refits import planner_of, share_of
from eval.rule import Rule, RuleError, digest, read_rule
from eval.studies import Study, StudyError
from shelffog.data import DataError
from shelffog.registry import Registry
from shelffog.shop import Ledger, Replayed

FINAL, REHEARSAL = "final", "rehearsal"
# Rule and door. They can't be in the digest, which the rule names, so they are held against main.
APART = ("eval/final.yaml", "eval/final.py")
# All that a cost or a verdict depends on, beside these two.
DEPENDS = (
    *("src/shelffog", "eval", "uv.lock", "data.lock", ".python-version", "pyproject.toml"),
    ".github/workflows/runs.yml",
)
# What may lie in the checkout beside the commit: the environment, which is made from uv.lock, and
# the downloads, whose sums are checked whenever they are read.
BESIDE = (".venv/", ".cache/")
PUBLISHED = "docs/results/final"
WORKFLOW = ".github/workflows/runs.yml"
BRANCHES = "runs/final-"
REPOSITORY = "Aman4563/shelf-fog"
PARTS = 3  # processes that play at the same time


class Shut(Exception):
    """The door stays shut."""


@dataclass(frozen=True)
class Facts:
    """What the door looks at.

    ``main``: its commit. ``merged``: this commit is that one or an older one of main. ``changed``:
    some file differs from this commit. ``strays``: files that git ignores and Python could pick up.
    ``strange``: which of rule and door are not as on main now. ``earlier``: every trace of an
    earlier run. ``public``: whether everybody can see this run.
    """

    main: str
    merged: bool
    changed: bool
    strays: tuple[str, ...]
    strange: tuple[str, ...]
    digest: str
    earlier: tuple[str, ...]
    public: bool


@dataclass(frozen=True)
class Year:
    """The weeks to play, by which rule, and what every result says about the door."""

    span: Span
    key: Key | None
    rule: Rule
    door: Mapping[str, Any]


# What is looked up.


def git(*words: str) -> bytes:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *words],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            check=True,
            timeout=120,
        )
    except subprocess.CalledProcessError as error:
        said = error.stderr.decode(errors="replace").strip()
        raise Shut(f"git {words[0]} failed: {said}") from None
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Shut(f"git {words[0]} failed: {error}") from None
    return done.stdout


def code_digest() -> str:
    """One hash for all these files. The same as sha256sum gives for the list that it makes of them,
    if they are in git's order."""
    names = git("ls-files", "-z", "--", *DEPENDS).decode().split("\0")
    lines = [
        f"{digest((ROOT / name).read_bytes())}  {name}\n"
        for name in names
        if name not in (*APART, "")
    ]
    return digest("".join(lines).encode())


def on_main(name: str) -> bytes | None:
    """A file as it is on main, or None. Main has just been fetched."""
    if not git("ls-tree", "FETCH_HEAD", "--", name):
        return None
    return git("show", f"FETCH_HEAD:{name}")


def fetched(address: str) -> Any:
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json"}
    headers |= {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(address, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
            return json.load(answer)
    except (OSError, ValueError) as error:
        raise Shut(f"GitHub's list of runs can't be read: {error}") from None


def patiently[T](ask: Callable[[], T]) -> T:
    """GitHub is busy now and then. It gets three tries, and the last one counts."""
    for wait in (5, 20):
        try:
            return ask()
        except Shut:
            time.sleep(wait)
    return ask()


def runs_before(ask: Callable[[str], Any]) -> list[str]:
    """Every other run of the workflow on a branch for the final test, finished or not.

    On GitHub this run has to be in the list as well, or the list can't be trusted.
    """
    repository = os.environ.get("GITHUB_REPOSITORY", REPOSITORY)
    name = WORKFLOW.rpartition("/")[2]
    address = f"https://api.github.com/repos/{repository}/actions/workflows/{name}/runs"
    runs: list[Any] = []
    while True:
        page = patiently(partial(ask, f"{address}?per_page=100&page={len(runs) // 100 + 1}"))
        runs += page["workflow_runs"]
        if len(page["workflow_runs"]) < 100:
            break
    this = os.environ.get("GITHUB_RUN_ID")
    if len(runs) < page["total_count"] or (this and this not in {str(run["id"]) for run in runs}):
        raise Shut("GitHub's list of runs is not complete")
    return [
        f"run {run['id']} on {run['head_branch']}, {run['created_at']}, "
        f"{run['conclusion'] or run['status']}"
        for run in runs
        if str(run["head_branch"]).startswith(BRANCHES) and str(run["id"]) != this
    ]


def look(ask: Callable[[str], Any] = fetched) -> Facts:
    """Everything that the door has to know. Fails if a part of it can't be looked up."""
    patiently(partial(git, "fetch", "--quiet", "origin", "main"))
    earlier = []
    if (ROOT / PUBLISHED).exists() or on_main(PUBLISHED) is not None:
        earlier.append(f"results in {PUBLISHED}")
    if any((CACHE / FINAL).glob("*.json")):
        earlier.append("results on this machine")
    status = git("status", "-z", "--untracked-files=normal", "--ignored").decode()
    beside = [line for line in status.split("\0") if line]
    ignored = [line[3:] for line in beside if line.startswith("!! ")]
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    if attempt != "1":
        earlier.append(f"this is attempt {attempt} of the same run")
    where = os.environ.get("GITHUB_WORKFLOW_REF", "")
    return Facts(
        main=git("rev-parse", "FETCH_HEAD").decode().strip(),
        merged=not git("rev-list", "--max-count=1", "FETCH_HEAD..HEAD"),
        changed=len(ignored) < len(beside),
        strays=tuple(name for name in ignored if name not in BESIDE),
        strange=tuple(name for name in APART if on_main(name) != (ROOT / name).read_bytes()),
        digest=code_digest(),
        earlier=(*earlier, *runs_before(ask)),
        public=f"/{WORKFLOW}@refs/heads/{BRANCHES}" in where,
    )


# The door.


def problems(facts: Facts, rule: Rule, reason: str) -> list[str]:
    """Why the door stays shut, or nothing."""
    found = [] if facts.merged else ["this commit is not on main"]
    if facts.changed:
        found.append("there are changes that are in no commit")
    found += [f"git ignores {name}, but Python could pick it up" for name in facts.strays]
    found += [f"{name} is not the one on main" for name in facts.strange]
    if facts.digest != rule.digest:
        found.append(f"final.yaml names another digest than that of this code, {facts.digest}")
    if not reason:
        found += [f"it takes a reason to play the year once more: {one}" for one in facts.earlier]
        if not facts.public:
            found.append(f"it takes a reason to play the year outside of {BRANCHES}* on GitHub")
    elif facts.public and not facts.earlier:
        found.append("there is no earlier run, so there can be no reason for another one")
    return found


def enter(kind: str, rule: Rule, reason: str, facts: Facts) -> Year:
    """The year to play. For the final test, only if nothing speaks against it."""
    found = problems(facts, rule, reason)
    door = {
        "kind": kind,
        "label": rule.label if kind == FINAL else "Rehearsal. It plays a year that was known.",
        "rule": rule.sha,
        "door": digest(Path(__file__).read_bytes()),
        "digest": facts.digest,
        "main": facts.main,
        "merged": facts.merged,
        "reason": reason,
        "earlier": list(facts.earlier),
    }
    if kind == REHEARSAL:
        for one in found:
            print(f"this would have kept the door shut: {one}")
        if facts.changed:
            raise Shut("commit your changes, or the results can't be traced")
        return Year(VALIDATE, None, rule, door)
    if kind != FINAL or found:
        raise Shut("; ".join(found))
    key = Key()
    span = Span(FINAL, rule.played_from, rule.scored_from, rule.scored_to, key)
    return Year(span, key, rule, door)


# Behind it.


def play(year: Year, study_of: Callable[[str], Study], folder: Path, part: str = "") -> int:
    """Play the runs that the rule needs, or a part of them named "k/n". Returns their number."""

    def more(done: Replayed, _: Ledger) -> dict[str, Any]:
        return {"tuned": planner_of(done).tuned, "door": dict(year.door)}

    def with_door(run: Run, study: Study, registry: Registry) -> dict[str, Any]:
        return measure(run, study, registry, more)

    cells = share_of(year.rule.cells(), part)
    todo = [
        (cell.key, Run(cell.study, year.span, cell.planner, year.rule.lost_sale)) for cell in cells
    ]
    run_all(todo, study_of, folder, play=with_door)
    return len(todo)


def play_part(year: Year, cache: Path, folder: Path, part: str) -> int:
    """In a process of its own."""
    return play(year, loader(cache, year.key), folder, part)


def play_all(year: Year, cache: Path, folder: Path) -> int:
    with ProcessPoolExecutor(PARTS, mp_context=get_context("spawn")) as pool:
        parts = [f"{k}/{PARTS}" for k in range(1, PARTS + 1)]
        jobs = [pool.submit(play_part, year, cache, folder, part) for part in parts]
        return sum(job.result() for job in jobs)


def main() -> int:
    parser = argparse.ArgumentParser(description="Play the final test, or rehearse it.")
    parser.add_argument("what", choices=[FINAL, REHEARSAL, "digest"])
    parser.add_argument("--reason", default="", help="why that year is played once more")
    parser.add_argument("--cache", type=Path, default=CACHE)
    asked = parser.parse_args()
    try:
        if asked.what == "digest":
            print(code_digest())
            return 0
        year = enter(asked.what, read_rule(), asked.reason.strip(), look())
        count = play_all(year, asked.cache, CACHE / asked.what)
    except (Shut, RuleError, ClosedError, DataError, StudyError) as error:
        print(f"final: {error}", file=sys.stderr)
        return 2
    print(f"{count} runs are there, for {year.span.score_from} to {year.span.end}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
