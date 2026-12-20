"""Which library item a release name or file path is."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from solarr import api_models as wire
from solarr.media import ClaimCoordinator, LibraryTarget, TargetPresentation
from solarr.native import resolution_payload
from solarr.routes.kernel import (
    MAX_NAME_LENGTH,
    LibraryRead,
    Runtime,
    RuntimeDep,
    parse_target,
)
from solarr_parser import parse_candidates, parse_path_candidates


class ResolveBody(BaseModel):
    input: str = Field(max_length=MAX_NAME_LENGTH)
    targets: list[str] = Field(default_factory=list)


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryRead])

    def resolve(body: ResolveBody, host: Runtime, *, path: bool) -> dict[str, object]:
        scope = [parse_target(specification) for specification in body.targets]
        modules = (host.library.movie_module("movie"), host.library.tv_module("tv"))
        coordinator = ClaimCoordinator(modules)
        by_owner = {module.owner: module for module in modules}

        def presentation(target: LibraryTarget) -> TargetPresentation:
            return by_owner[target.owner].presentation(target)

        if path:
            return resolution_payload(
                body.input,
                parse_path_candidates(body.input),
                coordinator.resolve_path(body.input, scope=tuple(scope)),
                mode="path",
                presentation=presentation,
            )
        return resolution_payload(
            body.input,
            parse_candidates(body.input),
            coordinator.resolve(body.input, scope=tuple(scope)),
            mode="name",
            presentation=presentation,
        )

    # Two operations rather than one with a flag, and named for what each
    # reads: a generated client reads ``resolveName`` and ``resolvePath`` as
    # the separate calls they are, which is the same reasoning
    # :func:`_register_instance_routes` applies to its own naming.
    @router.post(
        "/api/v1/resolve",
        operation_id="resolveName",
        response_model=wire.ResolutionResponse,
    )
    def resolve_name(body: ResolveBody, host: RuntimeDep) -> dict[str, object]:
        """Read one release name: how it parses, and what it could belong to."""

        return resolve(body, host, path=False)

    @router.post(
        "/api/v1/resolve-path",
        operation_id="resolvePath",
        response_model=wire.ResolutionResponse,
    )
    def resolve_path(body: ResolveBody, host: RuntimeDep) -> dict[str, object]:
        """The same reading, for a path rather than a bare release name."""

        return resolve(body, host, path=True)

    return router
