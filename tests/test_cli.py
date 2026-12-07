"""CLI entry point smoke tests."""

from __future__ import annotations

from pathlib import Path

from forgeroute import __version__
from forgeroute.cli import main


def test_version_defined() -> None:
    assert __version__ == "0.1.0"


def test_cli_no_args_prints_help(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main([])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "forgeroute" in captured.out


def test_cli_generate_command(sample_model_file: Path) -> None:
    exit_code = main(["generate", str(sample_model_file), "--model", "Item"])
    assert exit_code == 0
