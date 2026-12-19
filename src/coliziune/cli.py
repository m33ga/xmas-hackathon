"""The `coliziune` command line. Each area adds its own command group here (docs/contracts.md section 11)."""

import logging
import os

import typer

from coliziune import __version__
from coliziune.db import apply_migrations, connect

app = typer.Typer(help="Coliziune: review of Moldovan draft laws.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
app.add_typer(db_app, name="db")


@app.callback()
def main() -> None:
    level = os.environ.get("LOG_LEVEL", "INFO")
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@db_app.command("migrate")
def db_migrate() -> None:
    """Apply pending migrations from db/migrations."""
    with connect() as conn:
        applied = apply_migrations(conn)
    typer.echo(f"applied {len(applied)} migration(s)" + (": " + ", ".join(applied) if applied else ""))
