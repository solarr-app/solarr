"""RSS sync: each indexer's recent releases, judged for wanted items (ADR-0057)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import entry_points
from pathlib import Path, PurePosixPath
from threading import Barrier, BrokenBarrierError, Event
from typing import Any, ClassVar, cast
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.contract import AcquirableModule, TransferLifecycle
from solarr.acquisition.judging import INDEXER_SLOTS, IndexerSlots, ReleaseJudge
from solarr.acquisition.rss_sync import (
    RSS_SYNC_TASK,
    RssSync,
    RssSyncConfiguration,
    RssSyncSettings,
)
from solarr.acquisition.search_operations import (
    SearchBusyError,
    SearchOperationCoordinator,
    SearchOperationPersistence,
)
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.imports.placement import ImportPlacement
from solarr.library.service import LibraryDetailService
from solarr.log_text import strip_urls
from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieRecord,
    ReleaseReader,
    ReleaseReading,
    TargetEvaluation,
    TvRecord,
)
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.plugins.provider_status import ProviderStatusService
from solarr.plugins.registry import discover_download_clients, discover_indexers
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.policy.season_packs import PackUpgradeRule
from solarr.quality.definitions import QualityGroup, QualityProfile, QualityRegistry
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.blocklist import BlocklistStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.jobs import JobStore
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.storage.tags import TagStore
from solarr.system.jobs import JobService
from solarr.system.scheduler import StopSignal
from solarr_parser import Revision
from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    FeedIndexer,
    FeedRequest,
    IndexerQuery,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
    Release,
)

from .conftest import QuietHandler, entry_point, serve
from .test_acquisition import RecordingSlots

SHOW = LibraryTarget("tv", "show-name")
FILM = LibraryTarget("movie", "blade-runner")

EPISODE_ONE = "Show.Name.S01E01.1080p.WEB-DL.x264-GRP"
EPISODE_TWO = "Show.Name.S01E02.1080p.WEB-DL.x264-GRP"
SEASON = "Show.Name.S01.1080p.WEB-DL.x264-PACK"
MOVIE = "Blade.Runner.1982.1080p.BluRay.x264-GRP"


@dataclass
class Host:
    sync: RssSync
    acquisitions: AcquisitionService
    indexers: IndexerService
    details: LibraryDetailService
    files: ItemFileService
    tags: TagStore
    settings: RssSyncSettings
    formats: CustomFormatService
    profiles: QualityProfileService
    channel: ScriptedPluginChannel
    modules: Callable[[], tuple[AcquirableModule, ...]]
    upgrades: UpgradeService
    imports: ImportPlacement

    def grabbed(self) -> list[tuple[LibraryTarget, tuple[str, ...], str, str]]:
        return [
            (record.target, record.item_keys, record.release.title, record.indexer or "")
            for record in self.acquisitions.list()
            if record.state is AcquisitionState.GRABBED and record.release is not None
        ]


def build(
    tmp_path: Path,
    feeds: Mapping[str, str],
    *,
    search_indexer: bool = False,
    twin: bool = False,
    fillers: int = 0,
    availability: tuple[MinimumAvailability, MetadataResult | None] | None = None,
    indexer_status: ProviderStatusService | None = None,
    indexer_slots: IndexerSlots = INDEXER_SLOTS,
    pack_rule: Callable[[], PackUpgradeRule] = PackUpgradeRule,
) -> Host:
    """A host with the show (two episodes) and the film, and one feed indexer per entry.

    ``fillers`` adds that many further wanted series and films no feed names.
    ``availability`` gives the film a minimum availability and its recorded
    metadata, and the pass the host's availability gate on 2026-10-11.
    """

    channel = ScriptedPluginChannel()
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = LibraryStore(engine=engine)
    store.add_movie(
        MovieRecord(
            FILM,
            "Blade Runner",
            (),
            1982,
            (MovieEdition(MediaItem(FILM, "default"), is_default=True),),
            minimum_availability=None if availability is None else availability[0],
        )
    )
    store.add_tv(
        TvRecord(
            SHOW,
            "Show Name",
            (),
            (
                EpisodeRecord(MediaItem(SHOW, "s01e01"), 1, 1),
                EpisodeRecord(MediaItem(SHOW, "s01e02"), 1, 2),
            ),
        )
    )
    if twin:
        # A second series of the same name: every episode release claims both.
        other = LibraryTarget("tv", "show-name-2019")
        store.add_tv(
            TvRecord(other, "Show Name", (), (EpisodeRecord(MediaItem(other, "s01e01"), 1, 1),))
        )
    for index in range(fillers):
        filler_film = LibraryTarget("movie", f"filler-film-{index}")
        filler_show = LibraryTarget("tv", f"filler-show-{index}")
        store.add_movie(
            MovieRecord(
                filler_film,
                f"Filler Picture {index:03d}",
                (),
                2000,
                (MovieEdition(MediaItem(filler_film, "default"), is_default=True),),
            )
        )
        store.add_tv(
            TvRecord(
                filler_show,
                f"Filler Programme {index:03d}",
                (),
                (EpisodeRecord(MediaItem(filler_show, "s01e01"), 1, 1),),
            )
        )
    writes = WriteCoordinator()
    indexers = IndexerService(
        discover_indexers(
            (
                entry_point("feed", "tests.fake_pipeline_plugins:feed_indexer_definition", "x"),
                entry_point("pipeline", "tests.fake_pipeline_plugins:indexer_definition", "x"),
            )
        ),
        PluginInstanceStore(engine, kind=INDEXER_KIND),
        writes,
        status=indexer_status,
        channel=channel,
    )
    for key, feed in feeds.items():
        indexers.add(
            PluginInstance(
                None,
                key,
                key.title(),
                "example.pipeline.feed",
                1,
                {"endpoint": f"http://{key}.invalid"} | ({"feed": feed} if feed else {}),
            )
        )
    if search_indexer:
        # A search-only indexer whose every search times out.
        indexers.add(
            PluginInstance(
                None,
                "searcher",
                "Searcher",
                "example.pipeline.indexer",
                1,
                {"endpoint": "http://searcher.invalid", "catalog": "broken"},
            )
        )
    clients = DownloadClientService(
        discover_download_clients(
            (
                entry_point(
                    "pipeline-client", "tests.fake_pipeline_plugins:download_client_definition", "x"
                ),
            )
        ),
        PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND),
        writes,
        channel=channel,
    )
    clients.add(
        PluginInstance(
            None,
            "client",
            "Client",
            "example.pipeline.client",
            1,
            {"directory": str(tmp_path / "downloads")},
        )
    )
    modules: dict[str, AcquirableModule] = {
        "movie": store.movie_module("movie"),
        "tv": store.tv_module("tv"),
    }
    formats = CustomFormatService(CustomFormatStore(engine), writes)
    profiles = QualityProfileService(
        QualityRegistry(), QualityProfileStore(engine), writes, formats
    )
    files = ItemFileService(ItemFileStore(engine), writes)
    details = LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes)
    tags = TagStore(engine)
    blocklist = BlocklistStore(engine)
    store = AcquisitionStore(engine)
    item_files = ItemFileStore(engine)
    lifecycle = TransferLifecycle()
    imports = ImportPlacement(
        module_for=modules.get,
        policy_for=profiles.policy,
        download_clients=clients,
        store=store,
        writes=writes,
        files=item_files,
        events=None,
        transfer_lifecycle=lifecycle,
        library_root=tmp_path / "library",
        path_for=lambda target: None,
        block_release=blocklist.block,
        journal=ImportJournalStore(engine),
    )
    acquisitions = AcquisitionService(
        judging=ReleaseJudge(
            module_for=modules.get,
            policy_for=profiles.policy,
            indexers=indexers,
            store=store,
            files=item_files,
            tag_ids_for=tags.tag_ids,
            blocklist_for=blocklist.for_target,
            pack_rule=pack_rule,
        ),
        file_facts=imports.file_facts,
        indexers=indexers,
        download_clients=clients,
        store=store,
        writes=writes,
        transfer_lifecycle=lifecycle,
    )
    upgrades = UpgradeService(
        lambda: tuple(modules.values()), files, profiles, acquisitions, details
    )
    settings = RssSyncSettings(HostSettingsStore(engine))
    gate = (
        None
        if availability is None
        else AvailabilityGate(
            lambda target: availability[1] if target == FILM else None,
            clock=lambda: datetime(2026, 10, 11, 12, tzinfo=UTC),
        )
    )

    def every_module() -> tuple[AcquirableModule, ...]:
        return tuple(modules.values())

    sync = RssSync(
        every_module,
        indexers,
        upgrades,
        acquisitions,
        tags.tag_ids,
        settings,
        availability=gate,
        indexer_slots=indexer_slots,
        pack_rule=pack_rule,
    )
    return Host(
        sync,
        acquisitions,
        indexers,
        details,
        files,
        tags,
        settings,
        formats,
        profiles,
        channel,
        every_module,
        upgrades,
        imports,
    )


def test_a_feed_release_for_wanted_items_is_grabbed_and_others_are_ignored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = build(
        tmp_path,
        {"feed": f"{EPISODE_TWO}|{MOVIE}|Unknown.Show.S03E04.1080p.WEB-DL.x264-GRP"},
    )

    with caplog.at_level(logging.DEBUG, logger="solarr"):
        summary = host.sync.run()

    assert sorted(host.grabbed(), key=lambda grab: grab[2]) == [
        (FILM, ("default",), MOVIE, "feed"),
        (SHOW, ("s01e02",), EPISODE_TWO, "feed"),
    ]
    assert summary == ("read 3 releases from 1 of 1 indexer; 2 of 2 matches judged, 2 grabbed")
    # One INFO line for the pass; each search line stays at DEBUG.
    infos = [
        r
        for r in caplog.records
        if r.levelno >= logging.INFO and r.name == "solarr.acquisition.rss_sync"
    ]
    assert [r.getMessage() for r in infos] == [f"RSS sync {summary}"]
    assert all(
        r.levelno == logging.DEBUG
        for r in caplog.records
        if r.getMessage().startswith("automatic search for")
    )


def test_validating_a_search_scope_builds_no_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A search operation validates its item set when submitted, and
    its job then judges the set with a policy of its own. The validation built
    one too, reading the profile and every format again: a sixth of an RSS
    pass, which submits an operation per wanted item set."""

    built: list[LibraryTarget] = []
    policy = QualityProfileService.policy

    def counted(self: QualityProfileService, target: LibraryTarget) -> DecisionPolicy:
        built.append(target)
        return policy(self, target)

    monkeypatch.setattr(QualityProfileService, "policy", counted)
    host = build(tmp_path, {"feed": ""})

    assert host.acquisitions.normalize_items(SHOW, ("s01e02", "s01e02")) == ("s01e02",)
    assert built == []
    # The scope is still checked against the target's items.
    with pytest.raises(LookupError, match="unknown item keys: s09e09"):
        host.acquisitions.normalize_items(SHOW, ("s09e09",))


