"""Direct tests for the compatibility routing quirks and the library reads.

The replay harness (`tests/test_compat_replay.py`) covers what the ecosystem
actually sent. Several things it cannot cover are exercised here instead: the
path folding, whose captured requests are all owed to later slices; the 401
answer on every mounted endpoint rather than only the one the capture probed;
and every branch of the slice 2.3 library projection the recorded library does
not reach, above all a library with files in it.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from starlette.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from solarr.acquisition.upgrades import ItemFileService
from solarr.api.app import create_app
from solarr.compat.kernel import NormalizedPaths
from solarr.compat.library import (
    PresentFile,
    episode_file_payload,
    movie_file_payload,
)
from solarr.compat.qualities import row as quality_row
from solarr.files.records import ItemFile
from solarr.library.service import LibraryDetailService
from solarr.media import LibraryTarget

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}

SPECS = Path(__file__).parent / "fixtures" / "compat_scope" / "openapi"

# Every compatibility read slice 2.2 mounts, as the surface that mounts it.
MOUNTED = (
    ("sonarr", "system/status"),
    ("sonarr", "health"),
    ("sonarr", "rootfolder"),
    ("sonarr", "tag"),
    ("sonarr", "qualitydefinition"),
    ("sonarr", "qualityprofile"),
    ("sonarr", "languageprofile"),
    ("radarr", "system/status"),
    ("radarr", "health"),
    ("radarr", "rootfolder"),
    ("radarr", "tag"),
    ("radarr", "qualitydefinition"),
    ("radarr", "qualityprofile"),
)

HEALTH = (("sonarr", "health"), ("radarr", "health"))


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "library.db"


@pytest.fixture
def client(database: Path) -> Iterator[TestClient]:
    with TestClient(create_app(database, API_KEY)) as started:
        yield started


@pytest.mark.parametrize(("surface", "resource"), MOUNTED)
def test_every_mounted_read_answers_the_recorded_401_without_a_key(
    client: TestClient, surface: str, resource: str
) -> None:
    """Upstream's rejection is a bare 401: no body, and no version headers."""

    answer = client.get(f"/{surface}/api/v3/{resource}")

    assert answer.status_code == 401
    assert answer.content == b""
    assert answer.headers.get("Server") == "Kestrel"
    assert "X-Application-Version" not in answer.headers


@pytest.mark.parametrize(("surface", "resource"), HEALTH)
def test_every_mounted_read_answers_with_a_key(
    client: TestClient, surface: str, resource: str
) -> None:
    answer = client.get(f"/{surface}/api/v3/{resource}", headers={"X-Api-Key": API_KEY})

    assert answer.status_code == 200
    assert answer.headers["X-Application-Version"]


def test_seerr_can_create_and_rediscover_a_durable_requester_tag(database: Path) -> None:
    """Seerr creates the user tag before it submits the series request."""

    with TestClient(create_app(database, API_KEY)) as first:
        created = first.post(
            "/sonarr/api/v3/tag",
            headers=AUTH,
            json={"label": "1-nico"},
        )

        assert created.status_code == 201
        assert created.json() == {"label": "1-nico", "id": 1}
        assert created.headers["Location"] == "/api/v3/tag/1"
        assert first.get("/sonarr/api/v3/tag", headers=AUTH).json() == [
            {"label": "1-nico", "id": 1}
        ]
        assert first.get("/radarr/api/v3/tag", headers=AUTH).json() == []

    with TestClient(create_app(database, API_KEY)) as restarted:
        assert restarted.get("/sonarr/api/v3/tag", headers=AUTH).json() == [
            {"label": "1-nico", "id": 1}
        ]


def test_tag_creation_requires_authentication_and_a_nonblank_label(client: TestClient) -> None:
    unauthenticated = client.post("/sonarr/api/v3/tag", json={"label": "1-nico"})
    invalid = client.post("/sonarr/api/v3/tag", headers=AUTH, json={"label": "  "})

    assert unauthenticated.status_code == 401
    assert unauthenticated.content == b""
    assert invalid.status_code == 400
    assert invalid.json()[0]["propertyName"] == "label"


