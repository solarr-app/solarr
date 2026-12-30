"""The quality-definition surface: upstream's table, with this host's sizes.

Phase 2 slice 2.5 (ADR-0028 Decisions 1 to 4). Recyclarr reads this collection
to learn what a surface can hold and writes it to state size limits. Everything
about the *table* — which qualities exist, how they are numbered, what they are
called, what order they are in — is upstream's own static data and comes from
the generated asset. Everything about the *limits* is this host's, and is
answered from the size store, falling back to the captured upstream default for
a quality nothing has configured.

The write is the one place this surface deliberately reproduces a quirk rather
than a shape: upstream's ``202`` answers the collection as it stood when the
request arrived (ADR-0028 Decision 4), so the snapshot is taken before the
limits are stored and answered afterwards.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.policy.profiles import QualitySizeService, SizeTable
from solarr.quality.definitions import QualityRegistry
from solarr.storage.quality_sizes import QualitySize

from .kernel import (
    SURFACES,
    Authenticate,
    UpstreamError,
    answer,
    documents,
    guarded,
    integer,
    mapping,
)
from .qualities import MAX_SIZE, MIN_SIZE, PREFERRED_SIZE, QualityRow, quality_ids, rows
from .vocabulary import SURFACE_KINDS

__all__ = ["QualityDefinitionWrites", "definition_payload", "routes", "size_table", "size_tables"]

RESOURCE = "qualitydefinition"
UPDATE = f"{RESOURCE}/update"
QUALITY = "quality"
TITLE = "title"
WEIGHT = "weight"
IDENTIFIER = "id"
# Upstream answers a definition write with `202 Accepted`, not `200`.
ACCEPTED = 202


class QualityDefinitionWrites(Protocol):
    """The one service this surface needs, as the running host exposes it."""

    quality_sizes: QualitySizeService


Resolve = Callable[[Request], QualityDefinitionWrites]


def definition_payload(entry: QualityRow, sizes: QualitySize | None) -> dict[str, Any]:
    """One row as upstream answers it: its quality, its title, its limits.

    The size keys follow whichever source answered them. A configured row states
    ``minSize`` always and the other two only when they are limited, because
    upstream omits an absent limit rather than answering null; an unconfigured
    row states exactly the keys the capture recorded for it.
    """

    payload: dict[str, Any] = {
        QUALITY: dict(entry.quality),
        TITLE: entry.title,
        WEIGHT: entry.weight,
    }
    if sizes is None:
        payload.update(entry.sizes)
    else:
        payload[MIN_SIZE] = _number_out(sizes.minimum)
        if sizes.maximum is not None:
            payload[MAX_SIZE] = _number_out(sizes.maximum)
        if sizes.preferred is not None:
            payload[PREFERRED_SIZE] = _number_out(sizes.preferred)
    payload[IDENTIFIER] = entry.remote_id
    return payload


def _number_out(value: float) -> float | int:
    """A limit as upstream spells it: `10`, not `10.0`.

    The store keeps every limit as a float because upstream's own values are
    fractional (`199.9`), but .NET serialises a whole one without a decimal
    point and the capture shows it doing so on every unconfigured row. A JSON
    client cannot tell the two apart; the replay cannot either, because its diff
    folds both to "number". Matching anyway is what AGENTS.md means by mirroring
    upstream exactly, and this is the only place a limit becomes JSON.
    """

    return int(value) if float(value).is_integer() else value


def collection(surface: str, writes: QualityDefinitionWrites) -> list[dict[str, Any]]:
    """The surface's whole table, in upstream's weight order."""

    configured = {size.quality_id: size for size in writes.quality_sizes.list(surface)}
    return [definition_payload(entry, configured.get(entry.quality_id)) for entry in rows(surface)]


def size_table(registry: QualityRegistry, surface: str) -> SizeTable:
    """Where the native size policy reads this surface's rows (ADR-0048 Decision 3).

    The native definitions in the surface's own weight order, each at the
    upstream quality id its row is stored under, and every row's captured
    default so a row never written enforces what a read of it answers.
    """

    chosen = quality_ids(registry, surface)
    by_quality = {quality_id: definition for definition, quality_id in chosen.items()}
    qualities = {
        by_quality[entry.quality_id]: entry.quality_id
        for entry in rows(surface)
        if entry.quality_id in by_quality
    }
    defaults = {
        entry.quality_id: QualitySize(
            surface,
            entry.quality_id,
            entry.sizes.get(MIN_SIZE, 0),
            entry.sizes.get(MAX_SIZE),
            entry.sizes.get(PREFERRED_SIZE),
        )
        for entry in rows(surface)
    }
    return SizeTable(surface, qualities, defaults)


def size_tables(registry: QualityRegistry) -> Mapping[str, SizeTable]:
    """Each media kind's size policy, on the rows of the application that manages it.

    Series are Sonarr's and movies Radarr's, each in that application's own
    numbering and with its own defaults (ADR-0048 Decision 3).
    """

    return {kind: size_table(registry, surface) for surface, kind in SURFACE_KINDS.items()}


def submitted_sizes(surface: str, entries: Sequence[Mapping[str, Any]]) -> list[QualitySize]:
    """The limits a write states, refusing anything the surface cannot hold.

    An entry naming a quality this surface does not have is a refusal rather
    than a silently dropped row: the client is about to record our answer as
    agreement with what it sent (ADR-0028 Decision 8).

    An omitted ``maxSize`` or ``preferredSize`` means no limit, which is what
    upstream's own resource means by leaving the key out — so a write that omits
    one clears a limit rather than keeping it.
    """

    known = {entry.quality_id: entry for entry in rows(surface)}
    submitted: list[QualitySize] = []
    for entry in entries:
        quality = entry.get(QUALITY)
        quality_id = _identifier(quality)
        if quality_id is None or quality_id not in known:
            raise UpstreamError(
                f"quality {_named(quality)} is not one this surface defines",
                property_name=QUALITY,
            )
        minimum = _number(entry, MIN_SIZE, required=True) or 0
        maximum = _number(entry, MAX_SIZE)
        preferred = _number(entry, PREFERRED_SIZE)
        # Checked here rather than by catching the value object's own error,
        # because a refusal names the key the client got wrong and only the
        # comparison knows which one that is: a `maxSize` below the minimum is
        # not a `minSize` problem.
        if minimum < 0:
            raise UpstreamError(
                f"{MIN_SIZE} must not be negative: {minimum}", property_name=MIN_SIZE
            )
        if maximum is not None and maximum < minimum:
            raise UpstreamError(
                f"{MAX_SIZE} {maximum} must not be below {MIN_SIZE} {minimum}",
                property_name=MAX_SIZE,
            )
        if preferred is not None and preferred < minimum:
            raise UpstreamError(
                f"{PREFERRED_SIZE} {preferred} must not be below {MIN_SIZE} {minimum}",
                property_name=PREFERRED_SIZE,
            )
        submitted.append(QualitySize(surface, quality_id, minimum, maximum, preferred))
    return submitted


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    """The definition read and the definition write, on both surfaces."""

    built: list[Route] = []
    for surface in SURFACES:

        async def read(request: Request, surface: str = surface) -> Response:
            writes = resolve(request)
            return answer(surface, await run_in_threadpool(collection, surface, writes))

        async def update(request: Request, surface: str = surface) -> Response:
            entries = await documents(request)
            sizes = submitted_sizes(surface, entries)
            writes = resolve(request)
            # The snapshot is what upstream answers: the write is accepted, not
            # reflected (ADR-0028 Decision 4).
            snapshot = await run_in_threadpool(collection, surface, writes)
            await run_in_threadpool(writes.quality_sizes.replace, sizes)
            return answer(surface, snapshot, ACCEPTED)

        prefix = f"/{surface}/api/v3"
        built.append(Route(f"{prefix}/{RESOURCE}", guarded(authenticate, read), methods=["GET"]))
        built.append(Route(f"{prefix}/{UPDATE}", guarded(authenticate, update), methods=["PUT"]))
    return built


def _identifier(quality: object) -> int | None:
    entry = mapping(quality)
    return None if entry is None else integer(entry.get(IDENTIFIER))


def _named(quality: object) -> str:
    entry = mapping(quality)
    name = None if entry is None else entry.get("name")
    return repr(name) if isinstance(name, str) and name else "with no id"


def _number(entry: Mapping[str, Any], key: str, *, required: bool = False) -> float | None:
    value = entry.get(key)
    if value is None:
        if required:
            raise UpstreamError(f"{key} is required", property_name=key)
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UpstreamError(f"{key} must be a number", property_name=key)
    return float(value)
