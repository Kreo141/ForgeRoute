"""Shared pytest fixtures for ForgeRoute tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def sample_project(tmp_path: Path) -> Path:
    """Create a temporary `projectDIR` with `models/` containing Pydantic models."""
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    (models_dir / "__init__.py").write_text("", encoding="utf-8")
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
    return tmp_path
