"""Run one planner over one span and write down what came of it. A result says what it is.

A result is kept per row, because intervals resample whole products and whole stores.
"""

import hashlib
import json
import platform
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import cache
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from eval.periods import Span, scored_cost
from eval.studies import Study
from shelffog.level import LEVELS, WEEKLY
from shelffog.log import ShopLog
from shelffog.planner import LevelPlanner
from shelffog.registry import Registry, Version, fingerprint, write_whole
from shelffog.roster import AIMING, BY_ALARM, ROSTER
from shelffog.settings import read_settings
from shelffog.shop import Ledger, Replayed, replay_with_notes

ROOT = Path(__file__).resolve().parents[1]
# What a result depends on, beside the sales. The rest of eval only chooses or reads results.
LIBRARIES = ("numpy", "lightgbm")
CPU = Path("/proc/cpuinfo")
CODE = (
    "src/shelffog",
    "eval/alarms.py",
    "eval/changes.py",
    "eval/measure.py",
    "eval/opening.py",
    "eval/periods.py",
    "eval/refits.py",
    "eval/studies.py",
    "eval/tune.py",
)


@dataclass(frozen=True)
class Run:
    """``planner`` is a name in the roster."""

    study: str
    span: Span
    planner: str
    lost: int


@cache
def code_digest() -> str:
    """Of the code, without the settings, which each run names itself."""
    found = hashlib.sha256()
    for place in CODE:
        path = ROOT / place
        for file in sorted(path.rglob("*.py")) if path.is_dir() else [path]:
            found.update(file.relative_to(ROOT).as_posix().encode() + b"\0" + file.read_bytes())
    return found.hexdigest()


