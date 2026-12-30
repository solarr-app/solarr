"""Host cleanup-review policy and durability (ADR-0053)."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.host import WriteCoordinator
from solarr.library.cleanup import (
    CleanupConflictError,
    CleanupInventory,
    CleanupService,
    IdentityRelation,
    _inventory_identity,
)
from solarr.media import CleanupDescriptor, CleanupItem, LibraryTarget, MediaItem
from solarr.media.movie import MovieEdition, MovieRecord
from solarr.media.tv import EpisodeRecord, TvRecord
from solarr.media_kinds import MediaKindDisabled
from solarr.plugins.channel import InProcessPluginChannel, ScriptedCall, ScriptedPluginChannel
from solarr.plugins.registry import HostPlugins
from solarr.storage.cleanup import CleanupStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.jobs import JobStore
from solarr.system.jobs import JobService, JobState
from solarr_parser import InterpretationShape
from solarr_plugin_api import (
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    MetadataCredit,
    MetadataIdentifier,
)

from . import test_audiobook_host as audiobooks
from .conftest import enable_audiobooks


@dataclass
class _Module:
    owner: str
    descriptors: tuple[CleanupDescriptor, ...]

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]:
        return self.descriptors


def _descriptor(
    key: str,
    identifier: str,
    *,
    owner: str = "custom-owner",
    title: str | None = None,
    items: tuple[CleanupItem, ...] = (CleanupItem("episode-1", (1, 1)),),
) -> CleanupDescriptor:
    return CleanupDescriptor(
        LibraryTarget(owner, key),
        title or key,
        "series",
        "series",
        (MetadataIdentifier("tvdb", identifier),),
        items,
    )


def _remote(
    identifier: str,
    now: datetime,
    *,
    remote_id: str | None = None,
    watched: bool | None = False,
    members: tuple[ActivityItem, ...] | None = None,
    keep: bool = False,
    added: datetime | None = None,
    extra_identifiers: tuple[MetadataIdentifier, ...] = (),
) -> ActivityTarget:
    return ActivityTarget(
        remote_id or f"remote-{identifier}",
        "series",
        (MetadataIdentifier("tvdb", identifier), *extra_identifiers),
        members
        or (
            ActivityItem(
                f"episode-{identifier}",
                (1, 1),
                watched,
                now - timedelta(days=90),
            ),
        ),
        watched,
        now - timedelta(days=90) if added is None else added,
        keep,
    )


def _file(target: LibraryTarget, key: str = "episode-1", *, size: int = 100) -> ItemFile:
    return ItemFile(1, target, key, f"/library/{target.key}/{key}.mkv", "bluray-1080p", size=size)


def _service(
    database: Path,
    descriptors: tuple[CleanupDescriptor, ...],
    snapshot: ActivitySnapshot,
    files: dict[LibraryTarget, tuple[ItemFile, ...]],
    identity: list[str],
    file_reads: list[None] | None = None,
) -> tuple[CleanupService, JobService]:
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)
    module = _Module("custom-owner", descriptors)

    def every_file() -> tuple[ItemFile, ...]:
        if file_reads is not None:
            file_reads.append(None)
        return tuple(item for held in files.values() for item in held)

    service = CleanupService(
        CleanupStore(engine),
        jobs,
        writes,
        lambda _key: snapshot,
        lambda _key: identity[0],
        lambda: (module,),
        every_file,
    )
    return service, jobs


def _run(service: CleanupService, jobs: JobService, *, age_days: int = 60) -> str:
    scan = service.start("jellyfin", age_days)
    assert jobs.poll(scan.job_id, timeout=2).state is JobState.COMPLETED
    assert service.get(scan.id).state == "completed"
    return scan.id


def test_policy_is_conservative_across_identity_history_keep_age_and_custom_owner(
    tmp_path: Path,
) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    descriptors = tuple(
        _descriptor(key, identifier)
        for key, identifier in (
            ("conflict", "1"),
            ("shared-a", "2"),
            ("shared-b", "2"),
            ("unknown", "3"),
            ("watched-extra", "4"),
            ("protected", "5"),
            ("boundary", "6"),
            ("missing-date", "7"),
        )
    )
    targets: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        row.target: (_file(row.target),) for row in descriptors
    }
    snapshot = ActivitySnapshot(
        now,
        ("all-users",),
        (
            _remote("1", now, extra_identifiers=(MetadataIdentifier("imdb", "wrong"),)),
            _remote("2", now, remote_id="one-shared-work"),
            _remote("3", now, watched=None),
            _remote(
                "4",
                now,
                members=(
                    ActivityItem("managed", (1, 1), False, now - timedelta(days=90)),
                    ActivityItem("not-local", (1, 2), True, now - timedelta(days=90)),
                ),
            ),
            _remote("5", now, keep=True),
            _remote("6", now, added=now - timedelta(days=60)),
            _remote(
                "7",
                now,
                members=(ActivityItem("missing-added", (1, 1), False, None),),
            ),
        ),
    )
    # A conflicting shared namespace must refuse even if another ID agrees.
    descriptors = (
        CleanupDescriptor(
            descriptors[0].target,
            descriptors[0].title,
            descriptors[0].preset,
            descriptors[0].external_kind,
            (MetadataIdentifier("tvdb", "1"), MetadataIdentifier("imdb", "right")),
            descriptors[0].items,
        ),
        *descriptors[1:],
    )
    service, jobs = _service(tmp_path / "cleanup.sqlite", descriptors, snapshot, targets, ["v1"])
    try:
        scan_id = _run(service, jobs)
        rows = {row.target.key: row for row in service.candidates(scan_id, status="all").items}
        assert rows["conflict"].status == "ambiguous"
        assert rows["conflict"].reason == "Shared provider identifiers disagree"
        assert rows["conflict"].match_reason == "Conflicting provider identifiers"
        assert rows["shared-a"].status == rows["shared-b"].status == "ambiguous"
        assert rows["unknown"].status == "unknown"
        assert rows["watched-extra"].status == "watched"
        assert rows["protected"].status == "protected"
        assert rows["boundary"].status == "candidate"
        assert rows["missing-date"].status == "unknown"
    finally:
        jobs.shutdown()


def test_multiple_managed_empty_locators_are_unknown_and_latest_member_controls_age(
    tmp_path: Path,
) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    descriptor = CleanupDescriptor(
        LibraryTarget("custom-owner", "editions"),
        "Editions",
        "movies",
        "movie",
        (MetadataIdentifier("tmdb", "8"),),
        (CleanupItem("default", ()), CleanupItem("directors", ())),
    )
    snapshot = ActivitySnapshot(
        now,
        ("user",),
        (
            ActivityTarget(
                "movie-8",
                "movie",
                (MetadataIdentifier("tmdb", "8"),),
                (ActivityItem("movie-file", (), False, now - timedelta(days=90)),),
                False,
                now - timedelta(days=100),
            ),
        ),
    )
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        descriptor.target: (
            _file(descriptor.target, "default"),
            _file(descriptor.target, "directors"),
        )
    }
    service, jobs = _service(tmp_path / "cleanup.sqlite", (descriptor,), snapshot, files, ["v1"])
    try:
        scan_id = _run(service, jobs)
        row = service.candidates(scan_id, status="all").items[0]
        assert row.status == "unknown"
        assert "coverage" in row.reason.lower()
    finally:
        jobs.shutdown()


def test_exclusions_pagination_and_read_time_invalidation_survive_restart(tmp_path: Path) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    descriptors = tuple(
        _descriptor(f"title-{index:02d}", str(index), title=f"Title {index:02d}")
        for index in range(4)
    )
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        row.target: (_file(row.target, size=(index + 1) * 100),)
        for index, row in enumerate(descriptors)
    }
    snapshot = ActivitySnapshot(
        now, ("user",), tuple(_remote(str(index), now) for index in range(4))
    )
    database = tmp_path / "cleanup.sqlite"
    identity = ["v1"]
    service, jobs = _service(database, descriptors, snapshot, files, identity)
    scan_id = _run(service, jobs)
    assert service.set_exclusion(descriptors[1].target, True)
    page = service.candidates(
        scan_id, status="all", sort="size", direction="desc", offset=1, limit=2
    )
    assert page.total == 4
    assert [row.size_bytes for row in page.items] == [300, 200]
    assert page.items[-1].status == "excluded"
    # Every rows-per-page choice is a page the read accepts; past the cap is refused.
    assert service.candidates(scan_id, status="all", limit=200).total == 4
    with pytest.raises(ValueError, match="invalid cleanup page"):
        service.candidates(scan_id, status="all", limit=201)
    jobs.shutdown()

    restarted, restarted_jobs = _service(database, descriptors, snapshot, files, identity)
    try:
        assert restarted.candidates(scan_id, status="excluded").total == 1
        identity[0] = "v2"
        assert restarted.candidates(scan_id, status="candidate").total == 0
        assert restarted.candidates(scan_id, status="stale").total == 4
        identity[0] = "v1"
        files[descriptors[0].target] = ()
        stale = restarted.candidates(scan_id, status="stale")
        assert stale.total == 1
        assert stale.items[0].target == descriptors[0].target
        # A stale read keeps the scan's own verdict beside its status.
        [stored] = [
            row
            for row in restarted.candidates(scan_id, status="all").items
            if row.target == descriptors[0].target
        ]
        assert (stored.status, stored.verdict) == ("stale", "candidate")
        assert stored.verdict_reason.startswith("No recorded viewing"), stored.verdict_reason
    finally:
        restarted_jobs.shutdown()


def test_size_sort_ranks_a_show_by_all_its_distinct_files(tmp_path: Path) -> None:
    """A show's size is its whole inventory, as the library's size on disk reads it."""

    now = datetime.now(UTC).replace(microsecond=0)
    show = _descriptor("show", "1", title="Show")
    movie = _descriptor("movie", "2", title="Movie")
    double = f"/library/{show.target.key}/episodes-2-3.mkv"
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        # Each episode file is smaller than the movie; together they are larger.
        # The double episode's two rows name one file, which counts once.
        show.target: (
            _file(show.target, "episode-1", size=400),
            ItemFile(2, show.target, "episode-2", double, "bluray-1080p", size=400),
            ItemFile(3, show.target, "episode-3", double, "bluray-1080p", size=400),
        ),
        movie.target: (_file(movie.target, size=500),),
    }
    snapshot = ActivitySnapshot(now, ("user",), (_remote("1", now), _remote("2", now)))
    service, jobs = _service(tmp_path / "cleanup.sqlite", (show, movie), snapshot, files, ["v1"])
    try:
        scan_id = _run(service, jobs)
        items = service.candidates(scan_id, status="all", sort="size", direction="desc").items
        assert [(row.title, row.size_bytes, row.file_count) for row in items] == [
            ("Show", 800, 2),
            ("Movie", 500, 1),
        ]
    finally:
        jobs.shutdown()


def test_a_scan_and_a_page_read_the_files_once_however_many_titles(tmp_path: Path) -> None:
    """A page listed every scanned title's files with a query each, so
    its statements grew with the scan. Both read every file once."""

    now = datetime.now(UTC).replace(microsecond=0)
    descriptors = tuple(_descriptor(f"title-{index}", str(index)) for index in range(20))
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        row.target: (_file(row.target),) for row in descriptors
    }
    snapshot = ActivitySnapshot(
        now, ("user",), tuple(_remote(str(index), now) for index in range(20))
    )
    reads: list[None] = []
    service, jobs = _service(
        tmp_path / "cleanup.sqlite", descriptors, snapshot, files, ["v1"], reads
    )
    try:
        scan_id = _run(service, jobs)
        assert len(reads) == 1
        page = service.candidates(scan_id, status="all", limit=5)
        assert len(reads) == 2
        assert (page.total, len(page.items)) == (20, 5)
        # The rows still see their own files: all are current candidates.
        every = service.candidates(scan_id, status="all", limit=20).items
        assert {row.status for row in every} == {"candidate"}
        assert {row.file_count for row in every} == {1}
    finally:
        jobs.shutdown()


def test_a_scan_compares_each_title_only_with_works_sharing_a_provider_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every title was compared with every remote work, twice, so a
    scan grew with the square of the library."""

    import solarr.library.cleanup as cleanup_module

    compared: list[tuple[str, str]] = []
    relation = cleanup_module._identity_relation

    def counted(local: CleanupDescriptor, remote: ActivityTarget) -> IdentityRelation:
        compared.append((local.target.key, remote.id))
        return relation(local, remote)

    monkeypatch.setattr(cleanup_module, "_identity_relation", counted)
    now = datetime.now(UTC).replace(microsecond=0)
    descriptors = tuple(_descriptor(f"title-{index}", str(index)) for index in range(20))
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        row.target: (_file(row.target),) for row in descriptors
    }
    snapshot = ActivitySnapshot(
        now, ("user",), tuple(_remote(str(index), now) for index in range(20))
    )
    service, jobs = _service(tmp_path / "cleanup.sqlite", descriptors, snapshot, files, ["v1"])
    try:
        scan_id = _run(service, jobs)
        every = service.candidates(scan_id, status="all", limit=20).items
    finally:
        jobs.shutdown()

    assert sorted(compared) == sorted((f"title-{index}", f"remote-{index}") for index in range(20))
    assert {row.status for row in every} == {"candidate"}