def _dated(
    theatrical_release: date | None = None,
    physical_release: date | None = None,
    digital_release: date | None = None,
) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        "Blade Runner",
        (MetadataIdentifier("tmdb", "78"),),
        theatrical_release=theatrical_release,
        physical_release=physical_release,
        digital_release=digital_release,
    )


def test_a_movie_before_its_minimum_availability_is_not_grabbed(tmp_path: Path) -> None:
    """Upstream's `AvailabilitySpecification` refuses it in RSS (ADR-0060)."""

    # In cinemas, but no home release until next month: `released` waits.
    waiting = _dated(theatrical_release=date(2026, 10, 1), digital_release=date(2026, 11, 20))
    host = build(
        tmp_path,
        {"feed": f"{MOVIE}|{EPISODE_TWO}"},
        availability=(MinimumAvailability.RELEASED, waiting),
    )

    summary = host.sync.run()

    # The series is not held back; the film's release is never judged, so
    # nothing stands recorded for it.
    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]
    assert [record.target for record in host.acquisitions.list()] == [SHOW]
    assert summary == (
        "read 2 releases from 1 of 1 indexer; 1 of 1 match judged, 1 grabbed,"
        " 1 title not yet available"
    )


@pytest.mark.parametrize(
    ("minimum", "dates"),
    (
        (MinimumAvailability.IN_CINEMAS, {"theatrical_release": date(2026, 10, 1)}),
        (MinimumAvailability.RELEASED, {"digital_release": date(2026, 10, 11)}),
        (MinimumAvailability.ANNOUNCED, {}),
    ),
)
def test_a_movie_that_reached_its_minimum_availability_is_grabbed(
    tmp_path: Path, minimum: MinimumAvailability, dates: dict[str, date]
) -> None:
    host = build(tmp_path, {"feed": MOVIE}, availability=(minimum, _dated(**dates)))

    summary = host.sync.run()

    assert host.grabbed() == [(FILM, ("default",), MOVIE, "feed")]
    assert "not yet available" not in summary


def test_a_movie_without_any_release_date_waits(tmp_path: Path) -> None:
    """Upstream's fallback: no dates at all is never available, metadata or not."""

    for name, metadata in (("none", None), ("blank", _dated())):
        host = build(
            tmp_path / name, {"feed": MOVIE}, availability=(MinimumAvailability.RELEASED, metadata)
        )
        summary = host.sync.run()
        assert host.grabbed() == []
        # Told apart from a title waiting for a known date.
        assert summary.endswith(", 1 title with no release date known"), summary
        assert "not yet available" not in summary


def test_a_search_a_person_starts_grabs_a_movie_rss_holds_back(tmp_path: Path) -> None:
    """Upstream accepts a user-invoked search whatever the availability (ADR-0060)."""

    waiting = _dated(digital_release=date(2027, 1, 1))
    host = build(tmp_path, {"feed": MOVIE}, availability=(MinimumAvailability.RELEASED, waiting))
    host.sync.run()
    assert host.grabbed() == []
    host.indexers.add(
        PluginInstance(
            None,
            "searcher",
            "Searcher",
            "example.pipeline.indexer",
            1,
            {"endpoint": "http://s.invalid"},
        )
    )

    record = host.acquisitions.start(FILM, ("default",))

    assert record.state is AcquisitionState.GRABBED
    assert host.grabbed() == [
        (FILM, ("default",), "Blade.Runner.1982.1080p.BluRay.x264-GRP", "searcher")
    ]


