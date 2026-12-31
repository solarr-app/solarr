"""Sonarr-, Radarr- and Readarr-shaped indexer resources for application sync.

These are inbound transport adapters, not clients of the native API and not
plugins: they translate the upstream payloads characterized in
``docs/prowlarr-sync-capture.md`` into normalized provisioning commands, and
render the durable result back in the exact shape, status codes, and headers
the recorded traffic requires (ADR-0018 Decision 5, ADR-0020).

This module is the only place in the application that may name upstream
implementation literals, upstream field names, or upstream response headers.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import replace
from functools import partial
from typing import Any, cast

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.plugins.provisioning import (
    IndexerProvisioning,
    IndexerRequest,
    NameInUse,
    ProvisionedIndexer,
    ProvisioningError,
)

from . import schema
from .kernel import (
    BODY_METHODS,
    Authenticate,
    UpstreamError,
    answer,
    api_root,
)
from .kernel import document as read_document
from .kernel import guarded as kernel_guarded

# Upstream implementation literals map to stable built-in plugin IDs here and
# nowhere else.
PLUGIN_IDS: Mapping[str, str] = {
    "Newznab": "org.solarr.newznab",
    "Torznab": "org.solarr.torznab",
}

BASE_URL_FIELD = "baseUrl"
API_PATH_FIELD = "apiPath"
API_KEY_FIELD = "apiKey"
API_KEY_CONFIGURATION = "api_key"
MINIMUM_SEEDERS_FIELD = "minimumSeeders"
ENABLE_FLAGS = ("enableRss", "enableAutomaticSearch", "enableInteractiveSearch")
NAME_PROPERTY = "Name"
NO_CATEGORIES = "none"
# Settings of the built-in adapters that no upstream field states, so they can
# only be set in Solarr. A syncing client's own query timeout bounds its requests to the
# tracker and is never synced. A field upstream has but did not send, or sent
# malformed, does not belong here: it falls back to the adapter's default.
# Nor do the categories of a kind the surface never searches, which are always off;
# audiobooks are the exception (see `_audiobooks_unstated`).
INEXPRESSIBLE = frozenset({"timeout"})
AUDIOBOOK_CATEGORIES = "audiobook_categories"
# Marks a stored definition whose audiobook categories a person has set. Rendering
# answers only the keys of the schema, so a client never sees it.
EDITED_KEY = "solarrAudiobooksEdited"
# Newznab's Books family: e-books, comics and magazines, which no media kind here
# is. A Readarr sync names them beside the audiobooks.
BOOK_CATEGORIES = range(7000, 8000)
# Each surface's category fields by the search kind configuration field they
# fill. A kind the surface's application never searches is turned
# off: a Sonarr-synced indexer was never asked for a movie, and the
# Radarr-synced resource of the same indexer serves those searches.
SURFACE_CATEGORY_FIELDS: Mapping[str, Mapping[str, str | None]] = {
    "sonarr": {
        "tv_categories": "categories",
        "anime_categories": "animeCategories",
        "movie_categories": None,
    },
    "radarr": {
        "tv_categories": None,
        "anime_categories": None,
        "movie_categories": "categories",
    },
    "readarr": {
        "tv_categories": None,
        "anime_categories": None,
        "movie_categories": None,
        AUDIOBOOK_CATEGORIES: "categories",
    },
}

Provisioning = Callable[[Request, str], IndexerProvisioning]
Handler = Callable[[Request, "Mapping[str, Any]", IndexerProvisioning], "Response"]


def _translate(surface: str, document: Mapping[str, Any]) -> IndexerRequest:
    """One upstream definition as a normalized provisioning command."""

    implementation = document.get(schema.IMPLEMENTATION)
    plugin_id = PLUGIN_IDS.get(implementation) if isinstance(implementation, str) else None
    if plugin_id is None:
        raise UpstreamError(
            "unsupported indexer implementation", property_name=schema.IMPLEMENTATION
        )
    fields = _field_values(document.get(schema.FIELDS))
    name = document.get("name")
    if not isinstance(name, str) or not name.strip():
        raise UpstreamError("name is required", property_name=NAME_PROPERTY)
    configuration = {
        "url": _text(fields.get(BASE_URL_FIELD), BASE_URL_FIELD).rstrip("/"),
        API_KEY_CONFIGURATION: _text(fields.get(API_KEY_FIELD), API_KEY_FIELD),
    }
    api_path = fields.get(API_PATH_FIELD)
    if isinstance(api_path, str) and api_path.strip():
        configuration["api_path"] = api_path
    minimum_seeders = fields.get(MINIMUM_SEEDERS_FIELD)
    # Torznab's own setting; a malformed value leaves the adapter's default.
    if (
        plugin_id == PLUGIN_IDS["Torznab"]
        and isinstance(minimum_seeders, int)
        and not isinstance(minimum_seeders, bool)
        and minimum_seeders >= 0
    ):
        configuration["minimum_seeders"] = str(minimum_seeders)
    configuration.update(_categories(surface, fields))
    audiobooks = _audiobooks_unstated(surface)
    return IndexerRequest(
        name,
        plugin_id,
        configuration,
        # The secret is stored once, in the instance configuration; the stored
        # document keeps the field's shape and gets the value back on render.
        json.dumps(_without_secret(document), sort_keys=True),
        _enabled(document),
        INEXPRESSIBLE | audiobooks,
        # Searches no audiobooks until a person sets their categories.
        dict.fromkeys(audiobooks, NO_CATEGORIES),
        partial(_keep_edited_audiobooks, surface),
    )


def _audiobooks_unstated(surface: str) -> frozenset[str]:
    """The audiobook categories, where the surface's application has none.

    They are kept as a person set them instead of being turned off by each sync.
    """

    return frozenset({AUDIOBOOK_CATEGORIES}.difference(SURFACE_CATEGORY_FIELDS[surface]))


def _keep_edited_audiobooks(
    surface: str, request: IndexerRequest, earlier: str, stored: Mapping[str, str]
) -> IndexerRequest:
    """Keep the audiobook categories a person set over those a sync states.

    A stored value other than the earlier definition's is a person's. The new
    document records that, so the edit outlasts a sync that states the same value.
    """

    if _audiobooks_unstated(surface):
        return request
    previous = cast("dict[str, Any]", json.loads(earlier))
    stated = _categories(surface, _field_values(previous.get(schema.FIELDS)))
    current = stored.get(AUDIOBOOK_CATEGORIES, "")
    if not previous.get(EDITED_KEY) and current == stated.get(AUDIOBOOK_CATEGORIES, ""):
        return request
    configuration = {**request.configuration, AUDIOBOOK_CATEGORIES: current}
    if not current:
        # A field a person cleared is stored by leaving it out.
        del configuration[AUDIOBOOK_CATEGORIES]
    document = {**json.loads(request.document), EDITED_KEY: True}
    return replace(
        request, configuration=configuration, document=json.dumps(document, sort_keys=True)
    )


def _categories(surface: str, fields: Mapping[str, object]) -> dict[str, str]:
    """The search kinds' categories as upstream's settings state them.

    An empty list is upstream's "leave blank to disable"; a field not sent,
    or not a list of numbers, leaves the kind's default.
    """

    configured: dict[str, str] = {}
    for configuration_field, upstream_field in SURFACE_CATEGORY_FIELDS[surface].items():
        if upstream_field is None:
            configured[configuration_field] = NO_CATEGORIES
            continue
        value = fields.get(upstream_field)
        if not isinstance(value, list):
            continue
        categories = [
            category
            for category in cast("list[object]", value)
            if isinstance(category, int) and not isinstance(category, bool) and category > 0
        ]
        if len(categories) != len(cast("list[object]", value)):
            continue
        if configuration_field == AUDIOBOOK_CATEGORIES:
            categories = [category for category in categories if category not in BOOK_CATEGORIES]
        configured[configuration_field] = (
            ",".join(str(category) for category in dict.fromkeys(categories)) or NO_CATEGORIES
        )
    return configured


def _enabled(document: Mapping[str, Any]) -> bool:
    """An upstream definition with every capability switched off is disabled."""

    return any(bool(document.get(flag, False)) for flag in ENABLE_FLAGS)


def _without_secret(document: Mapping[str, Any]) -> dict[str, Any]:
    stripped = dict(document)
    fields = document.get(schema.FIELDS)
    if isinstance(fields, list):
        stripped[schema.FIELDS] = [_hidden(field) for field in cast("list[object]", fields)]
    return stripped


def _hidden(field: object) -> Any:
    """One upstream field, with the secret's value dropped but its shape kept."""

    if not isinstance(field, Mapping):
        return field
    entry = cast(Mapping[str, Any], field)
    if entry.get(schema.NAME) != API_KEY_FIELD:
        return dict(entry)
    return {key: value for key, value in entry.items() if key != schema.VALUE}


