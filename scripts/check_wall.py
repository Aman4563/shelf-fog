#!/usr/bin/env python3
"""Check that no planner can import what a shop can't know.

Usage: python3 scripts/check_wall.py

Inside src/shelffog, only shop.py opens the demand and the ledger. No other module may import
shop.py, the evaluation or the tests, and only the command line may load the recorded sales. The
usual ways around an import statement are refused too.

In the folder eval, which may open both, a shop is only run by ``replay``. So nothing is measured
that is not in the roster, whose planners are all tested for peeking. There, only periods.py makes a
``Demand``, and it refuses the dates that are kept for a final test, unless it is shown the ``Key``.
Only final.py may take that key, and nobody may import final.py. Only studies.py reads the files and
makes a ``Shop``.

Of the scripts and tests, only the ones named below read files of sales, and fewer may play what
they read. The key and final.py are for the tests of these two, which make up their sales. This
refuses the plain ways around final.py, not all of them.

Exit 0 when the wall holds, 1 with one line per problem, 2 when a file can't be read. Standard
library only.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "shelffog"
EVALUATION = ROOT / "eval"
OTHERS = (ROOT / "scripts", ROOT / "tests")
TRUTH = "shop.py"
LOADS_DATA = "cli.py"
# Modules of this package that need care, and the names that every module may take from them.
GUARDED: dict[str, set[str]] = {
    "shelffog.shop": set(),
    "shelffog.data": {"Row"},
    "shelffog.cli": set(),
    "eval.periods": set(),
}
OUTSIDE = {"eval", "tests", "support", "scripts"}
BACK_DOORS = {
    "builtins",
    "ctypes",
    "gc",
    "importlib",
    "inspect",
    "pickle",
    "runpy",
    "subprocess",
    "sys",
}
# Names of shop.py, refused wherever they come from: another module may have imported them.
SEALED = {"Demand", "Ledger", "Shop", "replay", "replay_with_notes"}
CALLS = {"__import__", "compile", "eval", "exec"}
# In the folder eval: the names that only one module may take.
KEEPERS = {
    "Demand": "periods.py",
    "Key": "final.py",
    "opened_by": "periods.py",
    "Shop": "studies.py",
    "load_vn2": "studies.py",
    "load_lt": "studies.py",
}
DOOR = "eval.final"  # run by hand or by the workflow, never by another module
# In scripts and tests: who may read files of sales. The tests in tests/unit write small ones first.
READS = {"load_vn2", "load_lt"}
# Who may also play what it reads. The bundle's game ends before the year of the final test, and the
# organiser's begins after it.
PLAYERS = {
    "scripts/make_bundle.py",
    "scripts/make_reference.py",
    "tests/data/test_bundle.py",
    "tests/data/test_official_game.py",
}
READERS = PLAYERS | {
    "scripts/profile_fresh.py",
    "tests/data/test_fresh.py",
    "tests/data/test_open_sales.py",
    "tests/data/test_vn2.py",
    "tests/unit/test_data.py",
    "tests/unit/test_lt.py",
    "tests/unit/test_profile_fresh.py",
    "tests/unit/test_runs.py",
}
TRY_THE_DOOR = {
    "tests/unit/test_final.py",
    "tests/unit/test_periods.py",
    "tests/unit/test_studies.py",
}
PRIVATE = {"_demand", "_entries", "_not_observed", "_opens", "_roster", "_start", "_wanted"}
FRAMES = {
    "__closure__",
    "__globals__",
    "__subclasses__",
    "__traceback__",
    "_getframe",
    "ag_frame",
    "cell_contents",
    "cr_frame",
    "f_back",
    "f_builtins",
    "f_globals",
    "f_locals",
    "gi_frame",
    "tb_frame",
    "tb_next",
}
ATTRIBUTES = PRIVATE | FRAMES | BACK_DOORS | SEALED


def imported(node: ast.Import | ast.ImportFrom, name: str) -> Iterator[tuple[str, str]]:
    """Each import as a module and a name in it. The name is empty for a whole module."""
    if isinstance(node, ast.Import):
        yield from ((alias.name, "") for alias in node.names)
        return
    module = node.module or ""
    if node.level:
        parents = ("shelffog", *PurePosixPath(name).parts[:-1])
        above = parents[: len(parents) - node.level + 1]
        module = ".".join((*above, *([module] if module else [])))
    for alias in node.names:
        whole = f"{module}.{alias.name}"
        yield (whole, "") if whole in GUARDED else (module, alias.name)


def refusal(module: str, taken: str, name: str) -> str | None:
    """Why this import is refused, or None."""
    top = module.partition(".")[0]
    if top in OUTSIDE:
        return f"{module} belongs to the evaluation or the tests"
    if top in BACK_DOORS:
        return f"{module} can reach around the wall"
    if taken in BACK_DOORS | CALLS | SEALED | PRIVATE:
        return f"{taken} is refused, also from {module}"
    if top == "shelffog" and not taken:
        return f"{module}: import names, not whole modules of this package"
    if module not in GUARDED or taken in GUARDED[module]:
        return None
    if module == "shelffog.data" and name == LOADS_DATA:
        return None
    return f"{taken} from {module} is not for planners"


def problems(name: str, text: str) -> list[str]:
    """One line per problem in one module, given its path inside the package."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            reasons = (refusal(module, taken, name) for module, taken in imported(node, name))
            found += [(node.lineno, reason) for reason in reasons if reason]
        elif isinstance(node, ast.Name) and node.id in CALLS:
            found.append((node.lineno, f"{node.id} can reach around the wall"))
        elif isinstance(node, ast.Attribute) and node.attr in ATTRIBUTES:
            found.append((node.lineno, f".{node.attr} can reach around the wall"))
    return [f"{name}:{line}: {reason}" for line, reason in sorted(found)]