def test_a_pass_costs_the_same_whatever_the_library_and_its_formats_hold(
    tmp_path: Path,
) -> None:
    """A pass reads formats, profiles and titles a fixed number of times.

    Every judged group read the target's profile one quality group at a time
    and every custom format's specifications one format at a time, and every
    feed release was matched against every title. Ten times the unrelated
    titles, formats and profile groups must cost the same statements for the
    same grabs.
    """

    definitions = ("hdtv-720p", "webdl-720p", "bluray-720p", "webdl-1080p", "bluray-1080p")

    def cost(size: int) -> tuple[int, list[tuple[LibraryTarget, tuple[str, ...], str, str]]]:
        root = tmp_path / str(size)
        root.mkdir()
        host = build(
            root, {"feed": f"{EPISODE_TWO}|{MOVIE}|Unknown.Show.S03E04.720p-GRP"}, fillers=size
        )
        for index in range(size):
            host.formats.add(
                CustomFormat(
                    None,
                    f"format-{index}",
                    f"Format {index}",
                    (
                        ReleaseTitleSpecification(f"tag{index}"),
                        ReleaseTitleSpecification(f"other{index}"),
                    ),
                )
            )
        groups = tuple(QualityGroup((definition,)) for definition in definitions[-min(size, 5) :])
        host.profiles.add(
            QualityProfile(None, "web", "Web", groups, None, {}, 0, groups[-1].definition_ids[0], 0)
        )
        for target in (SHOW, FILM):
            host.profiles.assign(target, "web")
        database = str(root / "library.db")
        statements: list[str] = []

        def record(*args: Any) -> None:
            if args[0].engine.url.database == database:
                statements.append(str(args[2]))

        event.listen(Engine, "before_cursor_execute", record)
        try:
            host.sync.run()
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        return len(statements), sorted(host.grabbed(), key=lambda grab: grab[2])

    small, small_grabs = cost(3)
    large, large_grabs = cost(30)

    assert (
        small_grabs
        == large_grabs
        == [
            (FILM, ("default",), MOVIE, "feed"),
            (SHOW, ("s01e02",), EPISODE_TWO, "feed"),
        ]
    )
    assert large == small


def test_unmonitored_targets_and_items_are_not_grabbed(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_ONE}|{EPISODE_TWO}|{MOVIE}"})
    host.details.set_monitoring(FILM, monitored=False)
    host.details.set_monitoring(SHOW, items={"s01e01": False})

    summary = host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]
    assert "1 of 1 match judged, 1 grabbed" in summary


def test_an_item_whose_file_meets_the_cutoff_is_not_grabbed(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_ONE}|{EPISODE_TWO}"})
    host.files.record(ItemFile(None, SHOW, "s01e01", "/library/e1.mkv", "bluray-2160p"))

    host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]


def test_a_format_upgrade_is_grabbed_though_the_wanted_list_omits_it(tmp_path: Path) -> None:
    """Upstream's RSS grabs below the cutoff format score; Wanted shows quality alone."""

    upgrade = "Show.Name.S01E01.1080p.WEB-DL.x265-GRP"
    host = build(tmp_path, {"feed": upgrade})
    host.formats.add(CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),)))
    host.profiles.add(
        QualityProfile(
            None,
            "web",
            "Web",
            (QualityGroup(("webdl-1080p",)),),
            None,
            {"hevc": 100},
            0,
            "webdl-1080p",
            100,
        )
    )
    host.profiles.assign(SHOW, "web")
    host.files.record(
        ItemFile(None, SHOW, "s01e01", "/library/e1.mkv", "webdl-1080p", release_title=EPISODE_ONE)
    )

    host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e01",), upgrade, "feed")]


def test_a_proper_is_grabbed_for_a_recent_file_no_other_release_may_replace(
    tmp_path: Path,
) -> None:
    """Upstream's RSS sync takes a proper or repack of the present
    quality whatever the cutoff and the upgrade setting say, but only of a file
    added in the last week (``ProperSpecification``) and, for a repack, only of
    the same release group (``RepackSpecification``). Releases that cannot be
    one never reach a judgement."""

    now = datetime.now(UTC)
    groups = (QualityGroup(("webdl-1080p",)), QualityGroup(("bluray-1080p",)))

    def host_with(name: str, feed: str, profile: QualityProfile, added: dict[str, datetime]):
        root = tmp_path / name
        root.mkdir()
        host = build(root, {"feed": feed})
        host.profiles.add(profile)
        host.profiles.assign(SHOW, profile.key)
        for item, when in added.items():
            host.files.record(
                ItemFile(
                    None,
                    SHOW,
                    item,
                    f"/library/{item}.mkv",
                    "webdl-1080p",
                    release_title=f"Show.Name.{item.upper()}.1080p.WEB-DL.x264-NTb",
                    added=when,
                )
            )
        return host

    proper = "Show.Name.S01E01.PROPER.1080p.WEB-DL.x264-GRP"
    locked = host_with(
        "locked",
        f"{proper}|Show.Name.S01E02.PROPER.1080p.WEB-DL.x264-GRP"
        "|Show.Name.S01E02.1080p.BluRay.x264-GRP",
        QualityProfile(
            None, "locked", "Locked", groups, cutoff="bluray-1080p", upgrade_allowed=False
        ),
        {"s01e01": now, "s01e02": now - timedelta(days=10)},
    )

    summary = locked.sync.run()

    assert locked.grabbed() == [(SHOW, ("s01e01",), proper, "feed")]
    # The old file's proper and the BluRay were never judged.
    assert "1 of 1 match judged, 1 grabbed" in summary

    repack = "Show.Name.S01E02.REPACK.1080p.WEB-DL.x264-ntb"
    met = host_with(
        "met",
        f"Show.Name.S01E01.REPACK.1080p.WEB-DL.x264-FLUX|{repack}",
        QualityProfile(None, "met", "Met", groups, cutoff="webdl-1080p"),
        {"s01e01": now, "s01e02": now},
    )

    summary = met.sync.run()

    assert met.grabbed() == [(SHOW, ("s01e02",), repack, "feed")]
    assert "1 of 1 match judged, 1 grabbed" in summary

    # Below the cutoff the item is wanted anyway, so the proper is judged, and
    # the gate refuses it for the old file as upstream's RSS sync does.
    below = host_with(
        "below",
        "Show.Name.S01E01.PROPER.1080p.WEB-DL.x264-NTb",
        QualityProfile(None, "below", "Below", groups, cutoff="bluray-1080p"),
        {"s01e01": now - timedelta(days=10)},
    )

    summary = below.sync.run()

    assert below.grabbed() == []
    assert "1 of 1 match judged, 0 grabbed" in summary


