import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load() -> ModuleType:
    script = ROOT / "scripts" / "check_public_text.py"
    spec = importlib.util.spec_from_file_location("check_public_text", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load()


def test_the_repository_is_clean(capsys: pytest.CaptureFixture[str]) -> None:
    assert check.main() == 0, capsys.readouterr().out


def test_files_are_found() -> None:
    files = check.public_files()
    for name in ("README.md", "LICENSE", ".github/workflows/ci.yml", ".githooks/pre-commit"):
        assert ROOT / name in files


@pytest.mark.parametrize(
    "text",
    [
        "State-of-the-art",
        "state of the\nart",
        "the world's best",
        "the first open-source stock planner",
        "our best forecaster",
        "the only public benchmark",
        "Guaranteed",
        "not only guaranteed",
    ],
)
def test_strong_claims_are_found(text: str) -> None:
    assert check.overclaims(text)


@pytest.mark.parametrize(
    "text",
    ["not guaranteed", "isn't a guarantee", "the first sale", "the first week", "at best"],
)
def test_honest_text_passes(text: str) -> None:
    assert not check.overclaims(text)


@pytest.mark.parametrize(
    "text",
    [
        "Task 3 adds it",
        "task-3",
        "gate 1",
        "Rulings",
        "Milestone two",
        "docs/sdd/notes.md",
        "docs/plans/x.md",
        "/Users/someone/x",
    ],
)
def test_private_references_are_found(text: str) -> None:
    assert check.internal_references(text)


@pytest.mark.parametrize("text", ["each task has tests", "1,140 tasks", "scheduling", "learning"])
def test_plain_words_pass(text: str) -> None:
    assert not check.internal_references(text)


def test_a_problem_names_its_file_and_line() -> None:
    assert check.problems("a.md", "Fine.\nSee the ruling.") == [
        "a.md:2: private reference: 'ruling'"
    ]


@pytest.mark.parametrize("name", ["Qwen3.5", "a GPT-5 planner", "gemma4:e4b", "Chronos-Bolt"])
def test_names_are_found_in_headings_and_the_opening(name: str) -> None:
    assert check.brands("docs/a.md", f"# One\n\n## {name}\n")
    assert check.brands("web/a.html", f"<h1>\n{name}\n</h1>")
    assert check.brands("README.md", f"# One\n\n{name} opens.\n")


def test_names_are_allowed_further_down() -> None:
    assert not check.brands("README.md", "# One\n\nOpening.\n\nThe model is Qwen.\n")
    assert not check.brands("docs/a.md", "# One\n\nThe model is Qwen.\n")
    assert not check.brands("a.py", "# Qwen\n")


@pytest.mark.parametrize("text", ["Maxair", "llamas", "the claudette"])
def test_other_words_are_not_names(text: str) -> None:
    assert not check.BRAND.search(text)


@pytest.mark.parametrize(
    ("page", "headings", "opening"),
    [
        ('<h1 align="center">\nOne\n</h1>\n\nText.', ["One"], "Text."),
        ("One\n===\n\nText.\n\nTwo\n---\n\nMore.", ["One", "Two"], "Text."),
        ("# One\n\n[![CI](b.svg)](u) ![x](y)\n\n> Quote.\n\nText.", ["# One"], "Text."),
        ("# One\n\n```\n# comment\n```\n\nText.\n\n#### Four", ["# One"], "Text."),
    ],
)
def test_outline(page: str, headings: list[str], opening: str) -> None:
    assert check.outline(page) == (headings, opening)


@pytest.mark.parametrize("name", ["a.yaml", "a.tsx", "LICENSE", ".githooks/pre-commit", "a.md"])
def test_text_files_are_checked(name: str) -> None:
    assert check.is_checked(name)


@pytest.mark.parametrize("name", ["a.json", "data.lock", "tests/fixtures/a.md", "a.png"])
def test_other_files_are_not_checked(name: str) -> None:
    assert not check.is_checked(name)