def evaluation_refusal(node: ast.AST, name: str) -> str | None:
    """Why a module of the evaluation may not hold this, or None."""
    roster = "run a planner of the roster with replay"
    if isinstance(node, ast.Attribute):
        if node.attr in PRIVATE:
            return f"{node.attr}: {roster}"
        if KEEPERS.get(node.attr, name) != name:
            return f"{node.attr} is for {KEEPERS[node.attr]} only"
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "step":
            return f"step: {roster}"
    elif isinstance(node, ast.Import | ast.ImportFrom):
        for module, taken in imported(node, name):
            if taken in PRIVATE:
                return f"{taken}: {roster}"
            if KEEPERS.get(taken, name) != name:
                return f"{taken} is for {KEEPERS[taken]} only"
            if DOOR in (module, f"{module}.{taken}"):
                return f"{DOOR} is run, not imported"
            whole = ("shelffog.shop", "shelffog.data", "eval.periods")
            if module in whole and taken in ("", "*"):
                return f"{module}: import names, not the whole module"
    return None


def evaluation_problems(name: str, text: str) -> list[str]:
    """One line per way around the roster or the open dates in a module of the evaluation."""
    found = [
        (node.lineno, reason)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.expr | ast.stmt) and (reason := evaluation_refusal(node, name))
    ]
    return [f"eval/{name}:{line}: {reason}" for line, reason in sorted(found)]


def taken_by(node: ast.AST, name: str) -> Iterator[str]:
    """The names and modules that a script or a test takes with this."""
    if isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, ast.Name) and node.id in READS:  # after an import of everything
        yield node.id
    elif isinstance(node, ast.Import | ast.ImportFrom):
        for module, taken in imported(node, name):
            yield from (module, taken, f"{module}.{taken}")


def other_refusal(taken: str, name: str) -> str | None:
    """Why a script or a test may not take this, or None."""
    if taken in ("Key", "opened_by", DOOR) and name not in TRY_THE_DOOR:
        return f"{taken} is for the final test, and for tests that make up their sales"
    if taken in READS and name not in READERS:
        return f"{taken} reads files of sales, and this file is not in READERS"
    if taken in SEALED and name in READERS - PLAYERS:
        return f"{taken}: this file reads sales, so it may not play them"
    return None


def other_problems(name: str, text: str) -> list[str]:
    """One line per way around final.py in a script or a test, given its path."""
    found = {
        (node.lineno, reason)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.expr | ast.stmt)
        for taken in taken_by(node, name)
        if (reason := other_refusal(taken, name))
    }
    return [f"{name}:{line}: {reason}" for line, reason in sorted(found)]


def main() -> int:
    try:
        files = sorted(PACKAGE.rglob("*.py"))
        if not files:
            raise ValueError(f"no module in {PACKAGE}")
        names = {path.relative_to(PACKAGE).as_posix(): path for path in files}
        found = [
            line
            for name, path in names.items()
            if name != TRUTH
            for line in problems(name, path.read_text(encoding="utf-8"))
        ]
        for path in sorted(EVALUATION.rglob("*.py")):
            name = path.relative_to(EVALUATION).as_posix()
            found += evaluation_problems(name, path.read_text(encoding="utf-8"))
        for folder in OTHERS:
            for path in sorted(folder.rglob("*.py")):
                name = path.relative_to(folder.parent).as_posix()
                found += other_problems(name, path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError) as error:
        print(f"check-wall: {error}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    print(f"check-wall: {len(files)} modules, {len(found)} problems", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