def test_a_release_refused_at_import_is_not_grabbed_again_by_the_next_pass(
    tmp_path: Path,
) -> None:
    """A failed acquisition frees its items, so a release its import
    refused would be grabbed by every later RSS pass. It is blocklisted."""

    proper = "Show.Name.S01E01.PROPER.1080p.WEB-DL.x264-GRP"
    host = build(tmp_path, {"feed": proper})
    original = ItemFile(
        None,
        SHOW,
        "s01e01",
        "/library/s01e01.mkv",
        "webdl-1080p",
        release_title=EPISODE_ONE,
        added=datetime.now(UTC),
    )
    host.files.record(original)

    host.sync.run()
    [grabbed] = [record for record in host.acquisitions.list() if record.release is not None]
    # A better revision arrives meanwhile (a reviewed import), so the import
    # of the grabbed proper is refused.
    host.files.record(
        replace(
            original,
            revision=Revision(2, 1),
            release_title="Show.Name.S01E01.REAL.PROPER.1080p.WEB-DL.x264-GRP",
        )
    )
    refused = host.imports.import_completed(grabbed.id)
    # The file the proper would have replaced is back, so the gate alone would
    # take the proper again.
    host.files.record(original)

    summary = host.sync.run()

    assert refused.state is AcquisitionState.FAILED
    assert refused.message.endswith("; release blocklisted")
    assert host.grabbed() == []
    assert "1 of 1 match judged, 0 grabbed" in summary


@pytest.mark.parametrize(
    "name",
    [
        # Its only video is another episode's.
        "Show.Name.S01E02.1080p.WEB-DL.x264-GRP.mkv",
        # Nothing in it is a video this host knows.
        "Show.Name.S01E01.1080p.WEB-DL.x264-GRP.xyz",
    ],
)
def test_a_release_with_nothing_to_import_gives_way_to_another(tmp_path: Path, name: str) -> None:
    """Each later pass grabbed the same release again, to fail the same way."""

    host = build(tmp_path, {"feed": EPISODE_ONE})
    host.sync.run()
    [grabbed] = [record for record in host.acquisitions.list() if record.release is not None]
    downloads = tmp_path / "downloads"
    downloaded = (downloads / f"{EPISODE_ONE}.mkv").rename(downloads / name)
    (downloads / f"{grabbed.handle}.transfer").write_text(str(downloaded))

    failed = host.imports.import_completed(grabbed.id)
    summary = host.sync.run()

    assert failed.state is AcquisitionState.FAILED
    assert host.grabbed() == []
    assert "1 of 1 match judged, 0 grabbed" in summary

    other = "Show.Name.S01E01.1080p.WEB-DL.x264-OTHER"
    host.indexers.add(
        PluginInstance(
            None,
            "second",
            "Second",
            "example.pipeline.feed",
            1,
            {"endpoint": "http://second.invalid", "feed": other},
        )
    )
    host.sync.run()

    assert [title for _target, _items, title, _indexer in host.grabbed()] == [other]


def test_an_item_with_a_live_acquisition_is_not_grabbed_again(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": EPISODE_TWO})
    host.sync.run()
    assert len(host.grabbed()) == 1

    summary = host.sync.run()

    assert len(host.grabbed()) == 1
    assert "0 of 0 matches judged" in summary


def test_a_season_pack_is_grabbed_only_when_every_item_it_covers_is_wanted(
    tmp_path: Path,
) -> None:
    covered = build(tmp_path / "covered", {"feed": SEASON})
    covered.files.record(ItemFile(None, SHOW, "s01e01", "/library/e1.mkv", "bluray-2160p"))
    covered.sync.run()
    assert covered.grabbed() == []

    wanted = build(tmp_path / "wanted", {"feed": f"{SEASON}|{EPISODE_ONE}"})
    wanted.sync.run()
    # The pack is judged first and covers the single episode, which is then
    # left alone rather than grabbed beside it.
    assert wanted.grabbed() == [(SHOW, ("s01e01", "s01e02"), SEASON, "feed")]


def test_an_indexer_whose_tags_exclude_the_target_is_not_used_for_it(tmp_path: Path) -> None:
    host = build(tmp_path, {"private": MOVIE, "public": EPISODE_TWO})
    private = host.tags.add("private")
    other = host.tags.add("other")
    current = host.indexers.get("private").instance
    host.indexers.replace(replace(current, tag_ids=(private.id,)))
    host.tags.replace(FILM, (other.id,))

    summary = host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "public")]
    # The film's release was never judged: no failed acquisition stands for it.
    assert summary == ("read 2 releases from 2 of 2 indexers; 1 of 1 match judged, 1 grabbed")
    assert [record.target for record in host.acquisitions.list()] == [SHOW]

    host.tags.replace(FILM, (private.id,))
    host.sync.run()
    assert (FILM, ("default",), MOVIE, "private") in host.grabbed()


def test_a_failing_indexer_is_logged_without_its_url_and_the_pass_continues(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = build(tmp_path, {"broken": "broken", "feed": EPISODE_TWO})

    with caplog.at_level(logging.WARNING, logger="solarr"):
        summary = host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]
    assert summary.startswith("read 1 release from 1 of 2 indexers")
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "Broken" in warnings[0] and "RSS feed read" in warnings[0]
    assert "apikey" not in warnings[0] and "broken.invalid" not in warnings[0]


@dataclass
class BusyFor:
    """Acquisitions whose scope for one target is held by another search."""

    inner: AcquisitionService
    busy: LibraryTarget
    started: list[tuple[LibraryTarget, tuple[str, ...]]]

    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord:
        self.started.append((target, item_keys))
        if target == self.busy:
            raise SearchBusyError(("7",))
        return self.inner.start(target, item_keys, category, quiet=quiet, candidates=candidates)

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return self.inner.live()


def test_a_busy_scope_is_skipped_until_the_next_pass(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_TWO}|{MOVIE}"})
    busy = BusyFor(host.acquisitions, SHOW, [])
    sync = RssSync(
        host.modules,
        host.indexers,
        host.upgrades,
        busy,
        host.tags.tag_ids,
        host.settings,
    )

    summary = sync.run()

    assert host.grabbed() == [(FILM, ("default",), MOVIE, "feed")]
    assert summary.endswith("1 of 2 matches judged, 1 grabbed, 1 skipped as busy")

    busy.busy = LibraryTarget("tv", "elsewhere")
    sync.run()
    assert (SHOW, ("s01e02",), EPISODE_TWO, "feed") in host.grabbed()


def test_a_stop_signal_ends_the_pass_before_judging(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": EPISODE_TWO})
    event = Event()
    event.set()

    summary = host.sync.run(StopSignal(event))

    assert host.grabbed() == []
    assert summary.endswith("; stopped by shutdown")


def test_a_pass_grabs_through_a_durable_search_operation(tmp_path: Path) -> None:
    """The host routes every automatic search through its operation owner; the
    feed indexer has no bounded search, which judging supplied releases needs not."""

    host = build(tmp_path, {"feed": EPISODE_TWO})
    engine = create_library_engine(tmp_path / "library.db")
    operations = SearchOperationStore(engine)
    with (
        JobService(JobStore(engine), WriteCoordinator()) as jobs,
        SearchOperationCoordinator(operations, jobs, host.acquisitions),
    ):
        summary = host.sync.run()

    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]
    assert summary.endswith("1 of 1 match judged, 1 grabbed")
    (operation,) = operations.list_target(SHOW)
    assert (operation.item_keys, operation.outcome) == (("s01e02",), "started")


