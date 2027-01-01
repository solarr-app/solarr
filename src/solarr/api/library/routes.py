"""Library titles: reads, artwork, adding, editing and removal."""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from solarr.api.kernel import (
    ARTWORK_RESPONSES,
    LibraryManage,
    LibraryRead,
    Runtime,
    RuntimeDep,
    SettingsManage,
    artwork_response,
    file_removal_payload,
    image_response,
    parse_target,
    problem,
)
from solarr.api.library.models import (
    AddedTargetResponse,
    BulkEditResponse,
    BulkRemovalBody,
    BulkRemovalResponse,
    ItemDescriptionResponse,
    ItemMediaResponse,
    LibraryFieldResponse,
    LibraryResolveBatchBody,
    LibraryResolveBatchMatchResponse,
    LibraryResolveBatchResponse,
    LibraryResolveResponse,
    LibraryRowResponse,
    MediaKindResponse,
    MetadataIdentifierResponse,
    MonitoringResponse,
    RefreshResponse,
    RemovedTargetResponse,
    TargetRowResponse,
)
from solarr.api.library.payloads import (
    added_target_payload,
    item_media_payload,
    library_entry_payload,
    library_field_payload,
    target_presence_payload,
)
from solarr.api.shared import PageEnvelope, page_payload
from solarr.files.records import paths_of
from solarr.library.artwork import Artwork
from solarr.library.catalog_refresh import RefreshUnavailableError
from solarr.library.readmodel import DEFAULT_PAGE_SIZE, LIBRARY_FIELDS, UnknownSortError
from solarr.library.target_removal import TargetRemovalOutcome
from solarr.media import DescribingModule, ItemDescription, LibraryTarget
from solarr.media_kinds import MediaKindRequired
from solarr.plugins.registry import ActivationError
from solarr.requests.resolve import BatchResolveItem
from solarr.requests.service import SourceUnavailable
from solarr_plugin_api import MetadataIdentifier

logger = logging.getLogger(__name__)


class BulkEditBody(BaseModel):
    """One editorial decision for many targets.

    Every edit is optional and defaults to saying nothing, the same rule
    :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
    omitting the field leaves every assignment alone, while sending it as null
    clears the assignments so those targets inherit the default profile again.
    """

    targets: list[str]
    monitored: bool | None = None
    profile: str | None = None
    #: How the titles are numbered (ADR-0098), as ``setTargetNumbering`` takes it.
    #: A title whose kind has no such choice reports that as its own failure.
    numbering: str | None = None


class MonitoringBody(BaseModel):
    """What the host should watch for one target, and for which of its items.

    Both fields are optional and both default to saying nothing: omitting
    ``monitored`` edits only the items named, and omitting ``items`` edits only
    the target. That is what makes repeating a request a no-op rather than a
    silent reset of whatever the body did not mention.
    """

    monitored: bool | None = None
    items: dict[str, bool] = Field(default_factory=dict[str, bool])
    preset: Literal["all", "missing", "future", "none"] | None = None

    @model_validator(mode="after")
    def one_kind_of_edit(self) -> MonitoringBody:
        if self.preset is not None and (self.monitored is not None or self.items):
            raise ValueError("a monitoring preset cannot be combined with direct monitoring edits")
        return self


class AddTargetBody(BaseModel):
    """Add one discovered title, by the identifier discovery answered with.

    The identifier rather than a candidate document: the host looks the title up
    again before it writes, so a client cannot persist a stale or edited summary,
    and repeating the same body is the same request (``discovery.py``).
    """

    kind: str
    namespace: str
    id: str
    #: The chosen root folder's path, which is its key.
    root_folder: str
    profile: str
    monitored: bool = True
    # Absent means the host's default folder under the chosen root, which is
    # what an operator adding from a search almost always wants.
    path: str | None = None
    #: One of the added kind's availability stages (ADR-0060); absent takes
    #: its default. Refused for a kind that holds nothing back.
    minimum_availability: str | None = None
    #: Which items of the new title to monitor, one of the kind's own words: for
    #: a series ``all``, ``future``, ``recent``, ``first_season``,
    #: ``latest_season`` or ``pilot``, none of which takes the specials.
    #: Absent monitors every item. Refused for a kind that offers no choice.
    monitor: str | None = None
    #: How release and file names number the title's items, one of the kind's own
    #: words: ``standard``, ``daily`` or ``anime`` for a series. Absent takes
    #: what its metadata suggests. Refused for a kind that offers no choice.
    numbering: str | None = None


