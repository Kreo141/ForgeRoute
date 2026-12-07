"""ForgeRoute: CLI tool that generates CRUD routes from Pydantic models."""

from forgeroute.generator import (
    GeneratedArtifact,
    GenerationOptions,
    generate_for_project,
)
from forgeroute.parser import FieldSpec, ModelSpec, parse_models

__version__ = "0.1.0"
__all__ = [
    "__version__",
    "FieldSpec",
    "GeneratedArtifact",
    "GenerationOptions",
    "ModelSpec",
    "generate_for_project",
    "parse_models",
]
