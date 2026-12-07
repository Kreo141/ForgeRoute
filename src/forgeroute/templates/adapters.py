"""Storage adapter code generators for `mysql`, `file`, and `default` modes."""

from __future__ import annotations

from typing import Literal

from forgeroute.parser import ModelSpec

BackendMode = Literal["mysql", "file", "default"]
MySQLDriver = Literal["pymysql", "mysql-connector", "sqlalchemy"]
FileFormat = Literal["json", "jsonl", "csv"]


def render_storage_adapter(
    model: ModelSpec,
    backend: BackendMode,
    *,
    mysql_driver: MySQLDriver = "pymysql",
    file_format: FileFormat = "json",
) -> str:
    """Render the storage adapter module for a given Pydantic ModelSpec."""
    if backend == "mysql":
        return _render_mysql_adapter(model, mysql_driver)
    if backend == "file":
        return _render_file_adapter(model, file_format)
    return _render_default_adapter(model)


def _schema_helpers_block(model: ModelSpec) -> str:
    """Render Create/Update/Record Pydantic schemas derived from the user's model."""
    cls = model.name
    id_field = model.id_field
    id_name = id_field.name
    id_type = id_field.python_base_type

    patch_lines: list[str] = []
    non_pk_fields = [f for f in model.fields if not f.is_primary_key]
    if non_pk_fields:
        for f in non_pk_fields:
            base_t = f.python_base_type
            patch_lines.append(f"    {f.name}: {base_t} | None = None")
    else:
        patch_lines.append("    pass")
    patch_body = "\n".join(patch_lines)

    if model.has_explicit_id:
        record_def = f"""class {cls}Record({cls}):
    \"\"\"Persisted `{cls}` representation including `{id_name}`.\"\"\"

    {id_name}: {id_type}
"""
    else:
        record_def = f"""class {cls}Record({cls}):
    \"\"\"Persisted `{cls}` representation with auto-assigned `{id_name}`.\"\"\"

    {id_name}: {id_type}
"""

    return f'''from {model.module_import_path} import {cls}


{record_def}

class {cls}Update(BaseModel):
    """Partial update payload for `{cls}` (`PATCH`)."""

{patch_body}
'''


def _build_ddl_sql(model: ModelSpec) -> str:
    id_field = model.id_field
    cols: list[str] = []
    if id_field.python_base_type == "int":
        cols.append(f"    `{id_field.name}` INT AUTO_INCREMENT PRIMARY KEY")
    else:
        cols.append(f"    `{id_field.name}` {id_field.sql_type} PRIMARY KEY")

    for f in model.fields:
        if f.is_primary_key:
            continue
        null_clause = "NOT NULL" if f.required else "NULL"
        cols.append(f"    `{f.name}` {f.sql_type} {null_clause}")

    joined = ",\n".join(cols)
    return f"CREATE TABLE IF NOT EXISTS `{model.table_name}` (\n{joined}\n);"


def _render_default_adapter(model: ModelSpec) -> str:
    cls = model.name
    id_field = model.id_field
    id_name = id_field.name
    id_type = id_field.python_base_type
    schemas = _schema_helpers_block(model)
    placeholder_fields = _placeholder_values(model)

    return f'''"""Default boilerplate storage adapter for `{cls}`.

Replace the placeholder method bodies below with your custom business logic.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

{schemas}

class {cls}Repository:
    """Boilerplate CRUD storage adapter for `{cls}`."""

    def _sample_record(
        self,
        item_id: {id_type},
        overrides: dict[str, Any] | None = None,
    ) -> {cls}Record:
        data: dict[str, Any] = {placeholder_fields}
        data["{id_name}"] = item_id
        if overrides:
            data.update(overrides)
        return {cls}Record.model_validate(data)

    def create(self, payload: {cls}) -> {cls}Record:
        """Validate payload and return a placeholder created record."""
        raw = payload.model_dump()
        item_id = raw.get("{id_name}") or {"1" if id_type == "int" else '"sample-id"'}
        raw["{id_name}"] = item_id
        # TODO: Replace with custom persistence logic
        return {cls}Record.model_validate(raw)

    def list_all(self) -> list[{cls}Record]:
        """Return placeholder list of `{cls}Record` items."""
        # TODO: Replace with custom query logic
        return [self._sample_record({"1" if id_type == "int" else '"sample-id"'})]

    def get_by_id(self, item_id: {id_type}) -> {cls}Record | None:
        """Return a placeholder `{cls}Record` by `{id_name}`, or `None` if not found."""
        # TODO: Replace with custom lookup logic
        return self._sample_record(item_id)

    def replace(self, item_id: {id_type}, payload: {cls}) -> {cls}Record | None:
        """Full update (`PUT`) stub returning validated payload bound to `item_id`."""
        raw = payload.model_dump()
        raw["{id_name}"] = item_id
        # TODO: Replace with custom full-update logic
        return {cls}Record.model_validate(raw)

    def update(self, item_id: {id_type}, payload: {cls}Update) -> {cls}Record | None:
        """Partial update (`PATCH`) stub merging provided fields."""
        changes = payload.model_dump(exclude_unset=True)
        # TODO: Replace with custom partial-update logic
        return self._sample_record(item_id, overrides=changes)

    def delete(self, item_id: {id_type}) -> bool:
        """Delete stub returning `True` when deleted."""
        # TODO: Replace with custom deletion logic
        _ = item_id
        return True
'''


