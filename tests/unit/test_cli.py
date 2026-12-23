from typer.testing import CliRunner

from shelffog import __version__
from shelffog.cli import app


def test_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert (result.exit_code, result.output.strip()) == (0, __version__)
