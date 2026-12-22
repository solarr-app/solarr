"""What the ecosystem actually asks Sonarr and Radarr for (Phase 2 slice 2.0).

The fixtures under ``tests/fixtures/compat_scope/`` are real traffic between
stock Overseerr, Bazarr, Recyclarr, and Notifiarr and a real Sonarr and Radarr
(see ``docs/compat-scope-capture.md``). These tests keep the capture, the pinned
upstream specs, and the document that scopes Phase 2 from drifting apart. They
assert nothing about Solarr: slice 2.1 is where the replay against Solarr lives.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from tools.render_compat_matrix import EXPERIMENTS, TOOL_SCENARIOS, operation, table

FIXTURES = Path(__file__).parent / "fixtures" / "compat_scope"
SPECS = FIXTURES / "openapi"
DOCUMENT = Path(__file__).parents[1] / "docs" / "compat-scope-capture.md"
MATRIX_MARKERS = ("<!-- BEGIN endpoint-matrix -->", "<!-- END endpoint-matrix -->")

# SignalR is a separate protocol with its own negotiation; upstream does not
# describe it in the OpenAPI document, which is itself a finding for slice 2.6.
OUTSIDE_OPENAPI = "/signalr"


def scenario(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def scenarios() -> list[str]:
    return [name for names in TOOL_SCENARIOS.values() for name in names] + list(EXPERIMENTS)


def spec_paths(surface: str) -> dict[str, set[str]]:
    """Every path template in the pinned spec, keyed lowercase, with its methods."""

    document = json.loads((SPECS / f"{surface}-v3.json").read_text())
    return {
        path.lower(): {method.upper() for method in operations}
        for path, operations in document["paths"].items()
    }


def matches(path: str, template: str) -> bool:
    """Upstream routing is case-insensitive and tolerates a trailing slash."""

    given = [segment for segment in path.lower().split("/") if segment]
    wanted = [segment for segment in template.lower().split("/") if segment]
    if len(given) != len(wanted):
        return False
    return all(
        expected.startswith("{") or expected == actual
        for actual, expected in zip(given, wanted, strict=True)
    )


def resolve(surface: str, method: str, path: str) -> str | None:
    for template, methods in spec_paths(surface).items():
        if matches(path, template) and method in methods:
            return template
    return None


def test_manifest_lists_every_scenario_and_its_operations() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    listed = {entry["scenario"]: entry for entry in manifest["scenarios"]}
    assert sorted(listed) == sorted(scenarios())
    for name, entry in listed.items():
        captured = scenario(name)
        assert entry["exchanges"] == len(captured["exchanges"])
        assert entry["surfaces"] == captured["surfaces"]
    assert set(manifest["captured_against"]) == {
        "bazarr",
        "notifiarr",
        "overseerr",
        "radarr",
        "recyclarr",
        "sonarr",
    }


def test_every_captured_endpoint_exists_in_the_pinned_upstream_spec() -> None:
    """Whatever the tools use, upstream documents — except where it answered 404."""

    unmatched: list[str] = []
    for name in scenarios():
        for entry in scenario(name)["exchanges"]:
            method, path, status = operation(entry)
            if method == "WS" or path.startswith(OUTSIDE_OPENAPI):
                continue
            surface = str(entry["surface"])
            found = resolve(surface, method, path)
            if status == 404:
                # A tool probing a path this upstream version does not have. The
                # capture records the probe; the spec must agree it is absent.
                assert found is None, f"{surface} {method} {path} answered 404 but is documented"
            elif found is None:
                unmatched.append(f"{name}: {surface} {method} {path} -> {status}")
    assert not unmatched, "captured operations missing from the pinned specs:\n" + "\n".join(
        unmatched
    )


def test_signalr_is_reached_but_undocumented() -> None:
    """Bazarr's live feed is real traffic that no upstream spec describes."""

    frames = [
        entry
        for entry in scenario("bazarr_signalr")["exchanges"]
        if "websocket" in entry or str(entry["request"]["path"]).startswith(OUTSIDE_OPENAPI)
    ]
    assert frames, "the SignalR session did not appear in the capture"
    negotiations = [
        entry
        for entry in frames
        if "websocket" not in entry and entry["request"]["path"].endswith("/negotiate")
    ]
    assert {entry["response"]["status"] for entry in negotiations} == {200}
    for surface in ("sonarr", "radarr"):
        assert any(entry["surface"] == surface for entry in frames)
        assert resolve(surface, "GET", "/signalr/messages") is None


def test_blocking_signalr_leaves_bazarr_working() -> None:
    """The degradation experiment behind the best-effort decision in the document."""

    degraded = scenario("signalr_blocked")
    refused = [entry for entry in degraded["exchanges"] if entry.get("blocked")]
    assert refused, "the experiment recorded no blocked request"
    assert {entry["response"]["status"] for entry in refused} == {404}
    assert all(str(entry["request"]["path"]).startswith(OUTSIDE_OPENAPI) for entry in refused)
    library = {
        (entry["surface"], entry["request"]["path"])
        for entry in degraded["exchanges"]
        if not entry.get("blocked")
        and "websocket" not in entry
        and entry["response"]["status"] == 200
    }
    assert ("sonarr", "/api/v3/series/") in library
    assert ("radarr", "/api/v3/movie") in library


def test_a_scenario_without_traffic_declares_a_blocker() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    blocked = {entry["scenario"] for entry in manifest["blockers"]}
    for name in scenarios():
        if not scenario(name)["exchanges"]:
            assert name in blocked, f"{name} captured nothing and explains nothing"
    for entry in manifest["blockers"]:
        assert entry["detail"].strip(), f"{entry['scenario']} has an empty blocker detail"


@pytest.mark.reads_docs
def test_the_document_carries_the_generated_matrix() -> None:
    text = DOCUMENT.read_text()
    start, end = MATRIX_MARKERS
    if start not in text or end not in text:
        pytest.fail(f"{DOCUMENT.name} is missing the endpoint-matrix markers")
    embedded = text.split(start, 1)[1].split(end, 1)[0].strip()
    assert embedded == table().strip(), (
        f"{DOCUMENT.name} is stale: regenerate with tools/render_compat_matrix.py"
    )


def test_the_pinned_specs_match_their_recorded_digests() -> None:
    """The committed spec files are what `tools/pin_upstream_openapi.py` wrote."""

    provenance = json.loads((SPECS / "provenance.json").read_text())

    for surface, entry in provenance.items():
        written = (SPECS / f"{surface}-v3.json").read_bytes()
        assert hashlib.sha256(written).hexdigest() == entry["file_sha256"], (
            f"{surface}-v3.json differs from the digest recorded when it was pinned"
        )