@pytest.mark.parametrize(
    "path",
    (
        "/sonarr/api/v3/qualityProfile",
        "/sonarr/API/V3/QualityProfile",
        "/radarr/api/v3/qualityProfile",
        "/sonarr/API/V3/Series",
        "/sonarr/api/v3/Series/",
    ),
)
def test_upstream_routing_is_case_insensitive(client: TestClient, path: str) -> None:
    """Recorded traffic reaches `qualityProfile` and `qualityprofile` alike."""

    assert client.get(path, headers={"X-Api-Key": API_KEY}).status_code == 200


def test_case_insensitive_routing_survives_a_reverse_proxy_root_path() -> None:
    """Seerr keeps its upstream casing when Solarr is mounted below a URL prefix."""

    captured: dict[str, object] = {}

    async def endpoint(scope: Scope, _receive: Receive, _send: Send) -> None:
        captured.update(scope)

    async def receive() -> Message:
        return {"type": "http.request"}

    async def send(_message: Message) -> None:
        return None

    async def invoke() -> None:
        path = "/user/solarr/radarr/api/v3/qualityProfile"
        await NormalizedPaths(endpoint)(
            cast(
                Scope,
                {
                    "type": "http",
                    "path": path,
                    "raw_path": path.encode(),
                    "root_path": "/user/solarr",
                },
            ),
            receive,
            send,
        )

    asyncio.run(invoke())

    assert captured["path"] == "/user/solarr/radarr/api/v3/qualityprofile"


@pytest.mark.parametrize("path", ("/sonarr/api/v3/tag/", "/radarr/api/v3/system/status/"))
def test_a_trailing_slash_is_the_same_endpoint(client: TestClient, path: str) -> None:
    """Upstream answers the resource, not a redirect."""

    answer = client.get(path, headers={"X-Api-Key": API_KEY}, follow_redirects=False)

    assert answer.status_code == 200


def test_the_native_api_keeps_its_own_paths(client: TestClient) -> None:
    """The folding is a compatibility quirk; it must not reach `/api/v1`."""

    assert client.get("/API/V1/health", headers={"X-Api-Key": API_KEY}).status_code == 404
    assert client.get("/api/v1/health", headers={"X-Api-Key": API_KEY}).status_code == 200


@pytest.mark.parametrize("surface", ("sonarr", "radarr"))
def test_an_unknown_compat_path_is_a_bodiless_404(client: TestClient, surface: str) -> None:
    answer = client.get(f"/{surface}/api/v3/nothing-here", headers={"X-Api-Key": API_KEY})

    assert answer.status_code == 404
    assert answer.content == b""


@dataclass(frozen=True, slots=True)
class Seeded:
    """A library equivalent in shape to the one the slice 2.0 capture recorded.

    Small on purpose: four episodes rather than eighty, but with the same
    features the recorded body exercises — a season 0 of specials alongside a
    numbered season, a movie work that expands to more than one edition item,
    and one root folder per surface.
    """

    client: TestClient
    tv_root: Path
    movie_root: Path


