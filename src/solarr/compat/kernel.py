"""What every Sonarr-, Radarr- and Readarr-shaped transport shares.

Phase 2 slice 2.2. This is an extraction, not a new design: the header set,
answer shaping, validation-failure body, and authentication all come from what
``indexers.py`` already carried for the indexer surface, plus the mechanisms the
slice 2.0 ecosystem capture added (``docs/compat-scope-capture.md``).

It is transport-shaped only. Nothing here knows about the library, media types,
quality, or storage: it turns a request into an authenticated call and a value
into the bytes upstream would have sent. Together with the per-resource modules
in this package, it is the only place in the application allowed to name upstream
literals (ADR-0018 Decision 5).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, cast

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from solarr.reserved_paths import everything_under

from .vocabulary import ANSWERED_SURFACES, COMPAT_SURFACES

# The upstream versions the compatibility surfaces emulate, independent of
# Solarr's own product version.
EMULATED_VERSIONS: Mapping[str, str] = {
    "radarr": "6.3.0.10514",
    "readarr": "0.4.18.2805",
    "sonarr": "4.0.19.2979",
}
logger = logging.getLogger(__name__)

# The surfaces answering the whole library API. The remaining emulated one,
# Readarr's, is answered only for the indexer sync (ADR-0100).
SURFACES: tuple[str, ...] = COMPAT_SURFACES

API_KEY_HEADER = "X-Api-Key"
# The ecosystem does not agree on one mechanism. Recyclarr sends the header;
# Overseerr and Bazarr send `?apikey=`; Bazarr's SignalR client sends
# `?access_token=`. All three are the same credential.
API_KEY_QUERY: tuple[str, ...] = ("apikey", "apiKey", "access_token")

BODY_METHODS = frozenset({"POST", "PUT"})

# Every recorded answer carries these; a resource answer adds `Vary` and the
# version header, and shapes `Cache-Control` and `Content-Type` differently.
SHARED_HEADERS: Mapping[str, str] = {
    "Expires": "-1",
    "Pragma": "no-cache",
    "Server": "Kestrel",
}

# Readarr never left its first API version.
_API_VERSIONS: Mapping[str, str] = {"readarr": "v1"}


def api_root(surface: str) -> str:
    """Where ``surface`` answers its upstream's API."""

    return f"/{surface}/api/{_API_VERSIONS.get(surface, 'v3')}"


Authenticate = Callable[[Request], bool]
Endpoint = Callable[[Request], Awaitable[Response]]

# Where FluentValidation breaks a property name into the words it shows.
_PASCAL_WORD = re.compile(r"(?<!^)(?=[A-Z])")


