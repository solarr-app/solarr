"""Files recorded for library items."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from solarr.api.item_files.models import ItemFileResponse, RemovedItemFileResponse
from solarr.api.item_files.payloads import item_file_payload
from solarr.api.kernel import (
    LibraryManage,
    LibraryRead,
    RuntimeDep,
    file_removal_payload,
    parse_target,
    problem,
)
from solarr.media import LibraryTarget


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/item-files", response_model=list[ItemFileResponse], dependencies=[LibraryRead]
    )
    def list_item_files(host: RuntimeDep, target: str | None = None) -> list[dict[str, object]]:
        scope = parse_target(target) if target is not None else None
        off = host.media_types.disabled_owners() if scope is None else frozenset()
        return [
            item_file_payload(item)
            for item in host.item_files.list(scope)
            if item.target.owner not in off
        ]

    @router.get(
        "/api/v1/item-files/{owner}/{key}/{item}",
        response_model=ItemFileResponse,
        dependencies=[LibraryRead],
    )
    def get_item_file(owner: str, key: str, item: str, host: RuntimeDep) -> dict[str, object]:
        item_file = host.item_files.get(LibraryTarget(owner, key), item)
        if item_file is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no file is recorded for this item")
        return item_file_payload(item_file)

    @router.delete(
        "/api/v1/item-files/{owner}/{key}/{item}",
        operation_id="removeItemFile",
        response_model=RemovedItemFileResponse,
        dependencies=[LibraryManage],
    )
    def forget_item_file(
        owner: str,
        key: str,
        item: str,
        host: RuntimeDep,
        delete_file: bool = False,
    ) -> dict[str, object]:
        try:
            outcome = host.removals.remove_item_file(
                LibraryTarget(owner, key), item, delete_file=delete_file
            )
        except LookupError as error:
            raise problem(error) from None
        return file_removal_payload(outcome)

    return router
