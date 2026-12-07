"""Command-line interface entry point for ForgeRoute."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from forgeroute import __version__
from forgeroute.generator import GenerationOptions, generate_for_project
from forgeroute.parser import parse_models

BACKENDS = ("default", "mysql", "file")
FRAMEWORKS = ("fastapi", "flask", "litestar")
MYSQL_DRIVERS = ("pymysql", "mysql-connector", "sqlalchemy")
FILE_FORMATS = ("json", "jsonl", "csv")
LAYOUTS = ("separate", "grouped")


def build_parser() -> argparse.ArgumentParser:
    """Build and return the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="forgeroute",
        description=(
            "Scan Pydantic models in projectDIR/models/ "
            "and generate RESTful CRUD routes."
        ),
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    # `forgeroute scan <project_dir>`
    scan_parser = subparsers.add_parser(
        "scan",
        help="List discovered Pydantic BaseModel classes in projectDIR/models/.",
    )
    scan_parser.add_argument(
        "project_dir",
        nargs="?",
        default=Path("."),
        type=Path,
        help=(
            "Path to project directory (scans projectDIR/models/) "
            "or a specific model file."
        ),
    )

    # `forgeroute generate <project_dir> [options]`
    gen_parser = subparsers.add_parser(
        "generate",
        help="Generate CRUD routes and storage adapters from Pydantic models.",
    )
    gen_parser.add_argument(
        "project_dir",
        nargs="?",
        default=Path("."),
        type=Path,
        help=(
            "Path to project directory containing models/ "
            "(default: current directory)."
        ),
    )
    gen_parser.add_argument(
        "-m",
        "--model",
        type=str,
        default=None,
        help="Generate routes only for a specific Pydantic model class name.",
    )
    gen_parser.add_argument(
        "-b",
        "--backend",
        choices=BACKENDS,
        default=None,
        help=(
            "Storage backend mode: 'mysql', 'file', or 'default' "
            "(default: 'default')."
        ),
    )
    gen_parser.add_argument(
        "-f",
        "--framework",
        choices=FRAMEWORKS,
        default=None,
        help=(
            "Target web framework: 'fastapi', 'flask', or 'litestar' "
            "(default: 'fastapi')."
        ),
    )
    gen_parser.add_argument(
        "--mysql-driver",
        choices=MYSQL_DRIVERS,
        default=None,
        help=(
            "MySQL library when --backend=mysql: "
            "'pymysql', 'mysql-connector', or 'sqlalchemy'."
        ),
    )
    gen_parser.add_argument(
        "--file-format",
        choices=FILE_FORMATS,
        default=None,
        help="Serialization format when --backend=file: 'json', 'jsonl', or 'csv'.",
    )
    gen_parser.add_argument(
        "--layout",
        choices=LAYOUTS,
        default=None,
        help=(
            "Output structure: 'separate' (routes/ + repositories/) "
            "or 'grouped' (routes/<model>/router.py + repository.py)."
        ),
    )
    gen_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Custom output root directory (defaults to projectDIR).",
    )
    gen_parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help=(
            "Interactively prompt for any unselected framework, backend, "
            "driver, format, or layout."
        ),
    )
    gen_parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Fail instead of overwriting existing generated files.",
    )

    return parser


def _prompt_choice(label: str, choices: Sequence[str], default: str) -> str:
    options_display = ", ".join(
        f"{idx}) {c}{' [default]' if c == default else ''}"
        for idx, c in enumerate(choices, start=1)
    )
    while True:
        raw = input(f"{label} ({options_display}): ").strip()
        if not raw:
            return default
        if raw.isdigit():
            idx = int(raw)
            if 1 <= idx <= len(choices):
                return choices[idx - 1]
        if raw in choices:
            return raw
        print(f"Invalid selection '{raw}'. Choose one of: {', '.join(choices)}.")


def _resolve_generation_options(args: argparse.Namespace) -> GenerationOptions:
    interactive = bool(args.interactive)

    backend: Any = args.backend
    if backend is None:
        backend = (
            _prompt_choice("Select storage backend", BACKENDS, "default")
            if interactive
            else "default"
        )

    framework: Any = args.framework
    if framework is None:
        framework = (
            _prompt_choice("Select web framework", FRAMEWORKS, "fastapi")
            if interactive
            else "fastapi"
        )

    mysql_driver: Any = args.mysql_driver
    if mysql_driver is None:
        mysql_driver = (
            _prompt_choice("Select MySQL library", MYSQL_DRIVERS, "pymysql")
            if (interactive and backend == "mysql")
            else "pymysql"
        )

    file_format: Any = args.file_format
    if file_format is None:
        file_format = (
            _prompt_choice("Select text file format", FILE_FORMATS, "json")
            if (interactive and backend == "file")
            else "json"
        )

    layout: Any = args.layout
    if layout is None:
        layout = (
            _prompt_choice("Select output folder layout", LAYOUTS, "separate")
            if interactive
            else "separate"
        )

    return GenerationOptions(
        backend=backend,
        framework=framework,
        mysql_driver=mysql_driver,
        file_format=file_format,
        layout=layout,
        output_dir=args.output,
        overwrite=not args.no_overwrite,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the ForgeRoute CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    try:
        if args.command == "scan":
            _, models = parse_models(args.project_dir)
            if not models:
                print(f"No Pydantic models found in {args.project_dir}.")
                return 0
            for spec in models:
                field_summary = ", ".join(
                    f"{f.name}: {f.type_annotation}" for f in spec.fields
                )
                print(f"- {spec.name} ({spec.module_import_path}) -> [{field_summary}]")
            return 0

        if args.command == "generate":
            options = _resolve_generation_options(args)
            artifacts = generate_for_project(
                args.project_dir,
                model_name=args.model,
                options=options,
            )
            for item in artifacts:
                header = (
                    f"Generated {item.model_name} "
                    f"({options.framework} + {options.backend}):"
                )
                print(
                    f"{header}\n"
                    f"  route:   {item.route_file}\n"
                    f"  adapter: {item.adapter_file}"
                )
            return 0
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1
