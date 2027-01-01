"""The CLI stays in step with the host's routes (docs/development.md).

Every native route is either a table command, a hand-written command or deliberately
without one. A new route fails here until a person chooses, which is what the written
rule alone could not make happen.

``HAND_WRITTEN`` is a person's word, checked only for naming real routes: deleting a
hand-written command leaves this green, and its own tests are what notice.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import attrs
import pytest

import solarr
from solarr import cli
from solarr.accounts.service import username_key
from solarr.api.app import create_app
from solarr.library.media_types import BUILTIN_OWNERS
from solarr.policy.formats import SpecificationKind
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, VIDEO_DOMAIN
from solarr.queue import AcquisitionState
from solarr_cli import server
from solarr_cli.bodies import SPECIFICATION_KINDS
from solarr_cli.commands import COMMANDS, HttpCommand, request_for
from solarr_cli.parser import (
    INTERPRETATION_SHAPES,
    MODIFIERS,
    QUALITY_DOMAINS,
    SOURCES,
    build_parser,
)
from solarr_parser import InterpretationShape, Modifier, Source

_METHODS = frozenset({"get", "post", "put", "patch", "delete"})
Route = tuple[str, str]


def _routes(*lines: str) -> frozenset[Route]:
    return frozenset(cast(Route, tuple(line.split(" ", 1))) for line in lines)


#: Commands in ``solarr.cli`` with logic the table does not express.
HAND_WRITTEN = _routes(
    "GET /api/v1/acquisition-history",
    "GET /api/v1/acquisitions",
    "GET /api/v1/acquisitions/{acquisition_id}",
    "GET /api/v1/acquisitions/{acquisition_id}/history",
    "GET /api/v1/custom-formats",
    "GET /api/v1/custom-formats/{key}",
    "GET /api/v1/cutoff-unmet",
    "GET /api/v1/download-clients",
    "GET /api/v1/download-clients/{key}",
    "GET /api/v1/indexers",
    "GET /api/v1/indexers/{key}",
    "GET /api/v1/media-servers",
    "GET /api/v1/media-servers/{key}",
    "GET /api/v1/metadata-providers",
    "GET /api/v1/metadata-providers/{key}",
    "GET /api/v1/movies",
    "GET /api/v1/movies/{key}",
    "GET /api/v1/notifiers",
    "GET /api/v1/notifiers/{key}",
    "GET /api/v1/plugins",
    "GET /api/v1/quality-definitions",
    "GET /api/v1/quality-profile-assignments/{owner}/{key}",
    "GET /api/v1/quality-profiles",
    "GET /api/v1/quality-profiles/{key}",
    "GET /api/v1/requests/defaults",
    "GET /api/v1/root-folders",
    "GET /api/v1/root-folders/{path}",
    "GET /api/v1/series",
    "GET /api/v1/series/{key}",
    "GET /api/v1/users",
    "GET /api/v1/users/external-sign-in",
    "GET /api/v1/users/import-candidates",
    "GET /api/v1/users/import-sources",
    "POST /api/v1/acquisitions",
    "POST /api/v1/acquisitions/{acquisition_id}/import",
    "POST /api/v1/custom-formats",
    "POST /api/v1/download-clients",
    "POST /api/v1/download-clients/test",
    "POST /api/v1/indexers",
    "POST /api/v1/indexers/test",
    "POST /api/v1/media-servers",
    "POST /api/v1/media-servers/test",
    "POST /api/v1/metadata-providers",
    "POST /api/v1/metadata-providers/test",
    "POST /api/v1/movies",
    "POST /api/v1/notifiers",
    "POST /api/v1/notifiers/test",
    "POST /api/v1/quality-profiles",
    "POST /api/v1/resolve",
    "POST /api/v1/resolve-path",
    "POST /api/v1/root-folders",
    "POST /api/v1/series",
    "POST /api/v1/upgrades",
    "POST /api/v1/users",
    "POST /api/v1/users/bulk-requests",
    "POST /api/v1/users/import",
    "POST /api/v1/users/{user_id}/link",
    "POST /api/v1/users/{user_id}/unlink",
    "PUT /api/v1/custom-formats/{key}",
    "PUT /api/v1/download-clients/{key}",
    "PUT /api/v1/indexers/{key}",
    "PUT /api/v1/media-servers/{key}",
    "PUT /api/v1/metadata-providers/{key}",
    "PUT /api/v1/movies/{key}",
    "PUT /api/v1/notifiers/{key}",
    "PUT /api/v1/quality-profile-assignments",
    "PUT /api/v1/quality-profiles/{key}",
    "PUT /api/v1/requests/default-allowances",
    "PUT /api/v1/requests/defaults",
    "PUT /api/v1/root-folders/{path}",
    "PUT /api/v1/series/{key}",
    "PUT /api/v1/users/external-sign-in",
    "PUT /api/v1/users/{user_id}",
    "DELETE /api/v1/custom-formats/{key}",
    "DELETE /api/v1/download-clients/{key}",
    "DELETE /api/v1/indexers/{key}",
    "DELETE /api/v1/media-servers/{key}",
    "DELETE /api/v1/metadata-providers/{key}",
    "DELETE /api/v1/movies/{key}",
    "DELETE /api/v1/notifiers/{key}",
    "DELETE /api/v1/quality-profiles/{key}",
    "DELETE /api/v1/root-folders/{path}",
    "DELETE /api/v1/series/{key}",
    "DELETE /api/v1/users/{user_id}",
)

#: Serving one client's rendering, a browser's session or a liveness probe, which
#: ``status`` and ``health`` answer better from a shell. ``events`` says only which of a
#: browser's caches went stale, and ``acquisition watch`` follows an entry from a shell.
#: The API key's routes print a credential to a shell that already holds it, or replace
#: the one that shell and every connected app runs with, so they stay in Settings > General.
#: Asking for titles and following one's requests need a signed-in Requester, which
#: the CLI's API key is not. Reading ``/api/v1/requests/enabled`` is for Settings >
#: General; from a shell ``request enable`` and ``request disable`` print the state
#: and ``request list`` / ``request defaults`` say when requests are off. Quick Connect
#: initiation and polling are browser sign-in steps, like ``POST /api/v1/session``.
#: ``POST /api/v1/library/resolve/batch`` is a bounded UI batch overlay for Discover
#: result grids; shells resolve one identifier at a time with ``library resolve``.
NO_COMMAND = _routes(
    "GET /api/v1/activity",
    "GET /api/v1/events",
    "GET /api/v1/filesystem/directories",
    "GET /api/v1/health",
    "GET /api/v1/library/fields",
    "GET /api/v1/library/{owner}/{key}/descriptions",
    "GET /api/v1/library/{owner}/{key}/items/{item}/image",
    "GET /api/v1/library/{owner}/{key}/poster",
    "GET /api/v1/metadata/{namespace}/{identifier}/poster",
    "GET /api/v1/requests/calendar",
    "GET /api/v1/requests/discover",
    "GET /api/v1/requests/enabled",
    "GET /api/v1/requests/mine",
    "GET /api/v1/requests/remaining",
    "GET /api/v1/requests/search",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}/explore",
    "GET /api/v1/requests/people/{namespace}/{value}",
    "GET /api/v1/requests/people/{namespace}/{value}/image",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image",
    "GET /api/v1/requests/titles/{kind}/{namespace}/{value}/poster",
    "GET /api/v1/session",
    "POST /api/v1/session/quick-connect",
    "POST /api/v1/session/quick-connect/poll",
    "GET /api/v1/session/preferences",
    "GET /api/v1/settings/api-key",
    "PATCH /api/v1/session/preferences",
    "POST /api/v1/library/resolve/batch",
    "POST /api/v1/requests",
    "POST /api/v1/session",
    "POST /api/v1/settings/api-key/regenerate",
    "PUT /api/v1/session/password",
    "DELETE /api/v1/session",
)


def _openapi_routes(tmp_path: Path) -> frozenset[Route]:
    document = create_app(tmp_path / "library.db", "key").openapi()
    return frozenset(
        (method.upper(), path)
        for path, operations in document["paths"].items()
        if path.startswith("/api/v1/")
        for method in operations
        if method in _METHODS
    )


#: The segments of a route one argument fills, when it is not just its own.
_SEGMENTS = {"target": ("owner", "key"), "item": ("owner", "key", "item")}


def _table_routes() -> frozenset[Route]:
    return frozenset((command.method, command.route) for command in COMMANDS)


def test_every_route_has_a_command_or_a_stated_reason(tmp_path: Path) -> None:
    covered = _table_routes() | HAND_WRITTEN | NO_COMMAND
    uncovered = sorted(_openapi_routes(tmp_path) - covered)
    assert not uncovered, (
        "these routes have no solarr command: add one, or list them with a reason, under "
        f"docs/development.md#keep-the-cli-in-step-with-the-api: {uncovered}"
    )


def test_the_lists_name_only_routes_that_exist_and_each_route_once(tmp_path: Path) -> None:
    real = _openapi_routes(tmp_path)
    lists = {
        "table": _table_routes(),
        "HAND_WRITTEN": HAND_WRITTEN,
        "NO_COMMAND": NO_COMMAND,
    }
    for name, routes in lists.items():
        assert not sorted(routes - real), f"{name} names a route the host does not have"
    names = list(lists)
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            assert not sorted(lists[first] & lists[second]), f"in both {first} and {second}"


@pytest.fixture(scope="module")
def application_parser() -> argparse.ArgumentParser:
    return build_parser(cli.HOST)


@pytest.fixture(scope="module")
def standalone_parser() -> argparse.ArgumentParser:
    return build_parser(None)


@pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command.words))
def test_table_command_contract(
    command: HttpCommand,
    application_parser: argparse.ArgumentParser,
    standalone_parser: argparse.ArgumentParser,
    capsys: pytest.CaptureFixture[str],
    subtests: pytest.Subtests,
) -> None:
    with subtests.test("route arguments"):
        _check_arguments(command)
    with subtests.test("rendered help"):
        # Compare one rendering through the real entry point, which builds
        # the same command tree afresh on every invocation.
        with pytest.raises(SystemExit) as finished:
            application_parser.parse_args([*command.words, "--help"])
        assert finished.value.code == 0
        help_text = capsys.readouterr().out
        if command is COMMANDS[0]:
            assert help_text == _help(capsys, *command.words)
        shown = " ".join(help_text.split())
        for argument in command.arguments:
            assert " ".join(argument.help.split()) in shown
    with subtests.test("request model"):
        _check_body(command, standalone_parser)


def _check_arguments(command: HttpCommand) -> None:
    assert command.help.strip()
    assert all(argument.help.strip() for argument in command.arguments)
    placeholders = set(re.findall(r"{(\w+)}", command.route))
    assert placeholders == {
        name
        for argument in command.arguments
        if argument.where in ("path", "target", "item")
        for name in _SEGMENTS.get(argument.where, (argument.wire or argument.dest,))
    }
    # These name the parsed invocation itself, so an argument cannot reuse them.
    reserved = {"kind", "action", "server", "database", "output"}
    assert not reserved & {argument.dest for argument in command.arguments}


def _help(capsys: pytest.CaptureFixture[str], *words: str) -> str:
    with pytest.raises(SystemExit) as finished:
        cli.main([*words, "--help"])
    assert finished.value.code == 0
    return capsys.readouterr().out


def _undescribed(parser: argparse.ArgumentParser, *words: str) -> Iterator[str]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            described = {row.dest for row in action._choices_actions}
            for name, child in action.choices.items():
                if name not in described:
                    yield " ".join((*words, name))
                yield from _undescribed(child, *words, name)
        elif not isinstance(action, argparse._HelpAction) and not action.help:
            yield " ".join((*words, action.dest))


def test_every_command_and_argument_says_what_it_is() -> None:
    assert list(_undescribed(build_parser(cli.HOST))) == []


def test_a_specification_names_every_kind_it_can_be(capsys: pytest.CaptureFixture[str]) -> None:
    # argparse may wrap at a hyphen.
    shown = " ".join(_help(capsys, "custom-format", "add").split()).replace("- ", "-")
    assert [kind.value for kind in SpecificationKind if f"{kind.value}," not in shown] == []


_DOCUMENT = json.loads((Path(solarr.__file__).with_name("openapi.json")).read_text())
_SHAPED_INVOCATIONS: dict[tuple[str, ...], tuple[str, ...]] = {
    ("download-transfer", "remove"): ("client:handle",),
    ("library", "monitoring"): ("tv/title", "--monitor-item", "s01e01"),
    ("library", "bulk-edit"): ("--target", "tv/title", "--clear-profile"),
    ("library", "clear-tags"): ("tv/title",),
    ("file-organization", "preview"): ("tv/title",),
    ("naming", "preview"): ("movie", "--value", "field=value"),
    ("naming", "set"): ("movie", "--value", "field=value"),
    ("media-kind", "enable"): ("audiobook",),
    ("media-kind", "disable"): ("audiobook",),
    ("request", "enable"): (),
    ("request", "disable"): (),
    ("cleanup", "exclude"): ("tv/title",),
    ("cleanup", "include"): ("tv/title",),
    ("series", "set-aliases"): ("title", "--alias", "2=Second Arc"),
    ("series", "set-scene-numbers"): ("title", "--scene", "s01e14=2x1@14"),
}


def _composes_a_body(command: HttpCommand) -> bool:
    """A body this command writes itself, rather than a document the caller supplies."""

    wheres = {argument.where for argument in command.arguments}
    return "file" not in wheres and ("body" in wheres or command.shape is not None)


def _fields(model: type[object]) -> set[str]:
    # The generator appends an underscore to a name Python keeps, such as ``input``.
    return {
        field.name.rstrip("_")
        for field in attrs.fields(cast(Any, model))
        if field.name != "additional_properties"
    }


def _check_body(command: HttpCommand, parser: argparse.ArgumentParser) -> None:
    if not _composes_a_body(command):
        assert command.model is None
        return
    assert command.model is not None
    operation = _DOCUMENT["paths"][command.route][command.method.lower()]
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert command.model.__name__ == schema["$ref"].rsplit("/", 1)[1]

    if command.shape is None:
        written = {
            argument.wire or argument.dest
            for argument in command.arguments
            if argument.where == "body"
        }
    else:
        arguments = parser.parse_args([*command.words, *_SHAPED_INVOCATIONS[command.words]])
        body = request_for(command, arguments)[1]
        assert isinstance(body, dict)
        written = set(cast("dict[str, object]", body))
    assert written and written <= _fields(command.model)


def _schema(reference: dict[str, Any]) -> dict[str, Any]:
    """The object a schema names, through a reference, a list or an optional."""

    if "$ref" in reference:
        return _schema(_DOCUMENT["components"]["schemas"][reference["$ref"].rsplit("/", 1)[1]])
    if "items" in reference and reference.get("type") == "array":
        return _schema(reference["items"])
    for option in reference.get("anyOf", ()):
        if option.get("type") != "null":
            return _schema(option)
    return reference


@pytest.mark.parametrize(
    "command",
    [command for command in COMMANDS if command.columns is not None],
    ids=lambda command: " ".join(command.words),
)
def test_a_chosen_column_is_a_field_the_route_answers_with(command: HttpCommand) -> None:
    assert command.columns is not None
    answered = _DOCUMENT["paths"][command.route][command.method.lower()]["responses"]["200"]
    schema = answered["content"]["application/json"]["schema"]
    row = _schema(schema)
    if "array" not in str(schema.get("type")):
        row = _schema(row["properties"][command.columns.rows])
    for column in command.columns.columns:
        found = row
        for name in column.field.split("."):
            found = _schema(found["properties"][name])
        assert found.get("type") not in ("object", "array"), column.field


def test_the_vocabulary_a_client_states_is_the_applications() -> None:
    assert SOURCES == tuple(Source)
    assert MODIFIERS == tuple(Modifier)
    assert INTERPRETATION_SHAPES == tuple(InterpretationShape)
    assert QUALITY_DOMAINS == (VIDEO_DOMAIN, AUDIOBOOK_DOMAIN)
    assert set(cli._OFFLINE_READERS) == set(BUILTIN_OWNERS)
    assert set(SPECIFICATION_KINDS) == {kind.value for kind in SpecificationKind}
    assert set(server._SETTLED_STATES) == {AcquisitionState.IMPORTED, AcquisitionState.FAILED}


@pytest.mark.parametrize(
    "name",
    ("Admin", "  ＡＤＭＩＮ ", "straße", "", "   ", "a" * 64, "a" * 65, "a" * 300, "ad\x07min"),
)
def test_a_client_addresses_an_account_as_the_host_does(name: str) -> None:
    assert server._username_key(name) == username_key(name)