def _seed_series(client: TestClient, root: Path) -> None:
    answer = client.post(
        "/api/v1/series",
        headers=AUTH,
        json={
            "key": "breaking-bad",
            "title": "Breaking Bad",
            "tvdb_id": 81189,
            "tmdb_id": 1396,
            "imdb_id": "tt0903747",
            "details": {
                "path": "/tv/Breaking Bad",
                "monitored": False,
                "added": "2026-08-22T13:13:10Z",
                "root_folder": str(root),
            },
            # Unmonitored throughout, as the whole recorded library is: every
            # one of its 80 episodes answers `monitored: false`, which is why
            # its recorded `episodeCount` is 0 in every season.
            "episodes": [
                {
                    "key": "s00e01",
                    "season": 0,
                    "number": 1,
                    "air_date": "2009-02-17",
                    "monitored": False,
                },
                {
                    "key": "s00e02",
                    "season": 0,
                    "number": 2,
                    "air_date": "2020-02-16",
                    "monitored": False,
                },
                {
                    "key": "s01e01",
                    "season": 1,
                    "number": 1,
                    "air_date": "2008-01-20",
                    "absolute_numbers": [1],
                    "monitored": False,
                },
                {
                    "key": "s01e02",
                    "season": 1,
                    "number": 2,
                    "air_date": "2008-01-27",
                    "monitored": False,
                },
            ],
        },
    )
    assert answer.status_code == 200, answer.text


def _seed_movies(client: TestClient, root: Path) -> None:
    for body in (
        {
            "key": "blade-runner-2049",
            "title": "Blade Runner 2049",
            "year": 2017,
            "tmdb_id": 335984,
            "imdb_id": "tt1856101",
            "details": {
                "path": "/movies/Blade Runner 2049 (2017)",
                "added": "2026-08-22T13:13:11Z",
                "root_folder": str(root),
            },
            # A work with two edition items, which upstream has no concept for.
            "editions": [
                {"key": "theatrical", "is_default": True},
                {"key": "final-cut", "aliases": ["Final Cut"]},
            ],
        },
        {
            "key": "blade-runner",
            "title": "Blade Runner",
            "year": 1982,
            "tmdb_id": 78,
            "imdb_id": "tt0083658",
            "details": {
                "path": "/movies/Blade Runner (1982)",
                "added": "2026-08-22T13:13:40Z",
                "root_folder": str(root),
            },
            "editions": [{"key": "theatrical", "is_default": True}],
        },
    ):
        answer = client.post("/api/v1/movies", headers=AUTH, json=body)
        assert answer.status_code == 200, answer.text


@pytest.fixture
def seeded(client: TestClient, tmp_path: Path) -> Seeded:
    tv_root = tmp_path / "tv"
    movie_root = tmp_path / "movies"
    for name, path in (("tv", tv_root), ("movies", movie_root)):
        path.mkdir()
        created = client.post(
            "/api/v1/root-folders", headers=AUTH, json={"name": name, "path": str(path)}
        )
        assert created.status_code == 201, created.text
    _seed_series(client, tv_root)
    _seed_movies(client, movie_root)
    return Seeded(client, tv_root, movie_root)


def _rows(client: TestClient, path: str) -> list[dict[str, Any]]:
    answer = client.get(path, headers=AUTH)
    assert answer.status_code == 200, answer.text
    return cast("list[dict[str, Any]]", answer.json())


def _runtime(client: TestClient) -> Any:
    """The running host, for the state no native route exposes a write for."""

    return cast("Any", client.app).state.runtime


def _files(client: TestClient) -> ItemFileService:
    return cast("ItemFileService", _runtime(client).item_files)


def _monitoring(client: TestClient) -> LibraryDetailService:
    return cast("LibraryDetailService", _runtime(client).details)


def _record_file(client: TestClient, target: LibraryTarget, item: str, size: int) -> None:
    _files(client).record(
        ItemFile(
            None,
            target,
            item,
            f"/tv/Breaking Bad/{item}.mkv",
            "hdtv-720p",
            size=size,
            release_title=f"Breaking.Bad.{item.upper()}.720p.HDTV.x264-CTU",
        )
    )


def _projection_rows(database: Path) -> int:
    with sqlite3.connect(database) as connection:
        return cast(
            "int", connection.execute("SELECT count(*) FROM compat_resource_ids").fetchone()[0]
        )


