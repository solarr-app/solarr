"""Configured quality size limits constrain acquisition (ADR-0048).

The pure rule first — units, inclusive bounds, disabled and unknown inputs —
then each media module's runtime, then the running host: the native and compat
surfaces over one stored table, and the same verdict in the manual list and the
automatic pick, across a restart.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import tests.discovery_provider
from solarr.api.app import create_app
from solarr.compat.definitions import size_table
from solarr.compat.qualities import definition_ids
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TvModule,
    TvRecord,
)
from solarr.quality.definitions import QualityRegistry
from solarr.quality.sizes import MEGABYTE, SIZE_STEP, SizeLimit, check_size, size_rank
from solarr_plugin_api import EpisodeMetadata, MetadataIdentifier, MetadataKind, MetadataResult

from .conftest import pipeline_plugins

HEADERS = {"X-Api-Key": "api-secret"}
PROFILE: dict[str, Any] = {"key": "web", "name": "WEB", "groups": [["webdl-1080p"]]}

# -- the rule ---------------------------------------------------------------

LIMIT = SizeLimit(10, 20)
RUNTIME = 100
MINIMUM = 10 * MEGABYTE * RUNTIME
MAXIMUM = 20 * MEGABYTE * RUNTIME


@pytest.mark.parametrize(
    ("size", "refused"),
    [
        (MINIMUM - 1, "below"),
        (MINIMUM, None),
        (MINIMUM + (MAXIMUM - MINIMUM) // 2, None),
        (MAXIMUM, None),
        (MAXIMUM + 1, "above"),
    ],
)
def test_bounds_are_inclusive_in_binary_megabytes_per_minute(
    size: int, refused: str | None
) -> None:
    verdict = check_size(LIMIT, size, RUNTIME, "WEBDL-1080p")

    if refused is None:
        assert verdict.refusal is None
        assert verdict.note == ""
    else:
        assert verdict.refusal is not None
        assert f"is {refused} the" in verdict.refusal
        assert "WEBDL-1080p (100 min at" in verdict.refusal


def test_refusal_states_the_actual_size_and_the_limit() -> None:
    verdict = check_size(LIMIT, MAXIMUM + MEGABYTE * 100, RUNTIME, "WEBDL-1080p")

    assert verdict.refusal == (
        "size 2.1 GiB is above the 2.0 GiB maximum for WEBDL-1080p (100 min at 20 MB/min)"
    )
    small = check_size(LIMIT, 500 * MEGABYTE, RUNTIME, "WEBDL-1080p")
    assert small.refusal == (
        "size 500.0 MiB is below the 1000.0 MiB minimum for WEBDL-1080p (100 min at 10 MB/min)"
    )


def test_a_fractional_rate_rounds_per_minute_before_the_runtime_as_upstream_does() -> None:
    # Convert.ToInt64(199.9 MiB) is 209610547 bytes; per 45 minutes that is the
    # exact inclusive maximum.
    per_minute = round(199.9 * MEGABYTE)
    maximum = per_minute * 45
    limit = SizeLimit(1, 199.9)

    assert check_size(limit, maximum, 45, "Unknown").refusal is None
    assert check_size(limit, maximum + 1, 45, "Unknown").refusal is not None


@pytest.mark.parametrize("limit", [None, SizeLimit(), SizeLimit(0, 0)])
def test_a_disabled_limit_says_nothing(limit: SizeLimit | None) -> None:
    assert check_size(limit, 1, 100, "SDTV") == check_size(limit, None, None, "SDTV")
    assert check_size(limit, 1, 100, "SDTV").refusal is None
    assert check_size(limit, 1, 100, "SDTV").note == ""


def test_a_zero_maximum_is_unlimited_above() -> None:
    assert check_size(SizeLimit(0, 0), 10**15, 1, "SDTV").refusal is None
    # Only with no minimum: a zero maximum over a positive minimum is refused
    # as a maximum below the minimum, as the compat write refuses it.
    with pytest.raises(ValueError):
        SizeLimit(1, 0)


@pytest.mark.parametrize(
    ("size", "runtime", "note"),
    [
        (None, 100, "size not checked: release size unknown"),
        (0, 100, "size not checked: release size unknown"),
        (MINIMUM, None, "size not checked: runtime unknown"),
        (MINIMUM, 0, "size not checked: runtime unknown"),
    ],
)
def test_an_unknown_size_or_runtime_is_not_checked_and_says_so(
    size: int | None, runtime: int | None, note: str
) -> None:
    verdict = check_size(LIMIT, size, runtime, "WEBDL-1080p")

    assert verdict.refusal is None
    assert verdict.note == note


@pytest.mark.parametrize(("minimum", "maximum"), [(-1, None), (5, 4), (0, -1)])
def test_an_impossible_limit_is_refused(minimum: float, maximum: float | None) -> None:
    with pytest.raises(ValueError):
        SizeLimit(minimum, maximum)


@pytest.mark.parametrize("surface", ["sonarr", "radarr"])
def test_each_native_quality_is_one_surface_row_so_every_enforced_row_is_answered(
    surface: str,
) -> None:
    # The policy reads one row per native definition; a re-capture that mapped
    # two upstream rows onto one definition would leave one answered but not
    # enforced (ADR-0048 Decision 3), so it has to fail here.
    mapped = definition_ids(QualityRegistry(), surface)

    assert len(set(mapped.values())) == len(mapped)
    assert set(size_table(QualityRegistry(), surface).qualities.values()) == set(mapped)


# -- runtime, per media module ----------------------------------------------

_SERIES = LibraryTarget("tv", "show")
_EPISODES = tuple(
    EpisodeRecord(MediaItem(_SERIES, f"s{season:02d}e{number:02d}"), season, number)
    for season, number in ((0, 1), (1, 1), (1, 2), (1, 3))
)
_TV = TvModule("tv", (TvRecord(_SERIES, "Show", (), _EPISODES),))


def _series(runtime: int | None, episodes: dict[tuple[int, int], int | None]) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Show",
        (MetadataIdentifier("tvdb", "1"),),
        runtime_minutes=runtime,
        episodes=tuple(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", f"{season}{number}"),
                season,
                number,
                "",
                runtime_minutes=minutes,
            )
            for (season, number), minutes in episodes.items()
        ),
    )


def _items(*keys: str) -> tuple[MediaItem, ...]:
    return tuple(MediaItem(_SERIES, key) for key in keys)


def test_a_pack_sums_episode_runtimes_falling_back_to_the_series_runtime() -> None:
    metadata = _series(45, {(1, 1): 50, (1, 2): None, (1, 3): 0})

    assert _TV.runtime_minutes(_items("s01e01"), metadata) == 50
    assert _TV.runtime_minutes(_items("s01e02"), metadata) == 45
    assert _TV.runtime_minutes(_items("s01e01", "s01e02", "s01e03"), metadata) == 140


def test_a_pack_with_any_unknown_episode_runtime_is_unknown_not_partial() -> None:
    metadata = _series(None, {(1, 1): 50, (1, 2): None})

    assert _TV.runtime_minutes(_items("s01e01"), metadata) == 50
    assert _TV.runtime_minutes(_items("s01e01", "s01e02"), metadata) is None
    assert _TV.runtime_minutes(_items("s01e01"), None) is None


def test_specials_are_not_judged_by_size() -> None:
    assert _TV.runtime_minutes(_items("s00e01"), _series(45, {(0, 1): 30})) is None


def test_a_movie_runtime_is_the_works_and_is_never_invented() -> None:
    target = LibraryTarget("movie", "film")
    item = MediaItem(target, "default")
    module = MovieModule(
        "movie", (MovieRecord(target, "Film", (), 2000, (MovieEdition(item, is_default=True),)),)
    )
    identifiers = (MetadataIdentifier("tmdb", "1"),)
    stated = MetadataResult(MetadataKind.MOVIE, "Film", identifiers, runtime_minutes=117)

    assert module.runtime_minutes((item,), stated) == 117
    assert (
        module.runtime_minutes((item,), MetadataResult(MetadataKind.MOVIE, "Film", identifiers))
        is None
    )
    assert module.runtime_minutes((item,), None) is None


# -- the running host ---------------------------------------------------------

Start = Callable[[str], TestClient]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    """Start a host over one database; later starts are restarts."""

    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    opened: list[TestClient] = []

    def started(catalog: str) -> TestClient:
        for previous in opened:
            previous.__exit__(None, None, None)
        opened.clear()
        app = create_app(
            tmp_path / "library.db", "api-secret", library_root=library, plugins=pipeline_plugins()
        )
        client = TestClient(app)
        client.__enter__()
        opened.append(client)
        if client.get("/api/v1/quality-profiles/web", headers=HEADERS).status_code == 404:
            _seed(client, library, tmp_path / "downloads")
        indexer = client.get("/api/v1/indexers/indexer", headers=HEADERS).json()
        indexer["configuration"].pop("catalog", None)
        if catalog:
            indexer["configuration"]["catalog"] = catalog
        replaced = client.put("/api/v1/indexers/indexer", headers=HEADERS, json=indexer)
        assert replaced.status_code == 200, replaced.text
        return client

    yield started
    for client in opened:
        client.__exit__(None, None, None)


def _created(response: Any) -> None:
    assert response.status_code in (200, 201), response.text


def _seed(client: TestClient, library: Path, downloads: Path) -> None:
    _created(client.post("/api/v1/quality-profiles", headers=HEADERS, json=PROFILE))
    _created(
        client.post(
            "/api/v1/root-folders",
            headers=HEADERS,
            json={"path": str(library)},
        )
    )
    _created(
        client.post(
            "/api/v1/metadata-providers",
            headers=HEADERS,
            json={
                "key": "controlled",
                "name": "Controlled",
                "plugin_id": "test.controlled-metadata",
                "configuration": {},
            },
        )
    )
    _created(
        client.post(
            "/api/v1/indexers",
            headers=HEADERS,
            json={
                "key": "indexer",
                "name": "Controlled indexer",
                "plugin_id": "example.pipeline.indexer",
                "configuration": {"endpoint": "http://controlled.invalid", "protocol": "torrent"},
            },
        )
    )
    _created(
        client.post(
            "/api/v1/download-clients",
            headers=HEADERS,
            json={
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(downloads)},
            },
        )
    )


def _add(client: TestClient, kind: str, namespace: str, identifier: str) -> tuple[str, list[str]]:
    added = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": kind,
            "namespace": namespace,
            "id": identifier,
            "profile": "web",
            "root_folder": client.get("/api/v1/root-folders", headers=HEADERS).json()[0]["path"],
        },
    )
    assert added.status_code == 201, added.text
    target = added.json()["target"]
    detail = client.get(f"/api/v1/library/{target}", headers=HEADERS).json()
    return target, [item["key"] for item in detail["items"]]


def _sizes(client: TestClient) -> dict[tuple[str, str], dict[str, Any]]:
    listed = client.get("/api/v1/quality-sizes", headers=HEADERS)
    assert listed.status_code == 200, listed.text
    return {(row["kind"], row["definition"]): row for row in listed.json()}


def _configure(client: TestClient, *changes: dict[str, Any]) -> Any:
    return client.put("/api/v1/quality-sizes", headers=HEADERS, json=list(changes))


def _candidates(client: TestClient, target: str, items: list[str]) -> list[dict[str, Any]]:
    listed = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
    )
    assert listed.status_code == 200, listed.text
    return listed.json()


def _definition(client: TestClient, surface: str, quality_id: int) -> dict[str, Any]:
    rows = client.get(f"/{surface}/api/v3/qualitydefinition", headers={"X-Api-Key": "api-secret"})
    assert rows.status_code == 200, rows.text
    return next(row for row in rows.json() if row["quality"]["id"] == quality_id)


# Movie runtime from the controlled provider is 117 minutes.
_MOVIE_MIN = 10 * MEGABYTE * 117
_MOVIE_MAX = 20 * MEGABYTE * 117
_MOVIE_CATALOG = "sizes:" + ",".join(
    str(size) for size in (_MOVIE_MIN - 1, _MOVIE_MIN, _MOVIE_MAX, _MOVIE_MAX + 1, 0)
)


def test_untouched_limits_are_upstreams_defaults_on_both_surfaces(start: Start) -> None:
    client = start("")
    sizes = _sizes(client)

    assert sizes["tv", "webdl-1080p"] == {
        "kind": "tv",
        "definition": "webdl-1080p",
        "minimum": 4,
        "maximum": 130,
        "preferred": 95,
        "configured": False,
        "default_minimum": 4,
        "default_maximum": 130,
        "default_preferred": 95,
    }
    assert sizes["movie", "bluray-1080p"]["maximum"] is None
    assert sizes["movie", "webdl-1080p"]["maximum"] == 100
    # A quality the kind's upstream table lacks has no row, so no limit.
    assert ("tv", "cam") not in sizes
    assert ("movie", "cam") in sizes


def test_native_and_compat_writes_share_one_durable_table_across_a_restart(
    start: Start,
) -> None:
    client = start("")
    before = _definition(client, "radarr", 3)

    written = _configure(
        client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20}
    )
    assert written.status_code == 200, written.text
    row = next(
        entry
        for entry in written.json()
        if (entry["kind"], entry["definition"]) == ("movie", "webdl-1080p")
    )
    assert row == {
        "kind": "movie",
        "definition": "webdl-1080p",
        "minimum": 10,
        "maximum": 20,
        "preferred": 20,
        "configured": True,
        # The captured Radarr default stays visible beside the stored row.
        "default_minimum": 0,
        "default_maximum": 100,
        "default_preferred": 95,
    }
    # The compat read answers the native write, keeping the upstream preference
    # clamped into the new range.
    after = _definition(client, "radarr", 3)
    assert (after["minSize"], after["maxSize"]) == (10, 20)
    assert after["preferredSize"] == min(before["preferredSize"], 20)
    # The Sonarr row for the same native quality is its own.
    assert _definition(client, "sonarr", 3)["minSize"] == 4

    compat = client.put(
        "/sonarr/api/v3/qualitydefinition/update",
        headers=HEADERS,
        json=[{**_definition(client, "sonarr", 3), "minSize": 6, "maxSize": 50}],
    )
    assert compat.status_code == 202, compat.text
    assert _sizes(client)["tv", "webdl-1080p"] == {
        "kind": "tv",
        "definition": "webdl-1080p",
        "minimum": 6,
        "maximum": 50,
        "preferred": 95,
        "configured": True,
        "default_minimum": 4,
        "default_maximum": 130,
        "default_preferred": 95,
    }

    restarted = start("")
    sizes = _sizes(restarted)
    assert (sizes["movie", "webdl-1080p"]["minimum"], sizes["movie", "webdl-1080p"]["maximum"]) == (
        10,
        20,
    )
    assert sizes["tv", "webdl-1080p"]["minimum"] == 6
    assert _definition(restarted, "radarr", 3) == after


def test_a_reset_forgets_the_stored_row_so_both_surfaces_answer_the_default(
    start: Start,
) -> None:
    client = start("")
    native_default = _sizes(client)["movie", "webdl-1080p"]
    compat_default = _definition(client, "radarr", 3)
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20})
    _configure(client, {"kind": "tv", "definition": "webdl-1080p", "minimum": 6, "maximum": 50})
    assert _definition(client, "radarr", 3) != compat_default

    reset = client.delete("/api/v1/quality-sizes/movie/webdl-1080p", headers=HEADERS)

    assert reset.status_code == 200, reset.text
    answered = {(row["kind"], row["definition"]): row for row in reset.json()}
    assert answered["movie", "webdl-1080p"] == native_default
    assert native_default["configured"] is False
    assert _sizes(client)["movie", "webdl-1080p"] == native_default
    assert _definition(client, "radarr", 3) == compat_default
    # Only the named kind's row is forgotten.
    assert _sizes(client)["tv", "webdl-1080p"]["configured"] is True
    assert _definition(client, "sonarr", 3)["minSize"] == 6

    # Resetting a row already at its default is a no-op, not an error.
    again = client.delete("/api/v1/quality-sizes/movie/webdl-1080p", headers=HEADERS)
    assert again.status_code == 200, again.text
    assert _sizes(start(""))["movie", "webdl-1080p"] == native_default


def test_reset_all_forgets_every_kinds_stored_rows_in_one_write(start: Start) -> None:
    client = start("")
    native_default = _sizes(client)
    compat_default = {surface: _definition(client, surface, 3) for surface in ("sonarr", "radarr")}
    # A compat-only row (no native definition) is not the native table's to reset.
    radarr = client.get("/radarr/api/v3/qualitydefinition", headers={"X-Api-Key": "api-secret"})
    dvdr = next(row for row in radarr.json() if row["quality"]["name"] == "DVD-R")
    written = client.put(
        "/radarr/api/v3/qualitydefinition/update",
        headers=HEADERS,
        json=[{**dvdr, "minSize": 1, "maxSize": 2, "preferredSize": 2}],
    )
    assert written.status_code == 202, written.text
    _configure(
        client,
        {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20},
        {"kind": "tv", "definition": "webdl-1080p", "minimum": 6, "maximum": 50},
        {"kind": "tv", "definition": "sdtv", "minimum": 2, "maximum": 100},
    )

    reset = client.delete("/api/v1/quality-sizes", headers=HEADERS)

    assert reset.status_code == 200, reset.text
    assert {(row["kind"], row["definition"]): row for row in reset.json()} == native_default
    assert _sizes(start("")) == native_default
    for surface, row in compat_default.items():
        assert _definition(client, surface, 3) == row
    assert _definition(client, "radarr", dvdr["quality"]["id"])["minSize"] == 1
    # A table already at its defaults resets unchanged.
    again = client.delete("/api/v1/quality-sizes", headers=HEADERS)
    assert again.status_code == 200, again.text
    assert _sizes(client) == native_default


@pytest.mark.parametrize("path", ["books/webdl-1080p", "tv/cam", "tv/nonsense"])
def test_resetting_an_unknown_row_is_not_found(start: Start, path: str) -> None:
    client = start("")
    before = _sizes(client)

    missing = client.delete(f"/api/v1/quality-sizes/{path}", headers=HEADERS)

    assert missing.status_code == 404, missing.text
    assert _sizes(client) == before


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "books", "definition": "webdl-1080p", "minimum": 1},
        {"kind": "tv", "definition": "cam", "minimum": 1},
        {"kind": "tv", "definition": "nonsense", "minimum": 1},
        {"kind": "tv", "definition": "webdl-1080p", "minimum": -1},
        {"kind": "tv", "definition": "webdl-1080p", "minimum": 5, "maximum": 4},
    ],
)
def test_an_impossible_change_is_refused_and_stores_nothing(
    start: Start, change: dict[str, Any]
) -> None:
    client = start("")
    before = _sizes(client)

    refused = _configure(
        client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 1}, change
    )

    assert refused.status_code == 422, refused.text
    assert _sizes(client) == before


def test_manual_results_and_the_automatic_pick_share_the_movie_verdict(start: Start) -> None:
    client = start(_MOVIE_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    assert (
        _configure(
            client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20}
        ).status_code
        == 200
    )

    listed = {row["title"].rsplit("-", 1)[1]: row for row in _candidates(client, target, items)}

    assert {key: row["accepted"] for key, row in listed.items()} == {
        "SIZE0": False,
        "SIZE1": True,
        "SIZE2": True,
        "SIZE3": False,
        "SIZE4": True,
    }
    assert listed["SIZE0"]["reason"] == (
        "size 1.1 GiB is below the 1.1 GiB minimum for WEBDL-1080p (117 min at 10 MB/min)"
    )
    assert listed["SIZE3"]["reason"].startswith("size 2.3 GiB is above the 2.3 GiB maximum")
    assert listed["SIZE3"]["grabbable"] is True
    assert listed["SIZE1"]["reason"] == "accepted as WEBDL-1080p scoring 0"
    assert listed["SIZE4"]["reason"] == (
        "accepted as WEBDL-1080p scoring 0; size not checked: release size unknown"
    )

    # The automatic search never takes a refused release, however well seeded.
    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )
    assert started.status_code == 201, started.text
    assert started.json()["release"]["title"].endswith(("SIZE1", "SIZE2", "SIZE4"))
    rejected = {
        row["title"].rsplit("-", 1)[1]: row["reason"] for row in started.json()["rejections"]
    }
    assert rejected == {"SIZE0": listed["SIZE0"]["reason"], "SIZE3": listed["SIZE3"]["reason"]}
    assert {row["category"] for row in started.json()["rejections"]} == {"size"}


def test_a_person_may_grab_over_a_size_refusal(start: Start) -> None:
    client = start(_MOVIE_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20})
    refused = next(
        row for row in _candidates(client, target, items) if row["title"].endswith("SIZE3")
    )

    grabbed = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": refused["id"]},
    )

    assert grabbed.status_code == 201, grabbed.text
    assert grabbed.json()["state"] == "grabbed"
    assert grabbed.json()["message"] == f"grabbed over the profile: {refused['reason']}"


def test_a_blocked_release_states_the_blocklist_before_its_size(start: Start) -> None:
    """Claim, blocklist, profile, size (ADR-0046 Decision 3, ADR-0048 Decision 1).

    A release that is both blocked and outside its size limit reports the
    person's block, while an unblocked release outside the limit still reports
    its size, so each refusal names the gate that refused it.
    """

    client = start(_MOVIE_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    oversized = next(
        row for row in _candidates(client, target, items) if row["title"].endswith("SIZE3")
    )
    grabbed = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": oversized["id"]},
    )
    assert grabbed.status_code == 201, grabbed.text
    blocked = client.post(
        "/api/v1/blocklist",
        headers=HEADERS,
        json={"acquisitions": [grabbed.json()["id"]], "remove": True},
    )
    assert blocked.status_code == 200, blocked.text
    entry = blocked.json()["outcomes"][0]["entry"]
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20})

    listed = {row["title"].rsplit("-", 1)[1]: row for row in _candidates(client, target, items)}

    assert listed["SIZE3"]["accepted"] is False
    assert listed["SIZE3"]["blocklist_id"] == entry["id"]
    assert listed["SIZE3"]["reason"] == (
        f"release is blocklisted since {entry['created'][:10]}: Manually blocklisted"
    )
    assert listed["SIZE0"]["blocklist_id"] is None
    assert listed["SIZE0"]["reason"].startswith("size 1.1 GiB is below the 1.1 GiB minimum")


def test_disabled_limits_keep_the_previous_verdicts(start: Start) -> None:
    client = start(_MOVIE_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 0})

    listed = _candidates(client, target, items)

    assert all(row["accepted"] for row in listed)
    assert {row["reason"] for row in listed} == {"accepted as WEBDL-1080p scoring 0"}


def test_limits_survive_a_restart_into_the_decision(start: Start) -> None:
    client = start(_MOVIE_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 10, "maximum": 20})

    restarted = start(_MOVIE_CATALOG)
    listed = {
        row["title"].rsplit("-", 1)[1]: row["accepted"]
        for row in _candidates(restarted, target, items)
    }

    assert listed == {"SIZE0": False, "SIZE1": True, "SIZE2": True, "SIZE3": False, "SIZE4": True}


_BREAKING_BAD = tests.discovery_provider.breaking_bad


def _with_runtimes(runtime: int | None, episodes: tuple[int | None, int | None]) -> MetadataResult:
    original = _BREAKING_BAD()
    return MetadataResult(
        original.kind,
        original.title,
        original.identifiers,
        year=original.year,
        runtime_minutes=runtime,
        episodes=tuple(
            EpisodeMetadata(
                episode.identifier,
                episode.season,
                episode.number,
                episode.title,
                runtime_minutes=minutes,
            )
            for episode, minutes in zip(original.episodes, episodes, strict=True)
        ),
    )


# Episode runtimes 50 and 60: a pack of both runs 110 minutes.
_PACK_MIN = 4 * MEGABYTE * 110
_PACK_MAX = 130 * MEGABYTE * 110


def test_a_season_pack_is_judged_against_the_sum_of_its_episodes(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        tests.discovery_provider, "breaking_bad", lambda: _with_runtimes(45, (50, 60))
    )
    sizes = (_PACK_MIN - 1, _PACK_MIN, _PACK_MAX, _PACK_MAX + 1)
    client = start("packsizes:" + ",".join(str(size) for size in sizes))
    target, items = _add(client, "series", "tvdb", "81189")

    # Untouched: Sonarr's own WEBDL-1080p default of 4 to 130 MB/min.
    listed = {row["title"].rsplit("-", 1)[1]: row for row in _candidates(client, target, items)}

    assert {key: row["accepted"] for key, row in listed.items()} == {
        "SIZE0": False,
        "SIZE1": True,
        "SIZE2": True,
        "SIZE3": False,
    }
    assert "(110 min at 4 MB/min)" in listed["SIZE0"]["reason"]
    assert "(110 min at 130 MB/min)" in listed["SIZE3"]["reason"]


def test_a_series_without_runtime_is_not_checked_and_says_so(start: Start) -> None:
    client = start("packsizes:1,10000000000000")
    target, items = _add(client, "series", "tvdb", "81189")

    listed = _candidates(client, target, items)

    assert [row["accepted"] for row in listed] == [True, True]
    assert {row["reason"] for row in listed} == {
        "accepted as WEBDL-1080p scoring 0; size not checked: runtime unknown"
    }


# -- the seeders gate beside it -----------------------------------------------

# Three releases of unknown size, seeded 0, 1 and 2 in order.
_SEEDED_CATALOG = "sizes:0,0,0"


def _require_seeders(client: TestClient, minimum: str) -> None:
    indexer = client.get("/api/v1/indexers/indexer", headers=HEADERS).json()
    indexer["configuration"]["minimum_seeders"] = minimum
    replaced = client.put("/api/v1/indexers/indexer", headers=HEADERS, json=indexer)
    assert replaced.status_code == 200, replaced.text


def test_a_release_below_its_indexers_minimum_seeders_is_refused(start: Start) -> None:
    """Upstream's TorrentSeedingSpecification: refused below, accepted at the minimum."""

    client = start(_SEEDED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _require_seeders(client, "1")

    listed = {row["title"].rsplit("-", 1)[1]: row for row in _candidates(client, target, items)}

    assert {key: row["accepted"] for key, row in listed.items()} == {
        "SIZE0": False,
        "SIZE1": True,
        "SIZE2": True,
    }
    assert listed["SIZE0"]["reason"] == "seeders 0 is below the indexer's 1 minimum"
    assert listed["SIZE0"]["grabbable"] is True

    _require_seeders(client, "2")
    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )

    assert started.status_code == 201, started.text
    assert started.json()["release"]["title"].endswith("SIZE2")
    rejected = {
        row["title"].rsplit("-", 1)[1]: (row["category"], row["reason"])
        for row in started.json()["rejections"]
    }
    assert rejected == {
        "SIZE0": ("seeders", "seeders 0 is below the indexer's 2 minimum"),
        "SIZE1": ("seeders", "seeders 1 is below the indexer's 2 minimum"),
    }