@cache
def commit() -> str:
    """Git's name for the code, marked if any file differs from it or isn't in it."""

    def git(*words: str) -> str:
        done = subprocess.run(  # noqa: S603
            ["git", *words],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return done.stdout.strip()

    return git("rev-parse", "HEAD") + ("-changed" if git("status", "--porcelain") else "")


def settings_of(run: Run) -> dict[str, Any]:
    """The settings that this planner uses, so that choosing others leaves its results valid."""
    # Through JSON, so that they look the same when they are read again.
    found = json.loads(json.dumps(asdict(read_settings())))
    forecaster, _, tuner, *rest = run.planner.rpartition(" ")[2].split("/")
    used = {
        "average": ["window"],
        "tsb": ["alpha", "beta"],
        "trees": ["trees"],
        "count-trees": ["trees", "count_rounds", "spread"],
    }[forecaster]
    settings = {name: found[name] for name in used}
    if tuner in AIMING:
        settings["target"] = found["targets"].get(forecaster, {}).get(str(run.lost))
    if rest and rest[-1] in BY_ALARM:
        settings |= {"spread": found["spread"], "alarms": found["alarms"].get(forecaster)}
    return settings


def libraries() -> dict[str, str]:
    return {name: version(name) for name in LIBRARIES}


def processor(text: str) -> str:
    """The processor in what Linux says about it: a name, or an ARM one's maker and part number."""
    known = ("model name", "CPU implementer", "CPU part")
    lines = (line.partition(":") for line in text.splitlines())
    return " ".join(
        dict.fromkeys(value.strip() for name, _, value in lines if name.strip() in known)
    )


@cache
def machine() -> str:
    """Trees may round differently on another kind."""
    name = processor(CPU.read_text(encoding="utf-8")) if CPU.exists() else ""
    return f"{platform.system()} {platform.machine()} {name}".strip()


def stamp(run: Run, study: Study) -> str:
    """Changes with anything that could change the result, so that no old result is reused."""
    parts = {
        "run": [run.study, repr(run.span), run.planner, run.lost],
        "sales": study.digest,
        "code": code_digest(),
        "settings": settings_of(run),
        "libraries": libraries(),
        "machine": machine(),
        "commit": commit(),
    }
    text = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def forecast_errors(log: ShopLog, planner: LevelPlanner, past: int, span: Span) -> Any:
    """Per row, the forecast's error and the sales it was meant to hit, on the planner's own log.

    Each forecast covers the periods until the next order can arrive, so it is compared with the
    sales of all of them together. It counts if the row was open and every period was observed and
    lies among the scored ones.
    """
    cover = planner.cover
    error = np.zeros(len(log.rows))
    sold = np.zeros(len(log.rows), np.int64)
    for t in range(past + span.scored.start, past + span.scored.stop - cover + 1):
        ahead = slice(t, t + cover)
        counts = log.open[:, t] & ~log.not_observed[:, ahead].any(axis=1)
        total = log.sold[:, ahead].sum(axis=1)
        error += np.where(counts, np.abs(planner.issued[:, t] - total), 0.0)
        sold += np.where(counts, total, 0)
    return error, sold


def dead_rows(log: ShopLog, ledger: Ledger, past: int, window: int) -> tuple[Any, Any]:
    """Rows whose shelf stayed bare, with nothing ordered, through all of the last periods.

    Their own sales are zero, so a planner that believes them never orders again. The second mark
    says that people still wanted something then.
    """
    is_open = log.open[:, -window - 1 : -1].all(axis=1)
    seen = ~log.not_observed[:, -window:]
    bare = (log.nothing_to_sell[:, -window:] | ~seen).all(axis=1) & seen.any(axis=1)
    dead = is_open & bare & (log.ordered[:, -window:] == 0).all(axis=1)
    return dead, dead & (ledger.lost[:, -window:] > 0).any(axis=1)


def bare_openings(log: ShopLog) -> Any:
    """Rows that opened with nothing on the shelf and nothing on its way. They sold too little."""
    first = log.open.argmax(axis=1)
    every = np.arange(len(log.rows))
    stock = log.shelf[every, first].sum(axis=1) + log.transit[every, first].sum(axis=1)
    return log.open[every, first] & (stock == 0)


More = Callable[[Replayed, Ledger], dict[str, Any]]


def measure(
    run: Run, study: Study, registry: Registry | None = None, more: More | None = None
) -> dict[str, Any]:
    """Play the whole span and score its last part. The stock is never restarted.

    ``more`` adds what else is needed from the finished run.
    """
    entry = ROSTER[run.planner]
    shop, log = study.open(run.span, run.lost, entry.all_sales_shown)
    done = replay_with_notes(shop, run.planner, log)
    planner, log, ledger = done.planner, done.log, shop.ledger()
    if not isinstance(planner, LevelPlanner):
        raise TypeError(f"{run.planner} keeps no forecasts")
    past, scored = study.past(run.span), run.span.scored
    error, sold = forecast_errors(log, planner, past, run.span)
    dead, wanted = dead_rows(log, ledger, past, WEEKLY.window)
    counts = log.shelf_counts(scored.stop - scored.start)
    levels = planner.levels[scored]
    result = {
        "what": "YARDSTICK, not a planner that a shop could run" if entry.yardstick else "planner",
        "all_sales_shown": entry.all_sales_shown,
        "truth_tuned": entry.truth_tuned,
        "study": run.study,
        "span": run.span.name,
        "scored_from": str(run.span.score_from),
        "scored_to": str(run.span.end),
        "planner": run.planner,
        "lost_sale": run.lost,
        "commit": commit(),
        "code": code_digest(),
        "sales": study.digest,
        "settings": settings_of(run),
        "stamp": stamp(run, study),
        "libraries": libraries(),
        "machine": machine(),
        "rows": [row.id for row in study.rows],
        "products": [row.product for row in study.rows],
        "stores": [row.store for row in study.rows],
        "cost": scored_cost(run.span, run.span.play_from, ledger).tolist(),
        "lost_units": ledger.lost[:, scored].sum(axis=1).tolist(),
        "forecast_error": error.tolist(),
        "own_sales": sold.tolist(),
        "opened": log.open[:, -1].tolist(),
        "opened_without_stock": bare_openings(log).tolist(),
        "dead": dead.tolist(),
        "dead_but_wanted": wanted.tolist(),
        "emptied": counts.emptied.tolist(),
        "judged": counts.judged.tolist(),
        "periods": len(levels),
        "levels": levels,
        "periods_at_lowest_level": levels.count(LEVELS[0]),
        "periods_at_highest_level": levels.count(LEVELS[-1]),
        "refits": planner.refitted,
    }
    if more is not None:
        result |= more(done, ledger)
    if registry is not None:
        made = Version(run.planner, study.digest, fingerprint(log), settings_of(run), commit())
        result["version"] = registry.save(made)
    return result


def save_result(path: Path, result: dict[str, Any]) -> None:
    write_whole(path, json.dumps(result, sort_keys=True) + "\n")


def read_result(path: Path) -> dict[str, Any] | None:
    """A finished result, or None if there is none that can be read."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    return found if isinstance(found, dict) and "stamp" in found else None
