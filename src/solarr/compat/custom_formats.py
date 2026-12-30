"""The custom-format surface: read and create, in upstream's resource shape.

Phase 2 slice 2.5 (ADR-0028 Decisions 5, 6, 8 and 12). Recyclarr creates the
formats a TRaSH guide defines and reads them back to decide what to update, so
this surface has to survive a round trip: what it answers has to be recognizable
as what was sent, down to the labels on each specification.

Three things are worth naming.

The translation is the importer's, run backwards: ``compat/specifications.py``
owns both directions of the vocabulary, so a format written through this surface
and a format read out of an upstream database become the same native value.

A write refuses what it cannot express. The importer *reports* an untranslatable
specification because a bulk migration's partial result is still worth having; a
client posting one is present and synchronous, and about to record our ``201`` as
agreement with what it sent.

The presentational half of the answer — ``implementationName``, ``infoLink``,
each field's label and select options — is upstream's UI copy. Where the capture
recorded it, it comes from the generated asset verbatim. Where it did not, this
module derives the structure and leaves the copy out rather than inventing
strings upstream has never been observed to say.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from typing import Any, Protocol, cast

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.policy.formats import CustomFormat, Specification
from solarr.policy.profiles import CustomFormatService, NameTaken, name_slug
from solarr.storage.projection import CompatResourceStore

from .kernel import (
    SURFACES,
    Authenticate,
    UpstreamError,
    answer,
    array,
    bare,
    document,
    guarded,
    mapping,
    not_empty,
    not_found_failure,
    objects,
    refuse,
)
from .qualities import specification_template
from .specifications import IMPLEMENTATIONS, KINDS, read_specification, write_specification
from .vocabulary import SURFACE_KINDS

__all__ = [
    "CustomFormatSurface",
    "format_payload",
    "native_format",
    "routes",
    "upstream_expressible",
]

RESOURCE = "customformat"
NAME = "name"
# Upstream names a failed rule by the resource's property, not its JSON key.
NAME_PROPERTY = "Name"
SPECIFICATIONS_PROPERTY = "Specifications"
IMPLEMENTATION = "implementation"
IMPLEMENTATION_NAME = "implementationName"
INFO_LINK = "infoLink"
FIELDS = "fields"
VALUE = "value"
SPECIFICATIONS = "specifications"
NEGATE = "negate"
REQUIRED = "required"
INCLUDE_WHEN_RENAMING = "includeCustomFormatWhenRenaming"
IDENTIFIER = "id"
CREATED = 201
ACCEPTED = 202

# Upstream's own help link, which differs only by which application is asking.
# Pinned for Sonarr by the capture; the Radarr spelling is this substitution,
# and it is a derived value rather than an observed one.
_INFO_LINK = "https://wiki.servarr.com/{surface}/settings#custom-formats-2"
_WORD = re.compile(r"(?<!^)(?=[A-Z])")


class CustomFormatSurface(Protocol):
    """The services this surface needs, as the running host exposes them."""

    formats: CustomFormatService
    compat_ids: CompatResourceStore


Resolve = Callable[[Request], CustomFormatSurface]


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    """The format read, create, update and delete, on both surfaces.

    Recyclarr adopts a listed format by name and ``PUT``s any difference, and
    deletes one its cache holds that the guide dropped; an error that
    is not a per-format rejection stops its whole sync.
    """

    built: list[Route] = []
    for surface in SURFACES:

        async def read(request: Request, surface: str = surface) -> Response:
            surfaces = resolve(request)
            return answer(surface, await run_in_threadpool(collection, surface, surfaces))

        async def create(request: Request, surface: str = surface) -> Response:
            payload = await document(request)
            surfaces = resolve(request)
            return answer(
                surface, await run_in_threadpool(_create, surface, surfaces, payload), CREATED
            )

        async def update(request: Request, surface: str = surface) -> Response:
            payload = await document(request)
            remote_id = cast("int", request.path_params["remote_id"])
            surfaces = resolve(request)
            stored = await run_in_threadpool(
                surfaces.formats.atomically,
                lambda: _update(surface, surfaces, remote_id, payload),
            )
            if stored is None:
                # An id nothing on this surface answers to, as the profile
                # write answers it.
                return bare(surface, 404)
            location = str(request.url.replace(query=""))
            return answer(surface, stored, ACCEPTED, location)

        async def remove(request: Request, surface: str = surface) -> Response:
            remote_id = cast("int", request.path_params["remote_id"])
            surfaces = resolve(request)
            if not await run_in_threadpool(
                surfaces.formats.atomically, lambda: _remove(surface, surfaces, remote_id)
            ):
                # Upstream's delete reads the format first and throws for an
                # id it lacks, so a repeated delete is a not-found.
                return not_found_failure("CustomFormat", remote_id)
            # Its action returns nothing: a 200 with no body.
            return bare(surface, 200)

        prefix = f"/{surface}/api/v3"
        item = f"{prefix}/{RESOURCE}/{{remote_id:int}}"
        built.append(Route(f"{prefix}/{RESOURCE}", guarded(authenticate, read), methods=["GET"]))
        built.append(Route(f"{prefix}/{RESOURCE}", guarded(authenticate, create), methods=["POST"]))
        built.append(Route(item, guarded(authenticate, update), methods=["PUT"]))
        built.append(Route(item, guarded(authenticate, remove), methods=["DELETE"]))
    return built


def collection(surface: str, surfaces: CustomFormatSurface) -> list[dict[str, Any]]:
    """Every stored format this surface addresses, in id order.

    Only formats judging the surface's media kind are its own, as each
    application held only its own. A format with no projection on
    this surface is absent rather than answered with a sentinel id, for the
    reason a library read leaves an unprojected record out (ADR-0025 Decision
    6): an id a client cannot address is worse than a collection that does not
    claim to hold it.
    """

    kind = SURFACE_KINDS[surface]
    rows: list[tuple[int, dict[str, Any]]] = []
    for item in surfaces.formats.list():
        if not item.applies_to(kind):
            continue
        remote_id = surfaces.compat_ids.remote_id(surface, RESOURCE, item.key)
        if remote_id is None or not upstream_expressible(item):
            continue
        rows.append((remote_id, format_payload(surface, item, remote_id)))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def upstream_expressible(item: CustomFormat) -> bool:
    """Whether upstream has an implementation for every condition of ``item``.

    A format with a native-only condition (the subtitle language, ADR-0074) is
    not one upstream can state at all, so the surfaces leave it out for the
    reason they leave out an unprojected one: an id a client cannot read the
    format behind is worse than a collection that does not claim to hold it.
    """

    return all(entry.kind in IMPLEMENTATIONS for entry in item.specifications)


def format_payload(surface: str, item: CustomFormat, remote_id: int) -> dict[str, Any]:
    """One stored format as upstream answers it."""

    return {
        IDENTIFIER: remote_id,
        NAME: item.name,
        INCLUDE_WHEN_RENAMING: item.include_when_renaming,
        SPECIFICATIONS: [_specification_payload(surface, entry) for entry in item.specifications],
    }


def native_format(
    surface: str,
    payload: Mapping[str, Any],
    taken: frozenset[str],
    names: frozenset[str],
) -> CustomFormat:
    """The native format a submitted document states, or a refusal.

    ``taken`` is the set of keys already in use, because the native model keys a
    format by a slug of its own and upstream addresses it by an integer this
    host allocates; the slug is derived here and disambiguated rather than
    demanded of a client that has no idea it exists. ``names`` are the stored
    formats' names, which upstream's shared validator keeps unique.
    """

    name = payload.get(NAME)
    raw = payload.get(SPECIFICATIONS)
    entries = objects(array(raw) or (), SPECIFICATIONS)
    refuse(_shared_failures(surface, name, raw, entries, names))
    # Each condition's own values are checked only once the format as a whole
    # passed, as upstream's action validates them after its shared validator.
    specifications = tuple(_native_specification(surface, entry) for entry in entries)
    stated = cast("str", name)  # the shared validator refused anything else
    return CustomFormat(
        None,
        _key(stated, taken),
        stated,
        specifications,
        True,
        payload.get(INCLUDE_WHEN_RENAMING) is True,
    )


def _shared_failures(
    surface: str,
    name: object,
    raw: object,
    entries: Sequence[Mapping[str, Any]],
    names: frozenset[str],
) -> list[UpstreamError]:
    """Every rule of upstream's shared validator the submission fails, in order.

    Sonarr and Radarr declare the same rules but one: only Sonarr also states
    that ``Specifications`` must not be empty, beside the condition rule both
    have. The two condition rules are on the whole resource, so their failures
    name no property.
    """

    failures: list[UpstreamError] = []
    if not isinstance(name, str) or not name.strip():
        failures.append(not_empty(NAME_PROPERTY, name))
    elif name in names:
        failures.append(_not_unique(name))
    if not entries:
        if surface == "sonarr":
            failures.append(not_empty(SPECIFICATIONS_PROPERTY, raw))
        failures.append(UpstreamError("Must contain at least one Condition"))
    if any(not _label(entry).strip() for entry in entries):
        failures.append(
            UpstreamError("Condition name(s) cannot be empty or consist of only spaces")
        )
    return failures


def _not_unique(name: str) -> UpstreamError:
    """Upstream's unique-name rule: an exact, case-sensitive repeat."""

    return UpstreamError(
        "Must be unique.",
        property_name=NAME_PROPERTY,
        code="PredicateValidator",
        attempted=name,
    )


