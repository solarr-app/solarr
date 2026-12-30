"""Previewing and applying renames and moves."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from solarr.api.kernel import LibraryManage, LibraryRead, RuntimeDep, problem
from solarr.library.file_organization import FileOrganizationConflictError, OrganizationOperation
from solarr.media import LibraryTarget


class FileOrganizationTargetBody(BaseModel):
    owner: str
    key: str


class FileOrganizationPreviewBody(BaseModel):
    target: FileOrganizationTargetBody


class FileOrganizationApplyBody(BaseModel):
    entry_ids: list[str] = Field(min_length=1)


def _file_organization(
    operation: OrganizationOperation,
) -> FileOrganizationOperationResponse:
    return FileOrganizationOperationResponse(
        id=operation.id,
        target=FileOrganizationTargetResponse(
            owner=operation.target.owner, key=operation.target.key
        ),
        state=operation.state,
        job_id=operation.job_id,
        created=operation.created.isoformat(),
        selected_entry_ids=list(operation.selected_entry_ids),
        entries=[
            FileOrganizationEntryResponse(
                id=entry.id,
                item_keys=list(entry.item_keys),
                item_labels=list(entry.item_labels),
                source=entry.source,
                destination=entry.destination,
                status=entry.status,
                message=entry.message,
            )
            for entry in operation.entries
        ],
    )


def build_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/file-organization/preview",
        operation_id="previewFileOrganization",
        response_model=FileOrganizationOperationResponse,
        dependencies=[LibraryManage],
    )
    def preview_file_organization(
        body: FileOrganizationPreviewBody, host: RuntimeDep
    ) -> FileOrganizationOperationResponse:
        try:
            operation = host.file_organizations.preview(
                LibraryTarget(body.target.owner, body.target.key)
            )
        except (LookupError, OSError, ValueError) as error:
            raise problem(error) from None
        return _file_organization(operation)

    @router.get(
        "/api/v1/file-organization",
        operation_id="listFileOrganizations",
        response_model=FileOrganizationOperationsResponse,
        dependencies=[LibraryRead],
    )
    def list_file_organizations(
        owner: str,
        key: str,
        host: RuntimeDep,
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> FileOrganizationOperationsResponse:
        operations = host.file_organizations.list_target(LibraryTarget(owner, key), limit)
        return FileOrganizationOperationsResponse(
            operations=[_file_organization(operation) for operation in operations]
        )

    @router.get(
        "/api/v1/file-organization/{organization_id}",
        operation_id="getFileOrganization",
        response_model=FileOrganizationOperationResponse,
        dependencies=[LibraryRead],
    )
    def get_file_organization(
        organization_id: str, host: RuntimeDep
    ) -> FileOrganizationOperationResponse:
        try:
            return _file_organization(host.file_organizations.get(organization_id))
        except LookupError as error:
            raise problem(error) from None

    @router.post(
        "/api/v1/file-organization/{organization_id}/apply",
        operation_id="applyFileOrganization",
        response_model=FileOrganizationOperationResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[LibraryManage],
    )
    def apply_file_organization(
        organization_id: str,
        body: FileOrganizationApplyBody,
        host: RuntimeDep,
    ) -> FileOrganizationOperationResponse:
        try:
            return _file_organization(
                host.file_organizations.apply(organization_id, body.entry_ids)
            )
        except FileOrganizationConflictError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except (LookupError, ValueError) as error:
            raise problem(error) from None

    @router.post(
        "/api/v1/file-organization/{organization_id}/retry",
        operation_id="retryFileOrganization",
        response_model=FileOrganizationOperationResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[LibraryManage],
    )
    def retry_file_organization(
        organization_id: str, host: RuntimeDep
    ) -> FileOrganizationOperationResponse:
        try:
            return _file_organization(host.file_organizations.retry(organization_id))
        except FileOrganizationConflictError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        except (LookupError, ValueError) as error:
            raise problem(error) from None

    return router


class FileOrganizationTargetResponse(BaseModel):
    owner: str
    key: str


class FileOrganizationEntryResponse(BaseModel):
    id: str
    item_keys: list[str]
    item_labels: list[str]
    source: str
    destination: str | None
    status: Literal["ready", "unchanged", "blocked", "moved", "failed"]
    message: str


class FileOrganizationOperationResponse(BaseModel):
    id: str
    target: FileOrganizationTargetResponse
    state: Literal["previewed", "queued", "running", "completed", "partial", "interrupted"]
    job_id: int | None
    created: str
    selected_entry_ids: list[str]
    entries: list[FileOrganizationEntryResponse]


class FileOrganizationOperationsResponse(BaseModel):
    operations: list[FileOrganizationOperationResponse]