def test_startup_interrupts_unfinished_scan_and_snapshot_failure_is_terminal(
    tmp_path: Path,
) -> None:
    database = tmp_path / "cleanup.sqlite"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    store = CleanupStore(engine)
    pending, created = store.create("jellyfin", 60, "v1")
    assert created
    jobs = JobService(JobStore(engine), writes)
    service = CleanupService(
        store,
        jobs,
        writes,
        lambda _key: (_ for _ in ()).throw(RuntimeError("media server snapshot failed")),
        lambda _key: "v1",
        lambda: (_Module("custom-owner", ()),),
        lambda: (),
    )
    try:
        assert service.get(pending.id).state == "interrupted"
        # Each in its own vocabulary, the same fact. The job is the
        # execution record (it has no interrupted state); the scan is what a
        # reader sees, and no reader shows the job beside it.
        restarted = jobs.get(pending.job_id)
        assert (restarted.state, restarted.message) == (
            JobState.FAILED,
            "interrupted by host restart",
        )
        failed = service.start("jellyfin")
        assert jobs.poll(failed.job_id, timeout=2).state is JobState.FAILED
        receipt = service.get(failed.id)
        assert receipt.state == "failed"
        assert receipt.message == "media server snapshot failed"
    finally:
        jobs.shutdown()


