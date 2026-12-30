"""Direct tests for the slice 2.5 quality surfaces and the asset behind them.

The replay (`tests/test_compat_replay.py`) proves these surfaces answer what
Sonarr and Radarr answered for the recorded traffic, including an immediate
read after each recorded custom-format POST. Focused tests here cover branches
the successful capture does not reach.

That the generated asset is the capture: the replay reads the asset, so an asset
regenerated from different fixtures would move both sides of the comparison at
once. Regenerating it in memory and diffing against the checked-in file is what
pins it to `tests/fixtures/compat_scope/`.

The refusals are the shapes ADR-0028 Decision 8 promises. The recorded
traffic is a working client's, so every request in it succeeds.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
from starlette.testclient import TestClient

from solarr.api.app import create_app
from solarr.compat.qualities import QualityGroupLayout, layout, native_definition, rows, surfaces
from solarr.host import WriteCoordinator
from solarr.policy.profiles import CustomFormatService, NameTaken
from solarr.quality.definitions import QualityRegistry
from solarr.storage.database import create_library_engine
from solarr.storage.formats import CustomFormatStore

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}

ASSET = Path("src/solarr/compat/quality_schema.json")
GENERATOR = Path("tools/extract_compat_quality_schema.py")

# The one recorded quality this host has no definition for. Radarr ships a
# separate "DVD-R" tier; Solarr's own table has one DVD definition, so a profile
# read answers this quality `allowed: false` rather than claiming a rank for it
# (ADR-0028 Decision 9). Listing it here is what makes a *second* unmapped
# quality a test failure instead of a quiet degradation.
UNMAPPED = {("radarr", "DVD-R")}


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "library.db"


@pytest.fixture
def client(database: Path) -> Iterator[TestClient]:
    with TestClient(create_app(database, API_KEY)) as started:
        yield started


def _projection_rows(database: Path, resource: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(
            "SELECT surface, remote_id, native_key, retired FROM compat_resource_ids"
            " WHERE resource = ? ORDER BY surface, remote_id",
            (resource,),
        ).fetchall()


def _get(client: TestClient, path: str) -> Any:
    answer = client.get(path, headers=AUTH)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _profile(client: TestClient, key: str, groups: list[list[str]], **extra: Any) -> None:
    body = {"key": key, "name": key.title(), "groups": groups, **extra}
    answer = client.post("/api/v1/quality-profiles", json=body, headers=AUTH)
    assert answer.status_code == 201, answer.text


def _title_format(client: TestClient, name: str, surface: str = "sonarr") -> dict[str, Any]:
    """Create the simplest format upstream can express: one title pattern.

    Four tests need *a* format to exist rather than a particular one, and the
    ones that care about a specification's own shape build their payload inline.
    """

    created = client.post(
        f"/{surface}/api/v3/customformat",
        json={
            "name": name,
            "specifications": [
                {
                    "name": name,
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": name.lower()}],
                }
            ],
        },
        headers=AUTH,
    )
    assert created.status_code == 201, created.text
    answered: dict[str, Any] = created.json()
    return answered


def test_regenerating_the_asset_reproduces_the_checked_in_file() -> None:
    """The asset is the capture, not a file somebody edited once.

    Everything the quality surfaces answer that is upstream's own static data
    comes from this asset, and the replay diffs against the same fixtures it was
    built from — so a hand-edited asset would agree with the replay and disagree
    with the recorded traffic. Regenerating it here is the only check that
    notices.
    """

    specification = importlib.util.spec_from_file_location("generator", GENERATOR)
    assert specification is not None and specification.loader is not None
    generator = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(generator)

    regenerated = cast("dict[str, Any]", generator.extract())
    assert regenerated == json.loads(ASSET.read_text()), (
        "the checked-in quality asset is not what the fixtures generate; "
        f"run {GENERATOR} to rebuild it"
    )


def test_every_recorded_quality_maps_to_a_native_definition_or_is_listed() -> None:
    """A quality with no native definition cannot be allowed, so it is declared.

    The surfaces translate by name (`compat.qualities.native_definition`). A name
    that maps to nothing is a real, narrow loss — the profile write drops it — and
    the point of this test is that the set of such names is a decision somebody
    made rather than whatever the registry happens to hold today.
    """

    registry = QualityRegistry()
    unmapped = {
        (surface, entry.name)
        for surface in surfaces()
        for entry in rows(surface)
        if native_definition(registry, entry.name) is None
    }
    assert unmapped == UNMAPPED


def test_a_definition_write_is_answered_with_the_pre_write_snapshot(client: TestClient) -> None:
    """Upstream's 202 answers what it read, and the next read answers the write.

    Reproducing the quirk (ADR-0028 Decision 4) means the write's own answer
    cannot show whether anything was stored, so both halves are asserted: the
    answer is the old collection, and the following read is the new one.
    """

    before = _get(client, "/sonarr/api/v3/qualitydefinition")
    submitted = [
        {"quality": row["quality"], "minSize": 1.5, "maxSize": 99.0, "preferredSize": 50.0}
        for row in before[:2]
    ]

    answer = client.put("/sonarr/api/v3/qualitydefinition/update", json=submitted, headers=AUTH)
    assert answer.status_code == 202, answer.text
    assert answer.json() == before

    after = _get(client, "/sonarr/api/v3/qualitydefinition")
    assert [(row["minSize"], row["maxSize"], row["preferredSize"]) for row in after[:2]] == [
        (1.5, 99.0, 50.0),
        (1.5, 99.0, 50.0),
    ]
    # The rows nothing configured keep the limits the capture recorded for them.
    assert after[2:] == before[2:]
    # The store is keyed by surface and quality, so Radarr's table is untouched
    # by a write addressed to Sonarr even where the two share a quality id.
    radarr = _get(client, "/radarr/api/v3/qualitydefinition")
    assert (1.5, 99.0, 50.0) not in [
        (row.get("minSize"), row.get("maxSize"), row.get("preferredSize")) for row in radarr
    ]


def test_a_submitted_definition_without_limits_clears_them(client: TestClient) -> None:
    """An omitted maxSize means no limit, which is what upstream's own key means."""

    quality = _get(client, "/sonarr/api/v3/qualitydefinition")[0]["quality"]
    for submitted in (
        {"quality": quality, "minSize": 2.0, "maxSize": 40.0, "preferredSize": 20.0},
        {"quality": quality, "minSize": 2.0},
    ):
        answer = client.put(
            "/sonarr/api/v3/qualitydefinition/update", json=[submitted], headers=AUTH
        )
        assert answer.status_code == 202, answer.text

    row = _get(client, "/sonarr/api/v3/qualitydefinition")[0]
    assert row["minSize"] == 2.0
    assert "maxSize" not in row
    assert "preferredSize" not in row