def _field_values(fields: object) -> dict[str, object]:
    """The named values of an upstream field list, ignoring malformed entries."""

    values: dict[str, object] = {}
    if not isinstance(fields, list):
        return values
    for field in cast("list[object]", fields):
        if not isinstance(field, Mapping):
            continue
        entry = cast(Mapping[str, object], field)
        name = entry.get(schema.NAME)
        if isinstance(name, str):
            values[name] = entry.get(schema.VALUE)
    return values


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UpstreamError(f"{field} is required", property_name=field)
    return value


def _rejected(error: ProvisioningError, command: IndexerRequest) -> UpstreamError:
    if isinstance(error, NameInUse):
        # Upstream's own wording for its provider uniqueness rule.
        return UpstreamError(
            "Should be unique",
            property_name=NAME_PROPERTY,
            code="PredicateValidator",
            attempted=command.name,
        )
    return UpstreamError(error.message, property_name=error.property_name)


def _remote_id(request: Request) -> int:
    try:
        return int(request.path_params["remote_id"])
    except (KeyError, TypeError, ValueError):
        # No captured exchange asks for a non-integer id; upstream would most
        # likely route it to a 404. Another guess to settle on re-capture.
        raise UpstreamError("invalid indexer id") from None


def routes(provisioning: Provisioning, authenticate: Authenticate) -> list[Route]:
    """Every compatibility surface's indexer resources, on its own path prefix."""

    built: list[Route] = []
    for surface in schema.surfaces():
        built.extend(_surface_routes(surface, provisioning, authenticate))
    return built