def test_root_folders_answer_this_hosts_own_disk(seeded: Seeded) -> None:
    """`freeSpace` and `accessible` describe this machine, not the recording's."""

    rows = _rows(seeded.client, "/sonarr/api/v3/rootfolder")

    assert [row["path"] for row in rows] == [str(seeded.tv_root)]
    assert all(row["accessible"] for row in rows)
    assert all(row["freeSpace"] > 0 for row in rows)
    assert all(row["unmappedFolders"] == [] for row in rows)


def test_a_root_folder_that_is_not_there_is_not_accessible(seeded: Seeded) -> None:
    seeded.tv_root.rmdir()

    row = next(
        row
        for row in _rows(seeded.client, "/sonarr/api/v3/rootfolder")
        if row["path"] == str(seeded.tv_root)
    )

    assert row["accessible"] is False
    assert row["freeSpace"] == 0


def test_a_root_folder_nothing_is_stored_under_reaches_no_surface(seeded: Seeded) -> None:
    """Which surface a folder belongs to is a fact about its content, so an
    empty one belongs to neither rather than to both."""

    (seeded.tv_root.parent / "unused").mkdir()
    created = seeded.client.post(
        "/api/v1/root-folders",
        headers=AUTH,
        json={"path": str(seeded.tv_root.parent / "unused")},
    )
    assert created.status_code == 201, created.text

    for surface in ("sonarr", "radarr"):
        paths = [row["path"] for row in _rows(seeded.client, f"/{surface}/api/v3/rootfolder")]
        assert str(seeded.tv_root.parent / "unused") not in paths


@pytest.mark.parametrize(
    "path",
    (
        "/sonarr/api/v3/rootfolder",
        "/radarr/api/v3/rootfolder",
        "/sonarr/api/v3/series",
        "/radarr/api/v3/movie",
    ),
)
def test_an_empty_library_answers_an_empty_collection(client: TestClient, path: str) -> None:
    assert _rows(client, path) == []


def test_a_target_with_no_details_row_reads_as_the_native_default(seeded: Seeded) -> None:
    """The compat answer for an unstated flag is the native model's, not a second one.

    Every native write records details, so a target without them comes from a
    library written before the details table existed. `TargetDetails.monitored`
    defaults to true for such a target, and the surface has to say the same
    thing the native API says about it — a target that read monitored on one
    transport and unmonitored on the other would be a disagreement inside one
    host rather than a gap in what Solarr knows.
    """

    _monitoring(seeded.client).forget_target(LibraryTarget("tv", "breaking-bad"))

    (series,) = _rows(seeded.client, "/sonarr/api/v3/series")

    assert series["monitored"] is True
    assert series["path"] == ""
    assert series["rootFolderPath"] == ""
    assert series["added"] == ""


def test_the_series_read_says_nothing_it_does_not_know(seeded: Seeded) -> None:
    """ADR-0026 Decision 2: absent metadata is answered empty, never invented."""

    (series,) = _rows(seeded.client, "/sonarr/api/v3/series")

    assert series["overview"] == ""
    assert series["network"] == ""
    assert series["certification"] == ""
    assert series["status"] == ""
    assert series["runtime"] == 0
    assert series["images"] == []
    assert series["genres"] == []
    assert series["ratings"] == {"votes": 0, "value": 0}
    assert series["originalLanguage"] == {"id": 0, "name": ""}


def test_statistics_count_the_files_that_are_present(seeded: Seeded) -> None:
    """A file makes its episode available whether or not the host monitors it."""

    target = LibraryTarget("tv", "breaking-bad")
    _record_file(seeded.client, target, "s01e01", 1_000)
    _record_file(seeded.client, target, "s01e02", 2_000)

    (series,) = _rows(seeded.client, "/sonarr/api/v3/series")
    statistics = cast("dict[str, Any]", series["statistics"])
    season_one = next(
        season
        for season in cast("list[dict[str, Any]]", series["seasons"])
        if season["seasonNumber"] == 1
    )

    assert statistics["episodeFileCount"] == 2
    assert statistics["episodeCount"] == 2
    assert statistics["sizeOnDisk"] == 3_000
    assert statistics["releaseGroups"] == ["CTU"]
    assert statistics["percentOfEpisodes"] == 100
    assert season_one["statistics"]["episodeFileCount"] == 2
    assert season_one["statistics"]["sizeOnDisk"] == 3_000