def test_supplied_candidates_are_judged_without_searching(tmp_path: Path) -> None:
    """The automatic search with candidates grabs one of them; an indexer whose
    search would time out is never asked."""

    host = build(tmp_path, {}, search_indexer=True)
    wrong = Release(MOVIE, "http://searcher.invalid/t/wrong.torrent", protocol="torrent")
    right = Release(EPISODE_TWO, "http://searcher.invalid/t/right.torrent", protocol="torrent")

    record = host.acquisitions.start(
        SHOW, ("s01e02",), candidates=((wrong, "searcher"), (right, "searcher"))
    )

    assert record.state is AcquisitionState.GRABBED
    assert record.release == right
    assert [rejection.title for rejection in record.rejections] == [MOVIE]


def test_supplied_candidates_from_an_indexer_the_target_tags_exclude_are_dropped(
    tmp_path: Path,
) -> None:
    host = build(tmp_path, {}, search_indexer=True)
    private = host.tags.add("private")
    other = host.tags.add("other")
    current = host.indexers.get("searcher").instance
    host.indexers.replace(replace(current, tag_ids=(private.id,)))
    host.tags.replace(SHOW, (other.id,))
    right = Release(EPISODE_TWO, "http://searcher.invalid/t/right.torrent", protocol="torrent")

    record = host.acquisitions.start(SHOW, ("s01e02",), candidates=((right, "searcher"),))

    assert record.state is AcquisitionState.FAILED
    assert record.release is None
    assert record.message == "no eligible indexers for target tags"


def test_settings_default_validate_and_persist(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    settings = RssSyncSettings(HostSettingsStore(engine))
    assert settings.current() == RssSyncConfiguration(True, 15)

    with pytest.raises(ValueError, match="between 10 and 120"):
        settings.update(RssSyncConfiguration(True, 9))
    with pytest.raises(ValueError, match="between 10 and 120"):
        settings.update(RssSyncConfiguration(True, 121))
    settings.update(RssSyncConfiguration(False, 30))

    assert RssSyncSettings(HostSettingsStore(engine)).current() == RssSyncConfiguration(False, 30)
    task = RssSync(
        tuple,
        cast(IndexerService, None),
        cast(UpgradeService, None),
        cast(AcquisitionService, None),
        lambda target: (),
        settings,
    ).task()
    assert (task.key, task.interval().total_seconds(), task.enabled()) == (
        RSS_SYNC_TASK,
        1800,
        False,
    )


def test_the_native_api_reads_and_saves_rss_settings_and_a_host_pass_runs(
    tmp_path: Path,
) -> None:
    headers = {"X-Api-Key": "api-secret"}
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        before = client.get("/api/v1/settings/rss-sync", headers=headers)
        runtime = cast(Runtime, app.state.runtime)
        runtime.scheduler.run_due()
        after_pass = client.get("/api/v1/settings/rss-sync", headers=headers)
        saved = client.put(
            "/api/v1/settings/rss-sync",
            headers=headers,
            json={"enabled": False, "interval_minutes": 60},
        )
        reread = client.get("/api/v1/settings/rss-sync", headers=headers)
        refused = client.put(
            "/api/v1/settings/rss-sync",
            headers=headers,
            json={"enabled": True, "interval_minutes": 5},
        )

    assert before.status_code == 200
    assert before.json() == {
        "enabled": True,
        "interval_minutes": 15,
        "running": False,
        "last_started": None,
        "last_finished": None,
        "last_summary": "",
        "next_due": before.json()["next_due"],
    }
    assert before.json()["next_due"] is not None
    assert after_pass.json()["last_summary"] == ("no enabled indexer to read")
    assert after_pass.json()["last_finished"] is not None
    assert saved.status_code == 200
    assert reread.json()["enabled"] is False and reread.json()["next_due"] is None
    assert reread.json()["interval_minutes"] == 60
    assert refused.status_code == 422


class _FeedHandler(QuietHandler):
    requests: ClassVar[list[dict[str, list[str]]]] = []

    def do_GET(self) -> None:
        type(self).requests.append(parse_qs(urlparse(self.path).query))
        payload = b"""<?xml version="1.0"?>
<rss><channel>
  <item><title>Show.Name.S01E02.1080p.WEB-DL.x264-GRP</title>
    <link>http://example.invalid/download/1</link><size>700</size></item>
  <item><title>Other.Release.720p-GRP</title>
    <link>http://example.invalid/download/2</link></item>
</channel></rss>"""
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def feed_server() -> Iterator[str]:
    _FeedHandler.requests = []
    with serve(_FeedHandler) as url:
        yield url


@pytest.mark.parametrize(
    ("plugin_id", "protocol"),
    (("org.solarr.newznab", "usenet"), ("org.solarr.torznab", "torrent")),
)
def test_built_in_adapters_read_their_feed_as_a_search_without_a_query(
    plugin_id: str, protocol: str, feed_server: str
) -> None:
    registry = discover_indexers(tuple(entry_points(group="solarr.indexers")))
    assert "rss" in registry.manifest(plugin_id).capabilities
    adapter, _ = registry.activate(plugin_id, 1, {"url": feed_server, "api_key": "secret"})

    assert isinstance(adapter, FeedIndexer)

    releases = adapter.recent(FeedRequest((5000,), 50), 5.0)
    searched = adapter.search(IndexerQuery("Show Name", (5000,), 10))

    assert [release.title for release in releases] == [EPISODE_TWO, "Other.Release.720p-GRP"]
    assert {release.protocol for release in releases} == {protocol}
    assert len(searched) == 2
    assert _FeedHandler.requests == [
        {"t": ["search"], "limit": ["50"], "cat": ["5000"], "apikey": ["secret"]},
        # A search still names its query after sharing the feed's reader.
        {
            "t": ["search"],
            "q": ["Show Name"],
            "limit": ["10"],
            "cat": ["5000"],
            "apikey": ["secret"],
        },
    ]


@dataclass
class RecordingSources:
    """The host's indexers, with what each feed read asked and chosen keys timing out."""

    inner: IndexerService
    late: frozenset[str] = frozenset()
    requests: list[FeedRequest] = field(default_factory=list[FeedRequest])

    def capable_selection(
        self, required: frozenset[str], *, target_tag_ids: frozenset[int] | None
    ) -> tuple[tuple[str, ...], bool]:
        return self.inner.capable_selection(required, target_tag_ids=target_tag_ids)

    def recent_with_timeout(
        self, key: str, request: FeedRequest, timeout: float
    ) -> tuple[Release, ...]:
        self.requests.append(request)
        if key in self.late:
            raise TimeoutError("external call deadline exceeded")
        return self.inner.recent_with_timeout(key, request, timeout)

    def answer_limit(self, key: str, usual: float) -> float:
        return self.inner.answer_limit(key, usual)

    def searches(self, key: str, kind: str) -> bool:
        return self.inner.searches(key, kind)

    def display_name(self, key: str) -> str:
        return self.inner.display_name(key)

    def blocked(self, keys: Sequence[str]) -> Mapping[str, datetime]:
        return self.inner.blocked(keys)

    def record_success(self, key: str) -> None:
        self.inner.record_success(key)

    def record_failure(self, key: str) -> None:
        self.inner.record_failure(key)


def rewired(
    host: Host,
    *,
    indexers: object = None,
    acquisitions: object = None,
    indexer_slots: IndexerSlots = INDEXER_SLOTS,
) -> RssSync:
    return RssSync(
        host.modules,
        cast(RecordingSources, indexers) if indexers is not None else host.indexers,
        host.upgrades,
        cast(BusyFor, acquisitions) if acquisitions is not None else host.acquisitions,
        host.tags.tag_ids,
        host.settings,
        indexer_slots=indexer_slots,
    )


def test_a_pass_reads_its_feeds_through_the_slot_pool_it_was_given(tmp_path: Path) -> None:
    slots = RecordingSlots()

    rewired(build(tmp_path, {"feed": EPISODE_TWO}), indexer_slots=slots).run()

    assert slots.fanned == [("feed",)]


def test_the_feed_is_asked_for_every_module_s_categories_and_a_late_indexer_is_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = build(tmp_path, {"late": MOVIE, "feed": EPISODE_TWO})
    sources = RecordingSources(host.indexers, frozenset({"late"}))

    with caplog.at_level(logging.WARNING, logger="solarr"):
        summary = rewired(host, indexers=sources).run()

    assert sources.requests == [FeedRequest((2000, 5000)), FeedRequest((2000, 5000))]
    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed")]
    assert summary.startswith("read 1 release from 1 of 2 indexers")
    assert [r.getMessage() for r in caplog.records] == [
        "indexer 'Late' did not answer the RSS feed read in time"
    ]


def test_a_host_without_rss_capable_indexers_reads_nothing(tmp_path: Path) -> None:
    host = build(tmp_path, {}, search_indexer=True)

    summary = host.sync.run()

    assert summary == ("no enabled indexer to read")
    assert host.acquisitions.list() == ()


def test_a_release_that_claims_two_targets_is_ignored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_ONE}|{MOVIE}"}, twin=True)

    with caplog.at_level(logging.WARNING, logger="solarr"):
        summary = host.sync.run()

    assert host.grabbed() == [(FILM, ("default",), MOVIE, "feed")]
    assert "1 of 1 match judged" in summary
    # Ignored as ambiguous, not as a failure.
    assert caplog.records == []


