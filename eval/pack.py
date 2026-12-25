"""Let the results of a heavy run out, or refuse.

Usage: uv run python eval/pack.py STEP FOLDER    copy what may be published into it
       uv run python eval/pack.py check FOLDER    after a download: all there and unchanged?

Heavy runs use machines that GitHub lends for free. Anyone can read their logs and download what
they keep, and they keep only what this script lets out. It is a second lock beside the one in
``periods.py``, and doesn't rely on it. A result gets out only if it was made from the open sales,
which are known here by their hash, and scored in the year that belongs to the step. One result that
breaks this stops them all. Only the step of the final test takes the sales of its year. It and its
rehearsal want every run that the rule asks for, with the mark of the door on each.

Beside the results lies ``manifest.json``: the source of the sales and its licence, the machine, the
libraries, the commit and the hash of every file. This script never prints a result.
"""

import argparse
import hashlib
import json
import os
import platform
import sys
import zlib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.arms import TRUTH
from eval.grid import CACHE
from eval.measure import ROOT, commit, libraries, machine
from eval.rule import read_rule
from shelffog.data import sources
from shelffog.registry import write_whole
from shelffog.settings import FILE

# The weekly sales up to the week of 10 April 2023, by the hash of all their rows and weeks.
OPEN = {
    "vn2": "59cede11a087be1f17b27d95866322d1e49865ccda9b23f1523847c5b6e1baf5",
    "vn2-zeros": "830841148b77165774fa3ba1f0bdbb1b0b890a27925ba7da1d6c38e055cb8ca1",
}
# The same up to the week of 8 April 2024. For the final test and no other step.
CLOSED = {
    "vn2": "a8aaf1501106b9113273c7e78867b4b39ab70b84f37e8ce2a04362436783a1df",
    "vn2-zeros": "aebddb31535feaae57f24b30b0e43f5fb0c7bcdd9d5812fc443f0aac2e5843da",
}
# The span and the scored weeks that belong to each step. Written out here as well, so that a slip
# in periods.py opens nothing.
SCORED = {
    "rounds": ("tune", "2021-10-18", "2022-04-11"),
    "tune": ("tune", "2021-10-18", "2022-04-11"),
    "grid": ("validate", "2022-04-18", "2023-04-10"),
    "look-back": ("tune", "2021-10-18", "2022-04-11"),
    "alarms": ("tune", "2021-10-18", "2022-04-11"),
    "refits": ("validate", "2022-04-18", "2023-04-10"),
    "rehearsal": ("validate", "2022-04-18", "2023-04-10"),
    "final": ("final", "2023-04-17", "2024-04-08"),
}
RESULTS = {
    "rounds": CACHE / "tune",
    "tune": CACHE / "tune",
    "grid": CACHE / "grid",
    "look-back": CACHE / "look-back",
    "alarms": CACHE / "alarms",
    "refits": CACHE / "refits",
    "rehearsal": CACHE / "rehearsal",
    "final": CACHE / "final",
}
TOTALS = ("cost", "lost_units", "emptied", "judged")
LOCKS = ("uv.lock", "data.lock")
MANIFEST = "manifest.json"
MOST_BYTES = 20_000_000  # compressed, as they are kept


class Refused(Exception):
    """These files may not be published, or are not what was published."""


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def refusal(result: Mapping[str, Any], step: str) -> str | None:
    """Why this result may not get out, or None."""
    known, kind = (CLOSED, "sales of the final test") if step == "final" else (OPEN, "open sales")
    if result.get("study") not in known or result.get("sales") != known[result["study"]]:
        return f"it was not made from the {kind}"
    scored = tuple(result.get(name) for name in ("span", "scored_from", "scored_to"))
    if scored != SCORED[step]:
        return f"it was scored as {scored[0]!r}, {scored[1]} to {scored[2]}"
    return None


def let_out(path: Path, step: str) -> tuple[str, dict[str, Any]]:
    """The text of a result and what it says, if it may be published."""
    text = path.read_text(encoding="utf-8")
    found: dict[str, Any] = json.loads(text)
    reason = refusal(found, step)
    if reason:
        raise Refused(f"{path.name} stays inside: {reason}")
    return text, found


def grid_files(folder: Path, step: str = "grid") -> dict[str, str]:
    """Every finished cell as it is. All of them belong to the commit that is checked out."""
    files = {}
    for path in sorted(folder.glob("*.json")):
        files[path.name], found = let_out(path, step)
        if found.get("commit") != commit() or commit().endswith("-changed"):
            raise Refused(f"{path.name} stays inside: it is not a result of this commit")
        marks = (path.name.startswith("SIMULATED"), found.get("what", "").startswith("SIMULATED"))
        if marks != ("change" in found,) * 2:
            raise Refused(f"{path.name} stays inside: it doesn't say whether it is SIMULATED")
    return files


def refits_files(folder: Path) -> dict[str, str]:
    """Those on the real sales and the SIMULATED ones. Each of the latter says so twice."""
    return grid_files(folder, "refits")


def door_files(folder: Path, step: str) -> dict[str, str]:
    """Every run that the rule of the final test asks for. Each one came through the door for it."""
    rule, files = read_rule(), grid_files(folder, step)
    missing = {f"{cell.key}.json" for cell in rule.cells()} ^ set(files)
    if missing:
        raise Refused(f"{len(missing)} runs are missing or too many, one of them {min(missing)}")
    for name, text in files.items():
        door = json.loads(text).get("door", {})
        if (door.get("kind"), door.get("rule")) != (step, rule.sha):
            raise Refused(f"{name} stays inside: it didn't come through the door for this step")
    return files


