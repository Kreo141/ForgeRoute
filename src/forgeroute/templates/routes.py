"""RESTful CRUD route generators for FastAPI, Flask, and Litestar."""

from __future__ import annotations

from typing import Literal

from forgeroute.parser import ModelSpec

FrameworkTarget = Literal["fastapi", "flask", "litestar"]


def render_route_module(
    model: ModelSpec,
    framework: FrameworkTarget,
    adapter_import_path: str,
) -> str:
    """Render RESTful CRUD route endpoints wired to the generated storage adapter."""
    if framework == "flask":
        return _render_flask_routes(model, adapter_import_path)
    if framework == "litestar":
        return _render_litestar_routes(model, adapter_import_path)
    return _render_fastapi_routes(model, adapter_import_path)


def _render_fastapi_routes(model: ModelSpec, adapter_import_path: str) -> str:
    cls = model.name
    snake = model.snake_name
    plural = model.plural_name
    prefix = model.route_prefix
    id_type = model.id_field.python_base_type

    return f'''"""FastAPI CRUD routes for `{cls}`."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from {model.module_import_path} import {cls}
from {adapter_import_path} import {cls}Record, {cls}Repository, {cls}Update

router = APIRouter(prefix="{prefix}", tags=["{plural}"])


def get_{snake}_repository() -> {cls}Repository:
    """Dependency provider for `{cls}Repository`."""
    return {cls}Repository()


@router.post(
    "/",
    response_model={cls}Record,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new {cls}",
)
def create_{snake}(
    payload: {cls},
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> {cls}Record:
    return repo.create(payload)


@router.get(
    "/",
    response_model=list[{cls}Record],
    summary="List all {plural}",
)
def list_{plural}(
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> list[{cls}Record]:
    return repo.list_all()


@router.get(
    "/{{item_id}}",
    response_model={cls}Record,
    summary="Get a {cls} by ID",
)
def get_{snake}(
    item_id: {id_type},
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> {cls}Record:
    record = repo.get_by_id(item_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{cls} '{{item_id}}' not found.",
        )
    return record


@router.put(
    "/{{item_id}}",
    response_model={cls}Record,
    summary="Replace a {cls} by ID",
)
def replace_{snake}(
    item_id: {id_type},
    payload: {cls},
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> {cls}Record:
    record = repo.replace(item_id, payload)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{cls} '{{item_id}}' not found.",
        )
    return record


@router.patch(
    "/{{item_id}}",
    response_model={cls}Record,
    summary="Partially update a {cls} by ID",
)
def update_{snake}(
    item_id: {id_type},
    payload: {cls}Update,
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> {cls}Record:
    record = repo.update(item_id, payload)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{cls} '{{item_id}}' not found.",
        )
    return record


@router.delete(
    "/{{item_id}}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a {cls} by ID",
)
def delete_{snake}(
    item_id: {id_type},
    repo: {cls}Repository = Depends(get_{snake}_repository),
) -> Response:
    deleted = repo.delete(item_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{cls} '{{item_id}}' not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
'''


