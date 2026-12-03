import json
from dataclasses import asdict
from enum import Enum
from pathlib import Path
from typing import Optional

import typer

from repo_atlas.adapters.filesystem import LocalSourceReader
from repo_atlas.app.mapping import map_repository
from repo_atlas.domain.export import markdown

app = typer.Typer(help="Map Python modules with source locations; current development foundation.")


class OutputFormat(str, Enum):
    json = "json"
    markdown = "markdown"


@app.command()
def scan(
    root: Path = typer.Argument(..., help="Explicit repository root to read"),
    format: OutputFormat = typer.Option(OutputFormat.json, "--format"),
    output: Optional[Path] = typer.Option(None, "--output"),
) -> None:
    """Read bounded Python sources and export an evidence map."""
    try:
        snapshot = map_repository(str(root), LocalSourceReader())
        result = markdown(snapshot) if format == OutputFormat.markdown else json.dumps(asdict(snapshot), ensure_ascii=False, indent=2)
        if output is None:
            typer.echo(result)
        else:
            output.write_text(result, encoding="utf-8")
    except (OSError, ValueError) as exc:
        typer.echo(f"Cannot map repository: {exc}", err=True)
        raise typer.Exit(2) from exc


@app.command()
def status() -> None:
    """Show the implemented scope without claiming unfinished model abilities."""
    typer.echo("Development: Python source mapping and export. Web workspace and model tasks are pending.")
