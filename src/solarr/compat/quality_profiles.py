"""The quality-profile surface: read, schema, and write.

Phase 2 slice 2.5 (ADR-0028 Decisions 7, 9 and 10). A profile is one native
object answered on two surfaces, so everything upstream-shaped about the answer
comes from the surface's own table: the item tree is upstream's default layout
with this profile's ``allowed`` flags on it, and the cutoff is named by the
surface's own quality id.

The write is the inverse and is deliberately lossy in exactly one direction: a
quality upstream has and this host has no definition for (Radarr's ``DVD-R``)
cannot be allowed, so it is dropped rather than refused — refusing it would make
Radarr's own default profile unwritable — and a read then answers it
``allowed: false``, which is what makes the loss visible to the client that
wrote it rather than silent.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.policy.formats import CustomFormat
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import VIDEO_DOMAIN, QualityGroup, QualityProfile, QualityRegistry
from solarr.storage.projection import CompatResourceStore

from .custom_formats import RESOURCE as CUSTOM_FORMAT
from .custom_formats import upstream_expressible
from .kernel import (
    SURFACES,
    Authenticate,
    UpstreamError,
    answer,
    array,
    bare,
    document,
    guarded,
    integer,
    mapping,
    not_empty,
    objects,
)
from .qualities import QualityGroupLayout, definition_ids, layout, quality_ids, row
from .specifications import LANGUAGE_IDS
from .vocabulary import SURFACE_KINDS

__all__ = ["QualityProfileSurface", "profile_payload", "routes", "schema_payload"]

RESOURCE = "qualityprofile"
SCHEMA = f"{RESOURCE}/schema"

NAME = "name"
ITEMS = "items"
QUALITY = "quality"
ALLOWED = "allowed"
IDENTIFIER = "id"
CUTOFF = "cutoff"
UPGRADE_ALLOWED = "upgradeAllowed"
MIN_FORMAT_SCORE = "minFormatScore"
CUTOFF_FORMAT_SCORE = "cutoffFormatScore"
MIN_UPGRADE_FORMAT_SCORE = "minUpgradeFormatScore"
FORMAT_ITEMS = "formatItems"
FORMAT = "format"
SCORE = "score"
LANGUAGE = "language"

ACCEPTED = 202

# Radarr's profile carries a language and Sonarr's does not — Sonarr moved the
# concept out to the deprecated language profile the 2.2 surface answers.
_LANGUAGE_SURFACE = "radarr"
# Upstream's own sentinels. A profile that constrains no language is upstream's
# "Any"; a profile constraining one upstream cannot name is its "Unknown",
# because claiming "Any" would understate a constraint that really exists.
_ANY_LANGUAGE: Mapping[str, object] = {IDENTIFIER: -1, NAME: "Any"}
_UNKNOWN_LANGUAGE: Mapping[str, object] = {IDENTIFIER: 0, NAME: "Unknown"}


class QualityProfileSurface(Protocol):
    """The services this surface needs, as the running host exposes them."""

    profiles: QualityProfileService
    formats: CustomFormatService
    compat_ids: CompatResourceStore


Resolve = Callable[[Request], QualityProfileSurface]


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    """The profile collection, the empty template, and the profile write."""

    built: list[Route] = []
    for surface in SURFACES:

        async def read(request: Request, surface: str = surface) -> Response:
            profiles = resolve(request)
            return answer(surface, await run_in_threadpool(collection, surface, profiles))

        async def schema(request: Request, surface: str = surface) -> Response:
            profiles = resolve(request)
            return answer(surface, await run_in_threadpool(_schema, surface, profiles))

        async def write(request: Request, surface: str = surface) -> Response:
            payload = await document(request)
            remote_id = _remote_id(request)
            profiles = resolve(request)
            stored = await run_in_threadpool(_write, surface, profiles, remote_id, payload)
            if stored is None:
                # A known route with an id nothing answers to. Upstream's own
                # body for this is not in the capture, so the surface answers
                # the bodiless 404 it uses for an unrouted path rather than
                # inventing a validation failure that means something else.
                return bare(surface, 404)
            return answer(surface, stored, ACCEPTED)

        prefix = f"/{surface}/api/v3"
        built.append(Route(f"{prefix}/{SCHEMA}", guarded(authenticate, schema), methods=["GET"]))
        built.append(Route(f"{prefix}/{RESOURCE}", guarded(authenticate, read), methods=["GET"]))
        built.append(
            Route(
                f"{prefix}/{RESOURCE}/{{remote_id:int}}",
                guarded(authenticate, write),
                methods=["PUT"],
            )
        )
    return built


def collection(surface: str, profiles: QualityProfileSurface) -> list[dict[str, Any]]:
    """Every stored profile this surface addresses, in id order."""

    formats = _formats(surface, profiles)
    registry = profiles.profiles.registry
    rows: list[tuple[int, dict[str, Any]]] = []
    for profile in profiles.profiles.list():
        if profile.domain != VIDEO_DOMAIN:
            continue
        remote_id = profiles.compat_ids.remote_id(surface, RESOURCE, profile.key)
        if remote_id is None:
            continue
        rows.append((remote_id, profile_payload(surface, registry, profile, remote_id, formats)))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def profile_payload(
    surface: str,
    registry: QualityRegistry,
    profile: QualityProfile,
    remote_id: int,
    formats: Sequence[tuple[int, CustomFormat]],
    format_order: Sequence[int] | None = None,
) -> dict[str, Any]:
    """One stored profile as upstream answers it.

    ``format_order`` is the order a client asked for, which a write echoes. The
    capture disagrees with itself about the collection's own order — the profile
    read lists the three formats 3, 2, 1 and the schema lists them 1, 2, 3, both
    recorded minutes apart against the same three formats — so each endpoint
    reproduces what it was recorded doing rather than one rule being invented
    for both. With three formats whose ids and names sort the same way, whether
    the read is ordered by descending id or by descending name is not decidable
    from the capture; the id is chosen because it is the field upstream keys on.
    """

    ordered = _ordered_formats(formats, format_order)
    payload: dict[str, Any] = {
        NAME: profile.name,
        UPGRADE_ALLOWED: profile.upgrade_allowed,
        CUTOFF: _cutoff(surface, registry, profile),
        ITEMS: items_payload(surface, registry, profile),
        MIN_FORMAT_SCORE: profile.min_format_score,
        CUTOFF_FORMAT_SCORE: profile.cutoff_format_score,
        MIN_UPGRADE_FORMAT_SCORE: profile.min_upgrade_format_score,
        FORMAT_ITEMS: [
            {FORMAT: format_id, NAME: item.name, SCORE: profile.format_scores.get(item.key, 0)}
            for format_id, item in ordered
        ],
    }
    if surface == _LANGUAGE_SURFACE:
        payload[LANGUAGE] = _language(profile)
    payload[IDENTIFIER] = remote_id
    return payload


def schema_payload(
    surface: str, registry: QualityRegistry, formats: Sequence[tuple[int, CustomFormat]]
) -> dict[str, Any]:
    """Upstream's empty profile template: the whole table, nothing allowed.

    No ``id``, and no language either — the recorded Sonarr template has neither,
    and nothing in the capture shows Radarr's. Answering the same shape on both
    surfaces is the narrower claim.
    """

    return {
        NAME: "",
        UPGRADE_ALLOWED: False,
        CUTOFF: 0,
        ITEMS: items_payload(surface, registry, None),
        MIN_FORMAT_SCORE: 0,
        CUTOFF_FORMAT_SCORE: 0,
        MIN_UPGRADE_FORMAT_SCORE: 1,
        FORMAT_ITEMS: [
            {FORMAT: format_id, NAME: item.name, SCORE: 0}
            for format_id, item in sorted(formats, key=lambda entry: entry[0])
        ],
    }


def items_payload(
    surface: str, registry: QualityRegistry, profile: QualityProfile | None
) -> list[dict[str, Any]]:
    """The surface's whole table in upstream's default layout.

    ``profile`` of ``None`` is the empty template, where nothing is allowed. A
    group's own flag is true when the profile allows any of its members: the
    group is how upstream says "these are interchangeable", and a profile that
    allows one of two interchangeable qualities does allow the group.
    """

    allowed = _allowed_quality_ids(surface, registry, profile)
    rendered: list[dict[str, Any]] = []
    for entry in layout(surface):
        if isinstance(entry, QualityGroupLayout):
            members = [_quality_item(surface, member, allowed) for member in entry.quality_ids]
            rendered.append(
                {
                    NAME: entry.name,
                    ITEMS: members,
                    ALLOWED: any(member[ALLOWED] for member in members),
                    IDENTIFIER: entry.remote_id,
                }
            )
            continue
        rendered.append(_quality_item(surface, entry, allowed))
    return rendered


def _quality_item(surface: str, quality_id: int, allowed: frozenset[int]) -> dict[str, Any]:
    entry = row(surface, quality_id)
    # Every layout id comes from the same asset as the table, so an unknown one
    # would mean the asset disagrees with itself.
    assert entry is not None, (
        f"{surface} layout names quality {quality_id}, which it has no row for"
    )
    return {QUALITY: dict(entry.quality), ITEMS: [], ALLOWED: quality_id in allowed}


def _allowed_quality_ids(
    surface: str, registry: QualityRegistry, profile: QualityProfile | None
) -> frozenset[int]:
    if profile is None:
        return frozenset()
    projected = quality_ids(registry, surface)
    return frozenset(
        projected[definition_id]
        for definition_id in profile.definition_ids
        if definition_id in projected
    )


def _cutoff(surface: str, registry: QualityRegistry, profile: QualityProfile) -> int:
    """The surface's quality id for the profile's cutoff.

    Zero when the cutoff names a definition this surface has no quality for,
    which is upstream's own "nothing" and the only honest answer: naming a
    neighbouring quality would move the cutoff.
    """

    projected = quality_ids(registry, surface)
    definitions = profile.groups[profile.cutoff_rank].definition_ids
    for definition_id in definitions:
        quality_id = projected.get(definition_id)
        if quality_id is not None:
            return quality_id
    return 0


def _language(profile: QualityProfile) -> Mapping[str, object]:
    if profile.language is None:
        return _ANY_LANGUAGE
    for identifier, language in sorted(LANGUAGE_IDS.items()):
        if language is profile.language:
            return {IDENTIFIER: identifier, NAME: profile.language.value.capitalize()}
    return _UNKNOWN_LANGUAGE


def _formats(surface: str, profiles: QualityProfileSurface) -> list[tuple[int, CustomFormat]]:
    """Every stored format this surface addresses, with its id: those judging
    its media kind, as its format collection lists them."""

    kind = SURFACE_KINDS[surface]
    collected: list[tuple[int, CustomFormat]] = []
    for item in profiles.formats.list():
        if not upstream_expressible(item) or not item.applies_to(kind):
            continue
        remote_id = profiles.compat_ids.remote_id(surface, CUSTOM_FORMAT, item.key)
        if remote_id is not None:
            collected.append((remote_id, item))
    return collected


def _ordered_formats(
    formats: Sequence[tuple[int, CustomFormat]], format_order: Sequence[int] | None
) -> list[tuple[int, CustomFormat]]:
    if format_order is None:
        return sorted(formats, key=lambda entry: entry[0], reverse=True)
    position = {format_id: index for index, format_id in enumerate(format_order)}
    return sorted(formats, key=lambda entry: (position.get(entry[0], len(position)), entry[0]))


def _schema(surface: str, profiles: QualityProfileSurface) -> dict[str, Any]:
    return schema_payload(surface, profiles.profiles.registry, _formats(surface, profiles))


def _write(
    surface: str,
    profiles: QualityProfileSurface,
    remote_id: int,
    payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    key = profiles.compat_ids.native_key(surface, RESOURCE, remote_id)
    if key is None:
        return None
    existing = profiles.profiles.get(key)
    if existing.domain != VIDEO_DOMAIN:
        return None
    registry = profiles.profiles.registry
    formats = _formats(surface, profiles)
    scores, order = _submitted_scores(surface, profiles, payload, existing)
    wanted = QualityProfile(
        existing.id,
        key,
        _submitted_name(payload, existing.name),
        _submitted_groups(surface, registry, payload, existing),
        existing.language,
        scores,
        _integer(payload, MIN_FORMAT_SCORE, existing.min_format_score),
        _submitted_cutoff(surface, registry, payload, existing),
        _integer(payload, CUTOFF_FORMAT_SCORE, existing.cutoff_format_score),
        payload.get(UPGRADE_ALLOWED) is True,
        _integer(payload, MIN_UPGRADE_FORMAT_SCORE, existing.min_upgrade_format_score),
        existing.domain,
    )
    try:
        stored = profiles.profiles.replace(wanted)
    except (LookupError, ValueError) as error:
        raise UpstreamError(str(error), property_name=ITEMS) from None
    return profile_payload(surface, registry, stored, remote_id, formats, order)


def _submitted_name(payload: Mapping[str, Any], fallback: str) -> str:
    name = payload.get(NAME)
    if name is None:
        return fallback
    if not isinstance(name, str) or not name.strip():
        raise not_empty("Name", name)
    return name


def _submitted_groups(
    surface: str,
    registry: QualityRegistry,
    payload: Mapping[str, Any],
    existing: QualityProfile,
) -> tuple[QualityGroup, ...]:
    """The groups a submitted item tree states, in the order it states them.

    Upstream orders its items worst to best exactly as a profile does here, so
    the order survives untouched — the same translation the importers do from an
    upstream database, because it is the same document shape.

    Only the leaves decide what is allowed. Upstream carries an ``allowed`` flag
    on a group *and* on each quality inside it, and a read here answers the
    group's as ``any`` of its members' (:func:`items_payload`) — so reading a
    group's own flag on the write path would let a partially-allowed group
    round-trip wider than it was sent. A group whose members are all disallowed
    contributes nothing, which is the same statement its own ``false`` makes.
    """

    entries: object = payload.get(ITEMS)
    if entries is None:
        return existing.groups
    items = array(entries)
    if items is None:
        raise UpstreamError("items must be an array", property_name=ITEMS)
    mapped = definition_ids(registry, surface)
    groups: list[QualityGroup] = []
    for entry in objects(items, ITEMS):
        children = objects(array(entry.get(ITEMS)) or (), ITEMS)
        members: list[str] = []
        for candidate in children or (entry,):
            if candidate.get(ALLOWED) is not True:
                continue
            definition_id = mapped.get(_quality_id(candidate))
            if definition_id is not None and definition_id not in members:
                members.append(definition_id)
        if members:
            groups.append(QualityGroup(tuple(members)))
    if not groups:
        raise UpstreamError("items allow no quality this host defines", property_name=ITEMS)
    return tuple(groups)


def _submitted_cutoff(
    surface: str,
    registry: QualityRegistry,
    payload: Mapping[str, Any],
    existing: QualityProfile,
) -> str | None:
    """The native definition a submitted cutoff names.

    Upstream's cutoff names either a bare quality or one of its groups, so the
    submitted tree is what says which — the same rule the importers apply. A
    cutoff naming something this host has no definition for leaves the profile
    without one, which means "the best quality it allows" rather than a
    neighbouring quality it did not ask for.
    """

    wanted = payload.get(CUTOFF)
    if not isinstance(wanted, int) or isinstance(wanted, bool):
        return existing.cutoff
    mapped = definition_ids(registry, surface)
    for entry in objects(array(payload.get(ITEMS)) or (), ITEMS):
        members = [entry, *objects(array(entry.get(ITEMS)) or (), ITEMS)]
        # The cutoff names either a quality or the group holding it.
        identifiers = {_quality_id(member) for member in members} | {integer(entry.get(IDENTIFIER))}
        if wanted not in identifiers:
            continue
        for member in members:
            definition_id = mapped.get(_quality_id(member))
            if definition_id is not None:
                return definition_id
    return None


def _submitted_scores(
    surface: str,
    profiles: QualityProfileSurface,
    payload: Mapping[str, Any],
    existing: QualityProfile,
) -> tuple[dict[str, int], Sequence[int] | None]:
    """The scores a submitted ``formatItems`` states, and the order it used.

    A score naming a format this host does not have is refused when it is
    non-zero: the client has just created its formats through this same surface,
    so a score for one that is missing means the two disagree about what exists,
    and storing the rest would leave a profile that scores releases differently
    from the one that was asked for. A zero for a missing format changes nothing
    and is ignored.
    """

    entries: object = payload.get(FORMAT_ITEMS)
    if entries is None:
        return dict(existing.format_scores), None
    items = array(entries)
    if items is None:
        raise UpstreamError("formatItems must be an array", property_name=FORMAT_ITEMS)
    # A format this surface does not show cannot be in what the client sent,
    # so its score is kept rather than read as cleared: one upstream cannot
    # express (ADR-0074), or one judging only another kind.
    kind = SURFACE_KINDS[surface]
    hidden = {
        item.key
        for item in profiles.formats.list()
        if not upstream_expressible(item) or not item.applies_to(kind)
    }
    scores: dict[str, int] = {
        key: score for key, score in existing.format_scores.items() if key in hidden
    }
    order: list[int] = []
    for entry in objects(items, FORMAT_ITEMS):
        format_id = integer(entry.get(FORMAT))
        score = integer(entry.get(SCORE)) or 0
        if format_id is None:
            raise UpstreamError("a formatItems entry names no format", property_name=FORMAT_ITEMS)
        order.append(format_id)
        key = profiles.compat_ids.native_key(surface, CUSTOM_FORMAT, format_id)
        if key is None:
            if score:
                raise UpstreamError(
                    f"score {score} names custom format {format_id}, which does not exist here",
                    property_name=FORMAT_ITEMS,
                )
            continue
        if score:
            scores[key] = score
    return scores, order


def _remote_id(request: Request) -> int:
    return int(request.path_params["remote_id"])


def _quality_id(entry: Mapping[str, Any]) -> int:
    """The upstream quality id one item names, or ``-1`` — a quality nothing has.

    A sentinel rather than ``None`` because every caller looks the result up in
    a mapping of real ids, and "not found" is the same answer for a malformed
    item as for a quality this surface does not define.
    """

    quality = mapping(entry.get(QUALITY))
    identifier = None if quality is None else integer(quality.get(IDENTIFIER))
    return -1 if identifier is None else identifier


def _integer(payload: Mapping[str, Any], key: str, fallback: int) -> int:
    candidate = payload.get(key)
    if candidate is None:
        return fallback
    if isinstance(candidate, bool) or not isinstance(candidate, int):
        raise UpstreamError(f"{key} must be an integer", property_name=key)
    return candidate
