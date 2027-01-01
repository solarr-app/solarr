"""The native surface the web client generates from is a declared contract.

ADR-0030 Decision 3 makes OpenAPI the frontend contract. That is only true if
the schema says something: an operation answering a bare object teaches the
generated client nothing, and the browser is left probing ``unknown`` and
substituting blanks for fields the host quietly stopped sending.

These tests assert the declared schema and complete wire field sets. Joined
identity values and orphan history are exercised in the readmodel page tests.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient

from solarr.api.acquisitions.payloads import acquisition_payload
from solarr.api.app import create_app
from solarr.changefeed import ChangeScope
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine, migrate

HEADERS = {"X-Api-Key": "api-secret"}

MOVIE: dict[str, Any] = {
    "key": "blade-runner",
    "title": "Blade Runner",
    "year": 1982,
    "editions": [{"key": "default", "aliases": [], "is_default": True}],
}


def _client_operations() -> set[str]:
    """Read actual SDK imports so newly used operations join the contract gate."""

    frontend = Path(__file__).parents[1] / "frontend" / "src"
    operations: set[str] = set()
    pattern = re.compile(
        r"import\s*\{([^}]+)\}\s*from\s*['\"][^'\"]*generated/sdk\.gen['\"]",
        re.DOTALL,
    )
    for source in frontend.rglob("*.ts*"):
        if "generated" in source.parts:
            continue
        for block in pattern.findall(source.read_text()):
            operations.update(
                item.strip().split()[0]
                for item in block.split(",")
                if item.strip() and not item.strip().startswith("type ")
            )
    assert operations, "no generated SDK imports found"
    return operations


#: The two operations whose success is an image rather than a document
#: (ADR-0038). They are the only native routes exempt from the named-component
#: rule above, and they are named here so the exemption is a decision rather
#: than an operation that quietly stopped declaring a schema.
CLIENT_IMAGE_OPERATIONS = ("readMetadataPoster", "readTargetPoster")
REQUEST_IMAGE_OPERATIONS = (
    "readRequestablePoster",
    "readRequestableBackdrop",
    "readRequestablePersonImage",
)


def _document(tmp_path: Path) -> dict[str, Any]:
    app = create_app(tmp_path / "openapi.db", "api-secret")
    return app.openapi()


def _responses(document: dict[str, Any], operation_id: str) -> dict[str, Any]:
    for methods in document["paths"].values():
        for operation in methods.values():
            if operation.get("operationId") == operation_id:
                responses: dict[str, Any] = operation["responses"]
                return responses
    raise AssertionError(f"{operation_id} is not on the native surface")


def _content(document: dict[str, Any], operation_id: str) -> dict[str, Any]:
    responses = _responses(document, operation_id)
    codes = [code for code in responses if code.startswith("2")]
    assert len(codes) == 1, f"{operation_id} declares {codes}"
    content: dict[str, Any] = responses[codes[0]]["content"]
    return content


def _success_schema(document: dict[str, Any], operation_id: str) -> dict[str, Any]:
    schema: dict[str, Any] = _content(document, operation_id)["application/json"]["schema"]
    return schema


def _referenced(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The component one response schema names, list responses included."""

    if schema.get("type") == "array":
        return _referenced(document, schema["items"])
    reference: str = schema["$ref"]
    prefix = "#/components/schemas/"
    assert reference.startswith(prefix), reference
    return document["components"]["schemas"][reference.removeprefix(prefix)]


def _assert_typed(
    document: dict[str, Any], schema: dict[str, Any], path: str, visited: set[str]
) -> None:
    if "$ref" in schema:
        reference: str = schema["$ref"]
        if reference not in visited:
            visited.add(reference)
            _assert_typed(document, _referenced(document, schema), reference, visited)
        return
    for union in ("anyOf", "oneOf", "allOf"):
        if union in schema:
            for index, member in enumerate(schema[union]):
                _assert_typed(document, member, f"{path}.{union}[{index}]", visited)
            return
    assert schema.get("type") or "enum" in schema or "const" in schema, path
    if schema.get("type") == "array":
        _assert_typed(document, schema.get("items", {}), f"{path}[]", visited)
    elif schema.get("type") == "object":
        properties = schema.get("properties", {})
        for name, declared in properties.items():
            _assert_typed(document, declared, f"{path}.{name}", visited)
        additional = schema.get("additionalProperties", False)
        # Two documents are intentionally opaque to OpenAPI: the exported upstream
        # format (ExportedFormatResponse), whose protocol shape has compatibility
        # owners, and a plugin's configuration, which is itself a JSON Schema
        # document typed by that standard (ADR-0065).
        if path in (
            "#/components/schemas/ExportedFormatResponse.document",
            "#/components/schemas/PluginManifestResponse.configuration_schema",
        ):
            assert additional is True
            return
        assert additional is not True, path
        if isinstance(additional, dict):
            _assert_typed(document, cast("dict[str, Any]", additional), f"{path}.*", visited)
        else:
            assert properties, path