def test_a_module_that_fails_to_select_costs_only_its_release(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_TWO}|{MOVIE}"})
    modules = host.modules()

    class Refusing:
        def __init__(self, module: AcquirableModule) -> None:
            self._module = module

        def __getattr__(self, name: str) -> object:
            return getattr(self._module, name)

        def select(self, target: LibraryTarget, claims: object) -> object:
            raise ValueError(f"cannot order claims for {target.key} at http://x.invalid/?k=1")

    wrapped = tuple(
        cast(AcquirableModule, Refusing(module)) if module.owner == "tv" else module
        for module in modules
    )
    sync = RssSync(
        lambda: wrapped,
        host.indexers,
        host.upgrades,
        host.acquisitions,
        host.tags.tag_ids,
        host.settings,
    )

    with caplog.at_level(logging.WARNING, logger="solarr"):
        sync.run()

    assert host.grabbed() == [(FILM, ("default",), MOVIE, "feed")]
    (warning,) = [r.getMessage() for r in caplog.records]
    assert warning.startswith(f"RSS release {EPISODE_TWO!r} was not resolved: cannot order")
    assert warning == strip_urls(warning)


@dataclass
class StopAfterFirst:
    inner: AcquisitionService
    event: Event

    def start(
        self,
        target: LibraryTarget,
        item_keys: tuple[str, ...],
        category: str = "",
        *,
        quiet: bool = False,
        candidates: Sequence[tuple[Release, str]] | None = None,
    ) -> AcquisitionRecord:
        self.event.set()
        return self.inner.start(target, item_keys, category, quiet=quiet, candidates=candidates)

    def live(self) -> tuple[AcquisitionRecord, ...]:
        return self.inner.live()


