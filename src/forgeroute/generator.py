"""CRUD route and storage adapter generation pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from forgeroute.parser import ModelSpec, parse_models
from forgeroute.templates import (
    BackendMode,
    FileFormat,
    FrameworkTarget,
    MySQLDriver,
    render_route_module,
    render_storage_adapter,
)

OutputLayout = Literal["separate", "grouped"]


@dataclass(slots=True)
class GenerationOptions:
    """Configuration options controlling CRUD route & adapter generation."""

    backend: BackendMode = "default"
    framework: FrameworkTarget = "fastapi"
    mysql_driver: MySQLDriver = "pymysql"
    file_format: FileFormat = "json"
    layout: OutputLayout = "separate"
    output_dir: Path | None = None
    overwrite: bool = True


@dataclass(slots=True)
class GeneratedArtifact:
    """Paths produced for a single Pydantic model."""

    model_name: str
    route_file: Path
    adapter_file: Path


def generate_for_project(
    target_path: Path,
    *,
    model_name: str | None = None,
    options: GenerationOptions | None = None,
) -> list[GeneratedArtifact]:
    """Discover models in `projectDIR/models/` and generate CRUD routes + adapters."""
    opts = options or GenerationOptions()
    project_dir, models = parse_models(target_path, model_name=model_name)
    if not models:
        raise ValueError(
            f"No Pydantic BaseModel subclasses found under {target_path}."
        )

    base_out = (opts.output_dir or project_dir).resolve()
    artifacts: list[GeneratedArtifact] = []

    for model in models:
        route_path, adapter_path, adapter_import = _resolve_output_paths(
            project_dir=project_dir,
            base_out=base_out,
            model=model,
            layout=opts.layout,
        )

        adapter_code = render_storage_adapter(
            model,
            opts.backend,
            mysql_driver=opts.mysql_driver,
            file_format=opts.file_format,
        )
        route_code = render_route_module(
            model,
            opts.framework,
            adapter_import_path=adapter_import,
        )

        _ensure_package_init(adapter_path.parent, stop_at=base_out)
        _ensure_package_init(route_path.parent, stop_at=base_out)

        write_code(adapter_code, adapter_path, overwrite=opts.overwrite)
        write_code(route_code, route_path, overwrite=opts.overwrite)

        artifacts.append(
            GeneratedArtifact(
                model_name=model.name,
                route_file=route_path,
                adapter_file=adapter_path,
            )
        )

    return artifacts


def _resolve_output_paths(
    *,
    project_dir: Path,
    base_out: Path,
    model: ModelSpec,
    layout: OutputLayout,
) -> tuple[Path, Path, str]:
    snake = model.snake_name
    if layout == "grouped":
        pkg_dir = base_out / "routes" / snake
        route_path = pkg_dir / "router.py"
        adapter_path = pkg_dir / "repository.py"
    else:
        route_path = base_out / "routes" / f"{snake}_routes.py"
        adapter_path = base_out / "repositories" / f"{snake}_repository.py"

    adapter_import = _module_path_from_root(project_dir, base_out, adapter_path)
    return route_path, adapter_path, adapter_import


def _module_path_from_root(
    project_dir: Path,
    base_out: Path,
    file_path: Path,
) -> str:
    for root in (project_dir.resolve(), base_out.resolve()):
        try:
            rel = file_path.resolve().relative_to(root)
            return ".".join(rel.with_suffix("").parts)
        except ValueError:
            continue
    return file_path.stem


def _ensure_package_init(directory: Path, *, stop_at: Path) -> None:
    """Create `__init__.py` in generated packages up to `stop_at`."""
    directory.mkdir(parents=True, exist_ok=True)
    current = directory.resolve()
    stop_resolved = stop_at.resolve()
    while current != stop_resolved and stop_resolved in current.parents:
        init_file = current / "__init__.py"
        if not init_file.exists():
            init_file.write_text("", encoding="utf-8")
        current = current.parent


def write_code(content: str, output_path: Path, *, overwrite: bool = True) -> None:
    """Write generated Python source code to disk."""
    if output_path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing file: {output_path} (use overwrite=True)."
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