def test_a_multi_episode_file_counts_its_size_once(seeded: Seeded) -> None:
    """One file covering two episodes is recorded for each, under one path.

    Upstream holds it as one episode file, so its size is summed once, while
    each episode it covers still counts as an episode with a file.
    """

    target = LibraryTarget("tv", "breaking-bad")
    for item in ("s01e01", "s01e02"):
        _files(seeded.client).record(
            ItemFile(
                None,
                target,
                item,
                "/tv/Breaking Bad/s01e01-e02.mkv",
                "hdtv-720p",
                size=2_500,
                release_title="Breaking.Bad.S01E01E02.720p.HDTV.x264-CTU",
            )
        )

    (series,) = _rows(seeded.client, "/sonarr/api/v3/series")
    season_one = next(
        season
        for season in cast("list[dict[str, Any]]", series["seasons"])
        if season["seasonNumber"] == 1
    )

    assert series["statistics"]["sizeOnDisk"] == 2_500
    assert series["statistics"]["episodeFileCount"] == 2
    assert season_one["statistics"]["sizeOnDisk"] == 2_500


def test_a_monitored_aired_episode_counts_without_a_file(seeded: Seeded) -> None:
    """Upstream's other half of `episodeCount`: wanted and already broadcast.

    An unaired episode stays out of the count even when monitored, which is why
    the season-0 special dated 2020 is not among the two counted here.
    """

    target = LibraryTarget("tv", "breaking-bad")
    for item in ("s01e01", "s01e02"):
        _monitoring(seeded.client).monitor_item(target, item, monitored=True)

    (series,) = _rows(seeded.client, "/sonarr/api/v3/series")
    seasons = cast("list[dict[str, Any]]", series["seasons"])

    assert series["statistics"]["episodeCount"] == 2
    assert series["statistics"]["episodeFileCount"] == 0
    assert series["statistics"]["percentOfEpisodes"] == 0
    assert [season["monitored"] for season in seasons] == [False, True]


def test_the_episode_read_of_an_unknown_series_is_empty(seeded: Seeded) -> None:
    assert _rows(seeded.client, "/sonarr/api/v3/episode?seriesId=99") == []


def test_the_episode_read_refuses_to_enumerate_everything(seeded: Seeded) -> None:
    answer = seeded.client.get("/sonarr/api/v3/episode", headers=AUTH)

    assert answer.status_code == 400
    assert answer.json()[0]["propertyName"] == "seriesId"


def test_series_and_episode_can_be_read_by_their_surface_ids(seeded: Seeded) -> None:
    series = _rows(seeded.client, "/sonarr/api/v3/series")
    episodes = _rows(seeded.client, "/sonarr/api/v3/episode?seriesId=1")

    series_answer = seeded.client.get("/sonarr/api/v3/series/1", headers=AUTH)
    episode_answer = seeded.client.get("/sonarr/api/v3/episode/3", headers=AUTH)

    assert series_answer.status_code == 200
    assert series_answer.json() == series[0]
    assert episode_answer.status_code == 200
    assert episode_answer.json() == episodes[2]
    for resource in ("series", "episode"):
        missing = seeded.client.get(f"/sonarr/api/v3/{resource}/99", headers=AUTH)
        assert missing.status_code == 404
        assert missing.content == b""


def test_a_movie_can_be_read_by_its_surface_id(seeded: Seeded) -> None:
    collection = _rows(seeded.client, "/radarr/api/v3/movie")

    answer = seeded.client.get(f"/radarr/api/v3/movie/2?apikey={API_KEY}")

    assert answer.status_code == 200
    assert answer.json() == collection[1]
    missing = seeded.client.get("/radarr/api/v3/movie/99", headers=AUTH)
    assert missing.status_code == 404
    assert missing.content == b""