def test_every_operation_the_client_calls_answers_a_named_component(tmp_path: Path) -> None:
    document = _document(tmp_path)
    visited: set[str] = set()
    for operation_id in _client_operations() - {"readChangeFeed"}:
        schema = _success_schema(document, operation_id)
        component = _referenced(document, schema)
        assert component.get("type") == "object", operation_id
        assert component.get("properties"), operation_id
        assert component.get("additionalProperties") is not True, operation_id
        _assert_typed(document, schema, operation_id, visited)
        if operation_id in {"readLibrary", "readQueue", "readHistory", "readWanted"}:
            assert set(component["properties"]) == {"items", "page", "page_size", "pages", "total"}
            assert component["properties"]["items"]["type"] == "array"


def _operations(document: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (method.upper(), path): operation
        for path, methods in document["paths"].items()
        for method, operation in methods.items()
    }


def test_every_native_document_answer_is_a_named_component(tmp_path: Path) -> None:
    """Generated clients get a type for every JSON success, not only the
    web client's; text, event-stream and image successes are not documents."""

    document = _document(tmp_path)
    visited: set[str] = set()
    checked = 0
    for (method, path), operation in _operations(document).items():
        for code, response in operation["responses"].items():
            json_body = response.get("content", {}).get("application/json")
            if not code.startswith("2") or json_body is None:
                continue
            schema = json_body["schema"]
            assert "$ref" in schema or "$ref" in schema.get("items", {}), (method, path)
            _assert_typed(document, schema, f"{method} {path}", visited)
            checked += 1
    assert checked > 150


def test_the_api_key_and_session_are_security_schemes(tmp_path: Path) -> None:
    document = _document(tmp_path)
    schemes = document["components"]["securitySchemes"]
    assert {name: (scheme["in"], scheme["name"]) for name, scheme in schemes.items()} == {
        "ApiKey": ("header", "X-Api-Key"),
        "Session": ("cookie", "solarr_session"),
    }
    operations = _operations(document)
    assert not [
        key
        for key, operation in operations.items()
        if any(parameter["name"] == "X-Api-Key" for parameter in operation.get("parameters", []))
    ]
    either: list[dict[str, list[str]]] = [{"ApiKey": []}, {"Session": []}]
    assert operations[("GET", "/api/v1/movies")]["security"] == either
    # Open to a caller with neither: the session read, the first account.
    assert operations[("GET", "/api/v1/session")]["security"] == [{}, *either]
    assert operations[("POST", "/api/v1/users")]["security"] == [{}, *either]
    # Signing in is how a credential is obtained.
    assert "security" not in operations[("POST", "/api/v1/session")]


def test_the_refusals_a_route_raises_are_declared(tmp_path: Path) -> None:
    document = _document(tmp_path)
    operations = _operations(document)

    def declared(method: str, path: str) -> set[str]:
        return {code for code in operations[(method, path)]["responses"] if code[0] in "45"}

    # Unknown title through problem(LookupError); credential and permission.
    assert declared("GET", "/api/v1/series/{key}") >= {"401", "403", "404"}
    # A duplicate key (FileExistsError) is a conflict; a body has a size limit.
    assert declared("POST", "/api/v1/movies") >= {"401", "403", "404", "409", "413", "422"}
    # The sign-in route raises 401 itself and takes no credential.
    assert declared("POST", "/api/v1/session") >= {"401", "413"}
    assert "403" not in declared("POST", "/api/v1/session")
    problem = {"$ref": "#/components/schemas/Problem"}
    responses = operations[("GET", "/api/v1/series/{key}")]["responses"]
    assert responses["404"]["content"]["application/json"]["schema"] == problem
    # The host's answers match what is declared.
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        missing = client.get("/api/v1/series/nothing", headers=HEADERS)
        assert missing.status_code == 404
        assert set(missing.json()) == {"detail"}
        assert client.get("/api/v1/series/nothing").status_code == 401
        client.post("/api/v1/movies", headers=HEADERS, json=MOVIE)
        assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 409