def test_a_definition_write_naming_an_unknown_quality_is_refused(client: TestClient) -> None:
    """A write this surface cannot express is refused, not partly applied."""

    before = _get(client, "/sonarr/api/v3/qualitydefinition")
    answer = client.put(
        "/sonarr/api/v3/qualitydefinition/update",
        json=[
            {"quality": before[0]["quality"], "minSize": 3.0},
            {"quality": {"id": 4242, "name": "Invented"}, "minSize": 3.0},
        ],
        headers=AUTH,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()[0]["propertyName"] == "quality"
    # Nothing landed: the refusal happens before the store is touched, so the
    # first entry — which was perfectly valid — is not applied either.
    assert _get(client, "/sonarr/api/v3/qualitydefinition") == before


def test_a_custom_format_belongs_to_the_surface_that_created_it(client: TestClient) -> None:
    """A format Radarr's client writes judges movies alone: Sonarr's never saw
    it, as two applications each held their own."""

    created = client.post(
        "/radarr/api/v3/customformat",
        json={
            "name": "Remux Tier 01",
            "specifications": [
                {
                    "name": "Remux",
                    "implementation": "QualityModifierSpecification",
                    "fields": [{"name": "value", "value": 5}],
                }
            ],
        },
        headers=AUTH,
    )
    assert created.status_code == 201, created.text
    assert [row["id"] for row in _get(client, "/radarr/api/v3/customformat")] == [1]
    assert _get(client, "/sonarr/api/v3/customformat") == []
    native = _get(client, "/api/v1/custom-formats")[0]
    assert native["include_when_renaming"] is False
    assert native["media_kinds"] == ["movie"]


def test_a_custom_format_name_repeated_exactly_is_refused_as_upstream_refuses_it(
    client: TestClient,
) -> None:
    """Upstream's shared validator: ``Must be unique.``, exact and case-sensitive.

    The refusal is upstream's predicate-failure shape. Another case is another
    name to upstream, so it is stored — unlike the native surface, which asks
    for a name a reader can tell apart.
    """

    _title_format(client, "x265")
    twin = client.post(
        "/sonarr/api/v3/customformat",
        json={
            "name": "x265",
            "specifications": [
                {
                    "name": "x265",
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": "x265"}],
                }
            ],
        },
        headers=AUTH,
    )
    assert twin.status_code == 400, twin.text
    assert twin.json() == [
        {
            "isWarning": False,
            "propertyName": "Name",
            "errorMessage": "Must be unique.",
            "attemptedValue": "x265",
            "severity": "error",
            "errorCode": "PredicateValidator",
            "formattedMessagePlaceholderValues": {"propertyName": "Name", "propertyValue": "x265"},
        }
    ]
    _title_format(client, "X265")
    assert [row["name"] for row in _get(client, "/sonarr/api/v3/customformat")] == [
        "x265",
        "X265",
    ]
    # Radarr's application has its own x265.
    _title_format(client, "x265", surface="radarr")
    assert [row["name"] for row in _get(client, "/radarr/api/v3/customformat")] == ["x265"]


_EMPTY_NAME = {
    "isWarning": False,
    "propertyName": "Name",
    "errorMessage": "'Name' must not be empty.",
    "attemptedValue": "",
    "severity": "error",
    "errorCode": "NotEmptyValidator",
    "formattedMessagePlaceholderValues": {"propertyName": "Name", "propertyValue": ""},
}
_NO_CONDITION = {
    "isWarning": False,
    "propertyName": "",
    "errorMessage": "Must contain at least one Condition",
    "severity": "error",
}


@pytest.mark.parametrize(
    ("surface", "expected"),
    [
        (
            "sonarr",
            [
                _EMPTY_NAME,
                {
                    "isWarning": False,
                    "propertyName": "Specifications",
                    "errorMessage": "'Specifications' must not be empty.",
                    "attemptedValue": [],
                    "severity": "error",
                    "errorCode": "NotEmptyValidator",
                    "formattedMessagePlaceholderValues": {
                        "propertyName": "Specifications",
                        "propertyValue": [],
                    },
                },
                _NO_CONDITION,
            ],
        ),
        # Radarr's validator has no rule on Specifications itself.
        ("radarr", [_EMPTY_NAME, _NO_CONDITION]),
    ],
)
def test_a_custom_format_failing_several_rules_is_refused_for_each(
    client: TestClient, surface: str, expected: list[dict[str, Any]]
) -> None:
    """Upstream's validator answers every rule that failed, in its order."""

    answer = client.post(
        f"/{surface}/api/v3/customformat",
        json={"name": "", "specifications": []},
        headers=AUTH,
    )

    assert answer.status_code == 400, answer.text
    assert answer.json() == expected
    assert _get(client, f"/{surface}/api/v3/customformat") == []


def test_a_repeated_name_and_an_unnamed_condition_are_refused_together(
    client: TestClient,
) -> None:
    _title_format(client, "x265")

    answer = client.post(
        "/sonarr/api/v3/customformat",
        json={
            "name": "x265",
            "specifications": [
                {
                    "name": "  ",
                    "implementation": "ReleaseTitleSpecification",
                    "fields": [{"name": "value", "value": "x265"}],
                }
            ],
        },
        headers=AUTH,
    )

    assert answer.status_code == 400, answer.text
    assert [(row["propertyName"], row["errorMessage"]) for row in answer.json()] == [
        ("Name", "Must be unique."),
        ("", "Condition name(s) cannot be empty or consist of only spaces"),
    ]
    assert [row["name"] for row in _get(client, "/sonarr/api/v3/customformat")] == ["x265"]


def _format_body(name: str, value: str = "x265", **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "specifications": [
            {
                "name": name,
                "implementation": "ReleaseTitleSpecification",
                "fields": [{"name": "value", "value": value}],
            }
        ],
        **extra,
    }


def test_a_custom_format_is_rewritten_in_place_as_recyclarr_adopts_it(
    client: TestClient,
) -> None:
    """Recyclarr adopts a listed format by name and ``PUT``s its guide's
    definition; the format keeps its key and its scores."""

    created = client.post("/radarr/api/v3/customformat", json=_format_body("HEVC"), headers=AUTH)
    assert created.status_code == 201, created.text
    _profile(client, "default", [["sdtv"]])
    native_key = _get(client, "/api/v1/custom-formats")[0]["key"]
    radarr_id = _get(client, "/radarr/api/v3/customformat")[0]["id"]
    scored = client.put(
        "/radarr/api/v3/qualityprofile/1",
        json={"formatItems": [{"format": radarr_id, "name": "HEVC", "score": 50}]},
        headers=AUTH,
    )
    assert scored.status_code == 202, scored.text

    answer = client.put(
        f"/radarr/api/v3/customformat/{radarr_id}",
        json=_format_body("HEVC (x265)", r"\bx265\b", id=radarr_id),
        headers=AUTH,
    )

    assert answer.status_code == 202, answer.text
    assert answer.headers["location"].endswith(f"/radarr/api/v3/customformat/{radarr_id}")
    assert answer.json()["name"] == "HEVC (x265)"
    stored = _get(client, "/radarr/api/v3/customformat")
    assert [(row["name"], row["specifications"][0]["fields"][0]["value"]) for row in stored] == [
        ("HEVC (x265)", r"\bx265\b")
    ]
    assert [row["key"] for row in _get(client, "/api/v1/custom-formats")] == [native_key]
    profile = _get(client, "/radarr/api/v3/qualityprofile")[0]
    assert [(item["name"], item["score"]) for item in profile["formatItems"]] == [
        ("HEVC (x265)", 50)
    ]


def test_a_custom_format_rewrite_keeps_upstreams_rules(client: TestClient) -> None:
    first = client.post("/sonarr/api/v3/customformat", json=_format_body("x264"), headers=AUTH)
    client.post("/sonarr/api/v3/customformat", json=_format_body("x265"), headers=AUTH)
    remote_id = first.json()["id"]

    # Its own name is no repeat; another format's is.
    kept = client.put(
        f"/sonarr/api/v3/customformat/{remote_id}", json=_format_body("x264"), headers=AUTH
    )
    taken = client.put(
        f"/sonarr/api/v3/customformat/{remote_id}", json=_format_body("x265"), headers=AUTH
    )
    unknown = client.put("/sonarr/api/v3/customformat/99", json=_format_body("x"), headers=AUTH)

    assert kept.status_code == 202, kept.text
    assert taken.status_code == 400, taken.text
    assert [(row["propertyName"], row["errorMessage"]) for row in taken.json()] == [
        ("Name", "Must be unique.")
    ]
    assert unknown.status_code == 404
    assert unknown.content == b""
    assert [row["name"] for row in _get(client, "/sonarr/api/v3/customformat")] == [
        "x264",
        "x265",
    ]


def test_a_rename_racing_onto_a_taken_name_is_refused_in_the_write(
    client: TestClient, database: Path
) -> None:
    """The compat ``PUT`` reads the names before it writes; the service checks
    again in the write's critical section, so two renames racing onto one
    name cannot both store it (as ``add`` refuses with ``exact_name``)."""

    for name in ("x264", "x265"):
        created = client.post("/sonarr/api/v3/customformat", json=_format_body(name), headers=AUTH)
        assert created.status_code == 201, created.text
    service = CustomFormatService(
        CustomFormatStore(create_library_engine(database)), WriteCoordinator()
    )
    first = next(item for item in service.list() if item.name == "x264")

    with pytest.raises(NameTaken):
        service.replace(replace(first, name="x265"), exact_name=True)

    # The other casing is another name upstream, and the format's own is kept.
    assert service.replace(replace(first, name="X265"), exact_name=True).name == "X265"
    assert service.replace(replace(first, name="X265"), exact_name=True).name == "X265"


def test_a_custom_format_delete_retires_it_on_both_surfaces_as_upstream_answers(
    client: TestClient,
) -> None:
    """Upstream's ``DeleteFormat`` returns nothing, and its service reads the
    format first, so an id it lacks is a not-found."""

    created = client.post("/radarr/api/v3/customformat", json=_format_body("x265"), headers=AUTH)
    remote_id = created.json()["id"]
    _profile(client, "default", [["sdtv"]])
    scored = client.put(
        "/radarr/api/v3/qualityprofile/1",
        json={"formatItems": [{"format": remote_id, "name": "x265", "score": 50}]},
        headers=AUTH,
    )
    assert scored.status_code == 202, scored.text

    first = client.delete(f"/radarr/api/v3/customformat/{remote_id}", headers=AUTH)
    again = client.delete(f"/radarr/api/v3/customformat/{remote_id}", headers=AUTH)

    assert (first.status_code, first.content) == (200, b"")
    assert "content-type" not in first.headers
    assert again.status_code == 404
    assert again.json() == {"message": f"CustomFormat with ID {remote_id} does not exist"}
    assert _get(client, "/sonarr/api/v3/customformat") == []
    assert _get(client, "/api/v1/custom-formats") == []
    # Its score leaves the profile with it, as upstream's delete event removes it.
    profile = _get(client, "/radarr/api/v3/qualityprofile")[0]
    assert profile["formatItems"] == []


def test_a_custom_format_this_host_cannot_express_is_refused(client: TestClient) -> None:
    """A synchronous client is told no rather than sold a 201 it cannot trust."""

    answer = client.post(
        "/sonarr/api/v3/customformat",
        json={
            "name": "Invented",
            "specifications": [
                {"name": "Invented", "implementation": "TelepathySpecification", "fields": []}
            ],
        },
        headers=AUTH,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()[0]["propertyName"] == "implementation"
    assert _get(client, "/sonarr/api/v3/customformat") == []


def test_a_profile_write_stores_what_it_allows_and_what_it_scores(client: TestClient) -> None:
    """Recyclarr's own write: allowed qualities, a cutoff, and format scores."""

    _profile(client, "default", [["sdtv"], ["hdtv-720p"]])
    format_id = _title_format(client, "Asian LQ")["id"]

    template = _get(client, "/sonarr/api/v3/qualityprofile/schema")
    wanted = [
        {**entry, "allowed": entry.get("quality", {}).get("name") in {"HDTV-720p", "Bluray-720p"}}
        for entry in template["items"]
    ]
    answer = client.put(
        "/sonarr/api/v3/qualityprofile/1",
        json={
            "name": "Recyclarr",
            "upgradeAllowed": True,
            "cutoff": 6,
            "items": wanted,
            "minFormatScore": 100,
            "minUpgradeFormatScore": 25,
            "formatItems": [{"format": format_id, "name": "Asian LQ", "score": -10000}],
            "id": 1,
        },
        headers=AUTH,
    )
    assert answer.status_code == 202, answer.text

    stored = _get(client, "/api/v1/quality-profiles")[0]
    assert stored["name"] == "Recyclarr"
    assert stored["groups"] == [["hdtv-720p"], ["bluray-720p"]]
    assert stored["cutoff"] == "bluray-720p"
    assert stored["min_format_score"] == 100
    assert stored["min_upgrade_format_score"] == 25
    assert stored["format_scores"] == {"asian-lq": -10000}

    read = _get(client, "/sonarr/api/v3/qualityprofile")[0]
    assert read["cutoff"] == 6
    assert read["minUpgradeFormatScore"] == 25
    assert read["formatItems"] == [{"format": format_id, "name": "Asian LQ", "score": -10000}]
    allowed = {
        entry["quality"]["name"]
        for entry in read["items"]
        if "quality" in entry and entry["allowed"]
    }
    assert allowed == {"HDTV-720p", "Bluray-720p"}


def test_a_profile_write_to_an_unknown_id_is_a_bodiless_404(client: TestClient) -> None:
    _profile(client, "default", [["sdtv"]])
    answer = client.put("/sonarr/api/v3/qualityprofile/99", json={"name": "Nope"}, headers=AUTH)
    assert answer.status_code == 404
    assert answer.content == b""


def test_a_profile_write_allowing_nothing_this_host_defines_is_refused(client: TestClient) -> None:
    """A profile that allows nothing would grab nothing, so the write is refused."""

    _profile(client, "default", [["sdtv"]])
    answer = client.put(
        "/sonarr/api/v3/qualityprofile/1",
        json={
            "name": "Empty",
            "items": [{"quality": {"id": 4242, "name": "Invented"}, "items": [], "allowed": True}],
        },
        headers=AUTH,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()[0]["propertyName"] == "items"
    assert _get(client, "/api/v1/quality-profiles")[0]["groups"] == [["sdtv"]]


def test_a_profile_write_with_an_empty_name_is_refused_as_upstream_words_it(
    client: TestClient,
) -> None:
    _profile(client, "default", [["sdtv"]])
    before = _get(client, "/api/v1/quality-profiles")[0]["name"]
    answer = client.put("/sonarr/api/v3/qualityprofile/1", json={"name": " "}, headers=AUTH)

    assert answer.status_code == 400, answer.text
    assert answer.json() == [
        {
            **_EMPTY_NAME,
            "attemptedValue": " ",
            "formattedMessagePlaceholderValues": {"propertyName": "Name", "propertyValue": " "},
        }
    ]
    assert _get(client, "/api/v1/quality-profiles")[0]["name"] == before


def test_a_score_naming_a_format_this_host_does_not_have_is_refused(client: TestClient) -> None:
    """A score for a format that does not exist here cannot be stored anywhere."""

    _profile(client, "default", [["sdtv"]])
    answer = client.put(
        "/sonarr/api/v3/qualityprofile/1",
        json={"formatItems": [{"format": 7, "name": "Absent", "score": -500}]},
        headers=AUTH,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()[0]["propertyName"] == "formatItems"


def test_the_layout_and_the_definitions_describe_the_same_qualities() -> None:
    """Both directions, because each omission fails differently.

    A layout naming a quality the table has no row for is caught at read time by
    an assertion. The other direction is silent: a layout that dropped a row
    would answer a shorter items tree than the surface's own table, and a client
    would conclude the quality does not exist rather than that it is disallowed.
    """

    for surface in surfaces():
        leaves: set[int] = set()
        for entry in layout(surface):
            if isinstance(entry, QualityGroupLayout):
                leaves.update(entry.quality_ids)
            else:
                leaves.add(entry)
        assert leaves == {row.quality_id for row in rows(surface)}, surface


def test_a_quality_read_allocates_nothing(client: TestClient, database: Path) -> None:
    """ADR-0025 Decision 4, on this slice's surfaces: a GET may not write.

    The formats and the profile both have projections, so reading them is the
    case that could allocate; the definition collection is here too because its
    ids come from the asset and a read that started projecting them would be a
    silent contradiction of ADR-0028 Decision 2.
    """

    _profile(client, "default", [["sdtv"]])
    _title_format(client, "Scored")
    before = {
        resource: _projection_rows(database, resource)
        for resource in ("customformat", "qualityprofile", "qualitydefinition")
    }
    assert before["customformat"] and before["qualityprofile"]
    # Nothing allocates an id for a quality definition, on any path.
    assert before["qualitydefinition"] == []

    for path in (
        "/sonarr/api/v3/qualitydefinition",
        "/radarr/api/v3/qualitydefinition",
        "/sonarr/api/v3/customformat",
        "/radarr/api/v3/customformat",
        "/sonarr/api/v3/qualityprofile",
        "/sonarr/api/v3/qualityprofile/schema",
    ):
        assert client.get(path, headers=AUTH).status_code == 200, path

    assert {resource: _projection_rows(database, resource) for resource in before} == before


def test_removing_a_custom_format_retires_its_ids_on_both_surfaces(
    client: TestClient, database: Path
) -> None:
    """A deleted format's integers are tombstoned, never handed out again.

    ADR-0025 Decision 5's rule, on the resource slice 2.5 added: a client that
    cached id 1 must not silently start reading a different format under it, and
    a profile's `formatItems` names formats by exactly these integers.
    """

    for name in ("First", "Second"):
        _native_format(client, name)

    removed = client.delete("/api/v1/custom-formats/first", headers=AUTH)
    assert removed.status_code == 200, removed.text

    assert [(row[0], row[1], row[3]) for row in _projection_rows(database, "customformat")] == [
        ("radarr", 1, 1),
        ("radarr", 2, 0),
        ("sonarr", 1, 1),
        ("sonarr", 2, 0),
    ]
    assert [row["id"] for row in _get(client, "/sonarr/api/v3/customformat")] == [2]

    # And the retired integer is not reused by the next format created.
    assert _title_format(client, "Third")["id"] == 3


def test_a_configured_limit_is_answered_as_upstream_spells_it(client: TestClient) -> None:
    """A whole limit is `10`, not `10.0` — what .NET serialises for a whole float.

    Invisible to the replay, whose diff folds int and float to "number", and to
    any JSON client. Mirrored anyway: AGENTS.md's rule for these surfaces is
    exactness, and a deviation nothing can see is the kind that survives.
    """

    quality = _get(client, "/sonarr/api/v3/qualitydefinition")[0]["quality"]
    answer = client.put(
        "/sonarr/api/v3/qualitydefinition/update",
        json=[{"quality": quality, "minSize": 10, "maxSize": 199.9}],
        headers=AUTH,
    )
    assert answer.status_code == 202, answer.text

    row = _get(client, "/sonarr/api/v3/qualitydefinition")[0]
    assert json.dumps(row["minSize"]) == "10"
    assert json.dumps(row["maxSize"]) == "199.9"


@pytest.mark.parametrize(
    ("submitted", "property_name"),
    (
        ({"minSize": -1.0}, "minSize"),
        ({"minSize": 10.0, "maxSize": 5.0}, "maxSize"),
        ({"minSize": 10.0, "preferredSize": 5.0}, "preferredSize"),
    ),
)
def test_an_impossible_limit_is_refused_naming_the_key_that_is_wrong(
    client: TestClient, submitted: dict[str, float], property_name: str
) -> None:
    """The client is told which of the three keys it got wrong, not always the first."""

    quality = _get(client, "/sonarr/api/v3/qualitydefinition")[0]["quality"]
    answer = client.put(
        "/sonarr/api/v3/qualitydefinition/update",
        json=[{"quality": quality, **submitted}],
        headers=AUTH,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()[0]["propertyName"] == property_name


def test_a_partially_allowed_group_is_stored_as_narrowly_as_it_was_sent(
    client: TestClient,
) -> None:
    """Only the leaves decide, on the write path as on the read path.

    Upstream flags a group and each quality in it, and a read answers the
    group's flag as `any` of its members'. So a client that allows one member of
    a group and not the other is sending exactly that, and a write that took the
    group's own flag as permission for all of it would round-trip wider than
    what arrived — an upgrade to a release the profile was told to refuse.
    """

    _profile(client, "default", [["sdtv"]])
    template = _get(client, "/sonarr/api/v3/qualityprofile/schema")
    wanted: list[dict[str, Any]] = []
    for entry in template["items"]:
        if entry.get("name") != "WEB 1080p":
            wanted.append(entry)
            continue
        members = [
            {**member, "allowed": member["quality"]["name"] == "WEBDL-1080p"}
            for member in entry["items"]
        ]
        wanted.append({**entry, "items": members, "allowed": True})

    answer = client.put(
        "/sonarr/api/v3/qualityprofile/1",
        json={"name": "Narrow", "items": wanted, "id": 1},
        headers=AUTH,
    )
    assert answer.status_code == 202, answer.text

    assert _get(client, "/api/v1/quality-profiles")[0]["groups"] == [["webdl-1080p"]]
    read = _get(client, "/sonarr/api/v3/qualityprofile")[0]
    group = next(entry for entry in read["items"] if entry.get("name") == "WEB 1080p")
    assert [(member["quality"]["name"], member["allowed"]) for member in group["items"]] == [
        ("WEBRip-1080p", False),
        ("WEBDL-1080p", True),
    ]
    # The group's own flag is `any` of its members', which is what upstream says.
    assert group["allowed"] is True


def _native_format(client: TestClient, name: str, value: str = "x265") -> dict[str, Any]:
    """A format stored through the native API: judging every media kind."""

    answer = client.post(
        "/api/v1/custom-formats",
        json={
            "name": name,
            "specifications": [
                {"kind": "release-title", "parameters": {"pattern": value}, "label": name}
            ],
        },
        headers=AUTH,
    )
    assert answer.status_code == 201, answer.text
    created: dict[str, Any] = answer.json()
    return created


def _patterns(client: TestClient, surface: str) -> list[tuple[int, str, str]]:
    return [
        (row["id"], row["name"], row["specifications"][0]["fields"][0]["value"])
        for row in _get(client, f"/{surface}/api/v3/customformat")
    ]


def _scores(client: TestClient, surface: str) -> list[tuple[str, int]]:
    profile = _get(client, f"/{surface}/api/v3/qualityprofile")[0]
    return [(item["name"], item["score"]) for item in profile["formatItems"]]


def test_both_surfaces_sync_their_own_guide_format_of_one_name(client: TestClient) -> None:
    """TRaSH's ``LQ`` lists different groups for each application.
    Each surface creates and rewrites its own; the other's never changes."""

    sonarr = client.post(
        "/sonarr/api/v3/customformat", json=_format_body("LQ", "TV-GROUP"), headers=AUTH
    )
    radarr = client.post(
        "/radarr/api/v3/customformat", json=_format_body("LQ", "MOVIE-GROUP"), headers=AUTH
    )
    assert sonarr.status_code == radarr.status_code == 201, (sonarr.text, radarr.text)
    sonarr_id = sonarr.json()["id"]

    rewritten = client.put(
        f"/sonarr/api/v3/customformat/{sonarr_id}",
        json=_format_body("LQ", "TV-GROUP|OTHER", id=sonarr_id),
        headers=AUTH,
    )

    assert rewritten.status_code == 202, rewritten.text
    assert _patterns(client, "sonarr") == [(sonarr_id, "LQ", "TV-GROUP|OTHER")]
    assert _patterns(client, "radarr") == [(radarr.json()["id"], "LQ", "MOVIE-GROUP")]
    assert sorted(
        (row["media_kinds"], row["specifications"][0]["parameters"]["pattern"])
        for row in _get(client, "/api/v1/custom-formats")
    ) == [(["movie"], "MOVIE-GROUP"), (["tv"], "TV-GROUP|OTHER")]


def test_a_surface_rewriting_a_shared_format_forks_its_own_copy(client: TestClient) -> None:
    """A format every kind shares (made natively, or before kinds)
    is copied for the writing surface's kind, under the id it wrote to and
    with the original's scores; the other surface keeps the original."""

    shared = _native_format(client, "HEVC")
    _profile(client, "default", [["sdtv"]], format_scores={shared["key"]: 40})
    sonarr_id = _patterns(client, "sonarr")[0][0]
    radarr_id = _patterns(client, "radarr")[0][0]

    listed = _get(client, "/sonarr/api/v3/customformat")[0]
    same = client.put(f"/sonarr/api/v3/customformat/{sonarr_id}", json=listed, headers=AUTH)
    assert same.status_code == 202, same.text
    # Writing back what was read copies nothing.
    assert [row["key"] for row in _get(client, "/api/v1/custom-formats")] == [shared["key"]]

    forked = client.put(
        f"/sonarr/api/v3/customformat/{sonarr_id}",
        json=_format_body("HEVC", r"\bhevc\b", id=sonarr_id),
        headers=AUTH,
    )

    assert forked.status_code == 202, forked.text
    assert forked.json()["id"] == sonarr_id
    assert _patterns(client, "sonarr") == [(sonarr_id, "HEVC", r"\bhevc\b")]
    assert _patterns(client, "radarr") == [(radarr_id, "HEVC", "x265")]
    native = {row["key"]: row for row in _get(client, "/api/v1/custom-formats")}
    assert native[shared["key"]]["media_kinds"] == ["movie"]
    (copy,) = (row for key, row in native.items() if key != shared["key"])
    assert copy["media_kinds"] == ["tv"]
    assert _scores(client, "sonarr") == [("HEVC", 40)]
    assert _scores(client, "radarr") == [("HEVC", 40)]
    profile = _get(client, "/api/v1/quality-profiles/default")
    assert profile["format_scores"] == {shared["key"]: 40, copy["key"]: 40}


def test_a_surface_deleting_a_shared_format_removes_it_from_its_kind_alone(
    client: TestClient,
) -> None:
    """The delete answers as upstream's on the deleting surface; the
    other surface's application still has its format, scores and all."""

    shared = _native_format(client, "HEVC")
    _profile(client, "default", [["sdtv"]], format_scores={shared["key"]: 40})
    sonarr_id = _patterns(client, "sonarr")[0][0]
    radarr_id = _patterns(client, "radarr")[0][0]

    deleted = client.delete(f"/sonarr/api/v3/customformat/{sonarr_id}", headers=AUTH)
    again = client.delete(f"/sonarr/api/v3/customformat/{sonarr_id}", headers=AUTH)

    assert deleted.status_code == 200, deleted.text
    assert again.status_code == 404
    assert _patterns(client, "sonarr") == []
    assert _scores(client, "sonarr") == []
    assert _patterns(client, "radarr") == [(radarr_id, "HEVC", "x265")]
    assert _scores(client, "radarr") == [("HEVC", 40)]
    assert [row["media_kinds"] for row in _get(client, "/api/v1/custom-formats")] == [["movie"]]

    gone = client.delete(f"/radarr/api/v3/customformat/{radarr_id}", headers=AUTH)
    assert gone.status_code == 200, gone.text
    assert _get(client, "/api/v1/custom-formats") == []


def test_a_profile_write_keeps_the_scores_of_another_kinds_formats(client: TestClient) -> None:
    """Sonarr's client never sees Radarr's formats, so a score it
    leaves out of ``formatItems`` for one of them is not a score it cleared."""

    movie = client.post(
        "/radarr/api/v3/customformat", json=_format_body("Remux", "remux"), headers=AUTH
    )
    series = client.post(
        "/sonarr/api/v3/customformat", json=_format_body("WEB", "web"), headers=AUTH
    )
    _profile(client, "default", [["sdtv"]])
    radarr_scored = client.put(
        "/radarr/api/v3/qualityprofile/1",
        json={"formatItems": [{"format": movie.json()["id"], "name": "Remux", "score": 30}]},
        headers=AUTH,
    )
    assert radarr_scored.status_code == 202, radarr_scored.text

    sonarr_scored = client.put(
        "/sonarr/api/v3/qualityprofile/1",
        json={"formatItems": [{"format": series.json()["id"], "name": "WEB", "score": 10}]},
        headers=AUTH,
    )

    assert sonarr_scored.status_code == 202, sonarr_scored.text
    assert _scores(client, "sonarr") == [("WEB", 10)]
    assert _scores(client, "radarr") == [("Remux", 30)]


def test_an_unlabeled_native_condition_is_listed_under_a_name_upstream_accepts(
    client: TestClient,
) -> None:
    """Upstream refuses a condition without a name, so one a native
    client left unlabeled is listed under its implementation. Writing back
    what was read changes nothing: the format stays shared and unlabeled."""

    answer = client.post(
        "/api/v1/custom-formats",
        json={
            "name": "HEVC",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
        },
        headers=AUTH,
    )
    assert answer.status_code == 201, answer.text
    listed = _get(client, "/sonarr/api/v3/customformat")[0]
    assert [entry["name"] for entry in listed["specifications"]] == ["ReleaseTitleSpecification"]

    written = client.put(f"/sonarr/api/v3/customformat/{listed['id']}", json=listed, headers=AUTH)

    assert written.status_code == 202, written.text
    (native,) = _get(client, "/api/v1/custom-formats")
    assert native["media_kinds"] == ["movie", "tv"]
    assert native["specifications"][0]["label"] == ""


def test_two_writes_to_one_shared_format_are_decided_one_after_the_other(
    database: Path,
) -> None:
    """A second Sonarr write to a shared format arriving while the
    first forks it must see the fork, and rewrite the copy as upstream would
    (202), rather than try to fork a format Sonarr no longer shares."""

    app = create_app(database, API_KEY)
    with TestClient(app) as client:
        _native_format(client, "HEVC")
        sonarr_id = _patterns(client, "sonarr")[0][0]
        formats = cast(CustomFormatService, app.state.runtime.formats)
        entered, release = threading.Event(), threading.Event()
        fork = formats.fork

        def paused_fork(*args: Any, **kwargs: Any) -> Any:
            entered.set()
            assert release.wait(30)
            return fork(*args, **kwargs)

        formats.fork = paused_fork  # type: ignore[method-assign]
        answers: dict[str, int] = {}

        def put(name: str, pattern: str) -> None:
            answer = client.put(
                f"/sonarr/api/v3/customformat/{sonarr_id}",
                json=_format_body("HEVC", pattern, id=sonarr_id),
                headers=AUTH,
            )
            answers[name] = answer.status_code

        first = threading.Thread(target=put, args=("first", "first"))
        first.start()
        assert entered.wait(30)
        second = threading.Thread(target=put, args=("second", "second"))
        second.start()
        # The second write reaches its read while the first is mid-fork.
        second.join(0.3)
        release.set()
        first.join(30)
        second.join(30)

        assert answers == {"first": 202, "second": 202}
        assert _patterns(client, "sonarr") == [(sonarr_id, "HEVC", "second")]
        assert _patterns(client, "radarr")[0][2] == "x265"
        assert len(_get(client, "/api/v1/custom-formats")) == 2


def test_reordering_a_shared_formats_conditions_forks_nothing(client: TestClient) -> None:
    """Upstream evaluates every condition, whatever its place, so a
    client writing a shared format's conditions back in another order changed
    nothing to give its kind a copy over."""

    answer = client.post(
        "/api/v1/custom-formats",
        json={
            "name": "HEVC",
            "specifications": [
                {"kind": "release-title", "parameters": {"pattern": "x265"}, "label": "x265"},
                {"kind": "release-title", "parameters": {"pattern": "hevc"}, "label": "hevc"},
            ],
        },
        headers=AUTH,
    )
    assert answer.status_code == 201, answer.text
    listed = _get(client, "/sonarr/api/v3/customformat")[0]
    reordered = {**listed, "specifications": listed["specifications"][::-1]}

    written = client.put(
        f"/sonarr/api/v3/customformat/{listed['id']}", json=reordered, headers=AUTH
    )

    assert written.status_code == 202, written.text
    assert [row["media_kinds"] for row in _get(client, "/api/v1/custom-formats")] == [
        ["movie", "tv"]
    ]


def test_non_video_quality_profile_does_not_project_to_sonarr_or_radarr(
    client: TestClient, database: Path
) -> None:
    from solarr.quality.definitions import QualityGroup, QualityProfile
    from solarr.storage.quality import QualityProfileStore

    _profile(client, "video-hd", [["webdl-1080p"]])

    engine = create_library_engine(database)
    try:
        stored = QualityProfileStore(engine).add(
            QualityProfile(
                None,
                "audio-hq",
                "Audio HQ",
                (QualityGroup(("m4b-128",)),),
                domain="audiobook",
            )
        )
        assert stored.domain == "audiobook"
        assert QualityProfileStore(engine).get("audio-hq").domain == "audiobook"
    finally:
        engine.dispose()

    projected = _projection_rows(database, "qualityprofile")
    assert all(row[2] != "audio-hq" for row in projected)
    assert any(row[2] == "video-hd" for row in projected)

    for surface in ("sonarr", "radarr"):
        listed = _get(client, f"/{surface}/api/v3/qualityprofile")
        assert [row["name"] for row in listed] == ["Video-Hd"]


def test_upstream_importer_does_not_recover_non_video_quality_profile(
    tmp_path: Path,
) -> None:
    from solarr.acquisition.upgrades import ItemFileService
    from solarr.compat.importers import SONARR, UpstreamImporter
    from solarr.library.naming import NamingService
    from solarr.library.service import LibraryDetailService, RootFolderService
    from solarr.policy.profiles import QualityProfileService
    from solarr.quality.definitions import QualityGroup, QualityProfile
    from solarr.storage.database import LibraryStore, migrate
    from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
    from solarr.storage.folders import RootFolderStore
    from solarr.storage.imports import ImportMappingStore
    from solarr.storage.naming import NamingSettingsStore
    from solarr.storage.quality import QualityProfileStore

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    registry = QualityRegistry()
    try:
        profile_store = QualityProfileStore(engine)
        profile_store.add(
            QualityProfile(
                None,
                "hd-1080p",
                "HD-1080p",
                (QualityGroup(("m4b-high",)),),
                domain="audiobook",
            )
        )
        upstream = tmp_path / "sonarr.db"
        connection = sqlite3.connect(upstream)
        try:
            connection.execute(
                "CREATE TABLE CustomFormats (Id INTEGER PRIMARY KEY, Name TEXT, Specifications TEXT)"
            )
            connection.execute(
                "CREATE TABLE QualityProfiles ("
                "Id INTEGER PRIMARY KEY, Name TEXT, Cutoff INTEGER, Items TEXT, "
                "MinFormatScore INTEGER, CutoffFormatScore INTEGER, "
                "UpgradeAllowed INTEGER, FormatItems TEXT)"
            )
            connection.execute(
                "INSERT INTO QualityProfiles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    1,
                    "HD-1080p",
                    7,
                    json.dumps(
                        [
                            {
                                "quality": {"id": 7, "name": "Bluray-1080p"},
                                "items": [],
                                "allowed": True,
                            }
                        ]
                    ),
                    0,
                    0,
                    1,
                    "[]",
                ),
            )
            connection.execute(
                "CREATE TABLE Series (Id INTEGER PRIMARY KEY, Title TEXT, Path TEXT)"
            )
            connection.execute("CREATE TABLE Episodes (SeriesId INTEGER)")
            connection.execute(
                "CREATE TABLE EpisodeFiles ("
                "Id INTEGER PRIMARY KEY, SeriesId INTEGER, RelativePath TEXT, "
                "Size INTEGER, Quality TEXT, SceneName TEXT)"
            )
            connection.commit()
        finally:
            connection.close()

        from solarr.storage.files import ItemFileStore

        importer = UpstreamImporter(
            LibraryStore(engine=engine),
            QualityProfileService(registry, profile_store, writes),
            CustomFormatService(CustomFormatStore(engine), writes),
            ItemFileService(ItemFileStore(engine), writes),
            ImportMappingStore(engine),
            RootFolderService(RootFolderStore(engine), writes),
            LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes),
            NamingService({}, NamingSettingsStore(engine), writes),
            recover_unmapped=True,
        )
        report = importer.run(SONARR, upstream)

        # The audiobook profile must be left untouched; Sonarr gets its own video profile.
        assert profile_store.get("hd-1080p").domain == "audiobook"
        video_profile = profile_store.get("hd-1080p-sonarr")
        assert video_profile.domain == "video"
        assert video_profile.definition_ids == {"bluray-1080p"}
        assert all(note.kind != "recovered" for note in report.notes)
    finally:
        engine.dispose()