def test_a_multi_edition_work_is_one_movie_whose_files_are_the_union(seeded: Seeded) -> None:
    """Editions are invisible to Radarr (ADR-0025 Decision 3)."""

    target = LibraryTarget("movie", "blade-runner-2049")
    files = _files(seeded.client)
    for item, size in (("theatrical", 4_000), ("final-cut", 5_000)):
        files.record(
            ItemFile(
                None,
                target,
                item,
                f"/movies/Blade Runner 2049 (2017)/{item}.mkv",
                "bluray-1080p",
                size=size,
                release_title="Blade.Runner.2049.2017.1080p.BluRay.x264-SPARKS",
            )
        )

    rows = _rows(seeded.client, "/radarr/api/v3/movie")
    (movie,) = [row for row in rows if row["title"] == "Blade Runner 2049"]

    assert movie["hasFile"] is True
    assert movie["sizeOnDisk"] == 9_000
    assert movie["statistics"] == {
        "movieFileCount": 2,
        "sizeOnDisk": 9_000,
        "releaseGroups": ["SPARKS"],
    }


def test_a_series_is_not_a_movie_and_a_movie_is_not_a_series(seeded: Seeded) -> None:
    """No projection on a surface means absent from it (ADR-0025 Decision 6)."""

    series = _rows(seeded.client, "/sonarr/api/v3/series")
    movies = _rows(seeded.client, "/radarr/api/v3/movie")

    assert [row["title"] for row in series] == ["Breaking Bad"]
    assert "Breaking Bad" not in [row["title"] for row in movies]


def test_a_library_read_allocates_nothing(seeded: Seeded, database: Path) -> None:
    """ADR-0025 Decision 4: a GET that wrote would make every list a mutation."""

    before = _projection_rows(database)

    for path in (
        "/sonarr/api/v3/rootfolder",
        "/radarr/api/v3/rootfolder",
        "/sonarr/api/v3/series",
        "/sonarr/api/v3/episode?seriesId=1",
        "/sonarr/api/v3/episode?seriesId=99",
        "/radarr/api/v3/movie",
    ):
        assert seeded.client.get(path, headers=AUTH).status_code == 200

    assert before > 0
    assert _projection_rows(database) == before


def test_an_episode_with_a_file_embeds_it_over_the_wire(seeded: Seeded) -> None:
    _record_file(seeded.client, LibraryTarget("tv", "breaking-bad"), "s01e01", 1_000)

    rows = _rows(seeded.client, "/sonarr/api/v3/episode?seriesId=1&includeEpisodeFile=true")
    with_file = next(row for row in rows if row["hasFile"])

    assert with_file["hasFile"] is True
    assert with_file["episodeFileId"] > 0
    assert with_file["episodeFile"] == {
        "seriesId": 1,
        "seasonNumber": 1,
        "dateAdded": "",
        "relativePath": "s01e01.mkv",
        "path": "/tv/Breaking Bad/s01e01.mkv",
        "size": 1_000,
        "sceneName": "Breaking.Bad.S01E01.720p.HDTV.x264-CTU",
        "releaseGroup": "CTU",
        "languages": [],
        "quality": {
            "quality": _quality("sonarr", 4),
            "revision": {"version": 1, "real": 0, "isRepack": False},
        },
        "customFormats": [],
        "customFormatScore": 0,
        "indexerFlags": 0,
        "mediaInfo": {},
        "qualityCutoffNotMet": False,
        "releaseType": "",
        "id": with_file["episodeFileId"],
    }
    # The quality is the surface's own enum row, not an id this host allocated
    # (ADR-0028 Decision 2). Until slice 2.5 generated the table there was
    # nothing to answer here and the file claimed quality `0` — which upstream
    # reads as "Unknown", so a client would have upgraded away from a file it
    # already had at the quality it wanted.
    omitted = _rows(seeded.client, "/sonarr/api/v3/episode?seriesId=1")
    same_episode = next(row for row in omitted if row["id"] == with_file["id"])
    assert same_episode["hasFile"] is True
    assert same_episode["episodeFileId"] == with_file["episodeFileId"]
    assert "episodeFile" not in same_episode


