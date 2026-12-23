from pathlib import Path

import pytest
from typer.testing import CliRunner

from shelffog import __version__, cli
from shelffog.cli import app
from shelffog.data import DataError


def test_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert (result.exit_code, result.output.strip()) == (0, __version__)


def test_fetch_refuses_an_unknown_source() -> None:
    result = CliRunner().invoke(app, ["fetch", "nothing"])
    assert result.exit_code == 2
    assert "vn2" in result.output


def test_fetch_reports_a_failed_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> Path:
        raise DataError("no network")

    monkeypatch.setattr(cli, "fetch", fail)
    result = CliRunner().invoke(app, ["fetch", "vn2"])
    assert result.exit_code == 1
    assert "no network" in result.output