def test_stale_provider_snapshot_fails_without_publishing_candidate_rows(tmp_path: Path) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    observed = now - timedelta(hours=24, seconds=1)
    descriptor = _descriptor("stale", "9")
    snapshot = ActivitySnapshot(observed, ("user",), (_remote("9", observed),))
    service, jobs = _service(
        tmp_path / "cleanup.sqlite",
        (descriptor,),
        snapshot,
        {descriptor.target: (_file(descriptor.target),)},
        ["v1"],
    )
    try:
        scan = service.start("jellyfin")
        assert jobs.poll(scan.job_id, timeout=2).state is JobState.FAILED
        receipt = service.get(scan.id)
        assert receipt.state == "failed"
        assert receipt.row_count == 0
        assert service.candidates(scan.id, status="all").total == 0
    finally:
        jobs.shutdown()


def test_active_scan_joins_exact_request_and_configuration_drift_refuses_publication(
    tmp_path: Path,
) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    descriptor = _descriptor("active", "10")
    snapshot = ActivitySnapshot(now, ("user",), (_remote("10", now),))
    identity = ["v1"]
    entered = Event()
    release = Event()
    database = tmp_path / "cleanup.sqlite"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)

    def blocked_snapshot(_key: str) -> ActivitySnapshot:
        entered.set()
        assert release.wait(30)
        return snapshot

    service = CleanupService(
        CleanupStore(engine),
        jobs,
        writes,
        blocked_snapshot,
        lambda _key: identity[0],
        lambda: (_Module("custom-owner", (descriptor,)),),
        lambda: (_file(descriptor.target),),
    )
    try:
        first = service.start("jellyfin", 60)
        assert entered.wait(30)
        assert service.start("jellyfin", 60).id == first.id
        with pytest.raises(CleanupConflictError):
            service.start("jellyfin", 61)
        identity[0] = "v2"
        release.set()
        assert jobs.poll(first.job_id, timeout=2).state is JobState.FAILED
        assert service.get(first.id).state == "failed"
        assert service.candidates(first.id, status="all").total == 0
    finally:
        release.set()
        jobs.shutdown()


def test_native_media_server_scan_and_exclusion_contract_survives_reload(tmp_path: Path) -> None:
    database = tmp_path / "library.sqlite"
    channel = ScriptedPluginChannel()
    app = create_app(database, "secret", plugins=HostPlugins(channel=channel))
    headers = {"X-Api-Key": "secret"}
    now = datetime.now(UTC).replace(microsecond=0)
    snapshot = ActivitySnapshot(
        now,
        ("user",),
        (
            ActivityTarget(
                "remote-movie",
                "movie",
                (MetadataIdentifier("tmdb", "42"),),
                (ActivityItem("remote-file", (), False, now - timedelta(days=90)),),
                False,
                now - timedelta(days=90),
            ),
        ),
    )
    instance = {
        "key": "jellyfin",
        "name": "Jellyfin",
        "plugin_id": "org.solarr.jellyfin",
        "configuration": {"base_url": "http://127.0.0.1:1", "api_key": "private"},
    }
    movie = {
        "key": "movie",
        "title": "Movie",
        "tmdb_id": 42,
        "editions": [{"key": "default", "is_default": True}],
    }
    with TestClient(app) as client:
        assert (
            client.post("/api/v1/media-servers", headers=headers, json=instance).status_code == 200
        )
        assert client.get("/api/v1/media-servers", headers=headers).json()[0]["key"] == "jellyfin"
        assert client.post("/api/v1/movies", headers=headers, json=movie).status_code == 200
        application = cast(Any, client.app)
        runtime = application.state.runtime

        def answer(_call: ScriptedCall) -> ActivitySnapshot:
            return snapshot

        channel.scripts[("jellyfin", "snapshot")] = answer
        started = client.post(
            "/api/v1/cleanup/scans",
            headers=headers,
            json={"instance_key": "jellyfin", "age_days": 60},
        )
        assert started.status_code == 202
        scan_id = started.json()["id"]
        runtime.jobs.poll(started.json()["job_id"], timeout=2)
        receipt = client.get(f"/api/v1/cleanup/scans/{scan_id}", headers=headers)
        rows = client.get(
            "/api/v1/cleanup/candidates",
            headers=headers,
            params={"scan_id": scan_id, "status": "all"},
        )
        exclusion = client.put(
            "/api/v1/cleanup/exclusions",
            headers=headers,
            json={"target": {"owner": "movie", "key": "movie"}, "excluded": True},
        )
        invalid_configuration = {"base_url": "not-a-url", "api_key": '"quoted"'}
        invalid_test = client.post(
            "/api/v1/media-servers/test",
            headers=headers,
            json={
                "plugin_id": "org.solarr.jellyfin",
                "configuration": invalid_configuration,
            },
        )
        invalid_add = client.post(
            "/api/v1/media-servers",
            headers=headers,
            json={
                **instance,
                "key": "invalid",
                "name": "Invalid",
                "configuration": invalid_configuration,
            },
        )
        invalid_update = client.put(
            "/api/v1/media-servers/jellyfin",
            headers=headers,
            json={**instance, "configuration": invalid_configuration},
        )
    assert receipt.status_code == 200 and receipt.json()["state"] == "completed"
    assert rows.status_code == 200 and rows.json()["total"] == 1
    assert exclusion.json() == {
        "target": {"owner": "movie", "key": "movie"},
        "excluded": True,
    }
    # A setting the plugin refuses is the request's fault, named.
    assert invalid_test.status_code == invalid_add.status_code == invalid_update.status_code == 422
    assert (
        invalid_test.json()["detail"]
        == invalid_add.json()["detail"]
        == invalid_update.json()["detail"]
    )

    with TestClient(
        create_app(database, "secret", plugins=HostPlugins(channel=InProcessPluginChannel()))
    ) as client:
        listed = client.get("/api/v1/cleanup/scans", headers=headers)
        excluded = client.get(
            "/api/v1/cleanup/candidates",
            headers=headers,
            params={"scan_id": scan_id, "status": "excluded"},
        )
        # A file committed through another connection invalidates this exact
        # listing, even when the exclusion and connector remain unchanged.
        engine = create_library_engine(database)
        try:
            ItemFileStore(engine).record(_file(LibraryTarget("movie", "movie"), "default"))
            refreshed = client.get(
                "/api/v1/cleanup/candidates",
                headers=headers,
                params={"scan_id": scan_id, "status": "excluded"},
            )
            assert refreshed.json()["total"] == 0
        finally:
            engine.dispose()
    assert listed.json()["scans"][0]["id"] == scan_id
    assert excluded.json()["total"] == 1