def _render_flask_routes(model: ModelSpec, adapter_import_path: str) -> str:
    cls = model.name
    snake = model.snake_name
    plural = model.plural_name
    prefix = model.route_prefix
    id_type = model.id_field.python_base_type
    flask_converter = "int" if id_type == "int" else "string"

    return f'''"""Flask Blueprint CRUD routes for `{cls}`."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, jsonify, request
from pydantic import ValidationError

from {model.module_import_path} import {cls}
from {adapter_import_path} import {cls}Repository, {cls}Update

bp = Blueprint("{plural}", __name__, url_prefix="{prefix}")
repo = {cls}Repository()


@bp.post("/")
def create_{snake}() -> tuple[Response, int]:
    try:
        payload = {cls}.model_validate(request.get_json(force=True))
    except ValidationError as exc:
        return jsonify({{"errors": exc.errors()}}), 422
    record = repo.create(payload)
    return jsonify(record.model_dump(mode="json")), 201


@bp.get("/")
def list_{plural}() -> tuple[Response, int]:
    records = [r.model_dump(mode="json") for r in repo.list_all()]
    return jsonify(records), 200


@bp.get("/<{flask_converter}:item_id>")
def get_{snake}(item_id: {id_type}) -> tuple[Response, int]:
    record = repo.get_by_id(item_id)
    if record is None:
        return jsonify({{"detail": f"{cls} '{{item_id}}' not found."}}), 404
    return jsonify(record.model_dump(mode="json")), 200


@bp.put("/<{flask_converter}:item_id>")
def replace_{snake}(item_id: {id_type}) -> tuple[Response, int]:
    try:
        payload = {cls}.model_validate(request.get_json(force=True))
    except ValidationError as exc:
        return jsonify({{"errors": exc.errors()}}), 422
    record = repo.replace(item_id, payload)
    if record is None:
        return jsonify({{"detail": f"{cls} '{{item_id}}' not found."}}), 404
    return jsonify(record.model_dump(mode="json")), 200


@bp.patch("/<{flask_converter}:item_id>")
def update_{snake}(item_id: {id_type}) -> tuple[Response, int]:
    try:
        raw: dict[str, Any] = request.get_json(force=True) or {{}}
        payload = {cls}Update.model_validate(raw)
    except ValidationError as exc:
        return jsonify({{"errors": exc.errors()}}), 422
    record = repo.update(item_id, payload)
    if record is None:
        return jsonify({{"detail": f"{cls} '{{item_id}}' not found."}}), 404
    return jsonify(record.model_dump(mode="json")), 200


@bp.delete("/<{flask_converter}:item_id>")
def delete_{snake}(item_id: {id_type}) -> tuple[str | Response, int]:
    deleted = repo.delete(item_id)
    if not deleted:
        return jsonify({{"detail": f"{cls} '{{item_id}}' not found."}}), 404
    return "", 204
'''


def _render_litestar_routes(model: ModelSpec, adapter_import_path: str) -> str:
    cls = model.name
    plural = model.plural_name
    prefix = model.route_prefix
    id_type = model.id_field.python_base_type

    return f'''"""Litestar Controller CRUD routes for `{cls}`."""

from __future__ import annotations

from litestar import Controller, delete, get, patch, post, put
from litestar.di import Provide
from litestar.exceptions import NotFoundException

from {model.module_import_path} import {cls}
from {adapter_import_path} import {cls}Record, {cls}Repository, {cls}Update


def provide_repo() -> {cls}Repository:
    return {cls}Repository()


class {cls}Controller(Controller):
    """RESTful CRUD controller for `{cls}`."""

    path = "{prefix}"
    tags = ["{plural}"]
    dependencies = {{"repo": Provide(provide_repo, sync_to_thread=False)}}

    @post("/")
    async def create_item(self, data: {cls}, repo: {cls}Repository) -> {cls}Record:
        return repo.create(data)

    @get("/")
    async def list_items(self, repo: {cls}Repository) -> list[{cls}Record]:
        return repo.list_all()

    @get("/{{item_id:{id_type}}}")
    async def get_item(self, item_id: {id_type}, repo: {cls}Repository) -> {cls}Record:
        record = repo.get_by_id(item_id)
        if record is None:
            raise NotFoundException(detail=f"{cls} '{{item_id}}' not found.")
        return record

    @put("/{{item_id:{id_type}}}")
    async def replace_item(
        self,
        item_id: {id_type},
        data: {cls},
        repo: {cls}Repository,
    ) -> {cls}Record:
        record = repo.replace(item_id, data)
        if record is None:
            raise NotFoundException(detail=f"{cls} '{{item_id}}' not found.")
        return record

    @patch("/{{item_id:{id_type}}}")
    async def update_item(
        self,
        item_id: {id_type},
        data: {cls}Update,
        repo: {cls}Repository,
    ) -> {cls}Record:
        record = repo.update(item_id, data)
        if record is None:
            raise NotFoundException(detail=f"{cls} '{{item_id}}' not found.")
        return record

    @delete("/{{item_id:{id_type}}}", status_code=204)
    async def delete_item(self, item_id: {id_type}, repo: {cls}Repository) -> None:
        if not repo.delete(item_id):
            raise NotFoundException(detail=f"{cls} '{{item_id}}' not found.")
'''