def _resource_keys(spec: str, resource: str) -> set[str]:
    """The property names one resource carries in a pinned upstream document."""

    document = cast("dict[str, Any]", json.loads((SPECS / spec).read_text(encoding="utf-8")))
    schema = cast("dict[str, Any]", document["components"]["schemas"][resource])
    return set(cast("dict[str, Any]", schema["properties"]))


def _quality(surface: str, quality_id: int) -> Mapping[str, object]:
    """One surface's own quality object, as the generated table records it."""

    entry = quality_row(surface, quality_id)
    assert entry is not None, f"{surface} has no quality {quality_id}"
    return entry.quality


_FILE = PresentFile(
    remote_id=7,
    path="/movies/Blade Runner 2049 (2017)/theatrical.mkv",
    relative_path="theatrical.mkv",
    size=1_000,
    release_group="SPARKS",
    release_title="Blade.Runner.2049.2017.1080p.BluRay.x264-SPARKS",
    quality=_quality("radarr", 7),
)


@pytest.mark.parametrize(
    ("payload", "spec", "resource"),
    (
        (
            episode_file_payload(_FILE, series_id=1, season_number=1),
            "sonarr-v3.json",
            "EpisodeFileResource",
        ),
        (movie_file_payload(_FILE, movie_id=1), "radarr-v3.json", "MovieFileResource"),
    ),
)
def test_an_embedded_file_carries_exactly_the_pinned_resources_keys(
    payload: dict[str, object], spec: str, resource: str
) -> None:
    """The provenance the two file payloads document, asserted rather than claimed.

    Neither object appears in the capture — the recorded library has no files —
    so both take their key set from the pinned upstream document instead. That
    is only a real constraint if something checks it: without this, re-pinning
    a spec would drift the payload away from the resource it says it mirrors,
    silently and in the direction ADR-0026 Decision 3 forbids.
    """

    assert set(payload) == _resource_keys(spec, resource)


def test_an_alternate_title_carries_exactly_the_pinned_resources_keys(seeded: Seeded) -> None:
    """The same convention, applied to the third element with no recorded example.

    The captured series has no alternate titles, so its recorded value is `[]`
    and nothing pins the element. It follows the file payloads' rule: the key
    set is `AlternateTitleResource`'s, and the scene-mapping keys Solarr has
    nothing for are answered empty rather than dropped.
    """

    created = seeded.client.post(
        "/api/v1/series",
        headers=AUTH,
        json={
            "key": "the-office",
            "title": "The Office",
            "aliases": [
                {"title": "The Office US"},
                {"title": "Kancelaria", "season": 2, "scene_season": 1},
            ],
            "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
        },
    )
    assert created.status_code == 200, created.text

    row = next(
        row for row in _rows(seeded.client, "/sonarr/api/v3/series") if row["title"] == "The Office"
    )
    titles = cast("list[dict[str, Any]]", row["alternateTitles"])

    assert [element["title"] for element in titles] == ["The Office US", "Kancelaria"]
    assert [element["seasonNumber"] for element in titles] == [-1, 2]
    assert [element["sceneSeasonNumber"] for element in titles] == [0, 1]
    assert all(
        set(element) == _resource_keys("sonarr-v3.json", "AlternateTitleResource")
        for element in titles
    )


def _record_movie_file(client: TestClient, item: str, size: int) -> None:
    _files(client).record(
        ItemFile(
            None,
            LibraryTarget("movie", "blade-runner-2049"),
            item,
            f"/movies/Blade Runner 2049 (2017)/{item}.mkv",
            "bluray-1080p",
            size=size,
            release_title=f"Blade.Runner.2049.2017.{item}.1080p.BluRay.x264-SPARKS",
        )
    )