def test_an_indexer_without_a_minimum_refuses_no_release_for_its_seeders(start: Start) -> None:
    client = start(_SEEDED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")

    assert all(row["accepted"] for row in _candidates(client, target, items))


@pytest.mark.parametrize("misbehaving", ["raise", "text"])
def test_a_minimum_the_plugin_cannot_state_refuses_no_release(
    start: Start, misbehaving: str
) -> None:
    client = start(_SEEDED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _require_seeders(client, misbehaving)

    assert all(row["accepted"] for row in _candidates(client, target, items))


def test_a_person_may_grab_over_a_seeders_refusal(start: Start) -> None:
    client = start(_SEEDED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _require_seeders(client, "1")
    refused = next(
        row for row in _candidates(client, target, items) if row["title"].endswith("SIZE0")
    )

    grabbed = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": refused["id"]},
    )

    assert grabbed.status_code == 201, grabbed.text
    assert grabbed.json()["state"] == "grabbed"


# -- preferred size -----------------------------------------------
#
# Upstream's DownloadDecisionComparer.CompareSize (Sonarr and Radarr develop):
# closest to preferred × runtime wins, else the largest, both in 200 MB steps
# truncated toward zero.


def test_the_release_closest_to_the_preferred_size_ranks_first() -> None:
    target = 10 * MEGABYTE * 100  # 10 MB/min over 100 minutes

    near = size_rank(10, target + SIZE_STEP, 100)
    far = size_rank(10, target + 3 * SIZE_STEP, 100)
    below = size_rank(10, target - 2 * SIZE_STEP, 100)

    assert near > below > far
    assert size_rank(10, target, 100) == 0


def test_sizes_within_one_200_mb_step_of_each_other_tie() -> None:
    target = 10 * MEGABYTE * 100

    # Truncated toward zero: anything less than a step away ranks as exact,
    # on either side of the preference.
    assert size_rank(10, target + SIZE_STEP - 1, 100) == size_rank(10, target, 100)
    assert size_rank(10, target - SIZE_STEP + 1, 100) == size_rank(10, target, 100)
    assert size_rank(10, target + SIZE_STEP, 100) < size_rank(10, target, 100)
    # The largest-wins fallback steps the same way.
    assert size_rank(None, SIZE_STEP * 5 + 1, 100) == size_rank(None, SIZE_STEP * 6 - 1, 100)


@pytest.mark.parametrize(("preferred", "runtime"), [(None, 100), (10, None), (10, 0)])
def test_no_preference_or_no_runtime_ranks_the_largest_first(
    preferred: float | None, runtime: int | None
) -> None:
    assert size_rank(preferred, 9 * SIZE_STEP, runtime) > size_rank(
        preferred, 2 * SIZE_STEP, runtime
    )
    assert size_rank(preferred, None, runtime) == 0


def test_a_zero_preference_ranks_the_smallest_first() -> None:
    assert size_rank(0, SIZE_STEP, 60) > size_rank(0, 5 * SIZE_STEP, 60)


def test_a_fractional_preference_rounds_per_minute_before_the_runtime() -> None:
    # Convert.ToInt64(199.9 MiB) per minute, times 45: the exact target.
    target = round(199.9 * MEGABYTE) * 45

    assert size_rank(199.9, target + SIZE_STEP - 1, 45) == 0
    assert size_rank(199.9, target + SIZE_STEP, 45) == -SIZE_STEP


def test_a_native_write_states_or_keeps_the_preference(start: Start) -> None:
    client = start("")

    stated = _configure(
        client,
        {
            "kind": "movie",
            "definition": "webdl-1080p",
            "minimum": 5,
            "maximum": 50,
            "preferred": 30,
        },
    )
    assert stated.status_code == 200, stated.text
    assert _sizes(client)["movie", "webdl-1080p"]["preferred"] == 30
    assert _definition(client, "radarr", 3)["preferredSize"] == 30

    # Omitted: kept, clamped into a range that moved past it.
    _configure(client, {"kind": "movie", "definition": "webdl-1080p", "minimum": 5, "maximum": 20})
    assert _sizes(client)["movie", "webdl-1080p"]["preferred"] == 20

    # Stated as null: prefer the largest, which upstream answers by omission.
    _configure(
        client,
        {"kind": "movie", "definition": "webdl-1080p", "minimum": 5, "preferred": None},
    )
    assert _sizes(client)["movie", "webdl-1080p"]["preferred"] is None
    assert "preferredSize" not in _definition(client, "radarr", 3)


@pytest.mark.parametrize(("preferred", "maximum"), [(4, 50), (51, 50), (-1, None)])
def test_a_preference_outside_the_range_is_refused(
    start: Start, preferred: float, maximum: float | None
) -> None:
    client = start("")
    before = _sizes(client)

    refused = _configure(
        client,
        {
            "kind": "movie",
            "definition": "webdl-1080p",
            "minimum": 5,
            "maximum": maximum,
            "preferred": preferred,
        },
    )

    assert refused.status_code == 422, refused.text
    assert _sizes(client) == before


# Equally seeded, so only size separates them; 117 minutes of movie runtime.
_PREFERRED_CATALOG = "evensizes:" + ",".join(
    str(size) for size in (5 * MEGABYTE * 117, 10 * MEGABYTE * 117, 30 * MEGABYTE * 117)
)


def test_selection_prefers_the_release_closest_to_the_preferred_size(start: Start) -> None:
    client = start(_PREFERRED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _configure(
        client,
        {"kind": "movie", "definition": "webdl-1080p", "minimum": 0, "preferred": 9},
    )

    listed = [row["title"].rsplit("-", 1)[1] for row in _candidates(client, target, items)]
    assert listed == ["SIZE1", "SIZE0", "SIZE2"]

    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )
    assert started.status_code == 201, started.text
    assert started.json()["release"]["title"].endswith("SIZE1")


def test_selection_without_a_preference_takes_the_largest(start: Start) -> None:
    client = start(_PREFERRED_CATALOG)
    target, items = _add(client, "movie", "tmdb", "78")
    _configure(
        client,
        {"kind": "movie", "definition": "webdl-1080p", "minimum": 0, "preferred": None},
    )

    listed = [row["title"].rsplit("-", 1)[1] for row in _candidates(client, target, items)]

    assert listed == ["SIZE2", "SIZE1", "SIZE0"]


def test_size_rank_respects_custom_domain_step() -> None:
    small = 250 * MEGABYTE
    large = 320 * MEGABYTE

    # Under the default 200 MB step, both truncate to 200 MB and tie.
    assert size_rank(None, small, None) == size_rank(None, large, None)
    # With a 10 MB step (e.g. an audio domain), they distinguish cleanly.
    assert size_rank(None, large, None, step=10 * MEGABYTE) > size_rank(
        None, small, None, step=10 * MEGABYTE
    )
