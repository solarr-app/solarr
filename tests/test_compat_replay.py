"""The Phase 2 contract-test gate: recorded ecosystem traffic, replayed.

Every Phase 2 slice from 2.2 on is accepted by this test. An operation is either
**live** — replayed against Solarr and diffed field by field against what real
Sonarr or Radarr answered, with no undeclared difference — or **pending**, named
here with the slice that owes it. A pending operation that suddenly matches fails
as stale, so the list shrinks as the slices land and cannot quietly outlive them.

The harness itself is ``tests/compat_replay.py``; the fixtures and what they mean
are ``docs/compat-scope-capture.md``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tools.render_compat_matrix import TOOL_SCENARIOS

from solarr.api.app import create_app
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import HostPlugins, discover_metadata_providers

from . import compat_seed
from .compat_library import (
    extract_episodes,
    extract_movies,
    extract_quality_profiles,
    extract_series,
)
from .compat_replay import (
    Delta,
    Exchange,
    Tolerance,
    compare,
    diff,
    load,
    matches,
    undeclared,
    unused,
)
from .compat_seed import seed
from .conftest import entry_point

API_KEY = "compat-secret"
WRONG_KEY = "not-the-key"
REDACTED = "<redacted>"
AUTHENTICATION = "authentication"

# Notifiarr captured no traffic (see the manifest's blockers), so it contributes
# no operations to replay.
# The authentication probe is replayed too: how a surface answers a bad key is
# part of the contract even though no tool ever sends one.
SCENARIOS = (
    *(name for tool, names in TOOL_SCENARIOS.items() if tool != "Notifiarr" for name in names),
    AUTHENTICATION,
)

# Operations no slice has implemented yet, each naming the slice that owes it.
# Remove an entry when that slice lands; the test fails if one becomes
# unnecessary and stays here.
PENDING: Mapping[str, str] = {}

# Differences Solarr is allowed to have from the recorded upstream answer. Each
# needs a reason; an undeclared difference fails the replay.
TOLERANCES: tuple[Tolerance, ...] = (
    Tolerance(
        "* POST /signalr/messages/negotiate",
        "$.connectionId",
        "an opaque one-use SignalR connection identifier generated for this negotiation",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.appData",
        "the directory holding this host's database, not the captured container's /config",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.startTime",
        "when this host started; the recorded value is when the capture ran",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.osName",
        "the operating system Solarr actually runs on, not the capture container's alpine",
    ),
    Tolerance("* GET /api/v3/system/status", "$.osVersion", "as osName"),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.databaseVersion",
        "the SQLite this process links against, not the captured container's",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.isDocker",
        "true only when this host really runs in a container; the capture always did",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.isUserInteractive",
        "whether this process has a terminal, which the test runner does not",
    ),
    Tolerance(
        "* GET /api/v3/system/status",
        "$.startupPath",
        "this installation's prefix; upstream's own bin path is not ours to claim",
    ),
    # ----------------------------------------------------------------- 2.3
    # Root folders. Both of these are measurements of the machine Solarr runs
    # on rather than values it stores, so they can only ever be this host's.
    Tolerance(
        "* GET /api/v3/rootfolder",
        "$[*].accessible",
        "whether this host can read the directory; the capture's /tv and /movies are not here",
    ),
    Tolerance(
        "* GET /api/v3/rootfolder",
        "$[*].freeSpace",
        "the room left on this host's disk, not on the machine the capture ran on",
    ),
    # Library reads. Everything below is a field ADR-0026 Decision 2 leaves
    # absent: metadata upstream holds because it refreshes every record from
    # TVDB or TMDB, which Solarr has no provider for yet. Each answers
    # upstream's key with a truthful empty value (Decision 3), and each
    # tolerance is deleted by the slice that fills the field rather than
    # surviving it.
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].status",
        "TVDB's production status; whether a show has ended is not something a"
        " library of episodes can tell, and guessing it from the last air date"
        " Solarr happens to hold would call every hiatus an ending",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].ended",
        "the boolean half of `status`, unknown for the same reason",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].overview",
        'the provider\'s synopsis; `""` says Solarr has none, not that the series has none',
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].network",
        "the broadcaster, which only the metadata provider knows",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].airTime",
        "the slot the series airs in; air dates alone carry no time of day",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].images.length",
        "MediaCover artwork. A fabricated URL would 404 for a user who believed"
        " the poster existed, which is a bug report rather than a missing image",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].originalLanguage.*",
        "only the metadata provider knows it",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].runtime",
        "the provider's episode length; nothing on disk is required to exist for"
        " Solarr to know a series, so there is nothing to measure it from",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].tvRageId",
        "an id for a service Solarr's TV record does not carry; TVDB, TMDB and IMDB it does",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].tvMazeId",
        "as tvRageId",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].certification",
        "a regional content rating, held by the provider",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].genres.length",
        "the provider's genre list",
    ),
    Tolerance(
        "sonarr GET /api/v3/series*",
        "$[*].ratings.*",
        "an aggregate of other people's scores; this host has nothing to compute it from",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].title",
        "the provider's episode title; Solarr addresses an episode by season and number",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].overview",
        "the provider's episode synopsis",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].runtime",
        "the provider's episode length",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].tvdbId",
        "a per-episode external id. Solarr's TV record carries the series' ids,"
        " not one per episode, and the claim matcher never needs one",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].airDateUtc",
        "the exact instant of broadcast: the air date combined with the"
        " network's local air time and timezone, neither of which Solarr"
        " stores. The recorded values are the proof — 2008-01-20 airs at"
        " 2008-01-21T02:00:00Z — so no arithmetic on the date alone reaches it",
    ),
    Tolerance(
        "sonarr GET /api/v3/episode",
        "$[*].finaleType",
        "upstream omits this key for an episode it has no finale designation"
        " for — 73 of the 80 recorded rows have no such key — so omitting it"
        " everywhere is upstream's own shape for `not known`, not a divergent"
        " key set. Six of the seven are derivable from the season's last"
        " episode, but `midseason` is a provider judgement, and half-deriving"
        " it would answer some finales and silently not others",
        kinds=("missing",),
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].originalTitle",
        "the title in the film's original language, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].originalLanguage.*",
        "as the series surface: no stored original language, and no id space to name one in",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].alternateTitles.length",
        "TMDB's thirteen localized titles, each with an id upstream allocated"
        " for it. Solarr's movie record stores the aliases a user gave it — the"
        " captured library has none — and does not invent the rest",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].status",
        "the provider's release status",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].overview",
        "the provider's synopsis",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].inCinemas",
        "a theatrical release date, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].physicalRelease",
        "as inCinemas",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].digitalRelease",
        "as inCinemas",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].releaseDate",
        "upstream picks the earliest of the three release dates it holds, and Solarr holds none",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].images.length",
        "MediaCover artwork, absent for the same reason as the series surface's",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].website",
        "the film's official site, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].youTubeTrailerId",
        "a trailer id, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].studio",
        "the production company, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].runtime",
        "the provider's running time",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].certification",
        "a regional content rating, held by the provider",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].genres.length",
        "the provider's genre list",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].keywords.length",
        "TMDB's keyword list",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].popularity",
        "TMDB's popularity score",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].isAvailable",
        "minimumAvailability evaluated against the release dates, so it is"
        " unknown exactly as far as both of those are",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].ratings.*",
        "Radarr nests one record per rating source. Answering five zeroed ones"
        " would assert that Metacritic scored the film 0, so the truthful empty"
        " value is an empty map and the source keys are genuinely absent",
        kinds=("missing",),
    ),
    # The three below are one disagreement, declared in three places because they
    # show up as three kinds of delta. Sonarr and Radarr ship six profiles under
    # the same six names and ids, and disagree about what is in them: Radarr's
    # rank releases Sonarr has no quality for at all (Remux, BR-DISK, the
    # pre-release tiers) and cut off higher. One seeded library cannot be both, so
    # the seed reproduces Sonarr's — the surface Recyclarr's recorded profile
    # write targets — and Radarr answers those same profiles projected onto its
    # own quality table (ADR-0028 Decision 10). The operation pattern's ``*``
    # stands for the one letter Overseerr and Bazarr spell with different case.
    Tolerance(
        "radarr GET /api/v3/quality*rofile",
        "$[*].items[*].allowed",
        "Radarr's shipped profiles allow qualities Sonarr's do not, and the"
        " seeded library is Sonarr's (ADR-0028 Decision 10). The layout is"
        " Radarr's own and every quality it has is answered; which of them each"
        " profile allows is the seed's, so it under-allows rather than inventing"
        " a Radarr profile nothing recorded",
    ),
    Tolerance(
        "radarr GET /api/v3/quality*rofile",
        "$[*].cutoff",
        "The cutoff of a Sonarr profile projected onto Radarr's quality table."
        " Radarr's own profiles cut off at qualities Sonarr does not rank"
        " (Bluray-480p, Remux-2160p), so the answered cutoff is the recorded"
        " Sonarr one's Radarr id, not the recorded Radarr one",
    ),
    Tolerance(
        "radarr GET /api/v3/quality*rofile",
        "$[*].language.*",
        "Radarr's shipped profiles select the release's original language, which"
        " it numbers -2. Solarr's seeded profiles name no language at all, and"
        " upstream's word for that is -1/Any — a truthful answer about a profile"
        " that does not filter by language, and not the sentinel Radarr chose",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].collection.*",
        "TMDB's collection membership. A zeroed record would say the film"
        " belongs to a collection with no name and no id, which is a claim;"
        " the empty container says only that Solarr knows of none",
        kinds=("missing",),
    ),
    # ----------------------------------------------------------------- 2.4
    # The request replay now starts with one movie and creates the second one,
    # exactly as the capture did. The remaining differences below are runtime
    # or unsupported-policy state, not metadata or write-contract gaps.
    Tolerance(
        "radarr POST /api/v3/movie",
        "$.added",
        "the instant this replay wrote the movie, not the capture's clock",
    ),
    Tolerance(
        "radarr POST /api/v3/movie",
        "$.addOptions.*",
        "Radarr expands omitted add-option defaults in its response; Solarr"
        " executes the requested search flag but stores no upstream-only defaults",
        kinds=("missing",),
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].images[*].url",
        "Radarr appends a filesystem last-write tick to cached local artwork;"
        " Solarr has not downloaded the provider image and answers its stable path",
    ),
    Tolerance(
        "radarr GET /api/v3/movie",
        "$[*].added",
        "the instant this replay wrote Blade Runner, not the capture's clock",
    ),
)


@pytest.fixture
def client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, any_root_folder: None
) -> Iterator[TestClient]:
    """A Solarr holding the library the capture recorded (ADR-0026 Decision 5).

    An empty database answers ``[]`` to every library read, which the diff
    reports as one length delta while leaving every field mapping underneath
    unverified. The seed goes in through the native API so the compatibility
    ids are allocated on the write path, which is what makes them come out as
    the integers the recorded traffic refers to.
    """

    provider = entry_point(
        "captured-metadata",
        "tests.compat_metadata:definition",
        "solarr.metadata_providers",
    )
    captured_movies = extract_movies()
    monkeypatch.setattr(compat_seed, "extract_movies", lambda: captured_movies[:1])
    # The captured source states other facts at the add than at the lookup before
    # it, which an answer given again would hide.
    monkeypatch.setattr("solarr.plugins.metadata.ANSWER_LIFETIME", 0.0)

    with TestClient(
        create_app(
            tmp_path / "library.db",
            API_KEY,
            plugins=HostPlugins(
                metadata_providers=discover_metadata_providers((provider,)),
                channel=InProcessPluginChannel(),
            ),
        )
    ) as started:
        seed(started, API_KEY)
        configured = started.post(
            "/api/v1/metadata-providers",
            headers={"X-Api-Key": API_KEY},
            json={
                "key": "captured-metadata",
                "name": "Captured metadata",
                "plugin_id": "test.captured-metadata",
                "configuration": {},
            },
        )
        assert configured.status_code == 200, configured.text
        yield started


def pending_reason(exchange: Exchange) -> str | None:
    for pattern, reason in PENDING.items():
        if matches(pattern, exchange.operation):
            return reason
    return None


def send(
    client: TestClient, exchange: Exchange, encoding: str = "identity"
) -> tuple[int, Mapping[str, str], Any]:
    """Replay one request, keeping the authentication mechanism it was recorded with."""

    # The recorder never keeps a credential's value, so a rejected key and an
    # accepted one both read as `<redacted>`. In the authentication probe — the
    # only scenario that sends a wrong key on purpose — the recorded answer is
    # what says which it was.
    key = WRONG_KEY if exchange.scenario == AUTHENTICATION and exchange.status == 401 else API_KEY
    url = exchange.url.replace(REDACTED, key)
    headers = {"X-Api-Key": key} if "x-api-key" in exchange.request_headers else {}
    # Never the client's own default: it would silently decode what it was sent.
    headers["Accept-Encoding"] = encoding
    answer = client.request(
        exchange.method, url, headers=headers, json=exchange.body, follow_redirects=False
    )
    try:
        body = answer.json()
    except ValueError:
        body = answer.text or None
    return answer.status_code, dict(answer.headers), body


def test_the_seed_is_given_the_ids_the_recorded_traffic_refers_to(client: TestClient) -> None:
    """The seeded library's compat ids are the recorded integers, on purpose.

    The replay would pass just as well if the ids happened to line up today,
    and would start failing later for a reason nobody could see. Asserting them
    against the recorded bodies says which write order the seed depends on:
    the surfaces number in allocation order, so the series has to be written
    before its episodes and the two movies in the order Bazarr saw them.
    """

    series = extract_series()
    episodes = extract_episodes(series)
    movies = extract_movies()
    profiles = extract_quality_profiles()

    answered = {
        "profile": [row["id"] for row in _collection(client, "/sonarr/api/v3/qualityprofile")],
        "series": [row["id"] for row in _collection(client, "/sonarr/api/v3/series")],
        "episode": [row["id"] for row in _collection(client, "/sonarr/api/v3/episode?seriesId=1")],
        "movie": [row["id"] for row in _collection(client, "/radarr/api/v3/movie")],
        "sonarr rootfolder": [
            row["id"] for row in _collection(client, "/sonarr/api/v3/rootfolder")
        ],
        "radarr rootfolder": [
            row["id"] for row in _collection(client, "/radarr/api/v3/rootfolder")
        ],
    }

    assert answered == {
        # Sonarr's own six, numbered 1-6: the library rows point at 1, which is
        # only the profile they resolve to if the recorded first profile is the
        # one written first (ADR-0028 Decision 10).
        "profile": [captured.id for captured in profiles],
        "series": [captured.id for captured in series],
        "episode": [captured.id for captured in episodes],
        # Overseerr's request scenario starts with Blade Runner 2049 only; its
        # captured POST then adds Blade Runner as movie id 2 before Bazarr reads.
        "movie": [captured.id for captured in movies[:1]],
        # One folder per surface, each id 1: the capture recorded Sonarr's /tv
        # and Radarr's /movies both as 1, which only holds because a folder is
        # projected onto the surfaces whose content lives in it.
        "sonarr rootfolder": [1],
        "radarr rootfolder": [1],
    }


def _collection(client: TestClient, path: str) -> list[dict[str, Any]]:
    answer = client.get(path, headers={"X-Api-Key": API_KEY})
    assert answer.status_code == 200, answer.text
    body: list[dict[str, Any]] = answer.json()
    return body


@pytest.mark.parametrize("encoding", ["identity", "gzip"])
def test_recorded_ecosystem_traffic_replays_against_the_compat_surfaces(
    client: TestClient, encoding: str
) -> None:
    """Upstream was recorded answering ``identity``; compressing changes nothing else."""

    encodings: set[str | None] = set()
    stale: list[str] = []
    failures: list[str] = []
    seen: dict[str, list[tuple[Exchange, Delta]]] = {}

    for exchange in load(SCENARIOS):
        status, headers, body = send(client, exchange, encoding)
        encodings.add(headers.get("content-encoding"))
        deltas = compare(exchange, status, headers, body)
        if exchange.method == "POST" and exchange.path == "/api/v3/customformat":
            stored = _collection(client, f"/{exchange.surface}/api/v3/customformat")
            assert body in stored, f"{exchange.label}: created custom format was not readable"
        reason = pending_reason(exchange)
        if reason is not None:
            # Deliberately before `seen`: a pending operation must not be what
            # keeps a tolerance alive, or the tolerance can never rot out.
            if not deltas:
                stale.append(f"{exchange.label}: now matches upstream — drop it from PENDING")
            continue
        seen.setdefault(exchange.operation, []).extend((exchange, delta) for delta in deltas)
        outstanding = undeclared(exchange, deltas, TOLERANCES)
        failures.extend(f"{exchange.label}: {delta}" for delta in outstanding)

    stale_tolerances = unused(seen, TOLERANCES)

    assert encodings == ({None, "gzip"} if encoding == "gzip" else {None})
    assert not stale, "\n".join(stale)
    assert not failures, "undeclared differences from recorded upstream:\n" + "\n".join(failures)
    assert not stale_tolerances, "tolerances nothing needs any more: " + ", ".join(
        tolerance.reason for tolerance in stale_tolerances
    )


def test_every_replayed_operation_is_live_or_owed_to_a_named_slice() -> None:
    exchanges = load(SCENARIOS)
    assert exchanges, "the capture fixtures produced nothing to replay"
    operations = {exchange.operation for exchange in exchanges}
    for reason in PENDING.values():
        assert reason.strip(), "a pending operation without a reason is a hidden gap"
    for pattern in PENDING:
        assert any(matches(pattern, operation) for operation in operations), (
            f"{pattern} is in PENDING but no captured operation matches it"
        )


def test_the_diff_reports_missing_extra_type_and_value_differences() -> None:
    deltas = {
        (delta.kind, delta.path)
        for delta in diff(
            {"a": 1, "b": {"c": "x"}, "d": [1, 2]},
            {"b": {"c": "x", "e": True}, "d": [1, 3], "f": None},
        )
    }
    assert ("missing", "$.a") in deltas
    assert ("extra", "$.f") in deltas
    assert ("extra", "$.b.e") in deltas
    assert ("value", "$.d[1]") in deltas
    assert {(delta.kind, delta.path) for delta in diff({"a": 1}, {"a": "1"})} == {("type", "$.a")}
    assert {(delta.kind, delta.path) for delta in diff([1], [1, 2])} == {("value", "$.length")}
    assert not list(diff({"a": [{"b": 1}]}, {"a": [{"b": 1}]}))


def test_a_tolerance_only_covers_what_it_names() -> None:
    exchange = load(("recyclarr_sync",))[0]
    delta = Delta("value", "$.version", "'4.0'", "'0.1'")
    matching = Tolerance(exchange.operation, "$.version", "our own version, not upstream's")
    assert matching.covers(exchange, delta)
    assert not Tolerance(exchange.operation, "$.other", "elsewhere").covers(exchange, delta)
    assert not Tolerance("sonarr POST /nothing", "$.version", "other operation").covers(
        exchange, delta
    )
    assert not undeclared(exchange, [delta], (matching,))
    assert undeclared(exchange, [delta], ())


def test_a_tolerance_over_array_elements_covers_every_index() -> None:
    """`$[*]` is a wildcard, not a character class.

    `fnmatch` would read `$[*].path` as `$` followed by a class matching a
    literal asterisk, so a tolerance written that way would cover nothing and
    the operation's real differences would fail with no hint why.
    """

    exchange = load(("bazarr_connect",))[0]
    covering = Tolerance(exchange.operation, "$[*].path", "every element's path")

    assert covering.covers(exchange, Delta("value", "$[0].path", "'/tv'", "'/media'"))
    assert covering.covers(exchange, Delta("value", "$[11].path", "'/tv'", "'/media'"))
    assert not covering.covers(exchange, Delta("value", "$[0].id", "1", "2"))


def test_a_tolerance_can_be_narrowed_to_one_scenario() -> None:
    """Two captures of one operation can have recorded different libraries."""

    exchange = load(("bazarr_connect",))[0]
    delta = Delta("value", "$.length", "1", "2")
    elsewhere = Tolerance(exchange.operation, "$.length", "another capture", scenario="overseerr")

    assert not elsewhere.covers(exchange, delta)
    assert Tolerance(
        exchange.operation, "$.length", "this capture", scenario=exchange.scenario
    ).covers(exchange, delta)
