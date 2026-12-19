from typer.testing import CliRunner

from coliziune import __version__
from coliziune.cli import app


def test_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__
