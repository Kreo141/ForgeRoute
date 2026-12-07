"""CRUD route code generation logic."""

from __future__ import annotations

from pathlib import Path

from forgeroute.parser import ModelSpec


def render_crud_routes(model: ModelSpec) -> str:
    """Render CRUD route Python source code from a parsed ModelSpec."""
    raise NotImplementedError("Route rendering is not implemented yet.")


def write_routes(content: str, output_path: Path) -> None:
    """Write generated CRUD route code to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
