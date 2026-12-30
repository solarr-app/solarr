"""Searches, releases, grabs, acquisitions, upgrades and unused transfers."""

from __future__ import annotations

from functools import cache
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from starlette.responses import Response

from solarr.acquisition.judging import IneligibleIndexers, NoEligibleIndexers
from solarr.acquisition.search_operations import SearchBusyError, SearchOutcome, SearchTerminalError
from solarr.api.acquisitions.models import (
    AcquisitionRowResponse,
    AcquisitionTransitionResponse,
    CutoffUnmetResponse,
    DownloadStatusResponse,
    DownloadTelemetryResponse,
    DuplicateReconciliationResponse,
    QueueRowResponse,
    ReleaseCandidateResponse,
    RemovedAcquisitionResponse,
    RemovedTransfersResponse,
    SearchOperationResponse,
    UnusedTransfersResponse,
)
from solarr.api.acquisitions.payloads import (
    acquisition_payload,
    release_candidate_payload,
    removed_acquisition_payload,
    search_operation_payload,
    transition_payload,
    upgrade_candidate_payload,
)
from solarr.api.kernel import LibraryManage, LibraryRead, RuntimeDep, parse_target, problem
from solarr.storage.acquisitions import SupersededAcquisitionError


class TransferBody(BaseModel):
    client: str = Field(min_length=1)
    handle: str = Field(min_length=1)


class RemoveTransfersBody(BaseModel):
    transfers: list[TransferBody] = Field(min_length=1, max_length=500)


class AcquisitionBody(BaseModel):
    target: str
    items: list[str]
    category: str = ""


class GrabBody(BaseModel):
    candidate: str = Field(min_length=1)
    category: str = ""


def _superseded(error: SupersededAcquisitionError) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        {
            "code": "acquisition_superseded",
            "acquisition": error.acquisition_id,
            "canonical": error.canonical_id,
        },
    )


def _search_busy(error: SearchBusyError) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        {"code": "search_busy", "operations": list(error.operation_ids)},
    )


def _search_terminal(error: SearchTerminalError) -> HTTPException:
    code = (
        status.HTTP_504_GATEWAY_TIMEOUT
        if error.operation.outcome is SearchOutcome.TIMEOUT
        else status.HTTP_409_CONFLICT
    )
    return HTTPException(
        code,
        {"code": error.operation.outcome.value, "operation": error.operation.id},
    )


