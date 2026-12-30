"""Authenticated native HTTP adapter for the Solarr host."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, status
from starlette.responses import JSONResponse, PlainTextResponse, Response

from solarr.accounts.service import InitialAdmin
from solarr.api import (
    blocklist,
    change_feed,
    cleanup,
    contract,
    file_organization,
    library_removals,
    metadata,
    naming,
    resolve,
    tags,
)
from solarr.api.accounts import routes as accounts
from solarr.api.acquisitions import routes as acquisitions
from solarr.api.diagnostics import routes as diagnostics
from solarr.api.http.body_limit import BodyLimit
from solarr.api.http.compression import ResponseCompression
from solarr.api.http.frontend import install_frontend
from solarr.api.http.frontend_cache import SecurityHeaders, content_security_policy
from solarr.api.item_files import routes as item_files
from solarr.api.kernel import Runtime, SignedIn, api_key_matches, runtime_of
from solarr.api.library import routes as library
from solarr.api.lifespan import build_lifespan
from solarr.api.manual_import import routes as manual_import
from solarr.api.plugin_instances import routes as plugin_instances
from solarr.api.quality import routes as quality
from solarr.api.requests import routes as requests
from solarr.api.root_folders import routes as root_folders
from solarr.api.services import HostOptions
from solarr.api.settings import routes as settings
from solarr.api.titles import routes as titles
from solarr.api.views import routes as views
from solarr.changefeed import ChangeFeed, publish_changes
from solarr.compat.blocklist import routes as compat_blocklist_routes
from solarr.compat.custom_formats import routes as compat_format_routes
from solarr.compat.definitions import routes as compat_definition_routes
from solarr.compat.import_events import CompatImportEvents
from solarr.compat.indexers import routes as indexer_routes
from solarr.compat.kernel import (
    NormalizedPaths,
    conflict_failure,
    constraint_failed,
    credential,
    on_compat_surface,
    unexpected_failure,
    unrouted,
)
from solarr.compat.library_reads import routes as compat_library_routes
from solarr.compat.naming_config import routes as compat_naming_routes
from solarr.compat.quality_profiles import routes as compat_profile_routes
from solarr.compat.queue import StatusCache
from solarr.compat.reads import routes as compat_read_routes
from solarr.compat.schema import surfaces
from solarr.compat.signalr import routes as signalr_routes
from solarr.compat.tags import routes as compat_tag_routes
from solarr.compat.writes import routes as compat_write_routes
from solarr.compat.writes import status_caches
from solarr.events import EventBus
from solarr.host import HostApiKey
from solarr.library.artwork import Fetch, urlopen_artwork
from solarr.library.media_types import BUILTIN_OWNERS
from solarr.library.scene_numbering import XemFetch
from solarr.plugins.lifecycle import InstanceConflict
from solarr.plugins.registry import HostPlugins
from solarr.queue import ImportUnfinishedError
from solarr.reserved_paths import everything_under

logger = logging.getLogger("solarr.api")

#: The owners this application composes a media module for, which are the
#: media kinds a custom format can be scoped to. Derived from the built-in
#: media type registry so offline commands and callers see the same tuple.
MEDIA_KINDS: tuple[str, ...] = BUILTIN_OWNERS


def _validate_public_origin(public_origin: str | None) -> None:
    if public_origin is None:
        return
    parsed_origin = urlsplit(public_origin)
    if (
        parsed_origin.scheme not in {"http", "https"}
        or not parsed_origin.hostname
        or parsed_origin.username is not None
        or parsed_origin.password is not None
        or public_origin != f"{parsed_origin.scheme}://{parsed_origin.netloc}"
        or any(character.isspace() for character in public_origin)
    ):
        raise ValueError("public origin must be an HTTP(S) origin without a path or credentials")
    # Accessing port validates its syntax and range before the host starts.
    _ = parsed_origin.port


async def _unhandled(request: Request, error: Exception) -> Response:
    """Record a request that failed with an unhandled exception.

    Starlette sends these to the server's own logger, which reaches stderr
    only; this puts them where the System page reads. The path, not the URL:
    a query string can carry a key. A compatibility surface answers as upstream
    does, and everything else with Starlette's own plain 500. The error is
    re-raised after, so stderr keeps the traceback.
    """

    logger.error("%s %s failed unexpectedly", request.method, request.url.path, exc_info=error)
    if on_compat_surface(request.scope):
        if constraint_failed(request.method, error):
            return conflict_failure()
        return unexpected_failure()
    return PlainTextResponse("Internal Server Error", status.HTTP_500_INTERNAL_SERVER_ERROR)


def _mount_native_routes(
    app: FastAPI,
    *,
    database: Path,
    started: datetime,
    changes: ChangeFeed,
    host_key: HostApiKey,
    events: EventBus,
) -> None:
    # Native routes, one router per domain. Since FastAPI 0.165 an included
    # router stays a lazy entry in app.routes; walk them with
    # fastapi.routing.iter_route_contexts. No two native paths can answer the
    # same request, so their order is free.
    app.include_router(accounts.build_router())
    app.include_router(acquisitions.build_router())
    app.include_router(blocklist.build_router())
    app.include_router(cleanup.build_router())
    app.include_router(diagnostics.build_router(database=database, started=started))
    app.include_router(change_feed.build_router(changes=changes, host_key=host_key))
    app.include_router(file_organization.build_router())
    app.include_router(item_files.build_router())
    app.include_router(library.build_router())
    app.include_router(library_removals.build_router())
    app.include_router(manual_import.build_router())
    app.include_router(metadata.build_router())
    app.include_router(naming.build_router())
    app.include_router(plugin_instances.build_router())
    app.include_router(quality.build_router())
    app.include_router(requests.build_router())
    app.include_router(resolve.build_router())
    app.include_router(root_folders.build_router())
    app.include_router(settings.build_router(host_key=host_key))
    app.include_router(tags.build_router())
    app.include_router(titles.build_router(events=events))
    app.include_router(views.build_router())


def _mount_compat_routes(
    app: FastAPI,
    *,
    database: Path,
    started: datetime,
    queue_statuses: Mapping[str, StatusCache],
    compat_events: CompatImportEvents,
) -> None:
    # Compatibility transports run inside this host, over the same services and
    # write coordinator as the native adapter above — never over loopback HTTP.
    # The ecosystem authenticates by header or by query parameter depending on
    # the tool, so the credential comes from the kernel rather than one header.
    def compat_authenticated(request: Request) -> bool:
        return api_key_matches(request, credential(request))

    app.router.routes.extend(
        indexer_routes(
            lambda request, surface: runtime_of(request).provisioning[surface],
            compat_authenticated,
        )
    )
    app.router.routes.extend(compat_read_routes(database.parent, started, compat_authenticated))
    app.router.routes.extend(compat_tag_routes(runtime_of, compat_authenticated))
    # The library projection reads the same services the native adapter does;
    # `Runtime` is what a library read needs, so it is passed as itself.
    app.router.routes.extend(compat_library_routes(runtime_of, compat_authenticated))
    # The quality surfaces read and write the same profiles, formats and size
    # limits the native adapter does; `Runtime` is what each of them needs, so
    # it is passed as itself the way the library projection's is.
    app.router.routes.extend(compat_definition_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_naming_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_format_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_profile_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(compat_write_routes(runtime_of, compat_authenticated, queue_statuses))
    app.router.routes.extend(compat_blocklist_routes(runtime_of, compat_authenticated))
    app.router.routes.extend(signalr_routes(compat_authenticated, compat_events.subscribe))
    # Registered after every compatibility resource, so it only answers paths no
    # surface serves — with upstream's bodiless 404 rather than FastAPI's.
    app.router.routes.extend(unrouted(surface) for surface in surfaces())


def create_app(
    database: Path,
    api_key: str | None = None,
    library_root: Path | None = None,
    frontend_root: Path | None = None,
    artwork_fetch: Fetch = urlopen_artwork,
    scene_numbering_fetch: XemFetch | None = None,
    update_fetch: Callable[[], bytes] | None = None,
    public_origin: str | None = None,
    health_check_interval: float | None = None,
    log_directory: Path | None = None,
    scheduled_tasks: bool = False,
    plugins: HostPlugins | None = None,
    plugins_dir: Path | None = None,
    stall_clock: Callable[[], float] = monotonic,
    initial_admin: InitialAdmin | None = None,
    web_url: str | None = None,
) -> FastAPI:
    """The native and compatibility surfaces over one library database.

    ``api_key`` is the operator's override (``SOLARR_API_KEY``). Left unset,
    the host reads its generated key from ``config.toml`` beside the
    database, generating it on the first start (ADR-0066).

    ``initial_admin`` is created as the first administrator when the host
    starts with no account, and ignored with a log line when it has one.

    ``web_url`` is where an operator opens the web UI, named in the startup
    warning of a host that has no administrator yet.

    ``artwork_fetch`` is the only transport this host performs on a reader's
    behalf that is not a plugin's, so it is injected rather than reached for:
    a test states what a provider's CDN answers instead of opening a socket.

    ``health_check_interval`` schedules health runs (ADR-0049); left unset, a
    host runs them only when asked, so no test probes its fixtures unasked.

    ``log_directory`` is where the rotating log files go (ADR-0049);
    left unset, a host writes none, so tests and embedders leave no files.

    ``scheduled_tasks`` starts the periodic host tasks (ADR-0055), such as the
    missing and cutoff search sweep; left off, they run only when asked.

    ``plugins`` are the registries the host runs with; left unset, each start
    discovers the installed entry points and the managed plugins in
    ``plugins_dir`` (``SOLARR_PLUGINS_DIR`` for ``serve``). A test passes the
    plugins it controls instead of replacing discovery behind the host's back.

    ``stall_clock`` is the monotonic time the stalled-download clock reads
    (ADR-0064), so a test advances it instead of waiting out a timeout.
    """

    host_key = HostApiKey(database.parent, api_key)
    _validate_public_origin(public_origin)

    started = datetime.now(UTC)
    events = EventBus()
    # The change feed is a subscriber of the host's own domain events rather
    # than a second publication every service performs: a write already says
    # what it did, and saying it twice is how the two accounts drift apart.
    changes = ChangeFeed()
    publish_changes(events, changes)
    queue_statuses = status_caches()

    app_ref: FastAPI | None = None

    def current_runtime() -> Runtime:
        assert app_ref is not None
        runtime: Runtime = app_ref.state.runtime
        return runtime

    compat_events = CompatImportEvents(events, current_runtime)
    options = HostOptions(
        database=database,
        host_key=host_key,
        started=started,
        events=events,
        compat_events=compat_events,
        library_root=library_root,
        artwork_fetch=artwork_fetch,
        scene_numbering_fetch=scene_numbering_fetch,
        update_fetch=update_fetch,
        health_check_interval=health_check_interval,
        log_directory=log_directory,
        scheduled_tasks=scheduled_tasks,
        plugins=plugins,
        plugins_dir=plugins_dir,
        stall_clock=stall_clock,
        initial_admin=initial_admin,
        web_url=web_url,
    )

    app = contract.NativeApp(
        title="Solarr native API",
        version="1",
        lifespan=build_lifespan(options, queue_statuses),
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )
    app_ref = app

    @app.get("/openapi.json", dependencies=[SignedIn], include_in_schema=False)
    def openapi_schema() -> dict[str, object]:
        return app.openapi()

    @app.exception_handler(ImportUnfinishedError)
    async def import_unfinished(_request: Request, error: ImportUnfinishedError) -> Response:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(InstanceConflict)
    async def instance_conflict(_request: Request, error: InstanceConflict) -> Response:
        return JSONResponse({"detail": str(error)}, status_code=409)

    app.state.host_key = host_key
    # Ended by the server as it shuts down (solarr.server).
    app.state.change_feed = changes
    app.state.setup_code = None
    app.state.public_origin = public_origin

    _mount_native_routes(
        app,
        database=database,
        started=started,
        changes=changes,
        host_key=host_key,
        events=events,
    )
    _mount_compat_routes(
        app,
        database=database,
        started=started,
        queue_statuses=queue_statuses,
        compat_events=compat_events,
    )
    # Upstream routes case-insensitively and ignores a trailing slash; the
    # ecosystem relies on both (docs/compat-scope-capture.md).
    app.add_middleware(NormalizedPaths)
    app.add_exception_handler(Exception, _unhandled)

    # FastAPI's frontend fallback is content-negotiated, so reserve the native
    # namespace explicitly: an HTML navigation typo under /api must remain an
    # API 404 rather than returning the application shell.
    @app.api_route(everything_under("/api"), methods=["GET", "HEAD"], include_in_schema=False)
    def unrouted_native(unrouted: str) -> None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no native route for {unrouted!r}")

    # This catch-all is deliberately last. It serves the first-party SPA while
    # leaving every native, compatibility, OpenAPI and SignalR route under its
    # owning adapter.
    index_html = install_frontend(app, frontend_root)
    app.add_middleware(
        SecurityHeaders,
        csp=content_security_policy(index_html if index_html.is_file() else None),
    )
    # Outside every layer that sets a header it reads, inside the body limit.
    app.add_middleware(ResponseCompression)
    # Outermost, so no other layer buffers a body before it is counted.
    app.add_middleware(BodyLimit)

    return app
