from typer.testing import CliRunner

from coliziune import __version__
from coliziune.cli import app


def test_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_gazette_sync_takes_since_or_days_not_both():
    result = CliRunner().invoke(app, ["gazette", "sync", "--since", "2026-01-01", "--days", "14"])
    assert result.exit_code == 2
    assert "not both" in result.output


def test_the_bootstrap_does_not_backfill_the_gazette():
    from coliziune.ops.daily import BOOTSTRAP_SCHEDULE, load_schedule

    runs = [step.run for step in load_schedule(BOOTSTRAP_SCHEDULE).steps if step.run.startswith("gazette")]
    assert runs == ["gazette sync --since 2009-04-14 --until 2009-04-14", "gazette sync --days 14"]
