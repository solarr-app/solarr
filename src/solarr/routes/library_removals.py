"""Library removals started here and followed until they finish (ADR-0088)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from solarr import api_models as wire
from solarr.library_removals import LibraryRemoval, RemovalTitleState, listed_removals
from solarr.routes.kernel import (
    LibraryManage,
    LibraryRead,
    RuntimeDep,
    file_removal_payload,
    parse_target,
    problem,
)
from solarr.routes.library import BulkRemovalBody


def _removal_payload(removal: LibraryRemoval) -> dict[str, object]:
    return {
        "id": removal.id,
        "state": "running" if removal.ended is None else "finished",
        "created": removal.created.isoformat(),
        "ended": None if removal.ended is None else removal.ended.isoformat(),
        "delete_files": removal.delete_files,
        "total": len(removal.titles),
        "removed": removal.count(RemovalTitleState.REMOVED),
        "failed": removal.count(RemovalTitleState.FAILED),
        "titles": [
            {
                "target": f"{title.target.owner}/{title.target.key}",
                "owner": title.target.owner,
                "key": title.target.key,
                "title": title.title,
                "state": title.state.value,
                "files_done": title.files_done,
                "files_total": title.files_total,
                "failed_files": [file_removal_payload(file) for file in title.failed_files],
                "error": title.error,
            }
            for title in removal.titles
        ],
    }


def build_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/library-removals",
        operation_id="startLibraryRemoval",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=wire.LibraryRemovalResponse,
        dependencies=[LibraryManage],
    )
    def start_library_removal(body: BulkRemovalBody, host: RuntimeDep) -> dict[str, object]:
        """Remove titles in the background; the answer is the removal to follow."""

        try:
            removal = host.library_removals.start(
                tuple(parse_target(target) for target in body.targets),
                delete_files=body.delete_files,
            )
        except ValueError as error:
            raise problem(error) from None
        except RuntimeError as error:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
        return _removal_payload(removal)

    @router.get(
        "/api/v1/library-removals",
        operation_id="listLibraryRemovals",
        response_model=list[wire.LibraryRemovalResponse],
        dependencies=[LibraryRead],
    )
    def list_library_removals(host: RuntimeDep) -> list[dict[str, object]]:
        """Removals still running and the newest finished ones since the host started."""

        removals = listed_removals(host.library_removals.list(), host.media_types.disabled_owners())
        return [_removal_payload(removal) for removal in removals]

    @router.get(
        "/api/v1/library-removals/{removal_id}",
        operation_id="getLibraryRemoval",
        response_model=wire.LibraryRemovalResponse,
        dependencies=[LibraryRead],
    )
    def get_library_removal(removal_id: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return _removal_payload(host.library_removals.get(removal_id))
        except LookupError as error:
            raise problem(error) from None

    return router