def rehearsal_files(folder: Path) -> dict[str, str]:
    return door_files(folder, "rehearsal")


def final_files(folder: Path) -> dict[str, str]:
    return door_files(folder, "final")


def only_file(folder: Path, step: str) -> dict[str, str]:
    """For a step that writes one record, named after itself."""
    path = folder / f"{step}.json"
    if not path.exists():
        raise Refused("there is nothing to publish")
    return {path.name: let_out(path, step)[0]}


def look_back_files(folder: Path) -> dict[str, str]:
    """What was tried before the look back for empty shelves was chosen."""
    return only_file(folder, "look-back")


def alarms_files(folder: Path, settings: Path = FILE) -> dict[str, str]:
    """The levels that were chosen, and how many alarms they raised on the tuning year."""
    return {"settings.json": settings.read_text(encoding="utf-8")} | only_file(folder, "alarms")


def trials(folder: Path, step: str) -> list[tuple[dict[str, Any], float]]:
    """Each setting that was tried, with its error."""
    found = [let_out(path, step)[1] for path in sorted((folder / "forecasts").glob("*.json"))]
    return [(one["tried"], one["error"]) for one in found]


def rounds_files(folder: Path, settings: Path = FILE) -> dict[str, str]:
    """The number of rounds that was chosen, and the errors that it was chosen by."""
    found = {what["rounds"]: error for what, error in trials(folder, "rounds") if "rounds" in what}
    return {
        "settings.json": settings.read_text(encoding="utf-8"),
        "rounds.json": json.dumps(dict(sorted(found.items())), indent=1) + "\n",
    }


def tune_files(folder: Path, settings: Path = FILE, truth: Path = TRUTH) -> dict[str, str]:
    """What was chosen, and the totals that it was chosen by."""
    runs = [let_out(path, "tune")[1] for path in sorted((folder / "levels").glob("*.json"))]
    spreads = {
        str(what["spread"]): error
        for what, error in trials(folder, "tune")
        if "spread" in what and "rounds" not in what
    }
    levels = {run["planner"]: {name: sum(run[name]) for name in TOTALS} for run in runs}
    return {
        "settings.json": settings.read_text(encoding="utf-8"),
        "truth.json": truth.read_text(encoding="utf-8"),
        "spreads.json": json.dumps(spreads, sort_keys=True, indent=1) + "\n",
        "levels.json": json.dumps(levels, sort_keys=True, indent=1) + "\n",
    }


PACKED: dict[str, Callable[[Path], dict[str, str]]] = {
    "rounds": rounds_files,
    "tune": tune_files,
    "grid": grid_files,
    "look-back": look_back_files,
    "alarms": alarms_files,
    "refits": refits_files,
    "rehearsal": rehearsal_files,
    "final": final_files,
}


def put(out: Path, step: str, files: Mapping[str, str]) -> None:
    """Write the files and their manifest into a folder."""
    if not files:
        raise Refused("there is nothing to publish")
    size = sum(len(zlib.compress(text.encode())) for text in files.values())
    if size > MOST_BYTES:
        raise Refused(f"{size:,} bytes are more than the {MOST_BYTES:,} that may be kept")
    data = sources()["vn2"]
    manifest = {
        "step": step,
        "data": {"source": data.source, "licence": data.licence},
        "commit": commit(),
        "machine": machine(),
        "system": platform.platform(),
        "image": " ".join(os.environ.get(name, "") for name in ("ImageOS", "ImageVersion")).strip(),
        "run": os.environ.get("GITHUB_RUN_ID", ""),
        "python": platform.python_version(),
        "libraries": libraries(),
        "locks": {name: digest((ROOT / name).read_text(encoding="utf-8")) for name in LOCKS},
        "files": {name: digest(text) for name, text in files.items()},
    }
    for name, text in {**files, MANIFEST: json.dumps(manifest, indent=1) + "\n"}.items():
        write_whole(out / name, text)


def check(folder: Path, record: Path | None = None) -> dict[str, Any]:
    """The manifest of a downloaded folder, if every file in it is the one that was published.

    ``record``: another copy of that manifest to go by, not the one in the folder.
    """
    path = record or folder / MANIFEST
    manifest: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    there = {path.name for path in folder.iterdir()} - {MANIFEST}
    wrong = sorted(there ^ set(manifest["files"]))
    wrong += [
        name
        for name, known in manifest["files"].items()
        if name in there and digest((folder / name).read_text(encoding="utf-8")) != known
    ]
    if wrong:
        raise Refused(f"not as published: {', '.join(wrong)}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Let results out of a heavy run, or check them.")
    parser.add_argument("what", choices=[*PACKED, "check"])
    parser.add_argument("folder", type=Path)
    asked = parser.parse_args()
    try:
        if asked.what != "check":
            put(asked.folder, asked.what, PACKED[asked.what](RESULTS[asked.what]))
        manifest = check(asked.folder)
    except (Refused, OSError, ValueError) as error:
        print(f"pack: {error}", file=sys.stderr)
        return 2
    print(f"{len(manifest['files'])} files, each as its hash says")
    for fact in ("step", "commit", "machine", "image", "system", "python", "libraries", "run"):
        print(f"{fact}: {manifest[fact]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
