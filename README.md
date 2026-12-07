# ForgeRoute

**ForgeRoute** is a Python CLI tool that scans `projectDIR/models/` for user-defined [Pydantic](https://docs.pydantic.dev/) `BaseModel` classes and generates RESTful CRUD endpoints cleanly separated from a pluggable storage adapter.

## Features

- **Automatic Model Discovery**: Scans `projectDIR/models/` for Pydantic `BaseModel` classes, preserving fields, types, defaults, primary keys, and `Field(...)` constraints (`max_length`, `gt`, etc.).
- **3 Storage Backend Modes (`--backend`)**:
  - `mysql` — Full MySQL CRUD + `CREATE TABLE IF NOT EXISTS` DDL. Choose your driver via `--mysql-driver`:
    - `pymysql` *(default)*
    - `mysql-connector` (`mysql-connector-python`)
    - `sqlalchemy` (SQLAlchemy 2.0 Engine)
  - `file` — Local text-file persistence. Choose your format via `--file-format`:
    - `json` *(default)*
    - `jsonl` (JSON Lines)
    - `csv` (CSV with header serialization)
  - `default` — Clean boilerplate stubs that validate Pydantic payloads and return placeholder records ready for custom business logic.
- **3 Web Framework Targets (`--framework`)**:
  - `fastapi` *(default)* (`APIRouter` with `Depends` repository injection)
  - `flask` (`Blueprint` with Pydantic validation)
  - `litestar` (`Controller` with DI `Provide`)
- **2 Output Folder Layouts (`--layout`)**:
  - `separate` *(default)*: `projectDIR/routes/<model>_routes.py` + `projectDIR/repositories/<model>_repository.py`
  - `grouped`: `projectDIR/routes/<model>/router.py` + `projectDIR/routes/<model>/repository.py`
- **Interactive Mode (`-i` / `--interactive`)**: Prompts you to pick from the options interactively if flags are omitted.

## Installation

```bash
pip install forgeroute
```

## Quick Start

1. Place your Pydantic models inside `my_app/models/`:

```python
# my_app/models/user.py
from pydantic import BaseModel, Field

class User(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str
    is_active: bool = True
```

2. Scan discovered models:

```bash
forgeroute scan ./my_app
```

3. Generate RESTful CRUD routes (`POST /`, `GET /`, `GET /{id}`, `PUT /{id}`, `PATCH /{id}`, `DELETE /{id}`):

```bash
# Interactive wizard (pick framework, backend, driver/format, and layout)
forgeroute generate ./my_app --interactive

# MySQL backend (choose: pymysql | mysql-connector | sqlalchemy)
forgeroute generate ./my_app --backend mysql --mysql-driver sqlalchemy --framework fastapi

# Text file backend (choose: json | jsonl | csv)
forgeroute generate ./my_app --backend file --file-format csv --framework flask

# Default boilerplate stubs
forgeroute generate ./my_app --backend default --framework litestar --layout grouped
```

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

pytest
ruff check .
mypy src
```

## License

Released under the [MIT License](LICENSE).
