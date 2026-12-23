"""Command line entry point."""

from pathlib import Path
from typing import Annotated

import typer

from shelffog import __version__
from shelffog.data import DataError, fetch, sources

app = typer.Typer(add_completion=False)
CACHE = Path(".cache")


def _print_version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Show what an empty shelf hides from a shop."""
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


@app.command("fetch")
def fetch_source(
    name: Annotated[str, typer.Argument(help="vn2, or browser-model for the browser check.")],
) -> None:
    """Download a pinned source into .cache and check every file's hash."""
    known = sources()
    if name not in known:
        raise typer.BadParameter(f"choose one of: {', '.join(known)}")
    source = known[name]
    try:
        folder = fetch(name, CACHE, source)
    except DataError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{folder} holds {len(source.files)} checked files")
    typer.echo(f"Source: {source.source}  Licence: {source.licence}")