def test_a_stop_signal_ends_the_pass_between_groups(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": f"{EPISODE_TWO}|{MOVIE}"})
    event = Event()
    sync = rewired(host, acquisitions=StopAfterFirst(host.acquisitions, event))

    summary = sync.run(StopSignal(event))

    # Groups go in target order: the film first, then the pass stops.
    assert host.grabbed() == [(FILM, ("default",), MOVIE, "feed")]
    assert summary.endswith("1 of 2 matches judged, 1 grabbed; stopped by shutdown")


def test_a_refused_feed_release_records_no_acquisition_pass_after_pass(tmp_path: Path) -> None:
    host = build(tmp_path, {"feed": "Show.Name.S01E02.CAM.x264-GRP"})
    engine = create_library_engine(tmp_path / "library.db")
    operations = SearchOperationStore(engine)
    with (
        JobService(JobStore(engine), WriteCoordinator()) as jobs,
        SearchOperationCoordinator(operations, jobs, host.acquisitions),
    ):
        summaries = [host.sync.run(), host.sync.run()]

    assert summaries == ["read 1 release from 1 of 1 indexer; 1 of 1 match judged, 0 grabbed"] * 2
    assert host.acquisitions.list() == ()
    # The operation is the scope's reservation, so it is kept; it names no acquisition.
    assert [(o.outcome, o.acquisition_id) for o in operations.list_target(SHOW)] == [
        ("no_result", None),
        ("no_result", None),
    ]


def test_a_longer_title_starting_with_the_target_s_is_not_grabbed(tmp_path: Path) -> None:
    """'Primal Survivor S01E03' was grabbed and imported as 'Primal'."""

    host = build(
        tmp_path,
        {
            "feed": "Show.Name.Survivor.S01E02.1080p.WEB-DL.x264-GRP"
            "|Blade.Runner.2049.2017.1080p.BluRay.x264-GRP"
            "|Blade.Runner.Black.Out.1080p.BluRay.x264-GRP"
        },
    )

    host.sync.run()

    assert host.grabbed() == []
    assert host.acquisitions.list() == ()


class HeldJobs:
    """Jobs that never start, so an operation keeps its scope reserved."""

    def schedule_stored(self, job_id: int, operation: object, *, lane: str = "") -> None:
        del job_id, operation, lane


def held_coordinator(host: Host, tmp_path: Path) -> SearchOperationCoordinator:
    store = SearchOperationStore(create_library_engine(tmp_path / "library.db"))
    return SearchOperationCoordinator(
        cast(SearchOperationPersistence, store), cast(JobService, HeldJobs()), host.acquisitions
    )


def test_an_rss_operation_never_joins_a_search_in_flight(tmp_path: Path) -> None:
    host = build(tmp_path, {})
    release = Release(EPISODE_TWO, "http://feed.invalid/t/0.torrent", protocol="torrent")
    with held_coordinator(host, tmp_path) as coordinator:
        ordinary = coordinator.submit(SHOW, ("s01e02",))
        # An ordinary caller joins an ordinary search of the same scope...
        assert coordinator.submit(SHOW, ("s01e02",)).id == ordinary.id
        # ...but RSS does not wait on, or report, a search it did not make.
        with pytest.raises(SearchBusyError) as busy:
            coordinator.submit(SHOW, ("s01e02",), candidates=((release, "feed"),))

    assert busy.value.operation_ids == (ordinary.id,)


def test_an_ordinary_search_never_joins_an_rss_operation(tmp_path: Path) -> None:
    host = build(tmp_path, {})
    release = Release(EPISODE_TWO, "http://feed.invalid/t/0.torrent", protocol="torrent")
    with held_coordinator(host, tmp_path) as coordinator:
        rss = coordinator.submit(SHOW, ("s01e02",), candidates=((release, "feed"),))
        with pytest.raises(SearchBusyError) as busy:
            coordinator.submit(SHOW, ("s01e02",))
        # Another RSS submit of the same scope is busy too.
        with pytest.raises(SearchBusyError):
            coordinator.submit(SHOW, ("s01e02",), candidates=((release, "feed"),))

    assert busy.value.operation_ids == (rss.id,)


def test_a_pass_reads_every_feed_at_once_and_keeps_source_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow feed costs the pass its own time, not the sum of all feeds.

    Each feed waits until all six are in flight, so a pass that reads them in
    turn breaks the barrier. A wall-clock budget failed on a loaded machine, and calls other tests
    left running could hold slots in the shared
    pool, so this pass gets its own.
    """

    host = build(
        tmp_path,
        {f"feed-{index}": EPISODE_TWO for index in range(6)},
        indexer_slots=IndexerSlots(),
    )
    overlap = Barrier(6, timeout=10)

    def recent(call: ScriptedCall) -> tuple[Release, ...]:
        key = call.generation.instance
        with suppress(BrokenBarrierError):
            overlap.wait()
        return (Release(EPISODE_TWO, f"https://{key}.invalid/one.torrent", protocol="torrent"),)

    host.channel.scripts[("*", "recent")] = recent
    summary = host.sync.run()

    assert not overlap.broken, "feeds were read one after another"
    assert summary.startswith("read 6 releases from 6 of 6 indexers")
    # Equal releases: the first source in order wins the grab.
    assert host.grabbed() == [(SHOW, ("s01e02",), EPISODE_TWO, "feed-0")]


DUNE_MOVIE = LibraryTarget("movie", "dune-2021")
YOUR_NAME_MOVIE = LibraryTarget("movie", "your-name-2016")
DUNE_AUDIOBOOK = LibraryTarget("audiobook", "dune")


class _SyntheticAudiobookReader:
    """Minimal audiobook ReleaseReader that ignores video scene releases."""

    @property
    def domain(self) -> str:
        return "audiobook"

    def _reading(self, value: str) -> tuple[ReleaseReading, ...]:
        lowered = value.casefold()
        if "audiobook" not in lowered and "m4b" not in lowered:
            return ()
        return (
            ReleaseReading(
                release_title=value,
                quality_definition_id="unknown",
                revision=Revision(),
                languages=(),
                release_group=None,
                edition=None,
                detail=value,
            ),
        )

    def parse_title(self, title: str) -> ReleaseReading | None:
        readings = self._reading(title)
        return readings[0] if readings else None

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        return self._reading(release_value)

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
        return self._reading(path)

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        del release_value
        return ()

    def parse_with_context(self, release_value: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self._reading(release_value)

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self._reading(path)

    def release_group(self, title: str) -> str | None:
        del title
        return None


class _SyntheticAudiobookModule:
    """Synthetic audiobook AcquirableModule holding Dune under category 3030."""

    def __init__(self, target: LibraryTarget = DUNE_AUDIOBOOK, title: str = "Dune") -> None:
        self._target = target
        self._title = title
        self._item = MediaItem(target, "default")
        self._reader: ReleaseReader = _SyntheticAudiobookReader()

    @property
    def owner(self) -> str:
        return self._target.owner

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    @property
    def feed_categories(self) -> tuple[int, ...]:
        return (3030,)

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        return ("audiobook",)

    def targets(self) -> tuple[LibraryTarget, ...]:
        return (self._target,)

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        if neutral and self._title.casefold() in release_value.casefold():
            return (self._target,)
        return ()

    def parser_context(self, target: LibraryTarget) -> object:
        assert target == self._target
        return self._title

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        assert target == self._target
        return (self._item,)

    def claims(
        self, evaluation: TargetEvaluation, interpretations: tuple[ReleaseReading, ...]
    ) -> frozenset[MediaClaim]:
        if evaluation.target != self._target:
            return frozenset()
        return frozenset(
            MediaClaim(self._target, reading, (self._item,))
            for reading in interpretations
            if self._title.casefold() in reading.release_title.casefold()
        )

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        del target
        return tuple(claims)

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        del items
        return self._title

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        del items
        return (IndexerQuery(self._title, self.feed_categories),)

    def import_layout(self, items: tuple[MediaItem, ...], file: object = None) -> PurePosixPath:
        del items, file
        return PurePosixPath(f"{self._title}/{self._title}")

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
        del items, metadata
        return None


def _build_domain_host(
    tmp_path: Path,
    releases: tuple[Release, ...],
    *,
    colliding_movies: bool = False,
    acquisition_enabled: Callable[[str], bool] = lambda _owner: True,
) -> Host:
    """Host with MovieModule (Dune 2021, Your Name 2016), TvModule, and audiobook Dune."""

    channel = ScriptedPluginChannel()
    channel.scripts[("*", "recent")] = lambda _call: releases
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    library.add_movie(
        MovieRecord(
            DUNE_MOVIE,
            "Dune",
            (),
            2021,
            (MovieEdition(MediaItem(DUNE_MOVIE, "default"), is_default=True),),
        )
    )
    library.add_movie(
        MovieRecord(
            YOUR_NAME_MOVIE,
            "Your Name",
            (),
            2016,
            (MovieEdition(MediaItem(YOUR_NAME_MOVIE, "default"), is_default=True),),
        )
    )
    if colliding_movies:
        for key in ("heat-1986", "heat-1995"):
            target = LibraryTarget("movie", key)
            library.add_movie(
                MovieRecord(
                    target,
                    "Heat",
                    (),
                    None,
                    (MovieEdition(MediaItem(target, "default"), is_default=True),),
                )
            )
    writes = WriteCoordinator()
    indexers = IndexerService(
        discover_indexers(
            (entry_point("feed", "tests.fake_pipeline_plugins:feed_indexer_definition", "x"),)
        ),
        PluginInstanceStore(engine, kind=INDEXER_KIND),
        writes,
        channel=channel,
    )
    indexers.add(
        PluginInstance(
            None,
            "feed",
            "Feed",
            "example.pipeline.feed",
            1,
            {"endpoint": "http://feed.invalid"},
        )
    )
    clients = DownloadClientService(
        discover_download_clients(
            (
                entry_point(
                    "pipeline-client", "tests.fake_pipeline_plugins:download_client_definition", "x"
                ),
            )
        ),
        PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND),
        writes,
        channel=channel,
    )
    clients.add(
        PluginInstance(
            None,
            "client",
            "Client",
            "example.pipeline.client",
            1,
            {"directory": str(tmp_path / "downloads")},
        )
    )
    modules: dict[str, AcquirableModule] = {
        "movie": library.movie_module("movie"),
        "tv": library.tv_module("tv"),
        "audiobook": _SyntheticAudiobookModule(),
    }
    formats = CustomFormatService(CustomFormatStore(engine), writes)
    profiles = QualityProfileService(
        QualityRegistry(), QualityProfileStore(engine), writes, formats
    )
    files = ItemFileService(ItemFileStore(engine), writes)
    details = LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes)
    tags = TagStore(engine)
    blocklist = BlocklistStore(engine)
    acq_store = AcquisitionStore(engine)
    item_files = ItemFileStore(engine)
    lifecycle = TransferLifecycle()
    imports = ImportPlacement(
        module_for=modules.get,
        policy_for=profiles.policy,
        download_clients=clients,
        store=acq_store,
        writes=writes,
        files=item_files,
        events=None,
        transfer_lifecycle=lifecycle,
        library_root=tmp_path / "library",
        path_for=lambda _target: None,
        block_release=blocklist.block,
        journal=ImportJournalStore(engine),
    )
    acquisitions = AcquisitionService(
        judging=ReleaseJudge(
            module_for=modules.get,
            policy_for=profiles.policy,
            indexers=indexers,
            store=acq_store,
            files=item_files,
            tag_ids_for=tags.tag_ids,
            blocklist_for=blocklist.for_target,
        ),
        file_facts=imports.file_facts,
        indexers=indexers,
        download_clients=clients,
        store=acq_store,
        writes=writes,
        transfer_lifecycle=lifecycle,
    )
    upgrades = UpgradeService(
        lambda: tuple(modules.values()), files, profiles, acquisitions, details
    )
    settings = RssSyncSettings(HostSettingsStore(engine))

    def every_module() -> tuple[AcquirableModule, ...]:
        return tuple(modules.values())

    sync = RssSync(
        every_module,
        indexers,
        upgrades,
        acquisitions,
        tags.tag_ids,
        settings,
        acquisition_enabled=acquisition_enabled,
    )
    return Host(
        sync,
        acquisitions,
        indexers,
        details,
        files,
        tags,
        settings,
        formats,
        profiles,
        channel,
        every_module,
        upgrades,
        imports,
    )


def test_rss_anime_category_still_matches_movie(tmp_path: Path) -> None:
    title = "Your.Name.2016.1080p.BluRay.x264-GRP"
    release = Release(
        title, "http://feed.invalid/t/your-name.torrent", protocol="torrent", categories=(5070,)
    )
    host = _build_domain_host(tmp_path, (release,))

    claims = ClaimCoordinator(host.modules()).resolve(title, categories=(5070,))
    assert {claim.target for claim in claims} == {YOUR_NAME_MOVIE}

    host.sync.run()

    assert host.grabbed() == [(YOUR_NAME_MOVIE, ("default",), title, "feed")]


@pytest.mark.parametrize("categories", [(8010,), ()])
def test_rss_unknown_or_custom_category_still_matches_movie(
    tmp_path: Path, categories: tuple[int, ...]
) -> None:
    title = "Dune.2021.1080p.BluRay.x264-GRP"
    release = Release(
        title, "http://feed.invalid/t/dune.torrent", protocol="torrent", categories=categories
    )
    host = _build_domain_host(tmp_path, (release,))

    claims = ClaimCoordinator(host.modules()).resolve(title, categories=categories)
    assert {claim.target for claim in claims} == {DUNE_MOVIE}

    host.sync.run()

    assert host.grabbed() == [(DUNE_MOVIE, ("default",), title, "feed")]


def test_rss_movie_grab_not_suppressed_by_same_title_audiobook(tmp_path: Path) -> None:
    title = "Dune.2021.1080p.BluRay.x264-GRP"
    release = Release(
        title, "http://feed.invalid/t/dune.torrent", protocol="torrent", categories=(2040,)
    )
    host = _build_domain_host(tmp_path, (release,))

    claims = ClaimCoordinator(host.modules()).resolve(title, categories=(2040,))
    assert {claim.target for claim in claims} == {DUNE_MOVIE}

    host.sync.run()

    assert host.grabbed() == [(DUNE_MOVIE, ("default",), title, "feed")]


@pytest.mark.parametrize("categories", [(3030,), (3000, 3030), (3030, 100013)])
def test_rss_audiobook_with_parent_or_custom_category_never_claims_movie(
    tmp_path: Path, categories: tuple[int, ...]
) -> None:
    title = "Dune 2021 Audiobook M4B"
    release = Release(
        title, "http://feed.invalid/t/dune-ab.torrent", protocol="torrent", categories=categories
    )
    host = _build_domain_host(tmp_path, (release,))

    claims = ClaimCoordinator(host.modules()).resolve(title, categories=categories)
    assert {claim.target for claim in claims} == {DUNE_AUDIOBOOK}

    modules = {module.owner: module for module in host.modules()}
    groups, _held = host.sync._groups(modules, ((release, "feed"),))
    assert list(groups) == [(DUNE_AUDIOBOOK, ("default",))]

    host.sync.run()

    assert all(target != DUNE_MOVIE for target, _items, _title, _indexer in host.grabbed())


def test_rss_same_domain_ambiguity_still_skips(tmp_path: Path) -> None:
    title = "Heat.1080p.BluRay.x264-GRP"
    release = Release(
        title, "http://feed.invalid/t/heat.torrent", protocol="torrent", categories=(2000,)
    )
    host = _build_domain_host(tmp_path, (release,), colliding_movies=True)

    claims = ClaimCoordinator(host.modules()).resolve(title, categories=(2000,))
    assert {claim.target for claim in claims} == {
        LibraryTarget("movie", "heat-1986"),
        LibraryTarget("movie", "heat-1995"),
    }

    summary = host.sync.run()

    assert host.grabbed() == []
    assert "0 of 0 matches judged" in summary


def test_rss_groups_drops_disabled_owner_claim_before_ambiguity_check(tmp_path: Path) -> None:
    title = "Dune.2021.1080p.BluRay.x264-AUDIOBOOK"
    release = Release(
        title,
        "http://feed.invalid/t/dune-both.torrent",
        protocol="torrent",
        categories=(2040, 3030),
    )
    host = _build_domain_host(
        tmp_path,
        (release,),
        acquisition_enabled=lambda owner: owner != "audiobook",
    )

    modules = {module.owner: module for module in host.modules()}
    claims = ClaimCoordinator(host.modules()).resolve(title, categories=release.categories)
    assert {claim.target for claim in claims} == {DUNE_MOVIE, DUNE_AUDIOBOOK}

    groups, _held = host.sync._groups(modules, ((release, "feed"),))
    assert list(groups) == [(DUNE_MOVIE, ("default",))]
