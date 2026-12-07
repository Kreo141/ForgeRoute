"""Comprehensive unit and CLI tests for ForgeRoute."""

from __future__ import annotations

import ast
import importlib.util
import sys
import tempfile
import types
import unittest
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

from forgeroute import (
    GenerationOptions,
    __version__,
    generate_for_project,
    parse_models,
)
from forgeroute.cli import (
    BACKENDS,
    FILE_FORMATS,
    FRAMEWORKS,
    LAYOUTS,
    MYSQL_DRIVERS,
    main,
)


def _create_project(root: Path) -> Path:
    models_dir = root / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "product.py").write_text(
        "from pydantic import BaseModel, Field\n\n"
        "class Product(BaseModel):\n"
        "    name: str = Field(..., min_length=1, max_length=120)\n"
        "    price: float = Field(..., gt=0)\n"
        "    in_stock: bool = True\n\n"
        "class Category(BaseModel):\n"
        "    id: str\n"
        "    title: str\n",
        encoding="utf-8",
    )
    return root


class ForgeRouteTestSuite(unittest.TestCase):
    def test_version(self) -> None:
        self.assertEqual(__version__, "0.1.0")

    def test_model_discovery_and_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = _create_project(Path(tmp))
            resolved_dir, specs = parse_models(project_dir)
            self.assertEqual(resolved_dir, project_dir.resolve())
            self.assertEqual([s.name for s in specs], ["Product", "Category"])

            product = specs[0]
            self.assertEqual(product.module_import_path, "models.product")
            self.assertEqual(product.route_prefix, "/products")
            self.assertFalse(product.has_explicit_id)
            name_field = next(f for f in product.fields if f.name == "name")
            self.assertTrue(name_field.required)
            self.assertEqual(name_field.constraints.get("max_length"), 120)
            self.assertEqual(name_field.sql_type, "VARCHAR(120)")

            category = specs[1]
            self.assertTrue(category.has_explicit_id)
            self.assertEqual(category.id_field.python_base_type, "str")
            self.assertEqual(category.route_prefix, "/categories")

    def test_all_backends_frameworks_drivers_formats_produce_valid_python(self) -> None:
        combos: list[GenerationOptions] = []
        for framework in FRAMEWORKS:
            combos.append(GenerationOptions(backend="default", framework=framework))
            for fmt in FILE_FORMATS:
                combos.append(
                    GenerationOptions(
                        backend="file",
                        framework=framework,
                        file_format=fmt,
                    )
                )
            for driver in MYSQL_DRIVERS:
                combos.append(
                    GenerationOptions(
                        backend="mysql",
                        framework=framework,
                        mysql_driver=driver,
                    )
                )

        for layout in LAYOUTS:
            for opts in combos:
                with tempfile.TemporaryDirectory() as tmp:
                    project_dir = _create_project(Path(tmp))
                    run_opts = GenerationOptions(
                        backend=opts.backend,
                        framework=opts.framework,
                        mysql_driver=opts.mysql_driver,
                        file_format=opts.file_format,
                        layout=layout,
                    )
                    artifacts = generate_for_project(project_dir, options=run_opts)
                    self.assertEqual(len(artifacts), 2)

                    for art in artifacts:
                        self.assertTrue(art.route_file.is_file())
                        self.assertTrue(art.adapter_file.is_file())
                        route_src = art.route_file.read_text(encoding="utf-8")
                        adapter_src = art.adapter_file.read_text(encoding="utf-8")

                        # Must parse as valid Python 3.10+ AST without syntax errors
                        ast.parse(route_src, filename=str(art.route_file))
                        ast.parse(adapter_src, filename=str(art.adapter_file))

                        # Verify clean separation: route imports Repository from adapter
                        self.assertIn(f"{art.model_name}Repository", route_src)
                        self.assertIn(f"class {art.model_name}Repository", adapter_src)

    def test_cli_scan_and_generate_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = _create_project(Path(tmp))

            buf = StringIO()
            with patch("sys.stdout", buf):
                code = main(["scan", str(project_dir)])
            self.assertEqual(code, 0)
            self.assertIn("Product (models.product)", buf.getvalue())
            self.assertIn("Category (models.product)", buf.getvalue())

            code = main(
                [
                    "generate",
                    str(project_dir),
                    "--model",
                    "Product",
                    "--backend",
                    "file",
                    "--file-format",
                    "csv",
                    "--framework",
                    "fastapi",
                    "--layout",
                    "separate",
                ]
            )
            self.assertEqual(code, 0)
            route_file = project_dir / "routes" / "product_routes.py"
            repo_file = project_dir / "repositories" / "product_repository.py"
            self.assertTrue(route_file.exists())
            self.assertTrue(repo_file.exists())
            self.assertIn("products.csv", repo_file.read_text(encoding="utf-8"))
            self.assertIn("@router.post", route_file.read_text(encoding="utf-8"))
            self.assertIn("@router.get", route_file.read_text(encoding="utf-8"))
            self.assertIn("@router.put", route_file.read_text(encoding="utf-8"))
            self.assertIn("@router.patch", route_file.read_text(encoding="utf-8"))
            self.assertIn("@router.delete", route_file.read_text(encoding="utf-8"))

    def test_cli_interactive_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = _create_project(Path(tmp))
            # Interactive answers:
            # backend=mysql, framework=flask, driver=sqlalchemy, layout=grouped
            inputs = iter(["mysql", "flask", "sqlalchemy", "grouped"])
            with patch("builtins.input", lambda _prompt: next(inputs)):
                code = main(
                    ["generate", str(project_dir), "--interactive", "-m", "Product"]
                )
            self.assertEqual(code, 0)
            router_py = project_dir / "routes" / "product" / "router.py"
            repo_py = project_dir / "routes" / "product" / "repository.py"
            self.assertTrue(router_py.exists())
            self.assertTrue(repo_py.exists())
            self.assertIn("Blueprint", router_py.read_text(encoding="utf-8"))
            self.assertIn("sqlalchemy", repo_py.read_text(encoding="utf-8"))

    def test_csv_adapter_structured_fields_round_trip(self) -> None:
        """Regression test for QA-001: CSV deserializes list/dict structured fields."""
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            models_dir = project_dir / "models"
            models_dir.mkdir(parents=True, exist_ok=True)
            (models_dir / "__init__.py").write_text("", encoding="utf-8")
            (models_dir / "item.py").write_text(
                "from typing import Any\n"
                "from pydantic import BaseModel\n\n"
                "class Item(BaseModel):\n"
                "    name: str\n"
                "    note: str | None = None\n"
                "    tags: list[str]\n"
                "    metadata: dict[str, Any] = {}\n"
                "    extra_tags: list[str] | None = None\n",
                encoding="utf-8",
            )

            artifacts = generate_for_project(
                project_dir,
                model_name="Item",
                options=GenerationOptions(
                    backend="file",
                    file_format="csv",
                    framework="fastapi",
                ),
            )
            self.assertEqual(len(artifacts), 1)
            repo_path = artifacts[0].adapter_file
            repo_src = repo_path.read_text(encoding="utf-8")
            ast.parse(repo_src, filename=str(repo_path))
            self.assertIn("JSON_FIELDS", repo_src)
            self.assertIn("'tags'", repo_src)
            self.assertIn("'metadata'", repo_src)
            self.assertIn("'extra_tags'", repo_src)
            self.assertNotIn("'name'", repo_src.split("JSON_FIELDS")[1].splitlines()[0])

            # Execute runtime create/list/get/update/replace round-trip.
            # Uses real pydantic if installed; otherwise exercises a minimal
            # BaseModel test double that enforces list/dict runtime types.
            use_stub = False
            try:
                import pydantic  # noqa: F401
            except ImportError:
                use_stub = True

            saved_modules = dict(sys.modules)
            sys.path.insert(0, str(project_dir))
            try:
                if use_stub:
                    _install_strict_pydantic_stub()

                mod_spec = importlib.util.spec_from_file_location(
                    "repositories.item_repository", repo_path
                )
                assert mod_spec is not None and mod_spec.loader is not None
                repo_mod = importlib.util.module_from_spec(mod_spec)
                mod_spec.loader.exec_module(repo_mod)

                csv_file = project_dir / "data" / "items.csv"
                repo = repo_mod.ItemRepository(file_path=csv_file)
                payload = repo_mod.Item(
                    name="Widget",
                    note="[keep-as-string]",
                    tags=["new", "sale"],
                    metadata={"color": "blue", "count": 2},
                    extra_tags=None,
                )

                created = repo.create(payload)
                self.assertEqual(created.tags, ["new", "sale"])
                self.assertEqual(created.metadata, {"color": "blue", "count": 2})

                listed = repo.list_all()
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0].tags, ["new", "sale"])
                self.assertEqual(listed[0].metadata, {"color": "blue", "count": 2})
                self.assertEqual(listed[0].note, "[keep-as-string]")
                self.assertIsNone(listed[0].extra_tags)

                fetched = repo.get_by_id(created.id)
                self.assertIsNotNone(fetched)
                assert fetched is not None
                self.assertEqual(fetched.tags, ["new", "sale"])
                self.assertEqual(fetched.metadata, {"color": "blue", "count": 2})

                updated = repo.update(
                    created.id,
                    repo_mod.ItemUpdate(
                        tags=["featured"],
                        extra_tags=["limited"],
                    ),
                )
                self.assertIsNotNone(updated)
                assert updated is not None
                self.assertEqual(updated.tags, ["featured"])
                self.assertEqual(updated.metadata, {"color": "blue", "count": 2})
                self.assertEqual(updated.extra_tags, ["limited"])

                replaced = repo.replace(
                    created.id,
                    repo_mod.Item(
                        name="Widget v2",
                        note=None,
                        tags=["archived"],
                        metadata={"v": 2},
                        extra_tags=[],
                    ),
                )
                self.assertIsNotNone(replaced)
                assert replaced is not None
                self.assertEqual(replaced.tags, ["archived"])
                self.assertEqual(replaced.metadata, {"v": 2})
                self.assertEqual(replaced.extra_tags, [])
            finally:
                if str(project_dir) in sys.path:
                    sys.path.remove(str(project_dir))
                for name in list(sys.modules):
                    if name not in saved_modules:
                        del sys.modules[name]
                sys.modules.update(saved_modules)

    def test_no_overwrite_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = _create_project(Path(tmp))
            self.assertEqual(main(["generate", str(project_dir), "-m", "Product"]), 0)
            err = StringIO()
            with patch("sys.stderr", err):
                code = main(
                    ["generate", str(project_dir), "-m", "Product", "--no-overwrite"]
                )
            self.assertEqual(code, 1)
            self.assertIn("Refusing to overwrite", err.getvalue())

    def test_option_tuples_complete(self) -> None:
        self.assertEqual(BACKENDS, ("default", "mysql", "file"))
        self.assertEqual(FRAMEWORKS, ("fastapi", "flask", "litestar"))
        self.assertEqual(MYSQL_DRIVERS, ("pymysql", "mysql-connector", "sqlalchemy"))
        self.assertEqual(FILE_FORMATS, ("json", "jsonl", "csv"))
        self.assertEqual(LAYOUTS, ("separate", "grouped"))


