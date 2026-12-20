"""Replay recorded ecosystem traffic against Solarr's compatibility surfaces.

Phase 2 slice 2.1. The fixtures under ``tests/fixtures/compat_scope/`` are real
requests from stock Overseerr, Bazarr, Recyclarr, and Notifiarr, together with
the answers a real Sonarr and Radarr gave them
(``docs/compat-scope-capture.md``). This module replays each request against
Solarr and reports, per JSON path, how Solarr's answer differs from the recorded
one. It decides nothing: the caller declares which differences are tolerated and
which operations are not implemented yet, and every declaration carries a
reason.

The machinery is deliberately separate from the test that uses it, because every
Phase 2 slice from 2.2 on is gated by the same replay with a shorter list of
declarations.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast, override

FIXTURES = Path(__file__).parent / "fixtures" / "compat_scope"

# The headers upstream sets on every answer. Compared name by name, including
# the ones upstream omits for a given status.
COMPARED_HEADERS = (
    "Cache-Control",
    "Content-Type",
    "Expires",
    "Pragma",
    "Server",
    "Vary",
    "X-Application-Version",
)


def matches(pattern: str, value: str) -> bool:
    """Whether ``value`` matches ``pattern``, where ``*`` is the only wildcard.

    Deliberately not :func:`fnmatch.fnmatch`. A JSON path spells an array
    element ``$[0]``, and a tolerance covering every element of one spells it
    ``$[*]`` — which ``fnmatch`` reads as a character class matching a literal
    asterisk, so the tolerance silently covers nothing and its operation's real
    differences fail the replay with no hint as to why. Here every character
    but ``*`` is literal.

    Note for whoever writes the next tolerance: ``*`` crosses path segments. So
    ``$[*].status`` also covers ``$[0].seasons[3].status``, and an operation
    pattern ending in ``*`` covers every longer path under it. Nothing captured
    today is over-covered by that, but a tolerance meant for one leaf can quietly
    excuse a nested one, so prefer the narrowest pattern that does the job.
    """

    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), value) is not None


@dataclass(frozen=True)
class Delta:
    """One difference between the recorded answer and Solarr's."""

    kind: str
    path: str
    expected: str
    actual: str

    @override
    def __str__(self) -> str:
        return f"{self.kind} at {self.path}: recorded {self.expected}, answered {self.actual}"


@dataclass(frozen=True)
class Exchange:
    """One recorded request/response pair, with where it came from."""

    scenario: str
    surface: str
    method: str
    path: str
    query: str
    body: Any
    request_headers: Mapping[str, str]
    status: int
    headers: Mapping[str, str]
    response_body: Any

    @property
    def operation(self) -> str:
        """A stable label with concrete ids folded away: ``sonarr GET /a/b/{id}``."""

        segments = ["{id}" if segment.isdigit() else segment for segment in self.path.split("/")]
        return f"{self.surface} {self.method} {'/'.join(segments)}"

    @property
    def label(self) -> str:
        return f"{self.scenario}: {self.operation}"

    @property
    def url(self) -> str:
        path = f"/{self.surface}{self.path}"
        return f"{path}?{self.query}" if self.query else path


@dataclass(frozen=True)
class Tolerance:
    """A declared, reasoned difference. Without a reason it does not exist.

    ``scenario`` narrows a tolerance to the capture it was written for. It is
    ``"*"`` almost always, because a difference between Solarr and upstream is
    normally a property of the operation rather than of who asked. The
    exception is a scenario that recorded the same operation against a
    different library than another scenario did — the capture ran the tools in
    sequence, so a tool driven after something was added saw more than one
    driven before it, and no single seeded library can satisfy both.
    """

    operation: str
    path: str
    reason: str
    kinds: tuple[str, ...] = ("value",)
    scenario: str = "*"

    def covers(self, exchange: Exchange, delta: Delta) -> bool:
        return (
            delta.kind in self.kinds
            and matches(self.scenario, exchange.scenario)
            and matches(self.operation, exchange.operation)
            and matches(self.path, delta.path)
        )


