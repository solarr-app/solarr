"""Blocked releases."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from solarr import api_models as wire
from solarr.media import LibraryTarget, TargetPresentation
from solarr.native import block_outcome_payload, blocklist_entry_payload, page_payload
from solarr.readmodel import DEFAULT_PAGE_SIZE, paged
from solarr.routes.kernel import (
    LibraryManage,
    LibraryRead,
    Runtime,
    RuntimeDep,
    parse_target,
    problem,
)


class BlockReleasesBody(BaseModel):
    """Block the releases of the selected acquisitions (ADR-0046 Decision 6).

    Every follow-up is its own opt-in: ``remove`` clears each queue entry and
    cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
    the downloaded data, and ``search`` starts a search operation for exactly
    that acquisition's target and items. Omitted, a block changes nothing but
    the blocklist.
    """

    acquisitions: Annotated[list[str], Field(min_length=1, max_length=100)]
    reason: Annotated[str, Field(max_length=500)] = ""
    remove: bool = False
    delete_data: bool = False
    search: bool = False
    category: str = ""


class UnblockReleasesBody(BaseModel):
    ids: Annotated[list[str], Field(min_length=1, max_length=500)]


def build_router() -> APIRouter:
    router = APIRouter()

    # -- Release blocklist (ADR-0046) ---------------------------------------

    def _blocklist_names(
        host: Runtime,
    ) -> Callable[[LibraryTarget], TargetPresentation | None]:
        cache: dict[LibraryTarget, TargetPresentation | None] = {}

        def names(target: LibraryTarget) -> TargetPresentation | None:
            if target not in cache:
                cache[target] = host.reads.named(target)
            return cache[target]

        return names

    @router.get(
        "/api/v1/blocklist",
        operation_id="listBlocklist",
        response_model=wire.PageEnvelope[wire.BlocklistEntryResponse],
        dependencies=[LibraryRead],
    )
    def list_blocklist(
        host: RuntimeDep,
        target: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """Every blocked release, newest first, optionally for one target."""

        entries = host.blocklist.list(parse_target(target) if target else None)
        answer = paged(entries, page, page_size)
        names = _blocklist_names(host)
        indexer_name = cache(host.indexers.display_name)
        return page_payload(
            answer,
            [
                blocklist_entry_payload(entry, names(entry.target), indexer_name)
                for entry in answer.items
            ],
        )

    @router.post(
        "/api/v1/blocklist",
        operation_id="blockReleases",
        response_model=wire.BlockReleasesResponse,
        dependencies=[LibraryManage],
    )
    def block_releases(body: BlockReleasesBody, host: RuntimeDep) -> dict[str, object]:
        """Block each selected acquisition's release, then remove or search as asked.

        Not retried by clients: a repeat of a request whose answer was lost
        would remove or search a second time. Blocking itself is idempotent.
        """

        try:
            outcomes = host.blocklist.block_acquisitions(
                tuple(body.acquisitions),
                reason=body.reason,
                remove=body.remove,
                delete_data=body.delete_data,
                search=body.search,
                category=body.category,
                settled_transfer=True,
            )
        except ValueError as error:
            raise problem(error) from None
        names = _blocklist_names(host)
        indexer_name = cache(host.indexers.display_name)
        return {
            "blocked": sum(outcome.entry is not None for outcome in outcomes),
            "failed": sum(outcome.entry is None for outcome in outcomes),
            "outcomes": [
                block_outcome_payload(
                    outcome,
                    None if outcome.entry is None else names(outcome.entry.target),
                    indexer_name,
                )
                for outcome in outcomes
            ],
        }

    @router.delete(
        "/api/v1/blocklist/{entry_id}",
        operation_id="unblockRelease",
        response_model=wire.BlocklistEntryResponse,
        dependencies=[LibraryManage],
    )
    def unblock_release(entry_id: str, host: RuntimeDep) -> dict[str, object]:
        """Forget one entry; the next search may choose its release again."""

        removed = host.blocklist.unblock((entry_id,))
        if not removed:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown blocklist entry: {entry_id!r}")
        return blocklist_entry_payload(
            removed[0], host.reads.named(removed[0].target), host.indexers.display_name
        )

    @router.post(
        "/api/v1/blocklist/unblock",
        operation_id="unblockReleases",
        response_model=wire.UnblockReleasesResponse,
        dependencies=[LibraryManage],
    )
    def unblock_releases(body: UnblockReleasesBody, host: RuntimeDep) -> dict[str, object]:
        """Forget the selected entries, reporting ids no entry answered to."""

        removed = host.blocklist.unblock(tuple(body.ids))
        found = {entry.id for entry in removed}
        names = _blocklist_names(host)
        indexer_name = cache(host.indexers.display_name)
        return {
            "removed": [
                blocklist_entry_payload(entry, names(entry.target), indexer_name)
                for entry in removed
            ],
            "missing": [entry_id for entry_id in dict.fromkeys(body.ids) if entry_id not in found],
        }

    return router