def test_a_movie_with_a_file_embeds_it_over_the_wire(seeded: Seeded) -> None:
    """Bazarr finds the video it subtitles through `movieFile.path`."""

    _record_movie_file(seeded.client, "theatrical", 4_000)

    (movie,) = [
        row for row in _rows(seeded.client, "/radarr/api/v3/movie") if row["hasFile"] is True
    ]
    embedded = cast("dict[str, Any]", movie["movieFile"])

    assert movie["movieFileId"] > 0
    assert embedded["id"] == movie["movieFileId"]
    assert embedded["movieId"] == movie["id"]
    assert embedded["path"] == "/movies/Blade Runner 2049 (2017)/theatrical.mkv"
    assert embedded["relativePath"] == "theatrical.mkv"
    assert embedded["releaseGroup"] == "SPARKS"
    assert embedded["size"] == 4_000
    # Editions are Radarr-invisible (ADR-0025 Decision 3), so the edition item
    # this file belongs to is not spelled into upstream's own edition text.
    assert embedded["edition"] == ""


def test_a_multi_edition_work_embeds_its_default_editions_file(seeded: Seeded) -> None:
    """One movie, one `movieFile`, and it is never a different file from `movieFileId`.

    Upstream has room for exactly one file per movie while a work's file state
    is the union over its edition items, so the nominee has to be chosen rather
    than discovered. The default edition wins: it is the cut the library treats
    as the work itself, and it is a stored fact rather than an ordering
    accident. The other editions' files stay counted in `sizeOnDisk` and
    `statistics.movieFileCount`, which is where upstream can see them.
    """

    _record_movie_file(seeded.client, "final-cut", 5_000)
    _record_movie_file(seeded.client, "theatrical", 4_000)

    (movie,) = [
        row for row in _rows(seeded.client, "/radarr/api/v3/movie") if row["hasFile"] is True
    ]
    embedded = cast("dict[str, Any]", movie["movieFile"])

    assert embedded["path"].endswith("/theatrical.mkv")
    assert embedded["size"] == 4_000
    assert embedded["id"] == movie["movieFileId"]
    assert movie["sizeOnDisk"] == 9_000
    assert movie["statistics"]["movieFileCount"] == 2


def test_a_non_default_edition_is_nominated_when_the_default_has_no_file(seeded: Seeded) -> None:
    """A work whose default cut is missing still points Bazarr at a real video."""

    _record_movie_file(seeded.client, "final-cut", 5_000)

    (movie,) = [
        row for row in _rows(seeded.client, "/radarr/api/v3/movie") if row["hasFile"] is True
    ]
    embedded = cast("dict[str, Any]", movie["movieFile"])

    assert embedded["path"].endswith("/final-cut.mkv")
    assert embedded["id"] == movie["movieFileId"]


def test_the_movie_collection_filters_by_tmdb_id(seeded: Seeded) -> None:
    # Radarr's `AllMovie(int? tmdbId, ...)` answers the one movie with that id,
    # or nothing; Seerr's availability sync asks this way per title.
    matched = _rows(seeded.client, "/radarr/api/v3/movie?tmdbId=78&excludeLocalCovers=true")
    assert [row["tmdbId"] for row in matched] == [78]
    assert _rows(seeded.client, "/radarr/api/v3/movie?tmdbId=999999") == []


def test_the_series_collection_filters_by_tvdb_id(seeded: Seeded) -> None:
    # Sonarr's `AllSeries(int? tvdbId, ...)` is `FindByTvdbId`: one row or none.
    matched = _rows(seeded.client, "/sonarr/api/v3/series?tvdbId=81189")
    assert [row["tvdbId"] for row in matched] == [81189]
    assert _rows(seeded.client, "/sonarr/api/v3/series?tvdbId=999999") == []