def _seed_sqlite_cleanup_library(
    database: Path, now: datetime
) -> tuple[Any, LibraryStore, ItemFileStore, CleanupStore, ActivitySnapshot]:
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    item_files = ItemFileStore(engine)
    cleanup_store = CleanupStore(engine)

    movies = (
        ("m-strasse", "straße", 101, 500, 90, False, False, False),
        ("m-caps", "STRASSE", 102, 500, 90, False, False, False),
        ("m-eclair", "Éclair", 103, 300, 75, False, False, False),
        ("m-young", "Alpha", 104, 800, 10, False, False, False),
        ("m-watched", "Watched Film", 105, 900, 120, True, False, False),
        ("m-protected", "Protected Film", 106, 400, 120, False, True, False),
        ("m-unmatched", "Unmatched Film", 107, 200, None, False, False, True),
        ("m-zero-age", "Zero Day", 108, 600, 0, False, False, False),
    )
    remote_targets: list[ActivityTarget] = []
    for key, title, tmdb_id, size, age_days, watched, keep, unmatched in movies:
        target = LibraryTarget("movie", key)
        library.add_movie(
            MovieRecord(
                target=target,
                title=title,
                aliases=(),
                year=2020,
                editions=(MovieEdition(MediaItem(target, "default"), is_default=True),),
                tmdb_id=tmdb_id,
            )
        )
        item_files.record(_file(target, "default", size=size))
        if not unmatched:
            added = None if age_days is None else now - timedelta(days=age_days)
            remote_targets.append(
                ActivityTarget(
                    f"remote-{key}",
                    "movie",
                    (MetadataIdentifier("tmdb", str(tmdb_id)),),
                    (ActivityItem(f"item-{key}", (), watched, added),),
                    watched,
                    added,
                    keep,
                )
            )

    series_specs: tuple[tuple[str, str, int, InterpretationShape | None, int, int | None], ...] = (
        ("s-shared-title", "Alpha", 201, None, 700, 100),
        ("s-anime", "éclair", 202, InterpretationShape.ABSOLUTE_EPISODE, 1200, 80),
        ("s-missing-date", "Missing Date Show", 203, None, 350, None),
    )
    for key, title, tvdb_id, shape, size, age_days in series_specs:
        target = LibraryTarget("tv", key)
        library.add_tv(
            TvRecord(
                target=target,
                title=title,
                aliases=(),
                episodes=(EpisodeRecord(MediaItem(target, "s01e01"), season=1, number=1),),
                preferred_shape=shape,
                tvdb_id=tvdb_id,
            )
        )
        item_files.record(_file(target, "s01e01", size=size))
        added = None if age_days is None else now - timedelta(days=age_days)
        remote_targets.append(
            ActivityTarget(
                f"remote-{key}",
                "series",
                (MetadataIdentifier("tvdb", str(tvdb_id)),),
                (ActivityItem(f"item-{key}", (1, 1), False, added),),
                False,
                added,
                False,
            )
        )

    snapshot = ActivitySnapshot(now, ("user-1",), tuple(remote_targets))
    return engine, library, item_files, cleanup_store, snapshot


def _sqlite_inventory(
    library: LibraryStore,
    item_files: ItemFileStore,
    cleanup_store: CleanupStore,
    *,
    descriptor_calls: list[LibraryTarget] | None = None,
    file_calls: list[LibraryTarget] | None = None,
) -> CleanupInventory:
    def descriptor_for(target: LibraryTarget) -> CleanupDescriptor | None:
        if descriptor_calls is not None:
            descriptor_calls.append(target)
        if target.owner == "movie":
            descriptors = library.movie_module("movie", key=target.key).cleanup_descriptors()
        elif target.owner == "tv":
            descriptors = library.tv_module("tv", key=target.key).cleanup_descriptors()
        else:
            return None
        return descriptors[0] if descriptors else None

    def files_for(target: LibraryTarget) -> tuple[ItemFile, ...]:
        if file_calls is not None:
            file_calls.append(target)
        return item_files.list(target)

    return CleanupInventory(
        cleanup_store.inventory_revision,
        cleanup_store.changed_inventory,
        descriptor_for,
        files_for,
    )