def _placeholder_values(model: ModelSpec) -> str:
    defaults = {
        "int": "1",
        "str": '"placeholder"',
        "float": "0.0",
        "bool": "True",
    }
    entries: list[str] = []
    for f in model.fields:
        if f.default_repr is not None and f.default_repr != "None":
            val = f.default_repr
        else:
            val = defaults.get(f.python_base_type, "None")
        entries.append(f'"{f.name}": {val}')
    return "{" + ", ".join(entries) + "}"


def _render_file_adapter(model: ModelSpec, file_format: FileFormat) -> str:
    cls = model.name
    id_field = model.id_field
    id_name = id_field.name
    id_type = id_field.python_base_type
    schemas = _schema_helpers_block(model)

    next_id_expr = (
        f'max((int(r["{id_name}"]) for r in rows), default=0) + 1'
        if id_type == "int"
        else "str(uuid.uuid4())"
    )
    uuid_import = "import uuid\n" if id_type != "int" else ""

    if file_format == "json":
        io_block = _json_file_io(model)
        ext = "json"
    elif file_format == "jsonl":
        io_block = _jsonl_file_io(model)
        ext = "jsonl"
    else:
        io_block = _csv_file_io(model)
        ext = "csv"

    return f'''"""Text-file (`{file_format}`) CRUD storage adapter for `{cls}`."""

from __future__ import annotations

import csv
import json
import os
{uuid_import}from pathlib import Path
from typing import Any

from pydantic import BaseModel

{schemas}

DEFAULT_DATA_FILE = Path(
    os.getenv("FORGEROUTE_DATA_DIR", "data")
) / "{model.plural_name}.{ext}"


class {cls}Repository:
    """File-backed (`{file_format.upper()}`) CRUD storage adapter for `{cls}`."""

    def __init__(self, file_path: Path | str = DEFAULT_DATA_FILE) -> None:
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

{io_block}
    def create(self, payload: {cls}) -> {cls}Record:
        rows = self._read_rows()
        data = payload.model_dump(mode="json")
        if data.get("{id_name}") is None:
            data["{id_name}"] = {next_id_expr}
        record = {cls}Record.model_validate(data)
        rows.append(record.model_dump(mode="json"))
        self._write_rows(rows)
        return record

    def list_all(self) -> list[{cls}Record]:
        return [{cls}Record.model_validate(row) for row in self._read_rows()]

    def get_by_id(self, item_id: {id_type}) -> {cls}Record | None:
        for row in self._read_rows():
            if str(row.get("{id_name}")) == str(item_id):
                return {cls}Record.model_validate(row)
        return None

    def replace(self, item_id: {id_type}, payload: {cls}) -> {cls}Record | None:
        rows = self._read_rows()
        for idx, row in enumerate(rows):
            if str(row.get("{id_name}")) == str(item_id):
                updated_data = payload.model_dump(mode="json")
                updated_data["{id_name}"] = item_id
                record = {cls}Record.model_validate(updated_data)
                rows[idx] = record.model_dump(mode="json")
                self._write_rows(rows)
                return record
        return None

    def update(self, item_id: {id_type}, payload: {cls}Update) -> {cls}Record | None:
        rows = self._read_rows()
        changes = payload.model_dump(exclude_unset=True, mode="json")
        for idx, row in enumerate(rows):
            if str(row.get("{id_name}")) == str(item_id):
                merged = {{**row, **changes, "{id_name}": item_id}}
                record = {cls}Record.model_validate(merged)
                rows[idx] = record.model_dump(mode="json")
                self._write_rows(rows)
                return record
        return None

    def delete(self, item_id: {id_type}) -> bool:
        rows = self._read_rows()
        kept = [r for r in rows if str(r.get("{id_name}")) != str(item_id)]
        if len(kept) == len(rows):
            return False
        self._write_rows(kept)
        return True
'''


