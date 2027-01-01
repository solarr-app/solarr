"""Native JSON payload projections for requests."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from solarr.api.kernel import Runtime
from solarr.api.requests.models import (
    ExternalLinkResponse,
    NewRequesterResponse,
    OwnRequestResponse,
    RequestableCastMemberResponse,
    RequestableCollectionResponse,
    RequestableCrewMemberResponse,
    RequestablePartItemResponse,
    RequestablePartResponse,
    RequestablePersonCreditResponse,
    RequestablePersonResponse,
    RequestableTitleExploreResponse,
    RequestableTitleResponse,
    RequestCandidateResponse,
    RequestDefaultsResponse,
    RequestHoldingResponse,
    RequestVariantDefaultsResponse,
)
from solarr.library.artwork import poster_url_of
from solarr.library.media_types import CoverAspect
from solarr.library.readmodel import first_rating
from solarr.media import ItemGroup
from solarr.media.presentation import credits_for_role
from solarr.media.requesting import RequestablePartItem
from solarr.requests.browsing import (
    FoundTitle,
    RequestablePerson,
    RequestableTitle,
    TitleExplore,
)
from solarr.requests.status import Holding, RequestState
from solarr.storage.requests import TitleRequest
from solarr_plugin_api import MetadataResult

_YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def title_fields(request: TitleRequest) -> dict[str, Any]:
    """What names a requested title, or one part of it."""

    identifier = request.identifiers[0]
    return {
        "kind": request.kind,
        "namespace": identifier.namespace,
        "value": identifier.value,
        "title": request.title,
        "year": request.year,
        "part": request.part,
        "part_label": request.part_label,
    }


def own_request_fields(
    request: TitleRequest,
    state: RequestState,
    metadata: MetadataResult | None,
    cover_aspect: CoverAspect = "poster",
) -> dict[str, Any]:
    return {
        **title_fields(request),
        "id": request.id,
        "requested_at": request.requested_at,
        "status": state.status,
        "so_far": state.so_far,
        "files": state.files,
        "items": state.items,
        "expected": state.expected,
        "progress": state.progress,
        "overview": "" if metadata is None else metadata.overview,
        "has_poster": metadata is not None and bool(poster_url_of(metadata)),
        "cover_aspect": cover_aspect,
    }


def request_rows(host: Runtime, requests: Sequence[TitleRequest]) -> dict[int, dict[str, Any]]:
    """The fields of each request by its id.

    A media type that is off has no state, and its requests are left out.
    """

    states = host.request_status.of(requests)
    described = host.target_metadata.summaries()
    return {
        request.id: own_request_fields(
            request,
            states[request.id],
            None if request.target is None else described.get(request.target),
            host.media_types.cover_aspect_for_kind(request.kind),
        )
        for request in requests
        if request.id in states
    }


def own_requests_payload(
    host: Runtime, requests: Sequence[TitleRequest]
) -> list[OwnRequestResponse]:
    return [OwnRequestResponse(**fields) for fields in request_rows(host, requests).values()]


def holding_payload(holding: Holding | None) -> RequestHoldingResponse | None:
    if holding is None:
        return None
    return RequestHoldingResponse(
        status=holding.status, so_far=holding.so_far, files=holding.files, items=holding.items
    )


def _valid_trailer_id(value: str) -> str | None:
    return value if _YOUTUBE_VIDEO_ID.fullmatch(value) else None


def _first_rating_votes(metadata: MetadataResult) -> int | None:
    if first_rating(metadata) is None or not metadata.ratings:
        return None
    votes = metadata.ratings[0].votes
    return votes if votes > 0 else None


def candidate_payload(host: Runtime, result: FoundTitle) -> RequestCandidateResponse:
    found = result.candidate
    return RequestCandidateResponse(
        kind=found.kind.value,
        namespace=found.identifier.namespace,
        value=found.identifier.value,
        title=found.title,
        year=found.year,
        original_title=found.original_title,
        overview=found.overview,
        authors=list(found.authors),
        narrators=list(found.narrators),
        abridged=found.abridged,
        rating=found.rating,
        has_poster=bool(found.poster_url),
        has_backdrop=bool(found.backdrop_url),
        cover_aspect=host.media_types.cover_aspect_for_kind(found.kind.value),
        holding=holding_payload(result.holding),
        request_status=result.request_status,
    )


def part_payload(group: ItemGroup, holding: Holding | None) -> RequestablePartResponse:
    return RequestablePartResponse(
        key=group.key,
        kind=group.kind,
        number=group.number,
        label=group.label,
        holding=holding_payload(holding),
    )


def part_item_payload(item: RequestablePartItem) -> RequestablePartItemResponse:
    return RequestablePartItemResponse(
        code=item.code,
        number=item.number,
        title=item.title,
        air_date=item.air_date,
        runtime_minutes=item.runtime_minutes,
        overview=item.overview,
        has_image=bool(item.image_url),
    )


def title_explore_payload(host: Runtime, explore: TitleExplore) -> RequestableTitleExploreResponse:
    return RequestableTitleExploreResponse(
        cast=[
            RequestableCastMemberResponse(
                namespace=member.namespace,
                value=member.value,
                name=member.name,
                character=member.character,
                episode_count=member.episode_count,
                has_image=member.has_image,
            )
            for member in explore.cast
        ],
        crew=[
            RequestableCrewMemberResponse(
                namespace=member.namespace,
                value=member.value,
                name=member.name,
                role=member.role,
                has_image=member.has_image,
            )
            for member in explore.crew
        ],
        collection=None
        if explore.collection is None
        else RequestableCollectionResponse(
            title=explore.collection.title,
            overview=explore.collection.overview,
            items=[candidate_payload(host, item) for item in explore.collection.items],
        ),
        recommendations=[candidate_payload(host, item) for item in explore.recommendations],
        similar=[candidate_payload(host, item) for item in explore.similar],
        tagline=explore.tagline,
        budget=explore.budget,
        revenue=explore.revenue,
        original_title=explore.original_title,
        original_language=explore.original_language,
        original_country=explore.original_country,
        external_links=[
            ExternalLinkResponse(kind=link.kind, url=link.url) for link in explore.external_links
        ],
    )


def person_payload(host: Runtime, person: RequestablePerson) -> RequestablePersonResponse:
    return RequestablePersonResponse(
        namespace=person.namespace,
        value=person.value,
        name=person.name,
        biography=person.biography,
        known_for=person.known_for,
        birthday=person.birthday,
        deathday=person.deathday,
        place_of_birth=person.place_of_birth,
        has_image=person.has_image,
        external_links=[
            ExternalLinkResponse(kind=link.kind, url=link.url) for link in person.external_links
        ],
        credits=[
            RequestablePersonCreditResponse(
                title=candidate_payload(host, credit.title),
                department=credit.department,
                role=credit.role,
                popularity=credit.popularity,
            )
            for credit in person.credits
        ],
    )


def requestable_title_payload(
    host: Runtime, title: RequestableTitle, namespace: str, value: str
) -> RequestableTitleResponse:
    """A title's page, under the id it was asked for by."""

    metadata = title.metadata
    return RequestableTitleResponse(
        kind=title.kind,
        namespace=namespace,
        value=value,
        title=metadata.title,
        year=metadata.year,
        overview=metadata.overview,
        genres=list(metadata.genres),
        runtime_minutes=metadata.runtime_minutes,
        rating=first_rating(metadata),
        rating_votes=_first_rating_votes(metadata),
        authors=list(credits_for_role(metadata, "author")),
        narrators=list(credits_for_role(metadata, "narrator")),
        abridged=metadata.abridged,
        publisher=metadata.publisher or None,
        studio=metadata.studio or None,
        network=metadata.network or None,
        certification=metadata.certification or None,
        status=metadata.status or None,
        collection_title=None if metadata.collection is None else metadata.collection.title,
        collection_position=None
        if metadata.collection is None
        else metadata.collection.position or None,
        theatrical_release=metadata.theatrical_release,
        digital_release=metadata.digital_release,
        physical_release=metadata.physical_release,
        trailer_id=_valid_trailer_id(metadata.trailer_id),
        requestable=title.requestable,
        has_poster=bool(poster_url_of(metadata)),
        has_backdrop=title.has_backdrop,
        cover_aspect=host.media_types.cover_aspect_for_kind(title.kind),
        parts=None
        if title.parts is None
        else [part_payload(group, title.part_holdings.get(group.key)) for group in title.parts],
        requests=own_requests_payload(host, title.requests),
        holding=holding_payload(title.holding),
    )


def defaults_payload(host: Runtime) -> list[RequestDefaultsResponse]:
    settings = host.title_requests.defaults
    stored = settings.stored()
    answer: list[RequestDefaultsResponse] = []
    for descriptor in host.media_types.descriptors:
        if not host.media_types.enabled(descriptor.owner):
            continue
        kind = descriptor.metadata_kind.value
        folder, profile = stored[kind]
        allowance = host.allowance_defaults.get(kind)
        answer.append(
            RequestDefaultsResponse(
                kind=kind,
                root_folder_key=folder,
                profile_key=profile,
                set_up=settings.get(kind) is not None,
                new_requester=NewRequesterResponse(
                    allowed=allowance.allowed,
                    weekly_limit=allowance.weekly_limit,
                ),
                variants=[
                    RequestVariantDefaultsResponse(
                        variant=variant, root_folder_key=own_folder, profile_key=own_profile
                    )
                    for variant, (own_folder, own_profile) in settings.variants(kind).items()
                ],
            )
        )
    return answer
