"""Shared pytest fixtures for ForgeRoute tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def sample_model_file(tmp_path: Path) -> Path:
    """Create a temporary Python file containing a sample Pydantic model."""
    model_file = tmp_path / "models.py"
    model_file.write_text(
        "from pydantic import BaseModel\n\n"
        "class Item(BaseModel):\n"
        "    id: int\n"
        "    name: str\n",
        encoding="utf-8",
    )
    return model_file