class MediaKindBody(BaseModel):
    enabled: bool


class AvailabilityBody(BaseModel):
    """The release stage automatic acquisition waits for (ADR-0060)."""

    minimum: str


class NumberingBody(BaseModel):
    """How release and file names number a title's items (ADR-0098)."""

    numbering: str


#: A library target's artwork: content-addressed, so nothing behind one URL
#: ever changes and re-validating it would only cost a request.
_TARGET_ARTWORK_CACHE = "public, max-age=31536000, immutable"
#: A target's own folder: revalidated every time. The file behind this URL is
#: the operator's to replace at any moment, and the ``ETag`` is the content, so
#: a 304 costs one request and never serves art that has been swapped out.
_LOCAL_ARTWORK_CACHE = "no-cache"
#: An item's still: a page shows dozens, and which one it is seldom changes.
_ITEM_IMAGE_CACHE = "public, max-age=86400"


def _item_descriptions(host: Runtime, target: LibraryTarget) -> tuple[ItemDescription, ...]:
    """What the stored metadata tells of each item; nothing for a type it does not divide."""

    try:
        module = host.media_types.module_for(target.owner, target.key)
        stored = host.target_metadata.get(target)
        if stored is None or not isinstance(module, DescribingModule):
            return ()
        return module.item_descriptions(target, stored.result)
    except LookupError:
        return ()