def test_refusals_raised_through_route_helpers_are_declared(tmp_path: Path) -> None:
    """A status a route helper raises for the endpoint is the endpoint's refusal.

    Module helpers (``_search_terminal``) and ``build_router`` closures
    (``throttled``, ``manual_import_folder_problem``) are both followed.
    """

    operations = _operations(_document(tmp_path))

    def declared(method: str, path: str) -> set[str]:
        return set(operations[(method, path)]["responses"])

    assert {"409", "504"} <= declared("POST", "/api/v1/acquisitions")
    assert "429" in declared("POST", "/api/v1/session")
    assert "404" in declared("GET", "/api/v1/manual-import")


def test_a_refusal_detail_is_a_sentence_or_a_coded_object(tmp_path: Path) -> None:
    document = _document(tmp_path)
    schemas = document["components"]["schemas"]
    detail = schemas["Problem"]["properties"]["detail"]
    assert detail["anyOf"] == [
        {"type": "string"},
        {"$ref": "#/components/schemas/CodedProblemDetail"},
    ]
    assert schemas["CodedProblemDetail"]["required"] == ["code"]
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        tag = client.post("/api/v1/tags", headers=HEADERS, json={"label": "kept"}).json()
        client.post("/api/v1/movies", headers=HEADERS, json=MOVIE)
        assigned = client.put(
            "/api/v1/library/movie/blade-runner/tags",
            headers=HEADERS,
            json={"tag_ids": [tag["id"]]},
        )
        assert assigned.status_code == 200, assigned.text
        refused = client.delete(f"/api/v1/tags/{tag['id']}", headers=HEADERS)
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "tag_referenced"


def test_every_credentialed_operation_has_its_refusals_declared(tmp_path: Path) -> None:
    """Each secured operation was matched to its route: none is left undeclared."""

    unmatched = [
        key
        for key, operation in _operations(_document(tmp_path)).items()
        if operation.get("security")
        and {} not in operation["security"]
        and "401" not in operation["responses"]
    ]
    assert unmatched == []


