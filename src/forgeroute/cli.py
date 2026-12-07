"""Command-line interface entry point for ForgeRoute."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from forgeroute import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build and return the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="forgeroute",
        description="Generate CRUD routes from Pydantic models.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    gen_parser = subparsers.add_parser(
        "generate",
        help="Generate CRUD routes from a Python file containing Pydantic models.",
    )
    gen_parser.add_argument(
        "source",
        type=Path,
        help="Path to the Python file defining the Pydantic model(s).",
    )
    gen_parser.add_argument(
        "-m",
        "--model",
        type=str,
        default=None,
        help="Specific Pydantic model class name to generate routes for.",
    )
    gen_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Destination file or directory for the generated route code.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the ForgeRoute CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "generate":
        # Placeholder hook into parser & generator modules
        print(f"Target source: {args.source} (model={args.model}, output={args.output})")
        return 0

    return 1
