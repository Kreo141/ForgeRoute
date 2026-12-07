"""Utilities for loading and inspecting Pydantic models."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class FieldSpec:
    """Metadata extracted from a single Pydantic model field."""

    name: str
    type_annotation: str
    required: bool = True


@dataclass(slots=True)
class ModelSpec:
    """Normalized representation of a Pydantic model for route generation."""

    name: str
    fields: list[FieldSpec]


def parse_models(source_path: Path, model_name: str | None = None) -> list[ModelSpec]:
    """Extract Pydantic model specifications from a Python source file."""
    raise NotImplementedError("Model parsing is not implemented yet.")