class UpstreamError(Exception):
    """A failure to answer in upstream's validation-failure shape."""

    def __init__(
        self,
        message: str,
        *,
        property_name: str = "",
        code: str | None = None,
        attempted: object = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.property_name = property_name
        self.code = code
        # The refused value, for a rule upstream states on it (a unique name, a
        # value that must not be empty): its failure then carries the value
        # twice, as the attempt and as the message's placeholder.
        self.attempted = attempted
        # The request's other failures. Upstream's validator runs every rule
        # and answers all that failed, in the order it declares them;
        # :func:`refuse` fills this.
        self.also: tuple[UpstreamError, ...] = ()


class ProviderFailedError(Exception):
    """A metadata source failed, not the request; ``status`` is upstream's for the call.

    Upstream's metadata search wraps the failure in ``SkyHookException``, which
    the error pipeline answers ``503``. Its add does not, and an unhandled
    ``HttpException`` is a ``500``. Both are an ``ErrorModel`` with the reason
    (Sonarr and Radarr ``SkyHookProxy``, ``SonarrErrorPipeline``).
    """

    def __init__(self, message: str, *, status: int) -> None:
        super().__init__(message)
        self.status = status


def refuse(failures: Sequence[UpstreamError]) -> None:
    """Refuse with every failure in ``failures`` at once, if there is any."""

    if failures:
        first, *rest = failures
        first.also = tuple(rest)
        raise first


def not_empty(property_name: str, attempted: object) -> UpstreamError:
    """FluentValidation's ``NotEmpty`` failure on a resource property.

    Worded as upstream's validator words it: the property's display name, which
    splits its PascalCase into words, in quotes. A missing value (``None``)
    answers no attempt, as upstream's serializer omits a null.
    """

    words = " ".join(_PASCAL_WORD.split(property_name))
    return UpstreamError(
        f"'{words}' must not be empty.",
        property_name=property_name,
        code="NotEmptyValidator",
        attempted=attempted,
    )


def credential(request: Request) -> str | None:
    """The API key this request presents, by whichever mechanism it used."""

    header = request.headers.get(API_KEY_HEADER)
    if header:
        return header
    for name in API_KEY_QUERY:
        value = request.query_params.get(name)
        if value:
            return value
    return None


def headers(surface: str) -> dict[str, str]:
    return {
        "Cache-Control": "no-cache, no-store",
        **SHARED_HEADERS,
        "Vary": "Accept-Encoding",
        "X-Application-Version": EMULATED_VERSIONS[surface],
    }


def answer(
    surface: str, payload: object, status: int = 200, location: str | None = None
) -> Response:
    built = headers(surface)
    if location is not None:
        built["Location"] = location
    return JSONResponse(
        payload,
        status_code=status,
        headers=built,
        media_type="application/json; charset=utf-8",
    )


def bare(surface: str, status: int) -> Response:
    """An answer with no body at all — upstream's shape for an unrouted path.

    No `Content-Type`, no `Vary`: the request never reached a controller, so
    nothing negotiated content.
    """

    return Response(
        status_code=status,
        headers={"Cache-Control": "no-cache, no-store", **SHARED_HEADERS}
        | {"X-Application-Version": EMULATED_VERSIONS[surface]},
    )


def unauthorized() -> Response:
    """Upstream's answer to a missing or wrong API key.

    Recorded by the capture's authentication probe: an empty body and a single
    `Server` header — no cache directives, no version header. The request is
    rejected before any controller runs, so nothing else gets to add anything.
    """

    return Response(status_code=401, headers={"Server": SHARED_HEADERS["Server"]})


_ERROR_PIPELINE_HEADERS: Mapping[str, str] = {
    "Cache-Control": "no-cache,no-store",
    **SHARED_HEADERS,
}


def failure(error: UpstreamError, status: int = 400) -> Response:
    # Upstream answers validation failures from a different pipeline than it
    # answers resources: no version header, no Vary, a Cache-Control without
    # the space, and a Content-Type without the charset. The capture records
    # the whole quirk, so the surfaces reproduce it.
    return JSONResponse(
        [_failure_detail(item) for item in (error, *error.also)],
        status_code=status,
        headers=_ERROR_PIPELINE_HEADERS,
    )


def _failure_detail(error: UpstreamError) -> dict[str, object]:
    detail: dict[str, object] = {
        "isWarning": False,
        "propertyName": error.property_name,
        "errorMessage": error.message,
        "severity": "error",
    }
    if error.attempted is not None:
        detail["attemptedValue"] = error.attempted
    if error.code is not None:
        detail["errorCode"] = error.code
    if error.attempted is not None:
        detail["formattedMessagePlaceholderValues"] = {
            "propertyName": error.property_name,
            "propertyValue": error.attempted,
        }
    return detail


async def document(request: Request) -> dict[str, Any]:
    """The request body as an object, or upstream's validation failure."""

    try:
        payload = cast("object", json.loads(await request.body()))
    except ValueError:
        raise UpstreamError("request body is not valid JSON") from None
    if not isinstance(payload, dict):
        raise UpstreamError("request body is not an object")
    return cast("dict[str, Any]", payload)


async def documents(request: Request) -> list[dict[str, Any]]:
    """The request body as a list of objects, or upstream's validation failure.

    Upstream's bulk writes take a bare array — ``PUT qualitydefinition/update``
    is one — so this is the list-shaped twin of :func:`document` rather than a
    variation on it.
    """

    try:
        payload = cast("object", json.loads(await request.body()))
    except ValueError:
        raise UpstreamError("request body is not valid JSON") from None
    if not isinstance(payload, list):
        raise UpstreamError("request body is not an array")
    entries = cast("list[object]", payload)
    if any(not isinstance(entry, dict) for entry in entries):
        raise UpstreamError("every element of the request body must be an object")
    return cast("list[dict[str, Any]]", entries)


def array(raw: object) -> Sequence[object] | None:
    """The array ``raw`` is, or ``None`` when it is not one.

    The two are different answers on a write: a client that omitted a key is
    asking for the stored value to stand, and a client that sent a string where
    an array belongs is being refused.
    """

    return cast("list[object]", raw) if isinstance(raw, list) else None


def objects(entries: Sequence[object], property_name: str) -> list[Mapping[str, Any]]:
    """Every element of ``entries`` as an object, or upstream's failure shape."""

    collected: list[Mapping[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise UpstreamError(
                f"every {property_name} entry must be an object", property_name=property_name
            )
        collected.append(cast("dict[str, Any]", entry))
    return collected


def mapping(raw: object) -> Mapping[str, Any] | None:
    """The object ``raw`` is, or ``None``."""

    return cast("dict[str, Any]", raw) if isinstance(raw, dict) else None


def integer(raw: object) -> int | None:
    """``raw`` as one of upstream's own integers, or ``None``.

    ``bool`` is a subclass of ``int`` in Python and is never one of upstream's
    ids, so ``true`` where an id belongs reads as absent rather than as ``1``.
    """

    return raw if isinstance(raw, int) and not isinstance(raw, bool) else None


def unexpected_failure() -> Response:
    """Upstream's answer to a request that failed unexpectedly: a JSON ``ErrorModel``.

    Upstream fills ``message`` with the exception's text and ``description`` with
    its stack trace. Both are withheld, because a database error's text carries
    SQL and its parameters (paths, titles). Upstream omits null fields, so
    ``description`` is simply absent. The headers are extrapolated from its
    captured validation failures: no 500 has been captured.
    """

    return JSONResponse(
        {"message": "Internal Server Error"}, status_code=500, headers=_ERROR_PIPELINE_HEADERS
    )


def not_found_failure(model: str, remote_id: int) -> Response:
    """Upstream's ``ErrorModel`` for a write naming a record it lacks.

    A service that reads the record first (``Repository.Get``) throws
    ``ModelNotFoundException``, which the error pipeline answers ``404`` with
    the exception's text. That text names only the model and the id, so it is
    kept; ``description`` (the stack trace) is absent, as in
    :func:`unexpected_failure`.
    """

    return JSONResponse(
        {"message": f"{model} with ID {remote_id} does not exist"},
        status_code=404,
        headers=_ERROR_PIPELINE_HEADERS,
    )


def constraint_failed(method: str, error: BaseException) -> bool:
    """Whether upstream would answer ``error`` as a conflict.

    The error pipeline of both emulated versions answers ``409`` for a SQLite
    error whose text says "constraint failed", on a ``POST`` or ``PUT`` only;
    the indexer-sync capture saw one when two syncs raced a duplicate create.
    SQLAlchemy wraps the driver's error, so its ``orig`` is what is read.
    """

    cause = getattr(error, "orig", None) or error
    return (
        method in BODY_METHODS
        and isinstance(cause, sqlite3.IntegrityError)
        and "constraint failed" in str(cause)
    )


def conflict_failure() -> Response:
    """Upstream's ``ErrorModel`` for a write a database constraint refused.

    Its message is withheld for the reason :func:`unexpected_failure` gives.
    """

    return JSONResponse({"message": "Conflict"}, status_code=409, headers=_ERROR_PIPELINE_HEADERS)


def guarded(authenticate: Authenticate, handler: Endpoint) -> Endpoint:
    """One endpoint behind the surface's authentication and failure shaping."""

    async def endpoint(request: Request) -> Response:
        if not authenticate(request):
            return unauthorized()
        try:
            return await handler(request)
        except UpstreamError as error:
            return failure(error)
        except ProviderFailedError as error:
            logger.warning("%s", error)
            # The service redacted the reason already, so unlike an unexpected
            # failure's text it can leave the host.
            return JSONResponse(
                {"message": str(error)}, status_code=error.status, headers=_ERROR_PIPELINE_HEADERS
            )

    return endpoint


_SURFACE_PREFIXES = tuple(f"/{surface}/" for surface in ANSWERED_SURFACES)


def _routed_path(scope: Scope) -> tuple[str, str]:
    """A request's mount prefix, and its path below that prefix."""

    path = cast("str", scope["path"])
    root_path = cast("str", scope.get("root_path", "")).rstrip("/")
    if root_path and path.startswith(f"{root_path}/"):
        return root_path, path[len(root_path) :]
    return "", path


def on_compat_surface(scope: Scope) -> bool:
    """Whether a request's path belongs to a compatibility surface."""

    return _routed_path(scope)[1].startswith(_SURFACE_PREFIXES)


def negotiates_encoding(scope: Scope, answered: Headers) -> bool:
    """Whether an answer may be compressed (ADR-0086).

    Upstream says so with ``Vary``. Its ``Startup.cs`` registers
    ``UseExceptionHandler`` before ``UseResponseCompression``, so the error
    pipeline's answers bypass compression and carry none. A native answer
    always may.
    """

    return "vary" in answered or not on_compat_surface(scope)


class NormalizedPaths:
    """Upstream routes case-insensitively and ignores a trailing slash.

    Overseerr asks for `/api/v3/qualityProfile` while Recyclarr asks for
    `/api/v3/qualityprofile`, and Bazarr asks for `/api/v3/series/` with the
    slash; a real Sonarr answers all three. Solarr's own routes are spelled the
    way upstream documents them, so the request is folded onto that spelling
    before routing — and only for the compatibility prefixes, because native
    paths carry case-sensitive keys.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = cast("str", scope["path"])
            prefix, routed = _routed_path(scope)
            if routed.startswith(_SURFACE_PREFIXES):
                folded = prefix + (routed.lower().rstrip("/") or "/")
                if folded != path:
                    scope = {**scope, "path": folded, "raw_path": folded.encode()}
        await self.app(scope, receive, send)


def unrouted(surface: str) -> Route:
    """Upstream's answer to a path it does not serve, per surface.

    Registered last, so it only sees what no resource route matched. One known
    deviation: a known path with the wrong method answers 404 here where
    upstream answers 405. No captured request does that; re-capture before
    treating either as the contract.
    """

    async def endpoint(_request: Request) -> Response:
        return bare(surface, 404)

    return Route(
        everything_under(f"/{surface}"),
        endpoint,
        methods=list(
            BODY_METHODS
            | {
                "DELETE",
                "GET",
                "HEAD",
                "OPTIONS",
                "PATCH",
            }
        ),
    )