def _label(entry: Mapping[str, Any]) -> str:
    label = entry.get(NAME)
    return label if isinstance(label, str) else ""


def _create(
    surface: str, surfaces: CustomFormatSurface, payload: Mapping[str, Any]
) -> dict[str, Any]:
    """A format of this surface's media kind alone: the other surface's
    application never saw it."""

    kind = SURFACE_KINDS[surface]
    existing = surfaces.formats.list()
    wanted = native_format(
        surface,
        payload,
        frozenset(item.key for item in existing),
        frozenset(item.name for item in existing if item.applies_to(kind)),
    )
    try:
        stored = surfaces.formats.add(
            replace(wanted, media_kinds=frozenset({kind})), exact_name=True
        )
    except NameTaken:
        # A format of the same name stored since the list above was read.
        raise _not_unique(wanted.name) from None
    except (FileExistsError, ValueError) as error:
        raise UpstreamError(str(error), property_name=NAME) from None
    remote_id = surfaces.compat_ids.remote_id(surface, RESOURCE, stored.key)
    if remote_id is None:  # pragma: no cover - the write path allocates it
        raise UpstreamError("the stored format has no id on this surface")
    return format_payload(surface, stored, remote_id)


def _addressed(surface: str, surfaces: CustomFormatSurface, remote_id: int) -> CustomFormat | None:
    """The stored format an id names on this surface, if the collection lists it.

    A format the collection leaves out (unexpressible upstream) is not one a
    client can address, so it is not found here either.
    """

    key = surfaces.compat_ids.native_key(surface, RESOURCE, remote_id)
    if key is None:
        return None
    with suppress(LookupError):
        item = surfaces.formats.get(key)
        if upstream_expressible(item) and item.applies_to(SURFACE_KINDS[surface]):
            return item
    return None


