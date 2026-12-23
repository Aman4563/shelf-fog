#!/usr/bin/env python3
"""Check that no planner can import what a shop can't know.

Usage: python3 scripts/check_wall.py

Inside src/shelffog, only shop.py opens the demand and the ledger. No other module may import
shop.py, the evaluation or the tests, and only the command line may load the recorded sales. The
usual ways around an import statement are refused too. Exit 0 when the wall holds, 1 with one line
per problem, 2 when a file can't be read. Standard library only.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "shelffog"
TRUTH = "shop.py"
LOADS_DATA = "cli.py"
# Modules of this package that need care, and the names that every module may take from them.
GUARDED: dict[str, set[str]] = {
    "shelffog.shop": set(),
    "shelffog.data": {"Row"},
    "shelffog.cli": set(),
}
OUTSIDE = {"eval", "tests", "support", "scripts"}
BACK_DOORS = {"builtins", "ctypes", "gc", "importlib", "inspect", "sys"}
CALLS = {"__import__", "compile", "eval", "exec"}
ATTRIBUTES = {"_demand", "_entries", "_not_observed", "_wanted", "__globals__", "__subclasses__"}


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
            found.append((node.lineno, f"{node.attr} is sealed"))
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
    except (OSError, SyntaxError, ValueError) as error:
        print(f"check-wall: {error}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    print(f"check-wall: {len(files)} modules, {len(found)} problems", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