def build_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/acquisitions",
        operation_id="startAcquisition",
        status_code=status.HTTP_201_CREATED,
        response_model=QueueRowResponse,
        dependencies=[LibraryManage],
    )
    def start_acquisition(body: AcquisitionBody, host: RuntimeDep) -> dict[str, object]:
        try:
            record = host.search_operations.submit_and_wait(
                parse_target(body.target), tuple(body.items), body.category
            )
        except SearchBusyError as error:
            raise _search_busy(error) from None
        except SearchTerminalError as error:
            raise _search_terminal(error) from None
        except (LookupError, RuntimeError, TypeError, ValueError) as error:
            raise problem(error) from None
        return acquisition_payload(record)

    @router.post(
        "/api/v1/search-operations",
        operation_id="startSearchOperation",
        status_code=status.HTTP_202_ACCEPTED,
        response_model=SearchOperationResponse,
        dependencies=[LibraryManage],
    )
    def start_search_operation(body: AcquisitionBody, host: RuntimeDep) -> dict[str, object]:
        try:
            operation = host.search_operations.submit(
                parse_target(body.target), tuple(body.items), body.category
            )
        except SearchBusyError as error:
            raise _search_busy(error) from None
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return search_operation_payload(operation, host.reads.named(operation.target))

    @router.get(
        "/api/v1/search-operations/{operation_id}",
        operation_id="getSearchOperation",
        response_model=SearchOperationResponse,
        dependencies=[LibraryRead],
    )
    def get_search_operation(operation_id: str, host: RuntimeDep) -> dict[str, object]:
        try:
            operation = host.search_operations.get(operation_id)
        except (LookupError, RuntimeError) as error:
            raise problem(error) from None
        return search_operation_payload(operation, host.reads.named(operation.target))

    @router.get(
        "/api/v1/search-operations",
        operation_id="listSearchOperations",
        response_model=list[SearchOperationResponse],
        dependencies=[LibraryRead],
    )
    def list_search_operations(
        host: RuntimeDep,
        target: Annotated[list[str] | None, Query(max_length=50)] = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> list[dict[str, object]]:
        """Searches for the given titles: every active one and the newest ``limit`` finished.

        Without ``target``, every search still in progress across the library,
        oldest first: what the top bar's activity shows as running.
        """

        if target is None:
            off = host.media_types.disabled_owners()
            operations = [
                operation
                for operation in host.search_operations.list_active()
                if operation.target.owner not in off
            ]
        else:
            operations = [
                operation
                for specification in dict.fromkeys(target)
                for operation in host.search_operations.list_target(
                    parse_target(specification), limit=limit
                )
            ]
            operations.sort(key=lambda operation: operation.created, reverse=True)
        names = {operation.target: host.reads.named(operation.target) for operation in operations}
        return [
            search_operation_payload(operation, names[operation.target]) for operation in operations
        ]

    @router.post(
        "/api/v1/search-operations/{operation_id}/cancel",
        operation_id="cancelSearchOperation",
        response_model=SearchOperationResponse,
        dependencies=[LibraryManage],
    )
    def cancel_search_operation(
        operation_id: str, response: Response, host: RuntimeDep
    ) -> dict[str, object]:
        try:
            operation, finishing = host.search_operations.cancel(operation_id)
        except LookupError as error:
            raise problem(error) from None
        if finishing:
            response.status_code = status.HTTP_202_ACCEPTED
        return search_operation_payload(operation, host.reads.named(operation.target))

    @router.post(
        "/api/v1/acquisitions/reconcile",
        operation_id="reconcileAcquisitions",
        response_model=DuplicateReconciliationResponse,
        dependencies=[LibraryManage],
    )
    def reconcile_acquisitions(host: RuntimeDep, apply: bool = False) -> dict[str, object]:
        return host.acquisitions.reconcile_duplicates(apply=apply)

    # The bare record: the names the queue page joins (``title``,
    # ``item_labels``) are left out rather than answered as unknown.
    @router.get(
        "/api/v1/acquisitions",
        operation_id="listAcquisitions",
        response_model=list[AcquisitionRowResponse],
        response_model_exclude_unset=True,
        dependencies=[LibraryRead],
    )
    def list_acquisitions(host: RuntimeDep) -> list[dict[str, object]]:
        """Every live acquisition, without its rejections; one's own read has them."""

        return [
            acquisition_payload(record, rejections=False)
            for record in host.acquisitions.list(rejections=False)
        ]

    @router.get(
        "/api/v1/cutoff-unmet",
        response_model=list[CutoffUnmetResponse],
        dependencies=[LibraryRead],
    )
    def list_cutoff_unmet(host: RuntimeDep, target: str | None = None) -> list[dict[str, object]]:
        scope = parse_target(target) if target is not None else None
        return [upgrade_candidate_payload(item) for item in host.upgrades.cutoff_unmet(scope)]

    @router.post(
        "/api/v1/upgrades",
        operation_id="runUpgrades",
        status_code=status.HTTP_201_CREATED,
        # The rows are acquisitions, so they are declared as the acquisition
        # document every other write already answers with. A sweep that started
        # four upgrades has put four rows in the queue, and a client should be
        # able to name them rather than count them.
        response_model=list[QueueRowResponse],
        dependencies=[LibraryManage],
    )
    def run_upgrades(
        host: RuntimeDep, target: str | None = None, category: str = ""
    ) -> list[dict[str, object]]:
        """Start an acquisition for each monitored item that is missing, below its
        cutoff, or has had files missing for a day."""

        scope = parse_target(target) if target is not None else None
        try:
            started = host.upgrades.run(scope, category)
        except SearchBusyError as error:
            raise _search_busy(error) from None
        except SearchTerminalError as error:
            raise _search_terminal(error) from None
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return [acquisition_payload(record) for record in started]

    @router.get(
        "/api/v1/acquisition-history",
        response_model=list[AcquisitionTransitionResponse],
        dependencies=[LibraryRead],
    )
    def list_history(host: RuntimeDep) -> list[dict[str, object]]:
        off = host.media_types.disabled_owners()
        return [transition_payload(item) for item in host.acquisitions.history(excluding=off)]

    @router.get(
        "/api/v1/acquisitions/{acquisition_id}/history",
        response_model=list[AcquisitionTransitionResponse],
        dependencies=[LibraryRead],
    )
    def acquisition_history(acquisition_id: str, host: RuntimeDep) -> list[dict[str, object]]:
        # A 404 for an unknown acquisition, rather than an empty history that
        # reads as "nothing ever happened to it".
        try:
            host.acquisitions.get(acquisition_id)
        except LookupError as error:
            raise problem(error) from None
        return [transition_payload(item) for item in host.acquisitions.history(acquisition_id)]

    @router.get(
        "/api/v1/acquisitions/{acquisition_id}",
        response_model=QueueRowResponse,
        response_model_exclude_unset=True,
        dependencies=[LibraryRead],
    )
    def get_acquisition(acquisition_id: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return acquisition_payload(host.acquisitions.get(acquisition_id))
        except LookupError as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/acquisitions/{acquisition_id}/download",
        operation_id="readDownload",
        response_model=DownloadStatusResponse,
        dependencies=[LibraryRead],
    )
    def read_download(
        acquisition_id: str,
        host: RuntimeDep,
        details: bool = False,
    ) -> DownloadStatusResponse:
        """Read one acquisition's live transfer without changing queue state."""

        try:
            snapshot = host.acquisitions.download_status(acquisition_id, details=details)
        except SupersededAcquisitionError as error:
            raise _superseded(error) from None
        except (LookupError, RuntimeError) as error:
            raise problem(error) from None
        return DownloadStatusResponse(
            available=snapshot.available,
            state=None if snapshot.state is None else snapshot.state.value,
            message=snapshot.message,
            stalled=snapshot.stalled,
            seed_goal_met=snapshot.seed_goal_met,
            telemetry=(
                None
                if snapshot.telemetry is None
                else DownloadTelemetryResponse.model_validate(
                    snapshot.telemetry, from_attributes=True
                )
            ),
        )

    @router.post(
        "/api/v1/acquisitions/{acquisition_id}/import",
        operation_id="importAcquisition",
        response_model=QueueRowResponse,
        dependencies=[LibraryManage],
    )
    def import_acquisition(acquisition_id: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return acquisition_payload(host.imports.import_completed(acquisition_id))
        except SupersededAcquisitionError as error:
            raise _superseded(error) from None
        except (LookupError, RuntimeError, TypeError, ValueError) as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/releases",
        operation_id="listReleaseCandidates",
        response_model=list[ReleaseCandidateResponse],
        dependencies=[LibraryManage],
    )
    def list_release_candidates(
        host: RuntimeDep, target: str, items: Annotated[list[str], Query()]
    ) -> list[dict[str, object]]:
        """The manual search: what the automatic one would have considered.

        Nothing is grabbed and nothing is recorded — this is the search's
        verdict shown rather than acted on, which is what makes it safe to run
        while looking at a failed acquisition.
        """

        try:
            candidates = host.acquisitions.candidates(parse_target(target), tuple(items))
        except NoEligibleIndexers as error:
            if error.cause is not IneligibleIndexers.KIND:
                raise problem(error) from None
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                {"code": "no_indexer_for_kind", "message": str(error)},
            ) from None
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        # One lookup per indexer: a search lists many releases of each.
        indexer_name = cache(host.indexers.display_name)
        return [release_candidate_payload(candidate, indexer_name) for candidate in candidates]

    @router.post(
        "/api/v1/releases/grab",
        operation_id="grabRelease",
        status_code=status.HTTP_201_CREATED,
        response_model=QueueRowResponse,
        dependencies=[LibraryManage],
    )
    def grab_release(body: GrabBody, host: RuntimeDep) -> dict[str, object]:
        """Grab one release a person chose from the manual search."""

        try:
            record = host.acquisitions.grab_candidate(body.candidate, body.category)
        except (LookupError, RuntimeError, TypeError, ValueError) as error:
            raise problem(error) from None
        return acquisition_payload(record)

    @router.delete(
        "/api/v1/acquisitions/{acquisition_id}",
        operation_id="removeAcquisition",
        response_model=RemovedAcquisitionResponse,
        dependencies=[LibraryManage],
    )
    def remove_acquisition(
        acquisition_id: str, host: RuntimeDep, delete_data: bool = False
    ) -> dict[str, object]:
        """Clear one queue entry, cancelling its transfer when it has one.

        With ``delete_data``, an imported or failed entry's transfer is removed
        from its client with its data too, unless a guard refuses (ADR-0071);
        ``deleted_data`` and ``detached`` say which.
        """

        try:
            removed = host.acquisition_removal.remove(
                acquisition_id, delete_data=delete_data, settled_transfer=True
            )
        except SupersededAcquisitionError as error:
            raise _superseded(error) from None
        except (LookupError, RuntimeError) as error:
            raise problem(error) from None
        return removed_acquisition_payload(removed)

    @router.post(
        "/api/v1/acquisitions/{acquisition_id}/retry",
        operation_id="retryAcquisition",
        status_code=status.HTTP_201_CREATED,
        response_model=QueueRowResponse,
        dependencies=[LibraryManage],
    )
    def retry_acquisition(
        acquisition_id: str, host: RuntimeDep, category: str = ""
    ) -> dict[str, object]:
        """Search and grab again for the same target and items, as a new entry."""

        try:
            return acquisition_payload(host.acquisitions.retry(acquisition_id, category))
        except SupersededAcquisitionError as error:
            raise _superseded(error) from None
        except SearchBusyError as error:
            raise _search_busy(error) from None
        except SearchTerminalError as error:
            raise _search_terminal(error) from None
        except (LookupError, RuntimeError, TypeError, ValueError) as error:
            raise problem(error) from None

    # -- Unused downloads (ADR-0071) ----------------------------------------

    @router.get(
        "/api/v1/download-transfers/unused",
        operation_id="listUnusedTransfers",
        response_model=UnusedTransfersResponse,
        dependencies=[LibraryRead],
    )
    def list_unused_transfers(host: RuntimeDep) -> dict[str, object]:
        """Finished downloads in each client's own category that no library file uses.

        Computed on each request from the clients and the disk, so it is not
        paged: a later page would be a different reading. ``unlisted`` names each
        client whose downloads could not be listed, and why.
        """

        listing = host.unused_transfers.list()
        return {
            "transfers": [
                {
                    "client": row.client,
                    "client_name": host.download_clients.display_name(row.client),
                    "handle": row.handle,
                    "name": row.name,
                    "size": row.size,
                    "ratio": row.ratio,
                    "seed_goal_met": row.seed_goal_met,
                    "acquisition": row.acquisition,
                }
                for row in listing.transfers
            ],
            "unlisted": [
                {
                    "client": row.client,
                    "client_name": host.download_clients.display_name(row.client),
                    "reason": row.reason,
                }
                for row in listing.unlisted
            ],
        }

    @router.post(
        "/api/v1/download-transfers/remove",
        operation_id="removeUnusedTransfers",
        response_model=RemovedTransfersResponse,
        dependencies=[LibraryManage],
    )
    def remove_unused_transfers(body: RemoveTransfersBody, host: RuntimeDep) -> dict[str, object]:
        """Remove each chosen download from its client with its data.

        Each is checked again first: still finished, used by no library file, and
        not being downloaded for a queue entry. Every one is answered. Not
        retried by clients, since the data is gone once it held.
        """

        try:
            outcomes = host.unused_transfers.remove(
                tuple((row.client, row.handle) for row in body.transfers)
            )
        except ValueError as error:
            raise problem(error) from None
        return {
            "removed": sum(not outcome.error for outcome in outcomes),
            "failed": sum(bool(outcome.error) for outcome in outcomes),
            "outcomes": [
                {
                    "client": outcome.client,
                    "handle": outcome.handle,
                    "removed": not outcome.error,
                    "error": outcome.error or None,
                }
                for outcome in outcomes
            ],
        }

    return router
