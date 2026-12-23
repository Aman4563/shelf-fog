#!/usr/bin/env python3
"""Check the text that anyone can read in this repository.

Usage: python3 scripts/check_public_text.py

It refuses claims that are too strong, references to private notes and folders, and model or vendor
names in a heading or in the README's opening. Exit 0 when the text is clean, 1 with one line per
problem, 2 when the files can't be listed or read. Standard library only.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
# An empty suffix covers LICENSE, dotfiles and Git hooks. JSON and lock files are data, not prose.
SUFFIXES = {"", ".md", ".txt", ".py", ".js", ".mjs", ".ts", ".tsx", ".html", ".css"}
SUFFIXES |= {".yml", ".yaml", ".toml"}
# Test inputs and recorded third-party text, which we don't edit, and the patterns themselves.
EXEMPT = (
    "tests/fixtures",
    "web/public/data",
    "scripts/check_public_text.py",
    "tests/unit/test_check_public_text.py",
)
# Spaces are matched as \s+ so that a phrase wrapped over two lines is still found.
OVERCLAIM = re.compile(
    r"\b(state[-\s]+of[-\s]+the[-\s]+art|world'?s\s+(first|best)"
    r"|(the|a|our)\s+(first|best|only)\s+((open[-\s]+source|public|stock|inventory)\s+)*"
    r"(planner|forecaster|benchmark|simulator|study|project|tool|game)"
    r"|(?P<promise>guarantee(s|d|ing)?))\b",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"(\b(not|no|never|without|cannot)|n['\u2019]t)(\s+(a|any|be|been|give|make|offer)){0,2}\s+$",
    re.IGNORECASE,
)
INTERNAL_REFERENCE = re.compile(
    r"\b(milestones?|rulings?)\b|\b(tasks?|gates?)[-_\s]*#?\s*\d+"
    r"|\bdocs/(sdd|plans|research)\b|/Users/",
    re.IGNORECASE,
)
# Digits may follow a name, as in "Qwen3.5" or "gemma4:e4b". Letters may not.
BRAND = re.compile(
    r"(?<![a-z])(GPT|ChatGPT|OpenAI|Claude|Anthropic|Gemini|Gemma|Grok|xAI|Llama|Mistral|Qwen"
    r"|DeepSeek|Chronos|TimesFM|TiRex|Moirai|TabPFN|Amazon|Google)(?![a-z])",
    re.IGNORECASE,
)


def is_checked(name: str) -> bool:
    """Whether this check reads the file, given its path from the repository root."""
    path = PurePosixPath(name)
    return path.suffix in SUFFIXES and not any(path.is_relative_to(item) for item in EXEMPT)


def public_files() -> list[Path]:
    """Tracked files, plus new ones that aren't ignored, so a mistake shows before the commit."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout.decode()
    paths = [ROOT / name for name in listed.split("\0") if name and is_checked(name)]
    return [path for path in paths if path.is_file()]


def overclaims(text: str) -> list[re.Match[str]]:
    """Claims that are too strong. "Not guaranteed" and the like are honest, so they pass."""
    return [
        match
        for match in OVERCLAIM.finditer(text)
        if not (match["promise"] and NEGATED.search(text, 0, match.start()))
    ]


def internal_references(text: str) -> list[re.Match[str]]:
    return list(INTERNAL_REFERENCE.finditer(text))


def is_prose(paragraph: str) -> bool:
    """False for a quote, and for a paragraph with nothing in it but badges or other images."""
    if paragraph.lstrip().startswith(">"):
        return False
    text = re.sub(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])|<[^>]*>", "", paragraph)
    text = re.sub(r"\[\s*\](\([^)]*\)|\[[^\]]*\])", "", text)
    return re.search(r"\w", text) is not None


def outline(page: str) -> tuple[list[str], str]:
    """The level 1 to 3 headings, in Markdown or HTML, and the first paragraph of prose."""
    flags = re.MULTILINE | re.DOTALL | re.IGNORECASE
    text = re.sub(r"<!--.*?-->", "", page, flags=flags)
    text = re.sub(r"^ {0,3}(```|~~~).*?^ {0,3}\1[`~]*[ \t]*$", "", text, flags=flags)
    html = r"<h([1-6])\b[^>]*>(.*?)</h\1\s*>"
    headings = [m[2].strip() for m in re.finditer(html, text, flags) if int(m[1]) <= 3]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in [*re.sub(html, "\n\n", text, flags=flags).splitlines(), ""]:
        hashes = re.match(r" {0,3}(#{1,6})(\s|$)", line)
        underline = re.fullmatch(r" {0,3}(=+|-+)\s*", line)
        if underline and current and not current[0].lstrip().startswith(">"):
            headings.append("\n".join(current))
            current = []
        elif hashes or underline or not line.strip():
            paragraphs.append("\n".join(current))
            current = []
            if hashes and len(hashes[1]) <= 3:
                headings.append(line.strip())
        else:
            current.append(line)
    return headings, next(filter(is_prose, paragraphs), "")


def brands(name: str, text: str) -> list[str]:
    """Names in the headings of a page, and in the opening paragraph of the README."""
    if PurePosixPath(name).suffix not in {".md", ".html"}:
        return []
    headings, opening = outline(text)
    if name == "README.md":
        if not headings:
            raise ValueError("the README has no heading")
        headings = [*headings, opening]
    return [match.group() for match in BRAND.finditer("\n".join(headings))]


def problems(name: str, text: str) -> list[str]:
    """One line per problem in one file."""
    checks: tuple[tuple[str, Callable[[str], list[re.Match[str]]]], ...] = (
        ("too strong a claim", overclaims),
        ("private reference", internal_references),
    )
    found = [
        f"{name}:{text.count(chr(10), 0, match.start()) + 1}: {label}: {match.group()!r}"
        for label, find in checks
        for match in find(text)
    ]
    return found + [
        f"{name}: name in a heading or the opening: {word!r}" for word in brands(name, text)
    ]


def main() -> int:
    try:
        files = public_files()
        if ROOT / "README.md" not in files:
            raise ValueError("the README was not found")
        found = [
            line
            for path in files
            for line in problems(
                path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8")
            )
        ]
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"check-public-text: {error}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    print(f"check-public-text: {len(files)} files, {len(found)} problems", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
