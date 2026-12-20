from typer.testing import CliRunner

from coliziune import __version__
from coliziune.cli import app


def test_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_the_bootstrap_fetches_only_the_laws_since_the_snapshot():
    from coliziune.ops.daily import BOOTSTRAP_SCHEDULE, load_schedule

    steps = load_schedule(BOOTSTRAP_SCHEDULE).steps
    runs = [step.run for step in steps if step.run.startswith("gazette")]
    assert runs == [
        "gazette sync --since 2009-04-14 --until 2009-04-14",
        "gazette sync --laws-only --since 2019-01-12",
    ]
    assert [s.run for s in steps if s.run.startswith("corpus")] == [
        "corpus rebuild --act cp --base-only",
        "corpus import-snapshot --act cp --replay",
        "corpus index --changed-only",
    ]