def test_sql_backed_cleanup_queries_match_full_evaluation_across_all_filters_sorts_and_states(
    tmp_path: Path,
) -> None:
    """Bounded SQL filtering, ordering and staleness match full evaluation exactly."""

    from sqlalchemy import update

    from solarr.storage.schema import CleanupScanRow

    now = datetime.now(UTC).replace(microsecond=0)
    database = tmp_path / "parity.sqlite"
    engine, library, item_files, cleanup_store, snapshot = _seed_sqlite_cleanup_library(
        database, now
    )
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)
    identity: list[str | None] = ["v1"]

    def connector_identity(_key: str) -> str:
        value = identity[0]
        if value is None:
            raise LookupError("connector removed")
        return value

    def modules() -> tuple[Any, ...]:
        return (library.movie_module("movie"), library.tv_module("tv"))

    sql_service = CleanupService(
        cleanup_store,
        jobs,
        writes,
        lambda _key: snapshot,
        connector_identity,
        modules,
        item_files.list,
        inventory=_sqlite_inventory(library, item_files, cleanup_store),
    )
    fallback_service = CleanupService(
        cleanup_store,
        jobs,
        writes,
        lambda _key: snapshot,
        connector_identity,
        modules,
        item_files.list,
    )

    try:
        scan_id = _run(sql_service, jobs)
        assert cleanup_store.get(scan_id).inventory_revision is not None

        # Create exclusions (including one target that also becomes stale so
        # stale-over-excluded precedence and excluded=True preservation are
        # checked across every filter/sort), a removed stale target, and a
        # target edited then reverted back to its original file (must NOT be stale).
        sql_service.set_exclusion(LibraryTarget("movie", "m-caps"), True)
        sql_service.set_exclusion(LibraryTarget("movie", "m-eclair"), True)
        sql_service.set_exclusion(LibraryTarget("tv", "s-anime"), True)
        item_files.record(_file(LibraryTarget("movie", "m-eclair"), "default", size=9999))
        library.remove_movie(LibraryTarget("movie", "m-zero-age"))
        original = item_files.get(LibraryTarget("movie", "m-strasse"), "default")
        assert original is not None
        item_files.record(_file(LibraryTarget("movie", "m-strasse"), "default", size=1234))
        item_files.record(original)

        def assert_exact_parity() -> None:
            for preset in ("all", "movies", "series", "anime"):
                for status in (
                    "all",
                    "candidate",
                    "excluded",
                    "protected",
                    "watched",
                    "young",
                    "unknown",
                    "unmatched",
                    "ambiguous",
                    "stale",
                    "unavailable",
                ):
                    for sort in ("title", "size", "age"):
                        for direction in ("asc", "desc"):
                            for offset, limit in ((0, 50), (1, 3), (20, 5)):
                                expected = fallback_service.candidates(
                                    scan_id,
                                    preset=preset,
                                    status=status,
                                    sort=sort,
                                    direction=direction,
                                    offset=offset,
                                    limit=limit,
                                )
                                actual = sql_service.candidates(
                                    scan_id,
                                    preset=preset,
                                    status=status,
                                    sort=sort,
                                    direction=direction,
                                    offset=offset,
                                    limit=limit,
                                )
                                assert (actual.total, actual.items) == (
                                    expected.total,
                                    expected.items,
                                ), (preset, status, sort, direction, offset, limit)

        # Live scan with mixed verdicts, exclusions, stale targets and reverted edit.
        assert_exact_parity()
        assert sql_service.candidates(scan_id, status="stale").total == 2
        assert sql_service.candidates(scan_id, status="excluded").total == 2

        # Global override: config changed.
        identity[0] = "v2"
        assert_exact_parity()

        # Global override: connector unavailable.
        identity[0] = None
        assert_exact_parity()

        # Global override: expired scan.
        identity[0] = "v1"
        with engine.begin() as connection:
            connection.execute(
                update(CleanupScanRow)
                .where(CleanupScanRow.id == scan_id)
                .values(expires_at=(now - timedelta(hours=1)).replace(tzinfo=None))
            )
        assert_exact_parity()
    finally:
        jobs.shutdown()
        engine.dispose()


def test_cold_and_changed_cleanup_pages_bound_inventory_reads_to_changed_targets(
    tmp_path: Path,
) -> None:
    """Cold reads and filter/sort changes do not scan descriptors or files."""

    now = datetime.now(UTC).replace(microsecond=0)
    database = tmp_path / "bounded.sqlite"
    engine, library, item_files, cleanup_store, snapshot = _seed_sqlite_cleanup_library(
        database, now
    )
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)

    whole_module_reads: list[None] = []
    whole_file_reads: list[None] = []
    descriptor_calls: list[LibraryTarget] = []
    file_calls: list[LibraryTarget] = []

    def modules() -> tuple[Any, ...]:
        whole_module_reads.append(None)
        return (library.movie_module("movie"), library.tv_module("tv"))

    def all_files() -> tuple[ItemFile, ...]:
        whole_file_reads.append(None)
        return item_files.list()

    def build_service() -> CleanupService:
        return CleanupService(
            cleanup_store,
            jobs,
            writes,
            lambda _key: snapshot,
            lambda _key: "v1",
            modules,
            all_files,
            inventory=_sqlite_inventory(
                library,
                item_files,
                cleanup_store,
                descriptor_calls=descriptor_calls,
                file_calls=file_calls,
            ),
        )

    try:
        scanner = build_service()
        scan_id = _run(scanner, jobs)
        assert (len(whole_module_reads), len(whole_file_reads)) == (1, 1)

        # Fresh service simulates a cold restart: zero whole-library or per-target reads.
        cold = build_service()
        first = cold.candidates(scan_id, limit=2)
        second = cold.candidates(scan_id, offset=2, limit=3)
        assert first.total == second.total == 5
        assert len(first.items) == 2 and len(second.items) == 3
        assert cold.candidates(scan_id, offset=50).items == ()
        for preset, status, sort, direction in (
            ("all", "candidate", "title", "asc"),
            ("movies", "all", "size", "desc"),
            ("series", "all", "age", "asc"),
            ("anime", "candidate", "age", "desc"),
        ):
            page = cold.candidates(
                scan_id, preset=preset, status=status, sort=sort, direction=direction
            )
            assert page.total > 0
        assert (len(whole_module_reads), len(whole_file_reads)) == (1, 1)
        assert descriptor_calls == []
        assert file_calls == []

        # Excluding one target checks only that target, never the whole library.
        excluded_target = LibraryTarget("movie", "m-strasse")
        assert cold.set_exclusion(excluded_target, True)
        assert (len(whole_module_reads), len(whole_file_reads)) == (1, 1)
        assert descriptor_calls == [excluded_target]
        assert cold.candidates(scan_id, status="excluded").total == 1

        # Mutating one target's file via a separate connection checks only that target.
        descriptor_calls.clear()
        file_calls.clear()
        changed_target = LibraryTarget("movie", "m-caps")
        other_engine = create_library_engine(database)
        try:
            ItemFileStore(other_engine).record(_file(changed_target, "default", size=7777))
        finally:
            other_engine.dispose()

        stale = cold.candidates(scan_id, status="stale")
        assert stale.total == 1
        assert stale.items[0].target == changed_target
        assert (len(whole_module_reads), len(whole_file_reads)) == (1, 1)
        assert descriptor_calls == [changed_target]
        assert file_calls == [changed_target]

        # Changed filters/sorts after the edit still check only the one changed target.
        assert (
            cold.candidates(scan_id, status="candidate", sort="size", direction="desc").total == 3
        )
        assert (len(whole_module_reads), len(whole_file_reads)) == (1, 1)
        assert set(descriptor_calls) == {changed_target}
        assert set(file_calls) == {changed_target}
    finally:
        jobs.shutdown()
        engine.dispose()


def test_cleanup_candidate_query_retries_on_concurrent_revision_bump(tmp_path: Path) -> None:
    """A write landing between staleness resolution and SQL paging triggers a clean retry."""

    now = datetime.now(UTC).replace(microsecond=0)
    database = tmp_path / "retry.sqlite"
    engine, library, item_files, cleanup_store, snapshot = _seed_sqlite_cleanup_library(
        database, now
    )
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)

    base_inventory = _sqlite_inventory(library, item_files, cleanup_store)
    injected_once = [False]
    target = LibraryTarget("movie", "m-caps")

    def racing_changed_since(since: int) -> tuple[int, frozenset[LibraryTarget] | None]:
        result = base_inventory.changed_since(since)
        if not injected_once[0]:
            injected_once[0] = True
            # Commit a file change right after changed_since returns the old revision,
            # so store.page sees expected_revision mismatch and forces a retry.
            item_files.record(_file(target, "default", size=4321))
        return result

    service = CleanupService(
        cleanup_store,
        jobs,
        writes,
        lambda _key: snapshot,
        lambda _key: "v1",
        lambda: (library.movie_module("movie"), library.tv_module("tv")),
        item_files.list,
        inventory=CleanupInventory(
            base_inventory.revision,
            racing_changed_since,
            base_inventory.descriptor,
            base_inventory.files,
        ),
    )
    try:
        scan_id = _run(service, jobs)
        stale = service.candidates(scan_id, status="stale")
        assert stale.total == 1
        assert stale.items[0].target == target
    finally:
        jobs.shutdown()
        engine.dispose()