def _surface_routes(
    surface: str, provisioning: Provisioning, authenticate: Authenticate
) -> list[Route]:
    def guarded(handler: Handler) -> Callable[[Request], Any]:
        async def endpoint(request: Request) -> Response:
            document = await read_document(request) if request.method in BODY_METHODS else {}
            indexers = provisioning(request, surface)
            # Provisioning probes indexers over the network and writes SQLite,
            # both synchronously; the host's event loop must not be the thread
            # that waits for them.
            return await run_in_threadpool(handler, request, document, indexers)

        # Authentication runs before the body is read, so a wrong key on a
        # malformed request is still the bare 401 upstream answers with.
        return kernel_guarded(authenticate, endpoint)

    def describe(_r: Request, _d: Mapping[str, Any], _i: IndexerProvisioning) -> Response:
        return answer(surface, list(schema.entries(surface)))

    def test(_r: Request, document: Mapping[str, Any], indexers: IndexerProvisioning) -> Response:
        command = _translate(surface, document)
        identifier = document.get("id")
        try:
            # Upstream's test skips its full validator but not the shared one,
            # so a taken name is refused here too; its own id is not a clash.
            indexers.check_name(
                command.name,
                remote_id=identifier
                if isinstance(identifier, int) and not isinstance(identifier, bool)
                else None,
            )
            indexers.test(command.plugin_id, command.configuration)
        except ProvisioningError as error:
            raise _rejected(error, command) from None
        return answer(surface, {})

    def index(_r: Request, _d: Mapping[str, Any], indexers: IndexerProvisioning) -> Response:
        return answer(surface, [_render(surface, resource) for resource in indexers.list()])

    def read(request: Request, _d: Mapping[str, Any], indexers: IndexerProvisioning) -> Response:
        try:
            resource = indexers.get(_remote_id(request))
        except LookupError:
            return answer(surface, {"message": "NotFound"}, 404)
        return answer(surface, _render(surface, resource))

    def create(
        request: Request, document: Mapping[str, Any], indexers: IndexerProvisioning
    ) -> Response:
        command = _translate(surface, document)
        try:
            resource = indexers.provision(command, validate=not _forced(request))
        except ProvisioningError as error:
            raise _rejected(error, command) from None
        return answer(
            surface,
            schema.render(surface, resource.remote_id, document),
            201,
            _location(request, prefix, resource.remote_id),
        )

    def update(
        request: Request, document: Mapping[str, Any], indexers: IndexerProvisioning
    ) -> Response:
        remote_id = _remote_id(request)
        command = _translate(surface, document)
        try:
            indexers.update(remote_id, command, validate=not _forced(request))
        except LookupError:
            return answer(surface, {"message": "NotFound"}, 404)
        except ProvisioningError as error:
            raise _rejected(error, command) from None
        return answer(
            surface,
            schema.render(surface, remote_id, document),
            202,
            _location(request, prefix, remote_id),
        )

    def remove(request: Request, _d: Mapping[str, Any], indexers: IndexerProvisioning) -> Response:
        # Upstream answers a repeated delete the same way as the first one.
        with suppress(LookupError):
            indexers.remove(_remote_id(request))
        return answer(surface, {})

    prefix = f"{api_root(surface)}/indexer"
    return [
        Route(f"{prefix}/schema", guarded(describe), methods=["GET"]),
        Route(f"{prefix}/test", guarded(test), methods=["POST"]),
        Route(prefix, guarded(index), methods=["GET"]),
        Route(prefix, guarded(create), methods=["POST"]),
        Route(f"{prefix}/{{remote_id}}", guarded(read), methods=["GET"]),
        Route(f"{prefix}/{{remote_id}}", guarded(update), methods=["PUT"]),
        Route(f"{prefix}/{{remote_id}}", guarded(remove), methods=["DELETE"]),
    ]


def _render(surface: str, resource: ProvisionedIndexer) -> dict[str, Any]:
    """A stored resource, with its secret put back from the instance it provisioned."""

    document = cast("dict[str, Any]", json.loads(resource.document))
    secret = resource.configuration.get(API_KEY_CONFIGURATION)
    if secret is not None:
        document[schema.FIELDS] = [
            {**field, schema.VALUE: secret}
            if field.get(schema.NAME) == API_KEY_FIELD
            else dict(field)
            for field in cast("list[Mapping[str, Any]]", document.get(schema.FIELDS, []))
        ]
    return schema.render(surface, resource.remote_id, document)


def _forced(request: Request) -> bool:
    return request.query_params.get("forceSave") == "true"


def _location(request: Request, prefix: str, remote_id: int) -> str:
    return str(request.url.replace(query="", path=f"{prefix}/{remote_id}"))