def _json_file_io(model: ModelSpec) -> str:
    _ = model
    return '''    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.file_path.exists():
            return []
        content = self.file_path.read_text(encoding="utf-8").strip()
        if not content:
            return []
        data = json.loads(content)
        return list(data) if isinstance(data, list) else []

    def _write_rows(self, rows: list[dict[str, Any]]) -> None:
        self.file_path.write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\\n",
            encoding="utf-8",
        )
'''


def _jsonl_file_io(model: ModelSpec) -> str:
    _ = model
    return '''    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.file_path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.file_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
        return rows

    def _write_rows(self, rows: list[dict[str, Any]]) -> None:
        lines = [json.dumps(row, ensure_ascii=False) for row in rows]
        payload = "\\n".join(lines) + ("\\n" if lines else "")
        self.file_path.write_text(payload, encoding="utf-8")
'''


def _is_structured_type(type_annotation: str) -> bool:
    """Return True if a field type serializes as JSON (list/dict/set/tuple/model)."""
    scalar_types = {
        "int",
        "str",
        "float",
        "bool",
        "bytes",
        "Decimal",
        "datetime",
        "date",
        "time",
        "UUID",
        "Any",
    }
    base = type_annotation.strip()
    if base.startswith("Optional[") and base.endswith("]"):
        base = base[9:-1].strip()
    if "|" in base:
        parts = [p.strip() for p in base.split("|") if p.strip() != "None"]
        if len(parts) == 1:
            base = parts[0]
    root = base.split("[", 1)[0].strip()
    return root not in scalar_types


def _csv_file_io(model: ModelSpec) -> str:
    id_name = model.id_field.name
    col_names = [id_name] + [f.name for f in model.fields if not f.is_primary_key]
    json_cols = sorted(
        f.name for f in model.fields if _is_structured_type(f.type_annotation)
    )
    cols_repr = repr(col_names)
    json_cols_repr = repr(json_cols)
    return f'''    FIELDNAMES: list[str] = {cols_repr}
    JSON_FIELDS: frozenset[str] = frozenset({json_cols_repr})

    def _decode_csv_value(self, key: str, value: str | None) -> Any:
        if value is None or value == "":
            return None
        if key in self.JSON_FIELDS:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return value

    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.file_path.exists():
            return []
        with self.file_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            rows: list[dict[str, Any]] = []
            for raw in reader:
                cleaned: dict[str, Any] = {{
                    k: self._decode_csv_value(k, v) for k, v in raw.items()
                }}
                rows.append(cleaned)
            return rows

    def _write_rows(self, rows: list[dict[str, Any]]) -> None:
        with self.file_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=self.FIELDNAMES)
            writer.writeheader()
            for row in rows:
                serialized = {{
                    k: (
                        json.dumps(row.get(k))
                        if isinstance(row.get(k), (list, dict))
                        else ("" if row.get(k) is None else row.get(k))
                    )
                    for k in self.FIELDNAMES
                }}
                writer.writerow(serialized)
'''


def _render_mysql_adapter(model: ModelSpec, driver: MySQLDriver) -> str:
    if driver == "sqlalchemy":
        return _render_mysql_sqlalchemy(model)
    if driver == "mysql-connector":
        return _render_mysql_dbapi(model, use_connector=True)
    return _render_mysql_dbapi(model, use_connector=False)


