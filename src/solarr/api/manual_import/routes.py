"""Scanning, previewing and running a manual import."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from solarr.api.kernel import LibraryManage, RuntimeDep, parse_target, problem
from solarr.api.manual_import.models import (
    ItemGroupResponse,
    ManualImportCandidateResponse,
    ManualImportFileResponse,
    ManualImportPartResponse,
    ManualImportPreviewResponse,
    ManualImportReadingResponse,
    ManualImportResultResponse,
    ManualImportRunResponse,
    ManualImportScanResponse,
)
from solarr.api.manual_import.payloads import item_group_payload
from solarr.imports.manual import (
    ImportRequest,
    InvalidImportFolder,
    MatchCandidate,
    SelectionPreview,
)


class ManualImportFileBody(BaseModel):
    """One reviewed file: its path below the folder and the items it is."""

    path: str
    target: str
    item_keys: list[str]
    #: Every file of an item of several, ``path`` among them, when a person
    #: groups them; without it ``path`` stands for the files the scan put
    #: together.
    paths: list[str] | None = Field(default=None, min_length=1)


class ManualImportBody(BaseModel):
    folder: str
    files: list[ManualImportFileBody] = Field(min_length=1)


def _manual_candidate(candidate: MatchCandidate) -> ManualImportCandidateResponse:
    return ManualImportCandidateResponse(
        target=f"{candidate.target.owner}/{candidate.target.key}",
        owner=candidate.target.owner,
        key=candidate.target.key,
        kind=candidate.kind,
        title=candidate.title,
        year=candidate.year,
        item_keys=list(candidate.item_keys),
        item_labels=list(candidate.item_labels),
        item_summary=candidate.item_summary,
        group=(
            None
            if candidate.group is None
            else ItemGroupResponse.model_validate(item_group_payload(candidate.group))
        ),
    )


def _manual_preview(preview: SelectionPreview) -> ManualImportPreviewResponse:
    return ManualImportPreviewResponse(
        path=preview.path,
        target=None if preview.target is None else f"{preview.target.owner}/{preview.target.key}",
        item_keys=list(preview.item_keys),
        status=preview.status,
        destination=preview.destination,
        quality=preview.quality,
        reason=preview.reason,
        warning=preview.warning,
        destinations=list(preview.destinations),
    )


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryManage])

    def manual_import_requests(body: ManualImportBody) -> tuple[ImportRequest, ...]:
        return tuple(
            ImportRequest(
                file.path,
                parse_target(file.target),
                tuple(file.item_keys),
                tuple(file.paths or ()),
            )
            for file in body.files
        )

    def manual_import_folder_problem(error: Exception) -> HTTPException:
        if isinstance(error, InvalidImportFolder):
            return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error))
        if isinstance(error, FileNotFoundError):
            return HTTPException(status.HTTP_404_NOT_FOUND, "folder does not exist")
        if isinstance(error, NotADirectoryError):
            return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "folder is not a directory")
        if isinstance(error, PermissionError):
            return HTTPException(status.HTTP_403_FORBIDDEN, "folder cannot be read")
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error))

    @router.get(
        "/api/v1/manual-import",
        operation_id="scanManualImport",
        response_model=ManualImportScanResponse,
    )
    def scan_manual_import(folder: str, host: RuntimeDep) -> ManualImportScanResponse:
        """Read every media file below one folder and what it could be; writes nothing."""

        try:
            scan = host.manual_imports.scan(folder)
        except (InvalidImportFolder, OSError) as error:
            raise manual_import_folder_problem(error) from None
        return ManualImportScanResponse(
            folder=scan.folder,
            truncated=scan.truncated,
            files=[
                ManualImportFileResponse(
                    path=item.path,
                    size=item.size,
                    match=item.match,
                    candidates=[_manual_candidate(candidate) for candidate in item.candidates],
                    proposal=None if item.proposal is None else _manual_preview(item.proposal),
                    reading=(
                        None
                        if item.reading is None
                        else ManualImportReadingResponse(
                            title=item.reading.title, year=item.reading.year
                        )
                    ),
                    parts=[
                        ManualImportPartResponse(
                            path=part.path, size=part.size, position=part.position
                        )
                        for part in item.parts
                    ],
                    reason=item.reason,
                )
                for item in scan.files
            ],
        )

    @router.post(
        "/api/v1/manual-import/preview",
        operation_id="previewManualImport",
        response_model=list[ManualImportPreviewResponse],
    )
    def preview_manual_import(
        body: ManualImportBody, host: RuntimeDep
    ) -> list[ManualImportPreviewResponse]:
        """Validate a reviewed selection and name each destination; writes nothing."""

        requests = manual_import_requests(body)
        try:
            previews = host.manual_imports.preview(body.folder, requests)
        except (InvalidImportFolder, OSError) as error:
            raise manual_import_folder_problem(error) from None
        except ValueError as error:
            raise problem(error) from None
        return [_manual_preview(preview) for preview in previews]

    @router.post(
        "/api/v1/manual-import",
        operation_id="runManualImport",
        response_model=ManualImportRunResponse,
    )
    def run_manual_import(body: ManualImportBody, host: RuntimeDep) -> ManualImportRunResponse:
        """Import each reviewed file independently and report every outcome."""

        requests = manual_import_requests(body)
        try:
            results = host.manual_imports.run(body.folder, requests)
        except (InvalidImportFolder, OSError) as error:
            raise manual_import_folder_problem(error) from None
        except ValueError as error:
            raise problem(error) from None
        return ManualImportRunResponse(
            imported=sum(result.status == "imported" for result in results),
            already_imported=sum(result.status == "already_imported" for result in results),
            failed=sum(result.status == "failed" for result in results),
            results=[
                ManualImportResultResponse(
                    path=result.path,
                    target=f"{result.target.owner}/{result.target.key}",
                    item_keys=list(result.item_keys),
                    status=result.status,
                    destination=result.destination,
                    message=result.message,
                    destinations=list(result.destinations),
                )
                for result in results
            ],
        )

    return router
