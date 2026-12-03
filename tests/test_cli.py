# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from hindsight import __version__
from hindsight.cli import build_parser, main


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_starts_app():
    assert build_parser().parse_args([]).command is None


def test_save_command():
    assert build_parser().parse_args(["save"]).command == "save"


def test_unknown_command_is_usage_error():
    with pytest.raises(SystemExit) as exc:
        main(["bogus"])
    assert exc.value.code == 2