def _render_mysql_dbapi(model: ModelSpec, *, use_connector: bool) -> str:
    cls = model.name
    table = model.table_name
    id_field = model.id_field
    id_name = id_field.name
    id_type = id_field.python_base_type
    schemas = _schema_helpers_block(model)
    ddl = _build_ddl_sql(model)

    non_pk_cols = [f.name for f in model.fields if not f.is_primary_key]
    all_cols = [id_name] + non_pk_cols
    all_cols_sql = ", ".join(f"`{c}`" for c in all_cols)

    if use_connector:
        driver_label = "mysql-connector-python"
        import_block = "import mysql.connector"
        connect_block = """    def _connect(self) -> Any:
        return mysql.connector.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
        )

    @staticmethod
    def _dict_cursor(conn: Any) -> Any:
        return conn.cursor(dictionary=True)"""
    else:
        driver_label = "PyMySQL"
        import_block = "import pymysql\nimport pymysql.cursors"
        connect_block = """    def _connect(self) -> Any:
        return pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            cursorclass=pymysql.cursors.DictCursor,
        )

    @staticmethod
    def _dict_cursor(conn: Any) -> Any:
        return conn.cursor()"""

    return f'''"""MySQL (`{driver_label}`) CRUD storage adapter for `{cls}`."""

from __future__ import annotations

import os
from typing import Any

{import_block}
from pydantic import BaseModel

{schemas}

CREATE_TABLE_SQL = """
{ddl}
""".strip()


class {cls}Repository:
    """MySQL CRUD storage adapter for `{cls}` using `{driver_label}`."""

    ALLOWED_COLUMNS: frozenset[str] = frozenset({repr(all_cols)})

    def __init__(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        user: str | None = None,
        password: str | None = None,
        database: str | None = None,
    ) -> None:
        self.host = host or os.getenv("MYSQL_HOST", "127.0.0.1")
        self.port = port or int(os.getenv("MYSQL_PORT", "3306"))
        self.user = user or os.getenv("MYSQL_USER", "root")
        self.password = password or os.getenv("MYSQL_PASSWORD", "")
        self.database = database or os.getenv("MYSQL_DATABASE", "app_db")

{connect_block}

    def ensure_table(self) -> None:
        """Create `{table}` table in MySQL if it does not already exist."""
        conn = self._connect()
        try:
            cur = self._dict_cursor(conn)
            cur.execute(CREATE_TABLE_SQL)
            conn.commit()
        finally:
            conn.close()

    def create(self, payload: {cls}) -> {cls}Record:
        data = payload.model_dump()
        if data.get("{id_name}") is None:
            data.pop("{id_name}", None)
        cols = [c for c in data if c in self.ALLOWED_COLUMNS]
        col_sql = ", ".join(f"`{{c}}`" for c in cols)
        placeholders = ", ".join(["%s"] * len(cols))
        values = tuple(data[c] for c in cols)

        conn = self._connect()
        try:
            cur = self._dict_cursor(conn)
            cur.execute(
                f"INSERT INTO `{table}` ({{col_sql}}) VALUES ({{placeholders}})",
                values,
            )
            conn.commit()
            item_id = data.get("{id_name}") or cur.lastrowid
        finally:
            conn.close()

        created = self.get_by_id(item_id)
        if created is None:
            data["{id_name}"] = item_id
            return {cls}Record.model_validate(data)
        return created

    def list_all(self) -> list[{cls}Record]:
        conn = self._connect()
        try:
            cur = self._dict_cursor(conn)
            cur.execute("SELECT {all_cols_sql} FROM `{table}`")
            rows = cur.fetchall()
        finally:
            conn.close()
        return [{cls}Record.model_validate(row) for row in rows]

    def get_by_id(self, item_id: {id_type}) -> {cls}Record | None:
        conn = self._connect()
        try:
            cur = self._dict_cursor(conn)
            cur.execute(
                "SELECT {all_cols_sql} FROM `{table}` WHERE `{id_name}` = %s",
                (item_id,),
            )
            row = cur.fetchone()
        finally:
            conn.close()
        return {cls}Record.model_validate(row) if row else None

    def replace(self, item_id: {id_type}, payload: {cls}) -> {cls}Record | None:
        if self.get_by_id(item_id) is None:
            return None
        data = payload.model_dump()
        data.pop("{id_name}", None)
        cols = [c for c in data if c in self.ALLOWED_COLUMNS and c != "{id_name}"]
        if cols:
            assignments = ", ".join(f"`{{c}}` = %s" for c in cols)
            values = tuple(data[c] for c in cols) + (item_id,)
            conn = self._connect()
            try:
                cur = self._dict_cursor(conn)
                cur.execute(
                    f"UPDATE `{table}` SET {{assignments}} WHERE `{id_name}` = %s",
                    values,
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_by_id(item_id)

    def update(self, item_id: {id_type}, payload: {cls}Update) -> {cls}Record | None:
        if self.get_by_id(item_id) is None:
            return None
        changes = payload.model_dump(exclude_unset=True)
        cols = [c for c in changes if c in self.ALLOWED_COLUMNS and c != "{id_name}"]
        if cols:
            assignments = ", ".join(f"`{{c}}` = %s" for c in cols)
            values = tuple(changes[c] for c in cols) + (item_id,)
            conn = self._connect()
            try:
                cur = self._dict_cursor(conn)
                cur.execute(
                    f"UPDATE `{table}` SET {{assignments}} WHERE `{id_name}` = %s",
                    values,
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_by_id(item_id)

    def delete(self, item_id: {id_type}) -> bool:
        conn = self._connect()
        try:
            cur = self._dict_cursor(conn)
            cur.execute(
                "DELETE FROM `{table}` WHERE `{id_name}` = %s",
                (item_id,),
            )
            conn.commit()
            deleted = int(cur.rowcount) > 0
        finally:
            conn.close()
        return deleted
'''


