"""Utilities for scanning `projectDIR/models/` and inspecting Pydantic models."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def to_snake_case(name: str) -> str:
    """Convert PascalCase or camelCase to snake_case."""
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def pluralize(word: str) -> str:
    """Simple English pluralizer for REST endpoint names and table names."""
    if word.endswith(("s", "x", "z", "ch", "sh")):
        return f"{word}es"
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return f"{word[:-1]}ies"
    return f"{word}s"


@dataclass(slots=True)
class FieldSpec:
    """Metadata extracted from a single Pydantic model field."""

    name: str
    type_annotation: str
    required: bool = True
    default_repr: str | None = None
    is_primary_key: bool = False
    constraints: dict[str, Any] = field(default_factory=dict)

    @property
    def sql_type(self) -> str:
        """Map Python/Pydantic type annotation to a standard MySQL column type."""
        base = self._strip_optional(self.type_annotation)
        max_len = self.constraints.get("max_length")
        mapping = {
            "int": "INT",
            "str": f"VARCHAR({max_len})" if max_len else "VARCHAR(255)",
            "float": "DOUBLE",
            "bool": "BOOLEAN",
            "bytes": "BLOB",
            "Decimal": "DECIMAL(18, 4)",
            "datetime": "DATETIME",
            "date": "DATE",
            "time": "TIME",
            "UUID": "CHAR(36)",
        }
        if base in mapping:
            return mapping[base]
        if base.startswith(("list", "List", "dict", "Dict", "set", "Set")):
            return "JSON"
        return "TEXT"

    @property
    def python_base_type(self) -> str:
        """Return core non-optional Python type string (e.g. 'int', 'str')."""
        return self._strip_optional(self.type_annotation)

    @staticmethod
    def _strip_optional(type_str: str) -> str:
        cleaned = type_str.strip()
        if cleaned.startswith("Optional[") and cleaned.endswith("]"):
            return cleaned[9:-1].strip()
        if "|" in cleaned:
            parts = [p.strip() for p in cleaned.split("|") if p.strip() != "None"]
            if len(parts) == 1:
                return parts[0]
        return cleaned


@dataclass(slots=True)
class ModelSpec:
    """Normalized representation of a Pydantic model for CRUD route generation."""

    name: str
    module_import_path: str
    source_file: Path
    fields: list[FieldSpec]

    @property
    def snake_name(self) -> str:
        return to_snake_case(self.name)

    @property
    def plural_name(self) -> str:
        return pluralize(self.snake_name)

    @property
    def table_name(self) -> str:
        return self.plural_name

    @property
    def route_prefix(self) -> str:
        return f"/{self.plural_name}"

    @property
    def id_field(self) -> FieldSpec:
        """Return the detected primary key field (defaults to `id: int` if absent)."""
        for f in self.fields:
            if f.is_primary_key:
                return f
        return FieldSpec(
            name="id",
            type_annotation="int",
            required=False,
            is_primary_key=True,
        )

    @property
    def has_explicit_id(self) -> bool:
        return any(f.is_primary_key for f in self.fields)


def discover_models_dir(target: Path) -> tuple[Path, list[Path]]:
    """Resolve `project_dir` and list Python files under `projectDIR/models/`.

    Accepts either:
    - `projectDIR` (scans `projectDIR/models/*.py`),
    - `projectDIR/models` directly, or
    - a single `.py` file inside `projectDIR/models/` or standalone.
    """
    resolved = target.resolve()
    if resolved.is_file():
        if resolved.parent.name == "models":
            project_dir = resolved.parent.parent
        else:
            project_dir = resolved.parent
        return project_dir, [resolved]

    if resolved.is_dir():
        if resolved.name == "models":
            models_dir = resolved
            project_dir = resolved.parent
        else:
            project_dir = resolved
            models_dir = resolved / "models"

        if not models_dir.is_dir():
            raise FileNotFoundError(
                f"Models directory not found: {models_dir}. "
                "Create `models/` inside your project directory with Pydantic models."
            )

        py_files = sorted(
            p for p in models_dir.rglob("*.py") if not p.name.startswith("_")
        )
        return project_dir, py_files

    raise FileNotFoundError(f"Target path does not exist: {target}")


def parse_models(
    target_path: Path,
    model_name: str | None = None,
) -> tuple[Path, list[ModelSpec]]:
    """Scan `projectDIR/models/` (or a specific file) and extract Pydantic models."""
    project_dir, py_files = discover_models_dir(target_path)
    discovered: list[ModelSpec] = []

    for py_file in py_files:
        module_import = _compute_import_path(project_dir, py_file)
        specs = _extract_from_file(py_file, project_dir, module_import)
        for spec in specs:
            if model_name is None or spec.name == model_name:
                discovered.append(spec)

    if model_name and not discovered:
        raise ValueError(
            f"Pydantic model '{model_name}' was not found under {target_path}."
        )

    return project_dir, discovered


def _compute_import_path(project_dir: Path, py_file: Path) -> str:
    try:
        rel = py_file.resolve().relative_to(project_dir.resolve())
        parts = list(rel.with_suffix("").parts)
        return ".".join(parts)
    except ValueError:
        return py_file.stem


def _extract_from_file(
    py_file: Path,
    project_dir: Path,
    module_import: str,
) -> list[ModelSpec]:
    """Attempt runtime Pydantic v2 inspection first, falling back to AST inspection."""
    runtime_specs = _try_runtime_pydantic_inspect(py_file, project_dir, module_import)
    if runtime_specs is not None:
        return runtime_specs
    return _ast_inspect_models(py_file, module_import)


def _try_runtime_pydantic_inspect(
    py_file: Path,
    project_dir: Path,
    module_import: str,
) -> list[ModelSpec] | None:
    """Import the module dynamically if `pydantic` is available in this environment."""
    try:
        import pydantic
    except ImportError:
        return None

    added_path = str(project_dir.resolve())
    path_inserted = False
    if added_path not in sys.path:
        sys.path.insert(0, added_path)
        path_inserted = True

    try:
        mod_name = f"_forgeroute_scan_{module_import.replace('.', '_')}"
        spec = importlib.util.spec_from_file_location(mod_name, py_file)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return None
    finally:
        if path_inserted and added_path in sys.path:
            sys.path.remove(added_path)

    ast_annotations = _collect_ast_annotations(py_file)
    results: list[ModelSpec] = []

    for attr_name, obj in vars(module).items():
        if (
            isinstance(obj, type)
            and issubclass(obj, pydantic.BaseModel)
            and obj is not pydantic.BaseModel
            and obj.__module__ == module.__name__
        ):
            class_ann = ast_annotations.get(attr_name, {})
            fields = _extract_pydantic_v2_fields(obj, class_ann)
            _mark_primary_key(fields, attr_name)
            results.append(
                ModelSpec(
                    name=attr_name,
                    module_import_path=module_import,
                    source_file=py_file,
                    fields=fields,
                )
            )
    return results


def _extract_pydantic_v2_fields(
    model_cls: Any,
    ast_ann: dict[str, str],
) -> list[FieldSpec]:
    fields: list[FieldSpec] = []
    model_fields = getattr(model_cls, "model_fields", {})
    for fname, finfo in model_fields.items():
        type_str = ast_ann.get(fname) or _format_type_annotation(finfo.annotation)
        required = bool(finfo.is_required())
        default_repr: str | None = None
        if not required:
            default_val = finfo.default
            if repr(default_val) != "PydanticUndefined":
                default_repr = repr(default_val)

        constraints: dict[str, Any] = {}
        for meta in getattr(finfo, "metadata", []) or []:
            for attr in ("gt", "ge", "lt", "le", "min_length", "max_length", "pattern"):
                if hasattr(meta, attr) and getattr(meta, attr) is not None:
                    constraints[attr] = getattr(meta, attr)

        fields.append(
            FieldSpec(
                name=fname,
                type_annotation=type_str,
                required=required,
                default_repr=default_repr,
                constraints=constraints,
            )
        )
    return fields


def _format_type_annotation(annotation: Any) -> str:
    if annotation is None:
        return "Any"
    if isinstance(annotation, type):
        return annotation.__name__
    text = str(annotation)
    return text.replace("typing.", "")


def _collect_ast_annotations(py_file: Path) -> dict[str, dict[str, str]]:
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))
    mapping: dict[str, dict[str, str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            fmap: dict[str, str] = {}
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(
                    stmt.target, ast.Name
                ):
                    fmap[stmt.target.id] = ast.unparse(stmt.annotation)
            mapping[node.name] = fmap
    return mapping


def _ast_inspect_models(py_file: Path, module_import: str) -> list[ModelSpec]:
    """Static AST parser for Pydantic BaseModel classes without importing code."""
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))

    pydantic_bases: set[str] = {"BaseModel", "pydantic.BaseModel"}
    results: list[ModelSpec] = []

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        base_names = {ast.unparse(b) for b in node.bases}
        if not (base_names & pydantic_bases):
            continue

        pydantic_bases.add(node.name)
        fields: list[FieldSpec] = []

        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(
                stmt.target, ast.Name
            ):
                continue
            fname = stmt.target.id
            if fname.startswith("_") or fname == "model_config":
                continue

            type_str = ast.unparse(stmt.annotation)
            required = True
            default_repr: str | None = None
            constraints: dict[str, Any] = {}

            if stmt.value is not None:
                required, default_repr, constraints = _parse_ast_field_value(stmt.value)

            fields.append(
                FieldSpec(
                    name=fname,
                    type_annotation=type_str,
                    required=required,
                    default_repr=default_repr,
                    constraints=constraints,
                )
            )

        _mark_primary_key(fields, node.name)
        results.append(
            ModelSpec(
                name=node.name,
                module_import_path=module_import,
                source_file=py_file,
                fields=fields,
            )
        )

    return results


def _parse_ast_field_value(
    val_node: ast.expr,
) -> tuple[bool, str | None, dict[str, Any]]:
    """Inspect default value or `Field(...)` call on an annotated assignment."""
    constraints: dict[str, Any] = {}

    if isinstance(val_node, ast.Call):
        func_name = ast.unparse(val_node.func)
        if func_name in {"Field", "pydantic.Field"}:
            required = True
            default_repr: str | None = None

            if val_node.args:
                first_arg = val_node.args[0]
                if not (
                    isinstance(first_arg, ast.Constant) and first_arg.value is Ellipsis
                ):
                    required = False
                    default_repr = ast.unparse(first_arg)

            for kw in val_node.keywords:
                if kw.arg == "default":
                    if not (
                        isinstance(kw.value, ast.Constant)
                        and kw.value.value is Ellipsis
                    ):
                        required = False
                        default_repr = ast.unparse(kw.value)
                elif kw.arg == "default_factory":
                    required = False
                    default_repr = f"{ast.unparse(kw.value)}()"
                elif kw.arg in {
                    "gt",
                    "ge",
                    "lt",
                    "le",
                    "min_length",
                    "max_length",
                    "pattern",
                }:
                    try:
                        constraints[kw.arg] = ast.literal_eval(kw.value)
                    except Exception:
                        constraints[kw.arg] = ast.unparse(kw.value)

            return required, default_repr, constraints

    return False, ast.unparse(val_node), constraints


def _mark_primary_key(fields: list[FieldSpec], model_name: str) -> None:
    """Identify the primary key field on the model (e.g. `id` or `<model>_id`)."""
    snake = to_snake_case(model_name)
    candidates = ("id", f"{snake}_id")
    for candidate in candidates:
        for f in fields:
            if f.name == candidate:
                f.is_primary_key = True
                return
