"""Cleanup scans, their candidates and exclusions."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from solarr.api.kernel import LibraryManage, LibraryRead, RuntimeDep, problem
from solarr.library.cleanup import CleanupCandidate, CleanupConflictError, CleanupScan
from solarr.media import CleanupPreset, LibraryTarget


class CleanupScanBody(BaseModel):
    instance_key: str
    age_days: int = Field(default=60, ge=1, le=36500)


class CleanupTargetBody(BaseModel):
    owner: str
    key: str


class CleanupExclusionBody(BaseModel):
    target: CleanupTargetBody
    excluded: bool


def _cleanup_scan(value: CleanupScan) -> CleanupScanResponse:
    return CleanupScanResponse(
        id=value.id,
        instance_key=value.instance_key,
        age_days=value.age_days,
        state=value.state,
        job_id=value.job_id,
        created=value.created.isoformat(),
        completed=None if value.completed is None else value.completed.isoformat(),
        expires_at=None if value.expires_at is None else value.expires_at.isoformat(),
        user_count=value.user_count,
        message=value.message,
        row_count=value.row_count,
    )


def _cleanup_candidate(value: CleanupCandidate) -> CleanupCandidateResponse:
    return CleanupCandidateResponse(
        target=CleanupTargetResponse(owner=value.target.owner, key=value.target.key),
        title=value.title,
        preset=value.preset,
        status=value.status,
        reason=value.reason,
        verdict=value.verdict,
        verdict_reason=value.verdict_reason,
        match_reason=value.match_reason,
        external_id=value.external_id,
        added_at=None if value.added_at is None else value.added_at.isoformat(),
        age_days=value.age_days,
        size_bytes=value.size_bytes,
        file_count=value.file_count,
        excluded=value.excluded,
    )


def build_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/cleanup/scans",
        operation_id="startCleanupScan",
        response_model=CleanupScanResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[LibraryManage],
    )
    def start_cleanup_scan(body: CleanupScanBody, host: RuntimeDep) -> CleanupScanResponse:
        try:
            return _cleanup_scan(host.cleanup.start(body.instance_key, body.age_days))
        except CleanupConflictError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except (LookupError, RuntimeError, ValueError) as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/cleanup/scans",
        operation_id="listCleanupScans",
        response_model=CleanupScansResponse,
        dependencies=[LibraryRead],
    )
    def list_cleanup_scans(host: RuntimeDep) -> CleanupScansResponse:
        return CleanupScansResponse(scans=[_cleanup_scan(row) for row in host.cleanup.list()])

    @router.get(
        "/api/v1/cleanup/scans/{scan_id}",
        operation_id="getCleanupScan",
        response_model=CleanupScanResponse,
        dependencies=[LibraryRead],
    )
    def get_cleanup_scan(scan_id: str, host: RuntimeDep) -> CleanupScanResponse:
        try:
            return _cleanup_scan(host.cleanup.get(scan_id))
        except LookupError as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/cleanup/candidates",
        operation_id="listCleanupCandidates",
        response_model=CleanupCandidatePageResponse,
        dependencies=[LibraryRead],
    )
    def list_cleanup_candidates(
        scan_id: str,
        host: RuntimeDep,
        preset: str = "all",
        row_status: str = Query(default="candidate", alias="status"),
        sort: str = "title",
        direction: str = "asc",
        offset: int = 0,
        limit: int = 50,
    ) -> CleanupCandidatePageResponse:
        try:
            page = host.cleanup.candidates(
                scan_id,
                preset=preset,
                status=row_status,
                sort=sort,
                direction=direction,
                offset=offset,
                limit=limit,
            )
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return CleanupCandidatePageResponse(
            scan=_cleanup_scan(page.scan),
            items=[_cleanup_candidate(row) for row in page.items],
            total=page.total,
            offset=page.offset,
            limit=page.limit,
        )

    @router.put(
        "/api/v1/cleanup/exclusions",
        operation_id="setCleanupExclusion",
        response_model=CleanupExclusionResponse,
        dependencies=[LibraryManage],
    )
    def set_cleanup_exclusion(
        body: CleanupExclusionBody, host: RuntimeDep
    ) -> CleanupExclusionResponse:
        target = LibraryTarget(body.target.owner, body.target.key)
        try:
            excluded = host.cleanup.set_exclusion(target, body.excluded)
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return CleanupExclusionResponse(
            target=CleanupTargetResponse(owner=target.owner, key=target.key),
            excluded=excluded,
        )

    return router


class CleanupTargetResponse(BaseModel):
    owner: str
    key: str


class CleanupScanResponse(BaseModel):
    id: str
    instance_key: str
    age_days: int
    state: Literal["queued", "running", "completed", "failed", "interrupted"]
    job_id: int
    created: str
    completed: str | None
    expires_at: str | None
    user_count: int
    message: str
    row_count: int


class CleanupScansResponse(BaseModel):
    scans: list[CleanupScanResponse]


class CleanupCandidateResponse(BaseModel):
    target: CleanupTargetResponse
    title: str
    preset: CleanupPreset
    status: Literal[
        "candidate",
        "excluded",
        "protected",
        "watched",
        "young",
        "unknown",
        "unmatched",
        "ambiguous",
        "stale",
        "unavailable",
    ]
    reason: str
    #: What the scan decided and why, beside ``status``: a stale or unavailable
    #: read, or an excluded target, keeps the verdict it was given.
    verdict: Literal[
        "candidate", "protected", "watched", "young", "unknown", "unmatched", "ambiguous"
    ]
    verdict_reason: str
    match_reason: str
    external_id: str | None
    added_at: str | None
    age_days: int | None
    size_bytes: int
    file_count: int
    excluded: bool


class CleanupCandidatePageResponse(BaseModel):
    scan: CleanupScanResponse
    items: list[CleanupCandidateResponse]
    total: int
    offset: int
    limit: int


class CleanupExclusionResponse(BaseModel):
    target: CleanupTargetResponse
    excluded: bool