def load(scenarios: Sequence[str]) -> list[Exchange]:
    """Every HTTP exchange in ``scenarios``, in recorded order.

    Three kinds of entry are skipped. WebSocket frames and the ``101`` upgrade
    that opens them are not HTTP exchanges — slice 2.6 answers those with a
    WebSocket client of its own. A blocked request records the recorder's answer
    from a degradation experiment, not upstream's.
    """

    collected: list[Exchange] = []
    for scenario in scenarios:
        document = cast("dict[str, Any]", json.loads((FIXTURES / f"{scenario}.json").read_text()))
        for entry in cast("list[dict[str, Any]]", document["exchanges"]):
            if "websocket" in entry or entry.get("blocked"):
                continue
            if int(cast("Mapping[str, Any]", entry["response"])["status"]) == 101:
                continue
            request = cast("Mapping[str, Any]", entry["request"])
            response = cast("Mapping[str, Any]", entry["response"])
            collected.append(
                Exchange(
                    scenario=scenario,
                    surface=str(entry["surface"]),
                    method=str(request["method"]),
                    path=str(request["path"]),
                    query=str(request["query"] or ""),
                    body=request.get("body"),
                    request_headers={
                        name.lower(): value
                        for name, value in cast("list[tuple[str, str]]", request["headers"])
                    },
                    status=int(response["status"]),
                    headers={
                        name.lower(): value
                        for name, value in cast("list[tuple[str, str]]", response["headers"])
                    },
                    response_body=response["body"],
                )
            )
    return collected


def diff(expected: object, actual: object, path: str = "$") -> Iterator[Delta]:
    """Field-level differences between two decoded JSON documents."""

    expected_kind, actual_kind = _kind(expected), _kind(actual)
    if expected_kind != actual_kind:
        yield Delta("type", path, expected_kind, actual_kind)
        return
    if expected_kind == "object":
        yield from _diff_mapping(
            cast("Mapping[str, Any]", expected), cast("Mapping[str, Any]", actual), path
        )
        return
    if expected_kind == "array":
        yield from _diff_list(cast("list[Any]", expected), cast("list[Any]", actual), path)
        return
    if expected != actual:
        yield Delta("value", path, _render(expected), _render(actual))


def _diff_mapping(
    expected: Mapping[str, Any], actual: Mapping[str, Any], path: str
) -> Iterator[Delta]:
    for key in expected:
        if key not in actual:
            yield Delta("missing", f"{path}.{key}", _render(expected[key]), "-")
    for key in actual:
        if key not in expected:
            yield Delta("extra", f"{path}.{key}", "-", _render(actual[key]))
    for key, value in expected.items():
        if key in actual:
            yield from diff(value, actual[key], f"{path}.{key}")


def _diff_list(expected: list[Any], actual: list[Any], path: str) -> Iterator[Delta]:
    if len(expected) != len(actual):
        yield Delta("value", f"{path}.length", str(len(expected)), str(len(actual)))
    for index, (left, right) in enumerate(zip(expected, actual, strict=False)):
        yield from diff(left, right, f"{path}[{index}]")


def _kind(value: object) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, Mapping):
        return "object"
    if isinstance(value, list):
        return "array"
    if value is None:
        return "null"
    return type(value).__name__


def _render(value: object) -> str:
    text = json.dumps(value, sort_keys=True) if not isinstance(value, str) else repr(value)
    return text if len(text) <= 80 else f"{text[:77]}..."


def compare(
    exchange: Exchange, status: int, headers: Mapping[str, str], body: object
) -> list[Delta]:
    """Every difference between the recorded answer and this one."""

    deltas: list[Delta] = []
    if status != exchange.status:
        deltas.append(Delta("value", "$status", str(exchange.status), str(status)))
    lowered = {name.lower(): value for name, value in headers.items()}
    for name in COMPARED_HEADERS:
        recorded = exchange.headers.get(name.lower())
        answered = lowered.get(name.lower())
        if recorded != answered:
            deltas.append(Delta("value", f"$header.{name}", _render(recorded), _render(answered)))
    deltas.extend(diff(exchange.response_body, body))
    return deltas


def undeclared(
    exchange: Exchange, deltas: Sequence[Delta], tolerances: Sequence[Tolerance]
) -> list[Delta]:
    return [
        delta
        for delta in deltas
        if not any(tolerance.covers(exchange, delta) for tolerance in tolerances)
    ]


def unused(
    seen: Mapping[str, Sequence[tuple[Exchange, Delta]]], tolerances: Sequence[Tolerance]
) -> list[Tolerance]:
    """Tolerances nothing needed any more: a stale list is a lying list."""

    return [
        tolerance
        for tolerance in tolerances
        if not any(
            tolerance.covers(exchange, delta)
            for pairs in seen.values()
            for exchange, delta in pairs
        )
    ]