def _render_mysql_sqlalchemy(model: ModelSpec) -> str:
    cls = model.name
    table = model.table_name
    id_field = model.id_field
    id_name = id_field.name
    id_type = id_field.python_base_type
    schemas = _schema_helpers_block(model)
    ddl = _build_ddl_sql(model)

    non_pk_cols = [f.name for f in model.fields if not f.is_primary_key]
    all_cols = [id_name] + non_pk_cols
    all_cols_sql = ", ".join(f"`{c}`" for c in all_cols)

    return f'''"""MySQL (SQLAlchemy 2.0) CRUD storage adapter for `{cls}`."""

from __future__ import annotations

import os

from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

{schemas}

CREATE_TABLE_SQL = """
{ddl}
""".strip()


class {cls}Repository:
    """MySQL CRUD storage adapter for `{cls}` backed by SQLAlchemy 2.0 Engine."""

    ALLOWED_COLUMNS: frozenset[str] = frozenset({repr(all_cols)})

    def __init__(
        self,
        database_url: str | None = None,
        engine: Engine | None = None,
    ) -> None:
        url = database_url or os.getenv(
            "MYSQL_URL",
            "mysql+pymysql://root:@127.0.0.1:3306/app_db",
        )
        self.engine: Engine = engine or create_engine(url, pool_pre_ping=True)

    def ensure_table(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(text(CREATE_TABLE_SQL))

    def create(self, payload: {cls}) -> {cls}Record:
        data = payload.model_dump()
        if data.get("{id_name}") is None:
            data.pop("{id_name}", None)
        cols = [c for c in data if c in self.ALLOWED_COLUMNS]
        col_sql = ", ".join(f"`{{c}}`" for c in cols)
        bind_sql = ", ".join(f":{{c}}" for c in cols)

        with self.engine.begin() as conn:
            result = conn.execute(
                text(f"INSERT INTO `{table}` ({{col_sql}}) VALUES ({{bind_sql}})"),
                {{c: data[c] for c in cols}},
            )
            item_id = data.get("{id_name}") or result.lastrowid

        created = self.get_by_id(item_id)
        if created is None:
            data["{id_name}"] = item_id
            return {cls}Record.model_validate(data)
        return created

    def list_all(self) -> list[{cls}Record]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text("SELECT {all_cols_sql} FROM `{table}`")
            ).mappings().all()
        return [{cls}Record.model_validate(dict(r)) for r in rows]

    def get_by_id(self, item_id: {id_type}) -> {cls}Record | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT {all_cols_sql} FROM `{table}` "
                    "WHERE `{id_name}` = :item_id"
                ),
                {{"item_id": item_id}},
            ).mappings().first()
        return {cls}Record.model_validate(dict(row)) if row else None

    def replace(self, item_id: {id_type}, payload: {cls}) -> {cls}Record | None:
        if self.get_by_id(item_id) is None:
            return None
        data = payload.model_dump()
        data.pop("{id_name}", None)
        cols = [c for c in data if c in self.ALLOWED_COLUMNS and c != "{id_name}"]
        if cols:
            assignments = ", ".join(f"`{{c}}` = :{{c}}" for c in cols)
            params = {{c: data[c] for c in cols}}
            params["_pk_id"] = item_id
            with self.engine.begin() as conn:
                conn.execute(
                    text(
                        f"UPDATE `{table}` SET {{assignments}} "
                        "WHERE `{id_name}` = :_pk_id"
                    ),
                    params,
                )
        return self.get_by_id(item_id)

    def update(self, item_id: {id_type}, payload: {cls}Update) -> {cls}Record | None:
        if self.get_by_id(item_id) is None:
            return None
        changes = payload.model_dump(exclude_unset=True)
        cols = [c for c in changes if c in self.ALLOWED_COLUMNS and c != "{id_name}"]
        if cols:
            assignments = ", ".join(f"`{{c}}` = :{{c}}" for c in cols)
            params = {{c: changes[c] for c in cols}}
            params["_pk_id"] = item_id
            with self.engine.begin() as conn:
                conn.execute(
                    text(
                        f"UPDATE `{table}` SET {{assignments}} "
                        "WHERE `{id_name}` = :_pk_id"
                    ),
                    params,
                )
        return self.get_by_id(item_id)

    def delete(self, item_id: {id_type}) -> bool:
        with self.engine.begin() as conn:
            result = conn.execute(
                text("DELETE FROM `{table}` WHERE `{id_name}` = :item_id"),
                {{"item_id": item_id}},
            )
            return bool(result.rowcount and result.rowcount > 0)
'''