def test_migration_0053_backfills_casefolded_title_sort_and_handles_legacy_scans(
    tmp_path: Path,
) -> None:
    """Upgrading from 0052 backfills exact casefolded title_sort and keeps old scans readable."""

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    import solarr.storage.database as db_module

    database = tmp_path / "upgrade.sqlite"
    config = Config()
    config.set_main_option("script_location", str(Path(db_module.__file__).with_name("migrations")))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, "0052_removed_acquisitions")

    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    now_str = now.isoformat(sep=" ")
    exp_str = (now + timedelta(hours=24)).isoformat(sep=" ")
    engine = create_library_engine(database)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO jobs (id, kind, request_json, state, created, message, result_json) "
                    "VALUES (1, 'cleanup-scan', '{}', 'completed', :now, '', '{}')"
                ),
                {"now": now_str},
            )
            connection.execute(
                text(
                    "INSERT INTO cleanup_scans "
                    "(id, instance_key, age_days, state, job_id, created, completed, expires_at, "
                    "user_count, message, row_count, configuration_identity) "
                    "VALUES ('legacy', 'jellyfin', 60, 'completed', 1, :now, :now, :exp, 1, '', 2, 'v1')"
                ),
                {"now": now_str, "exp": exp_str},
            )
            connection.execute(
                text(
                    "INSERT INTO cleanup_candidates "
                    "(scan_id, position, owner, target_key, title, preset, status, reason, "
                    "match_reason, external_id, added_at, age_days, size_bytes, file_count, inventory_identity) "
                    "VALUES "
                    "('legacy', 0, 'movie', 'm1', 'Straße', 'movies', 'candidate', 'ok', 'id', 'r1', :now, 90, 100, 1, 'id1'), "
                    "('legacy', 1, 'movie', 'm2', 'Éclair', 'movies', 'candidate', 'ok', 'id', 'r2', :now, 90, 100, 1, 'id2')"
                ),
                {"now": now_str},
            )
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    engine = create_library_engine(database)
    try:
        with engine.connect() as connection:
            rev = connection.execute(
                text("SELECT inventory_revision FROM cleanup_scans WHERE id = 'legacy'")
            ).scalar_one()
            assert rev is None
            sorts = dict(
                connection.execute(
                    text(
                        "SELECT target_key, title_sort FROM cleanup_candidates WHERE scan_id = 'legacy'"
                    )
                ).all()
            )
            assert sorts == {"m1": "straße".casefold(), "m2": "Éclair".casefold()}
        # Exercise the upgraded legacy scan on both live fallback (inventory_revision=None)
        # and global-override SQL paging (using the backfilled Unicode title_sort).
        writes = WriteCoordinator()
        jobs = JobService(JobStore(engine), writes)
        cleanup_store = CleanupStore(engine)
        identity = ["v1"]
        service = CleanupService(
            cleanup_store,
            jobs,
            writes,
            lambda _key: ActivitySnapshot(datetime.now(UTC), ("u",), ()),
            lambda _key: identity[0],
            lambda: (_Module("movie", ()),),
            lambda: (),
            inventory=CleanupInventory(
                cleanup_store.inventory_revision,
                cleanup_store.changed_inventory,
                lambda _target: None,
                lambda _target: (),
            ),
        )
        try:
            live = service.candidates("legacy", status="all")
            assert [row.target.key for row in live.items] == ["m1", "m2"]
            assert all(row.status == "stale" for row in live.items)
            identity[0] = "v2"
            override = service.candidates("legacy", status="stale", sort="title", direction="asc")
            assert [row.target.key for row in override.items] == ["m1", "m2"]
        finally:
            jobs.shutdown()
    finally:
        engine.dispose()

    # Downgrade and re-upgrade stay clean.
    command.downgrade(config, "0052_removed_acquisitions")
    command.upgrade(config, "head")


def test_cleanup_inventory_hash_is_unchanged_for_single_part_and_invalidates_on_secondary_part_change() -> (
    None
):
    descriptor = _descriptor(
        "show", "42", items=(CleanupItem("e1", (1, 1)), CleanupItem("e2", (1, 2)))
    )
    target = descriptor.target
    path = "/library/show/e1e2.mkv"
    shared = tuple(
        ItemFile(
            number,
            target,
            f"e{number}",
            path,
            "bluray-1080p",
            size=100,
            parts=(ItemFilePart(path, size=100),),
        )
        for number in (1, 2)
    )
    # Computed by the code before item files had parts: review state keeps its hash.
    before = "51f19a7e45c2bb19d636bedcb1ed36fba4570205af9c8f22da47c7b0edc7ee0a"

    assert _inventory_identity(descriptor, shared) == before

    def with_second(second: ItemFilePart) -> str:
        parts = (ItemFilePart(path, size=100), second)
        _path, size = header_of(parts)
        return _inventory_identity(
            descriptor, (replace(shared[0], size=size, parts=parts), shared[1])
        )

    recorded = ItemFilePart("/library/show/2.mp3", size=5, position=1)
    identities = {
        with_second(recorded),
        with_second(replace(recorded, path="/library/show/3.mp3")),
        with_second(replace(recorded, size=6)),
        with_second(replace(recorded, missing=True)),
    }
    assert len(identities) == 4
    assert before not in identities


def test_bytes_and_files_count_each_part_path_once(tmp_path: Path) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    show = _descriptor("show", "1")
    one = ItemFilePart("/library/show/1.mp3", size=10)
    shared = ItemFilePart("/library/show/2.mp3", size=20, position=1)
    files: dict[LibraryTarget, tuple[ItemFile, ...]] = {
        show.target: (
            ItemFile(
                1, show.target, "episode-1", one.path, "unknown", size=30, parts=(one, shared)
            ),
            ItemFile(2, show.target, "episode-2", shared.path, "unknown", size=20, parts=(shared,)),
        )
    }
    snapshot = ActivitySnapshot(now, ("user",), (_remote("1", now),))
    service, jobs = _service(tmp_path / "cleanup.sqlite", (show,), snapshot, files, ["v1"])
    try:
        scan_id = _run(service, jobs)
        [row] = service.candidates(scan_id, status="all").items
        assert (row.size_bytes, row.file_count) == (30, 2)
    finally:
        jobs.shutdown()


_NOW = datetime.now(UTC).replace(microsecond=0)
_OLD = _NOW - timedelta(days=900)