def _update(
    surface: str, surfaces: CustomFormatSurface, remote_id: int, payload: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Upstream's ``PUT customformat/{id}``: the same rules as a create.

    Its unique-name rule skips the format being written, so a format keeps
    its own name. A format judging this surface's kind alone is rewritten in
    place: renamed, not replaced, every profile score staying with it. One
    that other kinds share is forked: this kind gets the written copy under
    the same id and the original's scores, and the other surfaces keep the
    original untouched, as two applications each held their own. A
    write that changes nothing forks nothing.
    """

    kind = SURFACE_KINDS[surface]
    existing = _addressed(surface, surfaces, remote_id)
    if existing is None:
        return None
    stored_formats = surfaces.formats.list()
    others = frozenset(
        item.name for item in stored_formats if item.key != existing.key and item.applies_to(kind)
    )
    submitted = native_format(surface, payload, frozenset(), others)
    shared = bool(existing.media_kinds - {kind})
    # A format's conditions are a set to upstream: every one is evaluated,
    # whatever its place, so a reordered list is no change to fork over.
    unchanged = (
        submitted.name,
        Counter(submitted.specifications),
        submitted.include_when_renaming,
    ) == (existing.name, Counter(existing.specifications), existing.include_when_renaming)
    try:
        if not shared:
            stored = surfaces.formats.replace(
                # Upstream has no switch for a format, so the native one stands.
                replace(
                    submitted,
                    id=existing.id,
                    key=existing.key,
                    enabled=existing.enabled,
                    media_kinds=existing.media_kinds,
                ),
                exact_name=True,
            )
        elif unchanged:
            stored = existing
        else:
            stored = surfaces.formats.fork(
                existing.key,
                frozenset({kind}),
                replace(
                    submitted,
                    key=_key(submitted.name, frozenset(item.key for item in stored_formats)),
                    enabled=existing.enabled,
                ),
                addressed_on=surface,
            )
    except NameTaken:
        # Another format renamed onto this name since the list above was read.
        raise _not_unique(submitted.name) from None
    except LookupError:
        return None
    except (FileExistsError, ValueError) as error:
        raise UpstreamError(str(error), property_name=NAME) from None
    return format_payload(surface, stored, remote_id)


def _remove(surface: str, surfaces: CustomFormatSurface, remote_id: int) -> bool:
    """Whether the format the id names existed and is now gone from this surface.

    A format other kinds share stops judging this surface's kind and loses
    its id here; the other surfaces keep it.
    """

    existing = _addressed(surface, surfaces, remote_id)
    if existing is None:
        return False
    try:
        surfaces.formats.narrow(existing.key, SURFACE_KINDS[surface], addressed_on=surface)
    except LookupError:
        return False
    return True


def _native_specification(surface: str, entry: Mapping[str, Any]) -> Specification:
    """One submitted specification, or a refusal in upstream's error shape.

    The reading itself is :func:`read_specification`, shared with the importer
    and the native transfer routes so all three agree on what is expressible.
    What differs here is only what an inexpressible one means: a client posting
    a format is present and synchronous and about to record our ``201`` as
    agreement with what it sent, so this surface refuses where a document
    translation reports and keeps going.
    """

    implementation = entry.get(IMPLEMENTATION)
    read = read_specification(
        surface,
        implementation if isinstance(implementation, str) else "",
        _values(entry),
        negate=entry.get(NEGATE) is True,
        required=entry.get(REQUIRED) is True,
        label=_label(entry),
    )
    if read.specification is None:
        # An unknown implementation is a fault in the named field; anything
        # else is a fault in the values it carried.
        known = isinstance(implementation, str) and implementation in KINDS
        raise UpstreamError(read.note, property_name=FIELDS if known else IMPLEMENTATION)
    return read.specification


def _specification_payload(surface: str, item: Specification) -> dict[str, Any]:
    exported = write_specification(surface, item)
    fields = exported.fields
    if fields is None:
        # Reachable only for a stored format naming a value this surface has no
        # id for — a parser language upstream does not number, say. Answering
        # the specification with no fields at all would read as "matches
        # everything"; answering the format without it would read as a different
        # format. So the surface says what it is instead.
        raise UpstreamError(exported.note, property_name=SPECIFICATIONS)
    implementation = exported.implementation
    template = _template(surface, implementation)
    # Upstream refuses a condition without a name on write, so one a native
    # client left unlabeled is listed under its implementation, as the export
    # does; reading that name back stores no label again.
    payload: dict[str, Any] = {NAME: item.label or implementation}
    payload.update({key: value for key, value in template.items() if key != FIELDS})
    payload[NEGATE] = item.negate
    payload[REQUIRED] = item.required
    payload[FIELDS] = _merged_fields(
        _sequence(template.get(FIELDS)),
        fields,
    )
    return payload


def _template(surface: str, implementation: str) -> Mapping[str, Any]:
    """Upstream's presentation of one implementation, as far as it is known.

    Three tiers, and the answer says which by what it carries rather than by a
    flag: the surface's own recorded template, the other surface's with its help
    link swapped — the only part of it that is per-application — or a structural
    template with no UI copy in it at all, for an implementation the capture
    never showed.
    """

    pinned = specification_template(surface, implementation)
    if pinned is not None:
        return pinned
    for other in SURFACES:
        borrowed = specification_template(other, implementation)
        if borrowed is not None:
            return {**borrowed, INFO_LINK: _INFO_LINK.format(surface=surface)}
    return {
        IMPLEMENTATION: implementation,
        IMPLEMENTATION_NAME: _implementation_name(implementation),
        INFO_LINK: _INFO_LINK.format(surface=surface),
        FIELDS: (),
    }


def _implementation_name(implementation: str) -> str:
    """``ReleaseGroupSpecification`` -> ``Release Group``.

    Derived, not observed — though it does reproduce both names the capture
    recorded, which is the whole reason to trust it this far.
    """

    return " ".join(_WORD.split(implementation.removesuffix("Specification")))


def _merged_fields(
    template: Sequence[Mapping[str, Any]], values: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The template's field metadata with this specification's values in it.

    A value whose name the template does not describe is still answered, in
    order, with the position it was given: a structural template has no fields
    at all, and dropping the values would answer a specification that tests
    nothing.
    """

    described = {str(field[NAME]): dict(field) for field in template}
    merged: list[dict[str, Any]] = []
    for order, given in enumerate(values):
        name = str(given[NAME])
        field = described.pop(name, {"order": order, NAME: name})
        merged.append({**field, VALUE: given[VALUE]})
    # A described field this specification does not state keeps its place and
    # states no value, which is how upstream answers an unset field.
    merged.extend(described.values())
    return merged


def _values(entry: Mapping[str, Any]) -> Mapping[str, object]:
    """Upstream's ``fields`` list, flattened to the name/value pairs it carries."""

    values: dict[str, object] = {}
    for field in _sequence(entry.get(FIELDS)):
        name = field.get(NAME)
        if isinstance(name, str) and name:
            values[name] = field.get(VALUE)
    return values


def _sequence(raw: object) -> Sequence[Mapping[str, Any]]:
    """The objects in ``raw``, lenient: anything else in it is skipped.

    Used for reading upstream's own ``fields`` list, where a stray element is
    not worth refusing a request over — unlike a submitted specification, which
    goes through :func:`kernel.objects` and is refused.
    """

    entries = (mapping(entry) for entry in array(raw) or ())
    return [entry for entry in entries if entry is not None]


def _key(name: str, taken: frozenset[str]) -> str:
    """The native key a new format takes: a slug of its name, disambiguated.

    Sonarr and Radarr both ship TRaSH's own format names, so two surfaces
    creating "Anime Dual Audio" must not collide — the importers learned this on
    real data, and a transport write has the same problem for the same reason.
    """

    slug = name_slug(name, "format")
    if slug not in taken:
        return slug
    suffix = 2
    while f"{slug}-{suffix}" in taken:
        suffix += 1
    return f"{slug}-{suffix}"