def _install_strict_pydantic_stub() -> None:
    """Install a lightweight BaseModel double when pydantic is not installed."""
    stub = types.ModuleType("pydantic")

    class _BaseModel:
        def __init__(self, **kwargs: Any) -> None:
            annotations: dict[str, str] = {}
            for base in reversed(type(self).__mro__):
                annotations.update(getattr(base, "__annotations__", {}))
            self._fields_set: set[str] = set(kwargs.keys())
            for field_name, ann in annotations.items():
                if field_name in kwargs:
                    val = kwargs[field_name]
                elif hasattr(type(self), field_name):
                    val = getattr(type(self), field_name)
                else:
                    raise ValueError(f"Missing required field: {field_name}")
                val = _validate_stub_field(field_name, ann, val)
                setattr(self, field_name, val)

        def model_dump(
            self,
            *,
            exclude_unset: bool = False,
            mode: str = "python",
        ) -> dict[str, Any]:
            _ = mode
            annotations: dict[str, str] = {}
            for base in reversed(type(self).__mro__):
                annotations.update(getattr(base, "__annotations__", {}))
            keys = self._fields_set if exclude_unset else set(annotations.keys())
            return {k: getattr(self, k) for k in keys if hasattr(self, k)}

        @classmethod
        def model_validate(cls, data: dict[str, Any]) -> Any:
            return cls(**data)

    def _validate_stub_field(name: str, ann: Any, val: Any) -> Any:
        ann_str = str(ann)
        if val is None:
            return None
        if "list[" in ann_str and not isinstance(val, list):
            raise TypeError(f"{name}: Input should be a valid list, got {type(val)}")
        if "dict[" in ann_str and not isinstance(val, dict):
            raise TypeError(f"{name}: Input should be a valid dict, got {type(val)}")
        if ann_str == "int" and isinstance(val, str):
            return int(val)
        return val

    stub.BaseModel = _BaseModel  # type: ignore[attr-defined]
    sys.modules["pydantic"] = stub


if __name__ == "__main__":
    unittest.main()