@dataclass
class _Shelves:
    """A host holding films and audiobooks, with both media servers connected."""

    client: TestClient
    runtime: Runtime
    database: Path
    root: Path
    channel: ScriptedPluginChannel

    def book(
        self,
        asin: str,
        title: str,
        *,
        chapters: int = 1,
        folder: str | None = None,
        narrators: tuple[str, ...] = (),
    ) -> LibraryTarget:
        metadata = audiobooks._dune_audiobook(asin=asin, title=title)
        metadata = replace(
            metadata,
            credits=(
                MetadataCredit("author", "Frank Herbert"),
                *(MetadataCredit("narrator", name) for name in narrators),
            ),
        )
        if not asin:
            metadata = replace(metadata, identifiers=(MetadataIdentifier("isbn", "9780441013593"),))
        directory = self.root / (folder or title)
        directory.mkdir(parents=True, exist_ok=True)
        target = self.runtime.library_writes.add_audiobook(
            metadata,
            owner="audiobook",
            provider_instance_key="audible-test",
            refreshed=_NOW,
            root_folder_key=str(self.root),
            profile_key="audio-std",
            path=str(directory),
        ).target
        self.record(target, [directory / f"{n:02}.mp3" for n in range(1, chapters + 1)])
        return target

    def record(
        self,
        target: LibraryTarget,
        paths: list[Path],
        *,
        item_key: str = "default",
        size: int = 10,
    ) -> None:
        for path in paths:
            path.write_bytes(b"x" * size)
        parts = tuple(
            ItemFilePart(str(path), "primary", size, position=position)
            for position, path in enumerate(paths)
        )
        path, total = header_of(parts)
        engine = create_library_engine(self.database)
        try:
            ItemFileStore(engine).record(
                ItemFile(
                    None,
                    target,
                    item_key,
                    path,
                    "m4b-standard",
                    size=total,
                    parts=parts,
                )
            )
        finally:
            engine.dispose()

    def scan(self, server: str, *works: ActivityTarget) -> str:
        snapshot = ActivitySnapshot(datetime.now(UTC), ("user",), works)
        self.channel.scripts[(server, "snapshot")] = lambda _call: snapshot
        started = self.client.post(
            "/api/v1/cleanup/scans", json={"instance_key": server, "age_days": 60}
        )
        assert started.status_code == 202, started.text
        self.runtime.jobs.poll(started.json()["job_id"], timeout=2)
        scan_id = started.json()["id"]
        receipt = self.client.get(f"/api/v1/cleanup/scans/{scan_id}").json()
        assert receipt["state"] == "completed", receipt
        return scan_id

    def page(self, scan_id: str, **params: str) -> dict[str, Any]:
        answer = self.client.get(
            "/api/v1/cleanup/candidates",
            params={"scan_id": scan_id, "status": "all", **params},
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    def rows(self, scan_id: str) -> dict[str, dict[str, Any]]:
        return {row["title"]: row for row in self.page(scan_id)["items"]}

    def switch_audiobooks(self, *, on: bool) -> None:
        answer = self.client.put("/api/v1/media-kinds/audiobook", json={"enabled": on})
        assert answer.status_code == 200, answer.text


@contextmanager
def _shelves(tmp_path: Path) -> Generator[_Shelves]:
    database = tmp_path / "library.sqlite"
    enable_audiobooks(database)
    root = tmp_path / "media"
    root.mkdir()
    channel = ScriptedPluginChannel()
    app = create_app(database, "secret", plugins=HostPlugins(channel=channel))
    with TestClient(app, headers={"X-Api-Key": "secret"}) as client:
        runtime = cast(Runtime, cast(Any, client.app).state.runtime)
        audiobooks._seed_profiles(runtime)
        runtime.root_folders.add(audiobooks.RootFolder(None, str(root)))
        for key in ("jellyfin", "audiobookshelf"):
            added = client.post(
                "/api/v1/media-servers",
                json={
                    "key": key,
                    "name": key,
                    "plugin_id": f"org.solarr.{key}",
                    "configuration": {"base_url": "http://127.0.0.1:1", "api_key": "private"},
                },
            )
            assert added.status_code == 200, added.text
        yield _Shelves(client, runtime, database, root, channel)


def _heard(asin: str, *, watched: bool | None = False, keep: bool = False) -> ActivityTarget:
    identifiers = (MetadataIdentifier("asin", asin),) if asin else ()
    return ActivityTarget(
        f"abs-{asin}",
        "audiobook",
        identifiers,
        (ActivityItem(f"abs-item-{asin}", (), watched, _OLD),),
        watched,
        _OLD,
        keep,
    )


def _add_film(shelves: _Shelves) -> ActivityTarget:
    added = shelves.client.post(
        "/api/v1/movies",
        json={
            "key": "movie",
            "title": "Movie",
            "tmdb_id": 42,
            "editions": [{"key": "default", "is_default": True}],
        },
    )
    assert added.status_code == 200, added.text
    shelves.record(LibraryTarget("movie", "movie"), [shelves.root / "movie.mkv"])
    return ActivityTarget(
        "jf-movie",
        "movie",
        (MetadataIdentifier("tmdb", "42"),),
        (ActivityItem("jf-file", (), False, _OLD),),
        False,
        _OLD,
    )


def test_jellyfin_scan_lists_no_audiobooks(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        film = _add_film(shelves)
        shelves.book("B000000001", "Dune")

        rows = shelves.rows(shelves.scan("jellyfin", film))

        assert set(rows) == {"Movie"}
        assert rows["Movie"]["reason"] == "No recorded viewing and added 900 days ago"


def test_audiobookshelf_scan_lists_only_audiobooks(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        _add_film(shelves)
        shelves.book("B000000001", "Dune")

        scan_id = shelves.scan("audiobookshelf", _heard("B000000001"))
        rows = shelves.rows(scan_id)

        assert set(rows) == {"Dune"}
        assert rows["Dune"]["preset"] == "audiobooks"
        assert shelves.page(scan_id, preset="audiobooks")["total"] == 1
        assert shelves.page(scan_id, preset="movies")["total"] == 0


def test_a_book_row_names_who_reads_it(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        _add_film(shelves)
        shelves.book("B000000001", "Dune", folder="one", narrators=("Scott Brick",))
        shelves.book(
            "B000000002", "Dune", folder="cast", narrators=("Simon Vance", "Orlagh Cassidy")
        )
        shelves.book("B000000003", "Dune", folder="unknown")

        rows = shelves.rows(shelves.scan("audiobookshelf"))

        assert set(rows) == {"Dune (Scott Brick)", "Dune (Simon Vance and others)", "Dune"}


def test_unheard_old_book_is_a_candidate_with_every_part_counted(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        shelves.book("B000000001", "Dune", chapters=40)

        row = shelves.rows(shelves.scan("audiobookshelf", _heard("B000000001")))["Dune"]

        assert (row["status"], row["file_count"], row["size_bytes"]) == ("candidate", 40, 400)
        assert row["match_reason"] == "Exact provider ID: asin"
        assert row["reason"] == "No recorded listening and added 900 days ago"


def test_listened_kept_unmatched_and_unknown_books_are_not_removable(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        shelves.book("B000000001", "Heard")
        shelves.book("B000000002", "Kept")
        shelves.book("B000000003", "Elsewhere")
        shelves.book("B000000004", "Unsure")
        shelves.book("", "Nameless")
        # A second recording's files: the server's history is of the default one.
        other = shelves.book("B000000006", "Other Recording")
        shelves.runtime.item_files.forget(other, "default")
        shelves.record(other, [shelves.root / "other.m4b"], item_key="second")

        rows = shelves.rows(
            shelves.scan(
                "audiobookshelf",
                _heard("B000000001", watched=True),
                _heard("B000000002", keep=True),
                _heard("B000000004", watched=None),
                _heard(""),
                _heard("B000000006"),
            )
        )

        assert {title: (row["status"], row["reason"]) for title, row in rows.items()} == {
            "Heard": ("watched", "Recorded listening exists for this title"),
            "Kept": ("protected", "A media-server keep tag protects this title"),
            "Elsewhere": ("unmatched", "No exact media-server identifier match"),
            "Unsure": ("unknown", "Listening history is incomplete for one or more accounts"),
            "Nameless": ("unmatched", "No exact media-server identifier match"),
            "Other Recording": ("unknown", "Managed item coverage is incomplete or ambiguous"),
        }


def test_removing_a_book_deletes_its_parts_and_leaves_cover_and_siblings(
    tmp_path: Path,
) -> None:
    with _shelves(tmp_path) as shelves:
        book = shelves.book("B000000001", "Dune", chapters=3, folder="Frank Herbert/Dune")
        shelves.book("B000000002", "Dune Messiah", folder="Frank Herbert/Dune Messiah")
        folder = shelves.root / "Frank Herbert" / "Dune"
        (folder / "cover.jpg").write_bytes(b"art")
        scan_id = shelves.scan("audiobookshelf", _heard("B000000001"), _heard("B000000002"))

        started = shelves.client.post(
            "/api/v1/library-removals",
            json={"targets": [f"{book.owner}/{book.key}"], "delete_files": True},
        )
        assert started.status_code == 202, started.text
        deadline = monotonic() + 5
        while shelves.client.get(f"/api/v1/library-removals/{started.json()['id']}").json()[
            "state"
        ] != ("finished"):
            assert monotonic() < deadline
            sleep(0.01)

        assert sorted(path.name for path in folder.iterdir()) == ["cover.jpg"]
        assert (shelves.root / "Frank Herbert" / "Dune Messiah" / "01.mp3").exists()
        assert shelves.rows(scan_id)["Dune"]["status"] == "stale"
        assert shelves.rows(scan_id)["Dune Messiah"]["status"] == "candidate"


def test_a_changed_part_makes_a_stored_book_candidate_stale(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        book = shelves.book("B000000001", "Dune", chapters=3)
        scan_id = shelves.scan("audiobookshelf", _heard("B000000001"))
        assert shelves.rows(scan_id)["Dune"]["status"] == "candidate"

        engine = create_library_engine(shelves.database)
        try:
            store = ItemFileStore(engine)
            (held,) = store.list(book)
            # Only the last chapter differs: the file's own path and row stay.
            parts = (*held.parts[:2], replace(held.parts[2], size=11))
            path, size = header_of(parts)
            store.record(replace(held, path=path, size=size, parts=parts))
        finally:
            engine.dispose()

        assert shelves.rows(scan_id)["Dune"]["status"] == "stale"


def test_a_scan_while_audiobooks_are_off_lists_nothing_and_never_films(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        _add_film(shelves)
        shelves.book("B000000001", "Dune")
        shelves.switch_audiobooks(on=False)

        scan_id = shelves.scan("audiobookshelf", _heard("B000000001"))

        assert shelves.page(scan_id)["total"] == 0


def test_stored_books_leave_the_review_while_off_and_return(tmp_path: Path) -> None:
    with _shelves(tmp_path) as shelves:
        book = shelves.book("B000000001", "Dune")
        scan_id = shelves.scan("audiobookshelf", _heard("B000000001"))
        assert shelves.page(scan_id)["total"] == 1

        shelves.switch_audiobooks(on=False)
        assert shelves.page(scan_id)["total"] == 0
        for excluded in (True, False):
            refused = shelves.client.put(
                "/api/v1/cleanup/exclusions",
                json={"target": {"owner": book.owner, "key": book.key}, "excluded": excluded},
            )
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"]["code"] == "media_kind_disabled"

        shelves.switch_audiobooks(on=True)
        assert shelves.rows(scan_id)["Dune"]["status"] == "candidate"


@pytest.mark.parametrize("read", ["sql", "sql-override", "in-memory"])
def test_a_hidden_owner_is_neither_listed_nor_counted_on_any_read_path(
    tmp_path: Path, read: str
) -> None:
    database = tmp_path / "cleanup.sqlite"
    shown = _descriptor("a-shown", "1")
    hidden_row = _descriptor("b-hidden", "2", owner="other-owner")
    descriptors = {row.target: row for row in (shown, hidden_row)}
    files = {target: (_file(target),) for target in descriptors}
    snapshot = ActivitySnapshot(_NOW, ("u",), (_remote("1", _NOW), _remote("2", _NOW)))
    migrate(database)
    engine = create_library_engine(database)
    store = CleanupStore(engine)
    writes = WriteCoordinator()
    jobs = JobService(JobStore(engine), writes)
    identity = ["v1"]
    off: set[str] = set()

    def require_enabled(owner: str) -> None:
        if owner in off:
            raise MediaKindDisabled(owner)

    service = CleanupService(
        store,
        jobs,
        writes,
        lambda _key: snapshot,
        lambda _key: identity[0],
        lambda: (_Module("custom-owner", tuple(descriptors.values())),),
        lambda: tuple(held for row in files.values() for held in row),
        inventory=None
        if read == "in-memory"
        else CleanupInventory(
            store.inventory_revision,
            store.changed_inventory,
            descriptors.get,
            lambda target: files.get(target, ()),
        ),
        hidden=lambda: frozenset(off),
        require_enabled=require_enabled,
    )
    try:
        scan_id = _run(service, jobs)
        if read == "sql-override":
            identity[0] = "v2"
        off.add("other-owner")

        first = service.candidates(scan_id, status="all", limit=1)
        second = service.candidates(scan_id, status="all", offset=1, limit=1)

        assert [row.target for row in first.items] == [shown.target]
        assert (first.total, second.total, second.items) == (1, 1, ())
        with pytest.raises(MediaKindDisabled):
            service.set_exclusion(hidden_row.target, True)
    finally:
        jobs.shutdown()
        engine.dispose()
