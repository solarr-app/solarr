"""Native API response models for requests.

None of them is a library model with fields blanked: a requester may not see the
library (issue #106).
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel

from solarr.library.media_types import CoverAspect
from solarr.requests.status import RequestStatus


class OwnRequestResponse(BaseModel):
    """One requested title, or one part of it, and what became of it."""

    id: int
    kind: str
    #: The first stored id, which opens the title's page.
    namespace: str
    value: str
    title: str
    year: int | None
    part: str | None
    part_label: str | None
    requested_at: dt.datetime
    status: RequestStatus
    #: Available, and listed items are still to come.
    so_far: bool
    files: int
    items: int
    #: With ``not_out_yet``, when known.
    expected: dt.date | None
    #: Transfer progress (0..1) while ``downloading``, when observed; null otherwise.
    progress: float | None = None
    #: From the metadata stored with the title; blank once it was removed.
    overview: str
    #: The poster route serves it; a source's address is not sent (ADR-0038).
    has_poster: bool
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect = "poster"


class ListedRequestResponse(OwnRequestResponse):
    """A request as an admin reads it."""

    username: str
    #: The library title; null once it was removed.
    owner: str | None
    key: str | None


class RequestHoldingResponse(BaseModel):
    """How much of a title, or of one part of it, is already there."""

    status: Literal["available", "partly_available"]
    #: Available, and listed items are still to come.
    so_far: bool
    files: int
    items: int


class RequestCandidateResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    original_title: str
    overview: str
    authors: list[str]
    narrators: list[str]
    abridged: bool | None
    rating: float | None
    #: The poster route serves it; a source's address is not sent (ADR-0038).
    has_poster: bool
    #: The backdrop route serves it; a source's address is not sent (ADR-0038).
    has_backdrop: bool
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect = "poster"
    #: Null: no mark.
    holding: RequestHoldingResponse | None
    #: Rolled-up status of the reader's active requests for this title.
    request_status: RequestStatus | None


class DiscoverRequestableResponse(BaseModel):
    items: list[RequestCandidateResponse]
    has_more: bool
    unsupported_kinds: list[str]
    unavailable_kinds: list[str]


class RequestablePartResponse(BaseModel):
    key: str
    kind: str
    number: int | None
    label: str
    holding: RequestHoldingResponse | None


class RequestablePartItemResponse(BaseModel):
    code: str
    number: int
    title: str
    air_date: dt.date | None
    runtime_minutes: int | None
    overview: str
    #: The item's image route serves it; a source's address is not sent (ADR-0038).
    has_image: bool


class RequestableTitleResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    overview: str
    genres: list[str]
    runtime_minutes: int | None
    rating: float | None
    rating_votes: int | None
    authors: list[str]
    narrators: list[str]
    abridged: bool | None
    publisher: str | None
    studio: str | None
    network: str | None
    certification: str | None
    status: str | None
    collection_title: str | None
    #: Its place in the collection, in the source's words (``3``, ``1-3``).
    collection_position: str | None
    theatrical_release: dt.date | None
    digital_release: dt.date | None
    physical_release: dt.date | None
    #: Strictly validated 11-character YouTube video key, or null.
    trailer_id: str | None
    requestable: bool
    has_poster: bool
    has_backdrop: bool
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect = "poster"
    #: Null for a title that is requested as a whole.
    parts: list[RequestablePartResponse] | None
    #: The reader's own.
    requests: list[OwnRequestResponse]
    #: Null: no mark.
    holding: RequestHoldingResponse | None


class RemainingRequestsResponse(BaseModel):
    kind: str
    set_up: bool
    #: Null is no limit.
    weekly_limit: int | None
    left: int | None
    can_request: bool = True
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect = "poster"


class RequestDateResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    part: str | None
    part_label: str | None
    date: dt.date
    #: The item in its module's words, for a divided title.
    label: str | None
    available: bool


class NewRequesterResponse(BaseModel):
    """What an account that becomes a requester may ask for of one media type."""

    allowed: bool
    #: Null is no limit.
    weekly_limit: int | None


class RequestVariantDefaultsResponse(BaseModel):
    """The folder and profile of one variant of a media type, as saved; null
    takes the type's own."""

    variant: str
    root_folder_key: str | None
    profile_key: str | None


class RequestDefaultsResponse(BaseModel):
    """What titles requested of one media type are added with, and what a new
    requester starts with."""

    kind: str
    #: As saved, whether or not they still exist.
    root_folder_key: str | None
    profile_key: str | None
    set_up: bool
    new_requester: NewRequesterResponse
    variants: list[RequestVariantDefaultsResponse]


class RequestsEnabledResponse(BaseModel):
    enabled: bool


class RequestRemovedResponse(BaseModel):
    """Confirmation of one soft-deleted request."""

    id: int
    removed: bool


class ExternalLinkResponse(BaseModel):
    """One validated outbound reference link."""

    kind: str
    url: str


class RequestableCastMemberResponse(BaseModel):
    namespace: str | None
    value: str | None
    name: str
    character: str
    episode_count: int | None
    has_image: bool


class RequestableCrewMemberResponse(BaseModel):
    namespace: str | None
    value: str | None
    name: str
    role: str
    has_image: bool


class RequestableCollectionResponse(BaseModel):
    title: str
    overview: str
    items: list[RequestCandidateResponse]


class RequestableTitleExploreResponse(BaseModel):
    cast: list[RequestableCastMemberResponse]
    crew: list[RequestableCrewMemberResponse]
    collection: RequestableCollectionResponse | None
    recommendations: list[RequestCandidateResponse]
    similar: list[RequestCandidateResponse]
    tagline: str
    budget: int | None
    revenue: int | None
    original_title: str
    original_language: str
    original_country: str
    external_links: list[ExternalLinkResponse]


class RequestablePersonCreditResponse(BaseModel):
    title: RequestCandidateResponse
    department: Literal["cast", "crew"]
    role: str
    popularity: float | None


class RequestablePersonResponse(BaseModel):
    namespace: str
    value: str
    name: str
    biography: str
    known_for: str
    birthday: dt.date | None
    deathday: dt.date | None
    place_of_birth: str
    has_image: bool
    external_links: list[ExternalLinkResponse]
    credits: list[RequestablePersonCreditResponse]