def _target_removal_payload(outcome: TargetRemovalOutcome) -> dict[str, object]:
    return {
        "target": f"{outcome.target.owner}/{outcome.target.key}",
        "owner": outcome.target.owner,
        "key": outcome.target.key,
        "removed": outcome.removed,
        "files": [file_removal_payload(file) for file in outcome.files],
        "error": outcome.error,
    }


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/library/{owner}/{key}/media",
        operation_id="readTargetMedia",
        response_model=list[ItemMediaResponse],
        dependencies=[LibraryRead],
    )
    def read_target_media(owner: str, key: str, host: RuntimeDep) -> list[dict[str, object]]:
        """What is inside each of a title's files, by item (ADR-0070 Decision 4)."""

        target = LibraryTarget(owner, key)
        if not host.reads.owned(target):
            raise problem(LookupError("this title is not in the library"))
        files = host.item_files.list(target)
        states = host.media_analysis.states(paths_of(files))
        return [item_media_payload(item_file, states) for item_file in files]

    @router.get(
        "/api/v1/library",
        operation_id="readLibrary",
        response_model=PageEnvelope[LibraryRowResponse],
        dependencies=[LibraryRead],
    )
    def read_library(
        host: RuntimeDep,
        kind: str | None = None,
        query: str = "",
        monitored: bool | None = None,
        missing_only: bool = False,
        cutoff_unmet: bool = False,
        numbering_suggested: bool = False,
        tag_id: Annotated[list[int] | None, Query()] = None,
        sort: str = "title",
        descending: bool | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict[str, object]:
        """Every media type's targets in one paged, filtered, sorted list.

        ``missing_only`` selects targets with monitored items that have no file,
        before sorting and paging. ``cutoff_unmet`` selects monitored targets
        with a monitored, existing file below its effective profile cutoff.
        ``numbering_suggested`` selects targets whose metadata suggests another
        numbering than they have, which no write applies unasked.
        ``sort`` is any sortable field of ``GET /api/v1/library/fields``; the
        whole library is ordered before paging, unknown values last in either
        direction. Without ``descending`` the field's first direction applies
        (``descending_first``), so ``sort=missing`` alone lists the most
        missing first. Any other ``sort`` is refused (422).
        """

        try:
            answer = host.reads.library(
                kind=kind,
                query=query,
                monitored=monitored,
                missing_only=missing_only,
                cutoff_unmet=cutoff_unmet,
                numbering_suggested=numbering_suggested,
                tag_ids=tag_id or (),
                sort=sort,
                descending=descending,
                page=page,
                page_size=page_size,
            )
        except (LookupError, UnknownSortError) as error:
            raise problem(error) from None
        return page_payload(answer, [library_entry_payload(entry) for entry in answer.items])

    @router.get(
        "/api/v1/library/fields",
        operation_id="readLibraryFields",
        response_model=list[LibraryFieldResponse],
        dependencies=[LibraryRead],
    )
    def read_library_fields() -> list[dict[str, object]]:
        """The Library field catalog: what a row carries and can be sorted by.

        Fixed for a running host, so a client reads it once rather than
        hard-coding which fields the host can order the whole library by.
        """

        return [library_field_payload(field) for field in LIBRARY_FIELDS]

    @router.get(
        "/api/v1/library/resolve",
        operation_id="resolveLibraryTitle",
        response_model=LibraryResolveResponse,
        dependencies=[LibraryRead],
    )
    def resolve_library_title(
        host: RuntimeDep,
        kind: Annotated[str, Query(max_length=32)],
        namespace: Annotated[str, Query(max_length=64)],
        value: Annotated[str, Query(max_length=256)],
    ) -> LibraryResolveResponse:
        """Resolve one external identifier to native identity, held target, and refusals."""

        try:
            identifier = MetadataIdentifier(namespace, value)
        except ValueError as error:
            raise problem(error) from None
        try:
            resolved = host.operator_resolve.resolve(kind, identifier)
        except LookupError as error:
            raise problem(error) from None
        except SourceUnavailable:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "source_unavailable"}
            ) from None
        return LibraryResolveResponse(
            target=None
            if resolved.target is None
            else f"{resolved.target.owner}/{resolved.target.key}",
            native=(
                None
                if resolved.native is None
                else MetadataIdentifierResponse(
                    namespace=resolved.native.namespace, value=resolved.native.value
                )
            ),
            addable=resolved.addable,
            unavailable_reason=resolved.unavailable_reason,
            refused_parts=list(resolved.refused_parts),
        )

    @router.post(
        "/api/v1/library/resolve/batch",
        operation_id="resolveLibraryBatch",
        response_model=LibraryResolveBatchResponse,
        dependencies=[LibraryRead],
    )
    def resolve_library_batch(
        body: LibraryResolveBatchBody, host: RuntimeDep
    ) -> LibraryResolveBatchResponse:
        """Match up to 50 external identifiers locally with zero outbound provider calls."""

        try:
            items = [
                BatchResolveItem(item.kind, MetadataIdentifier(item.namespace, item.value))
                for item in body.items
            ]
        except ValueError as error:
            raise problem(error) from None
        matches = host.operator_resolve.resolve_batch(items)
        return LibraryResolveBatchResponse(
            matches=[
                LibraryResolveBatchMatchResponse(
                    kind=match.kind,
                    namespace=match.identifier.namespace,
                    value=match.identifier.value,
                    target=f"{match.target.owner}/{match.target.key}",
                    status=match.state.status,
                    so_far=match.state.so_far,
                    files=match.state.files,
                    items=match.state.items,
                )
                for match in matches
            ]
        )

    @router.get(
        "/api/v1/media-kinds",
        operation_id="listMediaKinds",
        response_model=list[MediaKindResponse],
        dependencies=[LibraryRead],
    )
    def list_media_kinds(host: RuntimeDep) -> list[dict[str, object]]:
        """The media kinds this host runs, the owners its titles are filed under.

        A client lists them rather than hard-coding movies and series: a
        custom format is scoped to some of them, and a later media
        module is one more entry here.
        """

        return [media_kind_payload(host, owner) for owner in host.media_types.owners]

    @router.put(
        "/api/v1/media-kinds/{owner}",
        operation_id="updateMediaKind",
        response_model=MediaKindResponse,
        dependencies=[SettingsManage],
    )
    def update_media_kind(owner: str, body: MediaKindBody, host: RuntimeDep) -> dict[str, object]:
        """Switch an optional media kind on or off.

        Off lists, searches and refreshes nothing of the kind and deletes
        nothing; a download already sent is still imported.
        """

        try:
            host.media_kinds.set_enabled(owner, body.enabled)
        except (LookupError, MediaKindRequired) as error:
            raise problem(error) from None
        return media_kind_payload(host, owner)

    def media_kind_payload(host: Runtime, owner: str) -> dict[str, object]:
        descriptor = host.media_types.get(owner)
        views = descriptor.default_library_views
        return {
            "id": owner,
            "presentation_kind": descriptor.presentation_kind,
            "quality_domain": descriptor.quality_domain,
            "acquisition_enabled": host.media_types.acquisition_enabled_for(owner),
            "enabled": host.media_types.enabled(owner),
            "optional": descriptor.optional,
            "cover_aspect": descriptor.cover_aspect,
            "default_library_views": {
                "table_columns": list(views.table_columns),
                "list_facts": list(views.list_facts),
                "poster_facts": list(views.poster_facts),
            },
        }

    @router.get(
        "/api/v1/library/{owner}/{key}",
        operation_id="readTarget",
        response_model=TargetRowResponse,
        dependencies=[LibraryRead],
    )
    def read_target(owner: str, key: str, host: RuntimeDep) -> dict[str, object]:
        """One target joined to its monitoring, profile, files and queue."""

        try:
            presence = host.reads.presence(LibraryTarget(owner, key))
        except LookupError as error:
            raise problem(error) from None
        return target_presence_payload(presence)

    @router.get(
        "/api/v1/library/{owner}/{key}/poster",
        operation_id="readTargetPoster",
        response_class=Response,
        responses=ARTWORK_RESPONSES,
        dependencies=[LibraryRead],
    )
    async def read_target_poster(
        owner: str, key: str, request: Request, host: RuntimeDep
    ) -> Response:
        """The cover art for one library target, from disk or from the provider.

        A poster in the target's own folder is answered first. That file is the
        only art anyone chose — the operator put it there, or whatever managed
        the library before this host did — so a provider's current artwork does
        not overrule it. It also means a host with no metadata credential, or
        none reachable, still shows the art the library already has.

        Otherwise the URL comes from the metadata document the add resolved and
        stored, so no provider is reached to decide *which* image this is; the
        image itself is fetched once and then served from disk.

        The provider's is cached immutably because that cache is addressed by
        the source URL: a target whose provider re-arts it answers with a
        different image under a different ``ETag``, so there is no stale entry
        to expire. A local file is revalidated instead, because nothing stops
        the operator from replacing it in place.
        """

        target = LibraryTarget(owner, key)

        def chosen() -> Artwork | str:
            details = host.details.get(target)
            local = host.local_posters.read(details.path if details is not None else None)
            return local if local is not None else host.target_metadata.poster_url(target)

        found = await run_in_threadpool(chosen)
        if isinstance(found, Artwork):
            return image_response(found, request, cache_control=_LOCAL_ARTWORK_CACHE)
        return await artwork_response(host, request, found, cache_control=_TARGET_ARTWORK_CACHE)

    @router.get(
        "/api/v1/library/{owner}/{key}/descriptions",
        operation_id="listTargetItemDescriptions",
        dependencies=[LibraryRead],
    )
    def list_target_item_descriptions(
        owner: str, key: str, host: RuntimeDep
    ) -> list[ItemDescriptionResponse]:
        """What each item is about, for the items a provider told anything of.

        Read beside the target, whose own read stays as small as its files. Empty
        for a title the host does not hold, as for one nothing is told of.
        """

        return [
            ItemDescriptionResponse(
                item=one.item_key, overview=one.overview, has_image=bool(one.image_url)
            )
            for one in _item_descriptions(host, LibraryTarget(owner, key))
        ]

    @router.get(
        "/api/v1/library/{owner}/{key}/items/{item}/image",
        operation_id="readTargetItemImage",
        response_class=Response,
        responses=ARTWORK_RESPONSES,
        dependencies=[LibraryRead],
    )
    async def read_target_item_image(
        owner: str, key: str, item: str, request: Request, host: RuntimeDep
    ) -> Response:
        """The still of one item, fetched once from its provider and then served from disk."""

        described = await run_in_threadpool(_item_descriptions, host, LibraryTarget(owner, key))
        url = next((one.image_url for one in described if one.item_key == item), "")
        # The address stays when the provider changes the picture, so not for ever.
        return await artwork_response(host, request, url, cache_control=_ITEM_IMAGE_CACHE)

    @router.post(
        "/api/v1/library",
        operation_id="addLibraryTarget",
        response_model=AddedTargetResponse,
        dependencies=[LibraryManage],
    )
    def add_library_target(
        body: AddTargetBody, host: RuntimeDep, response: Response
    ) -> dict[str, object]:
        """Add one discovered title. Repeating the request is not an error.

        A create answers 201; the same identifier added again answers 200 with
        the target it already has, so a client that lost the first response can
        retry instead of guessing whether its write landed.
        """

        try:
            added = host.discovery.add(
                body.kind,
                MetadataIdentifier(body.namespace, body.id),
                root_folder_key=body.root_folder,
                profile_key=body.profile,
                monitored=body.monitored,
                path=body.path,
                availability=body.minimum_availability,
                monitor=body.monitor,
                numbering=body.numbering,
            )
        except ActivationError as error:
            logger.warning("%s", error)
            # The metadata source, not the request, failed; its reason says what to do.
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        response.status_code = status.HTTP_201_CREATED if added.created else status.HTTP_200_OK
        return added_target_payload(added)

    # -- Phase 3.3 daily actions and recovery -------------------------------
    # Every write here addresses a target by its opaque owner and key, so a
    # client that followed a link from the combined library can act on what it
    # is looking at without first learning which media type filed it.

    @router.post(
        "/api/v1/library/{owner}/{key}/refresh",
        operation_id="refreshTarget",
        response_model=RefreshResponse,
        dependencies=[LibraryManage],
    )
    def refresh_target(owner: str, key: str, host: RuntimeDep) -> dict[str, object]:
        """Read one target's catalog and metadata again from its provider (ADR-0056).

        Runs in the request: one title is one provider lookup. New items take
        the monitoring upstream gives them; items the provider no longer lists
        are kept.
        """

        target = LibraryTarget(owner, key)
        try:
            outcome = host.catalog_refresh.refresh(target)
        except RefreshUnavailableError as error:
            # The provider, not the request, failed: the title stays as it was.
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
        except (LookupError, ValueError, RuntimeError) as error:
            raise problem(error) from None
        return {"title": outcome.title, "added": outcome.added, "retained": outcome.retained}

    @router.put(
        "/api/v1/library/{owner}/{key}/availability",
        operation_id="setTargetAvailability",
        response_model=TargetRowResponse,
        dependencies=[LibraryManage],
    )
    def set_target_availability(
        owner: str, key: str, body: AvailabilityBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Set the release stage automatic acquisition waits for (ADR-0060).

        Answered with the ``readTarget`` document. A target whose media type
        holds nothing back (a series) refuses the write rather than storing a
        policy nothing would read.
        """

        target = LibraryTarget(owner, key)
        try:
            presence = host.reads.presence(target)
        except LookupError as error:
            raise problem(error) from None
        write = host.availability_writes.get(owner)
        if presence.availability is None or write is None:
            raise problem(ValueError(f"{presence.presentation.title} has no minimum availability"))
        if body.minimum not in presence.availability.stages:
            raise problem(
                ValueError(
                    f"minimum availability must be one of: "
                    f"{', '.join(presence.availability.stages)}"
                )
            )
        try:
            host.writes.run(lambda: write(target, body.minimum))
        except LookupError as error:
            raise problem(error) from None
        return target_presence_payload(host.reads.presence(target))

    @router.put(
        "/api/v1/library/{owner}/{key}/numbering",
        operation_id="setTargetNumbering",
        response_model=TargetRowResponse,
        dependencies=[LibraryManage],
    )
    def set_target_numbering(
        owner: str, key: str, body: NumberingBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Set how release and file names number a title's items (ADR-0098).

        Searches, matching and the names of files imported or organized from
        then on follow it; no file is renamed here. Answered with the
        ``readTarget`` document. A target whose media type has no such choice
        (a movie) refuses the write.
        """

        target = LibraryTarget(owner, key)
        try:
            presence = host.reads.presence(target)
        except LookupError as error:
            raise problem(error) from None
        write = host.numbering_writes.get(owner)
        if write is None:
            raise problem(ValueError(f"{presence.presentation.title} has no choice of numbering"))
        try:
            host.writes.run(lambda: write(target, body.numbering))
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        return target_presence_payload(host.reads.presence(target))

    @router.put(
        "/api/v1/library/{owner}/{key}/monitoring",
        operation_id="setTargetMonitoring",
        response_model=MonitoringResponse,
        response_model_exclude_unset=True,
        dependencies=[LibraryManage],
    )
    def set_target_monitoring(
        owner: str, key: str, body: MonitoringBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Edit what the host watches for one target and its items.

        Answered with the same joined document ``readTarget`` returns, so a
        client applies one response rather than re-reading the page it just
        edited. Item keys are checked against the target's own items first: a
        typo that silently recorded monitoring for an item that does not exist
        would be invisible until the upgrade loop failed to explain itself.
        """

        target = LibraryTarget(owner, key)
        if body.preset is not None:
            try:
                outcome = host.monitoring.apply(target, body.preset)
            except (LookupError, ValueError) as error:
                raise problem(error) from None
            return {
                **target_presence_payload(host.reads.presence(target)),
                "monitoring": {
                    "preset": outcome.preset,
                    "target_monitored": outcome.target_monitored,
                    "item_count": outcome.item_count,
                    "monitored_item_count": outcome.monitored_item_count,
                    "missing_item_count": outcome.missing_item_count,
                },
            }
        try:
            presence = host.reads.presence(target)
        except LookupError as error:
            raise problem(error) from None
        known = {item.presentation.item.key for item in presence.items}
        unknown = sorted(set(body.items) - known)
        if unknown:
            raise problem(LookupError(f"unknown item keys: {', '.join(unknown)}"))
        host.details.set_monitoring(target, monitored=body.monitored, items=body.items)
        return target_presence_payload(host.reads.presence(target))

    @router.post(
        "/api/v1/library/bulk-edit",
        operation_id="bulkEditTargets",
        response_model=BulkEditResponse,
        dependencies=[LibraryManage],
    )
    def bulk_edit_targets(body: BulkEditBody, host: RuntimeDep) -> dict[str, object]:
        """Apply one monitoring value, profile assignment or numbering across a selection.

        Answered with every target's own outcome rather than a status code for
        the batch: a client that asked for forty edits needs to know which of
        them happened, and "207 partial" is not a fact it can render.
        """

        targets = [parse_target(specification) for specification in body.targets]
        try:
            outcomes = host.bulk_edits.apply(
                targets,
                monitored=body.monitored,
                profile=body.profile,
                unassign_profile="profile" in body.model_fields_set and body.profile is None,
                numbering=body.numbering,
            )
        except ValueError as error:
            raise problem(error) from None
        return {
            "applied": sum(1 for outcome in outcomes if outcome.applied),
            "failed": sum(1 for outcome in outcomes if not outcome.applied),
            "outcomes": [
                {
                    "target": f"{outcome.target.owner}/{outcome.target.key}",
                    "applied": outcome.applied,
                    "error": outcome.error,
                }
                for outcome in outcomes
            ],
        }

    @router.delete(
        "/api/v1/library/{owner}/{key}",
        operation_id="removeLibraryTarget",
        response_model=RemovedTargetResponse,
        dependencies=[LibraryManage],
    )
    def remove_library_target(
        owner: str,
        key: str,
        host: RuntimeDep,
        delete_files: bool = False,
    ) -> dict[str, object]:
        """Remove any kind's target, and every host-owned fact keyed on it."""

        try:
            outcome = host.removals.remove_owned(
                LibraryTarget(owner, key), delete_files=delete_files
            )
        except LookupError as error:
            raise problem(error) from None
        return _target_removal_payload(outcome)

    @router.post(
        "/api/v1/library/remove",
        operation_id="bulkRemoveLibraryTargets",
        response_model=BulkRemovalResponse,
        dependencies=[LibraryManage],
    )
    def bulk_remove_library_targets(body: BulkRemovalBody, host: RuntimeDep) -> dict[str, object]:
        """Apply one named removal decision and retain every target's outcome."""

        try:
            targets = tuple(parse_target(target) for target in body.targets)
            outcomes = host.removals.remove_many(targets, delete_files=body.delete_files)
        except ValueError as error:
            raise problem(error) from None
        return {
            "removed": sum(outcome.removed for outcome in outcomes),
            "failed": sum(not outcome.removed for outcome in outcomes),
            "outcomes": [_target_removal_payload(outcome) for outcome in outcomes],
        }

    return router