def test_an_acquisition_read_answers_the_record_without_unjoined_names(tmp_path: Path) -> None:
    """``title`` and ``item_labels`` are the queue's joins; the bare read leaves them out."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        stored = AcquisitionStore(engine).add(
            AcquisitionRecord(
                "",
                LibraryTarget("movie", "blade-runner"),
                ("default",),
                AcquisitionState.FAILED,
                "q",
                "nothing found",
            ),
            None,
        )
    finally:
        engine.dispose()
    with TestClient(create_app(database, "api-secret")) as client:
        listed = client.get("/api/v1/acquisitions", headers=HEADERS).json()
        one = client.get(f"/api/v1/acquisitions/{stored.id}", headers=HEADERS).json()
    # The list leaves each acquisition's rejections to its own read.
    assert listed == [{key: value for key, value in one.items() if key != "rejections"}]
    assert set(one) == set(acquisition_payload(stored))
    assert "title" not in one and "item_labels" not in one


def test_the_change_feed_declares_the_event_it_streams(tmp_path: Path) -> None:
    """The one operation whose success is a stream rather than a document.

    It is held to the same rule: a named component with named properties, so
    the browser reads a checked notice instead of probing an opaque string. The
    scope vocabulary is asserted with it, because the client keys its cache on
    exactly these words and a renamed scope is a silently dead invalidation.
    """

    document = _document(tmp_path)
    operation = document["paths"]["/api/v1/events"]["get"]
    assert operation["operationId"] == "readChangeFeed"
    content = operation["responses"]["200"]["content"]["text/event-stream"]
    component = _referenced(document, content["itemSchema"]["properties"]["data"]["contentSchema"])
    assert component["type"] == "object"
    assert set(component["properties"]) == {"seq", "scope", "owner", "key"}
    assert component["required"] == ["seq", "scope", "owner", "key"]
    assert {scope.value for scope in ChangeScope} == {
        "queue",
        "history",
        "overview",
        "library",
        "calendar",
        "target",
        "activity",
        "media-kinds",
        "requests",
    }


def test_a_declared_response_still_carries_every_field_it_did(tmp_path: Path) -> None:
    """The models describe the existing wire; they do not narrow it.

    Declaring a response model makes FastAPI validate and re-serialise the
    projection, which would silently drop any field the model forgot. The CLI,
    the importers and third-party clients read these documents, so the fields
    are asserted here rather than trusted.
    """

    app = create_app(tmp_path / "library.db", "api-secret")

    with TestClient(app) as client:
        assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 200
        started = client.post(
            "/api/v1/acquisitions",
            headers=HEADERS,
            json={"target": "movie/blade-runner", "items": ["default"]},
        )
        assert (
            client.post(
                "/api/v1/quality-profiles",
                headers=HEADERS,
                json={"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
            ).status_code
            == 201
        )
        target = client.get("/api/v1/library/movie/blade-runner", headers=HEADERS)
        library = client.get("/api/v1/library", headers=HEADERS)
        folders = client.get("/api/v1/root-folders", headers=HEADERS)
        profiles = client.get("/api/v1/quality-profiles", headers=HEADERS)

    assert set(started.json()) == {
        "id",
        "target",
        "owner",
        "key",
        "items",
        "state",
        "profile",
        "quality",
        "format_score",
        "matched_formats",
        "query",
        "message",
        "release",
        "indexer",
        "download_client",
        "rejections",
        "files",
        "title",
        "item_labels",
        "item_summary",
        "import_failures",
        "superseded_by",
        "superseded_at",
        "superseded_reason",
    }
    assert started.json()["item_labels"] == []
    assert set(target.json()) == {
        "target",
        "owner",
        "key",
        "kind",
        "title",
        "sort_title",
        "year",
        "monitored",
        "details",
        "assigned_profile",
        "effective_profile",
        "item_count",
        "file_count",
        "missing_count",
        "tag_ids",
        "poster",
        "metadata",
        "release",
        "aired",
        "availability",
        "numbering",
        "future_items",
        "items",
    }
    assert set(target.json()["items"][0]) == {
        "key",
        "label",
        "name",
        "ordering",
        "dated",
        "group",
        "monitored",
        "file",
        "unreleased",
        "wanted_reason",
        "acquisition",
    }
    assert set(library.json()["items"][0]) == {
        "target",
        "owner",
        "key",
        "kind",
        "title",
        "sort_title",
        "year",
        "monitored",
        "item_count",
        "file_count",
        "missing_count",
        "tag_ids",
        "poster",
        "details",
        "size_on_disk",
        "quality_profile",
        "status",
        "network",
        "release",
        "last_aired",
        "rating",
        "author",
        "narrator",
        "runtime_minutes",
    }
    assert folders.json() == []
    assert set(profiles.json()[0]) == {
        "id",
        "key",
        "name",
        "domain",
        "groups",
        "language",
        "format_scores",
        "min_format_score",
        "cutoff",
        "cutoff_format_score",
        "upgrade_allowed",
        "min_upgrade_format_score",
    }


def test_the_poster_routes_declare_the_image_they_answer(tmp_path: Path) -> None:
    """An image route must not appear as an untyped JSON body.

    These two are the whole of the exemption from
    ``test_every_operation_the_client_calls_answers_a_named_component``: they
    answer bytes, so there is no component to name. What the contract has to
    say instead is that the success is an image — otherwise the generated
    client would be handed an empty ``application/json`` schema, which is
    exactly the untyped ``unknown`` these tests exist to keep off the surface.
    """

    document = _document(tmp_path)

    for operation_id in CLIENT_IMAGE_OPERATIONS:
        content = _content(document, operation_id)
        assert "application/json" not in content, operation_id
        assert set(content) == {"image/*"}, operation_id
        # Absence and a failed provider request remain distinct response statuses.
        assert {"200", "404", "502"} <= set(_responses(document, operation_id)), operation_id
    for operation_id in REQUEST_IMAGE_OPERATIONS:
        content = _content(document, operation_id)
        assert "application/json" not in content, operation_id
        assert set(content) == {"image/*"}, operation_id
        assert {"200", "404", "503"} <= set(_responses(document, operation_id)), operation_id
