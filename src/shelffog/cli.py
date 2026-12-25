"""Command line entry point."""

import json
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from shelffog import __version__
from shelffog.batch import PLANNER, BatchError, run
from shelffog.data import DataError, fetch, sources
from shelffog.logfile import LogError, doubts, read_log

app = typer.Typer(add_completion=False)
CACHE = Path(".cache")
LOG, WEEKS = CACHE / "shop" / "log.json", CACHE / "shop" / "weeks"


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
    name: Annotated[str, typer.Argument(help="vn2, fresh-lt, fresh-50k or browser-model.")],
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


@app.command("run")
def run_weeks(
    until: Annotated[
        datetime, typer.Option(formats=["%Y-%m-%d"], help="A day of the last week to order for.")
    ],
    log: Annotated[Path, typer.Option(help="The shop's log, a JSON file.")] = LOG,
    out: Annotated[Path, typer.Option(help="The folder for the weeks.")] = WEEKS,
    planner: Annotated[str, typer.Option(help="A planner of the roster.")] = PLANNER,
) -> None:
    """Write what to order, one file per week, from a shop's own log.

    A second call gives the same files again.
    """
    if not log.exists():
        typer.echo(
            f"{log} isn't there. eval/shop_log.py writes the log of a simulated shop.", err=True
        )
        raise typer.Exit(1)
    try:
        found, first = read_log(log)
        for line in doubts(found):
            typer.echo(f"{log.name}: {line}", err=True)
        new = run(found, first, until.date(), out, planner)
    except (BatchError, LogError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{new} new weeks in {out}, for: {json.loads(log.read_text('utf-8')).get('what')}")
