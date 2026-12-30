"""Blocked releases."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from solarr.acquisition.blocklist import BlocklistEntry, BlockOutcome
from solarr.api.acquisitions.models import SearchOperationResponse
from solarr.api.acquisitions.payloads import search_operation_payload
from solarr.api.kernel import (
    LibraryManage,
    LibraryRead,
    RuntimeDep,
    parse_target,
    problem,
)
from solarr.api.shared import PageEnvelope, _labels, page_payload
from solarr.library.readmodel import DEFAULT_PAGE_SIZE, paged
from solarr.media import TargetPresentation, item_summary
from solarr.timestamps import format_instant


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

    @router.get(
        "/api/v1/blocklist",
        operation_id="listBlocklist",
        response_model=PageEnvelope[BlocklistEntryResponse],
        dependencies=[LibraryRead],
    )
    def list_blocklist(
        host: RuntimeDep,
        target: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """Every blocked release, newest first, optionally for one target."""

        entries = (
            host.blocklist.list(parse_target(target))
            if target
            else host.blocklist.list(excluding=host.media_types.disabled_owners())
        )
        answer = paged(entries, page, page_size)
        names = cache(host.reads.named)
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
        response_model=BlockReleasesResponse,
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
        names = cache(host.reads.named)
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
        response_model=BlocklistEntryResponse,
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
        response_model=UnblockReleasesResponse,
        dependencies=[LibraryManage],
    )
    def unblock_releases(body: UnblockReleasesBody, host: RuntimeDep) -> dict[str, object]:
        """Forget the selected entries, reporting ids no entry answered to."""

        removed = host.blocklist.unblock(tuple(body.ids))
        found = {entry.id for entry in removed}
        names = cache(host.reads.named)
        indexer_name = cache(host.indexers.display_name)
        return {
            "removed": [
                blocklist_entry_payload(entry, names(entry.target), indexer_name)
                for entry in removed
            ],
            "missing": [entry_id for entry_id in dict.fromkeys(body.ids) if entry_id not in found],
        }

    return router


class BlocklistEntryResponse(BaseModel):
    """One refused release for one target (ADR-0046).

    ``title`` and ``item_labels`` are the owning module's names, null and empty
    once the target is gone. ``release_title``, ``protocol``, ``indexer``,
    ``size`` and ``info_hash`` are the whole identity the host matches on; no
    download or info URL is ever kept.
    """

    id: str
    target: str
    owner: str
    key: str
    title: str | None
    items: list[str]
    item_labels: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    release_title: str
    protocol: str
    indexer: str | None
    #: The indexer's configured name, to show; its key once it is removed.
    indexer_name: str | None
    size: int | None
    info_hash: str | None
    quality: str | None
    reason: str
    created: str
    acquisition: str | None


class BlockOutcomeResponse(BaseModel):
    """What blocking one acquisition's release did, step by step.

    ``error`` set means nothing was blocked and nothing else was tried.
    ``removal_error`` and ``search_error`` report the later steps on their own,
    because each is a separate external effect with its own recovery.
    """

    acquisition: str
    blocked: bool
    created: bool
    entry: BlocklistEntryResponse | None
    error: str | None
    removed: bool
    deleted_data: bool
    detached: str
    left_behind: str
    removal_error: str | None
    search_operation: SearchOperationResponse | None
    search_error: str | None


class BlockReleasesResponse(BaseModel):
    blocked: int
    failed: int
    outcomes: list[BlockOutcomeResponse]


class UnblockReleasesResponse(BaseModel):
    removed: list[BlocklistEntryResponse]
    #: Requested ids no entry answered to: already unblocked, or never were.
    missing: list[str]


def blocklist_entry_payload(
    entry: BlocklistEntry,
    named: TargetPresentation | None,
    indexer_name: Callable[[str], str],
) -> dict[str, object]:
    """One refused release, named by its module while the target exists."""

    release = entry.release
    return {
        "id": entry.id,
        "target": f"{entry.target.owner}/{entry.target.key}",
        "owner": entry.target.owner,
        "key": entry.target.key,
        "title": None if named is None else named.title,
        "items": list(entry.item_keys),
        "item_labels": _labels(named, entry.item_keys),
        "item_summary": "" if named is None else item_summary(named, entry.item_keys),
        "release_title": release.title,
        "protocol": release.protocol,
        "indexer": release.indexer,
        "indexer_name": None if release.indexer is None else indexer_name(release.indexer),
        "size": release.size,
        "info_hash": release.info_hash,
        "quality": entry.quality,
        "reason": entry.reason,
        "created": format_instant(entry.created),
        "acquisition": entry.acquisition_id,
    }


def block_outcome_payload(
    outcome: BlockOutcome,
    named: TargetPresentation | None,
    indexer_name: Callable[[str], str],
) -> dict[str, object]:
    """What blocking one acquisition did, including what it could not do."""

    removal = outcome.removal
    return {
        "acquisition": outcome.acquisition_id,
        "blocked": outcome.entry is not None,
        "created": outcome.created,
        "entry": (
            None
            if outcome.entry is None
            else blocklist_entry_payload(outcome.entry, named, indexer_name)
        ),
        "error": outcome.error or None,
        "removed": removal is not None,
        "deleted_data": removal is not None and removal.deleted_data,
        "detached": "" if removal is None else removal.detached,
        "left_behind": "" if removal is None else removal.left_behind,
        "removal_error": outcome.removal_error or None,
        "search_operation": (
            None if outcome.search is None else search_operation_payload(outcome.search, named)
        ),
        "search_error": outcome.search_error or None,
    }
