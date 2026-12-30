"""Durable tag reads, creation and renaming for Sonarr/Radarr compatibility clients."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol, cast

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.host import WriteCoordinator
from solarr.storage.tags import CompatibilityTag, CompatibilityTagStore, TagStore

from .kernel import SURFACES, Authenticate, UpstreamError, answer, bare, document, guarded

RESOURCE = "tag"
CREATED = 201
ACCEPTED = 202


class TagSurface(Protocol):
    compat_tags: CompatibilityTagStore
    tags: TagStore
    writes: WriteCoordinator


Resolve = Callable[[Request], TagSurface]


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    """Mount the collection operations Seerr uses on both surfaces."""

    built: list[Route] = []
    for surface in SURFACES:

        async def read(request: Request, surface: str = surface) -> Response:
            host = resolve(request)
            tags = await run_in_threadpool(host.compat_tags.list, surface)
            return answer(surface, [_payload(tag) for tag in tags])

        async def create(request: Request, surface: str = surface) -> Response:
            submitted = await document(request)
            host = resolve(request)
            tag = await run_in_threadpool(_create, host, surface, submitted)
            return answer(surface, _payload(tag), CREATED, f"/api/v3/tag/{tag.remote_id}")

        async def update(request: Request, surface: str = surface) -> Response:
            submitted = await document(request)
            remote_id = cast("int", request.path_params["remote_id"])
            host = resolve(request)
            tag = await run_in_threadpool(_update, host, surface, remote_id, submitted)
            if tag is None:
                # An id nothing on this surface answers to, as the other
                # compat writes answer it.
                return bare(surface, 404)
            location = f"/api/v3/tag/{tag.remote_id}"
            return answer(surface, _payload(tag), ACCEPTED, location)

        prefix = f"/{surface}/api/v3/{RESOURCE}"
        built.append(Route(prefix, guarded(authenticate, read), methods=["GET"]))
        built.append(Route(prefix, guarded(authenticate, create), methods=["POST"]))
        built.append(
            Route(f"{prefix}/{{remote_id:int}}", guarded(authenticate, update), methods=["PUT"])
        )
    return built


def _label(submitted: Mapping[str, object]) -> str:
    label = submitted.get("label")
    if not isinstance(label, str) or not label.strip():
        raise UpstreamError("label is required", property_name="label", code="NotEmptyValidator")
    return label.strip()


def _addressed(host: TagSurface, surface: str, remote_id: int) -> CompatibilityTag | None:
    return next((tag for tag in host.compat_tags.list(surface) if tag.remote_id == remote_id), None)


def _update(
    host: TagSurface, surface: str, remote_id: int, submitted: Mapping[str, object]
) -> CompatibilityTag | None:
    """Upstream's ``PUT tag/{id}``: a rename.

    The compat tag names a native tag, so the native tag is renamed, and with
    it its label on every surface; its assignments stay.
    """

    label = _label(submitted)
    current = _addressed(host, surface, remote_id)
    if current is None:
        return None
    try:
        host.writes.run(lambda: host.tags.rename(current.tag_id, label))
    except LookupError:
        return None
    except (FileExistsError, ValueError) as error:
        raise UpstreamError(str(error), property_name="label") from None
    return _addressed(host, surface, remote_id)


def _create(host: TagSurface, surface: str, submitted: Mapping[str, object]) -> CompatibilityTag:
    normalized = _label(submitted)
    try:
        return host.writes.run(lambda: host.compat_tags.add(surface, normalized))
    except FileExistsError as error:
        raise UpstreamError(str(error), property_name="label") from None


def _payload(tag: CompatibilityTag) -> dict[str, object]:
    return {"label": tag.label, "id": tag.remote_id}
