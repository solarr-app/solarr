from __future__ import annotations

import errno
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from threading import Condition, Event, Lock, Thread
from time import monotonic, sleep, time
from typing import cast, override

import pytest
from sqlalchemy import Engine, update

import solarr.imports.placement
from solarr.acquisition.blocklist import BlocklistEntry
from solarr.acquisition.contract import AcquirableModule, TransferLifecycle
from solarr.acquisition.judging import INDEXER_SLOTS, IndexerSlots, ReleaseJudge
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import ItemFileService, UpgradeService
from solarr.events import AcquisitionGrabbed, AcquisitionUpdated, EventBus, ImportCompleted
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import ExtraFileConfiguration
from solarr.host import WriteCoordinator
from solarr.imports.placement import MISSING_TRANSFER_GRACE, ImportPlacement
from solarr.imports.removal import AcquisitionRemoval
from solarr.library.service import LibraryDetailService
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TitleAlias,
    TvRecord,
)
from solarr.media.info import MediaFacts
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.plugins.provider_status import ProviderStatusService
from solarr.plugins.registry import ActivationError, discover_download_clients, discover_indexers
from solarr.policy.formats import CustomFormat, ReleaseContext, ReleaseTitleSpecification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.policy.season_packs import PackUpgradeRule
from solarr.quality.definitions import QualityGroup, QualityProfile, QualityRegistry
from solarr.quality.sizes import SizeLimit
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectionCategory
from solarr.storage.acquisitions import AcquisitionStore, TransferOwnershipError
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.import_journal import ImportJournalStore
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.schema import AcquisitionRow
from solarr.storage.tags import TagStore
from solarr_parser import InterpretationShape, parse
from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    DownloadStatus,
    IndexerQuery,
    MetadataResult,
    Release,
)

from . import fake_pipeline_plugins
from .conftest import entry_point


@dataclass(frozen=True, slots=True)
class Pipeline:
    service: AcquisitionService
    store: LibraryStore
    clients: DownloadClientService
    profiles: QualityProfileService
    formats: CustomFormatService
    files: ItemFileService
    details: LibraryDetailService
    upgrades: UpgradeService
    library_root: Path
    downloads: Path
    indexers: IndexerService
    tags: TagStore
    channel: ScriptedPluginChannel
    modules: Mapping[str, AcquirableModule]
    acquisitions: AcquisitionStore
    writes: WriteCoordinator
    imports: ImportPlacement
    removal: AcquisitionRemoval


@dataclass(frozen=True, slots=True)
class Seams:
    """The collaborators a test states, through the service's own parameters."""

    indexer_status: ProviderStatusService | None = None
    block_release: Callable[[BlocklistEntry], tuple[BlocklistEntry, bool] | None] | None = None
    blocklist_for: Callable[[LibraryTarget], Sequence[BlocklistEntry]] | None = None
    remove_file: Callable[[LibraryTarget, str], object] | None = None
    read_source: Callable[[Path], MediaFacts | None] | None = None
    file_clock: Callable[[], float] = time
    target_exists: Callable[[LibraryTarget], bool] | None = None
    writes: WriteCoordinator | None = None
    tv_naming: Mapping[str, str] | None = None
    size_limits_for: Callable[[LibraryTarget], Mapping[str, SizeLimit]] | None = None
    metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None = None
    pack_rule: Callable[[], PackUpgradeRule] = PackUpgradeRule
    #: Waits between two download links of one host; a test never really waits.
    pause: Callable[[float], None] = lambda _seconds: None


def _build_pipeline(
    tmp_path: Path,
    *,
    indexer_protocol: str = "torrent",
    catalog: str = "",
    seed: bool = True,
    events: EventBus | None = None,
    extra_indexers: Sequence[tuple[str, str]] = (),
    paths: Mapping[LibraryTarget, str] | None = None,
    observe_status: Callable[[str, Exception | None], None] | None = None,
    observe_transfer: Callable[[AcquisitionRecord, DownloadStatus | Exception], None] | None = None,
    clock: Callable[[], float] = monotonic,
    indexer_slots: IndexerSlots | None = None,
    extra_files: Callable[[], ExtraFileConfiguration] | None = None,
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None = None,
    seams: Seams | None = None,
) -> Pipeline:
    """One host over ``tmp_path``; ``seed=False`` builds a second over the same database."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = LibraryStore(engine=engine)
    if not seed:
        return _wire(
            tmp_path,
            engine,
            store,
            indexer_protocol,
            catalog,
            events,
            paths=paths,
            observe_status=observe_status,
            observe_transfer=observe_transfer,
            clock=clock,
            indexer_slots=indexer_slots,
            extra_files=extra_files,
            remove_subtitles=remove_subtitles,
            seams=seams,
        )

    movie_target = LibraryTarget("movie", "blade-runner")
    store.add_movie(
        MovieRecord(
            movie_target,
            "Blade Runner",
            (),
            1982,
            (MovieEdition(MediaItem(movie_target, "default"), is_default=True),),
        )
    )
    tv_target = LibraryTarget("tv", "show-name")
    store.add_tv(
        TvRecord(
            tv_target,
            "Show Name",
            (),
            (EpisodeRecord(MediaItem(tv_target, "s01e02"), 1, 2),),
        )
    )

    return _wire(
        tmp_path,
        engine,
        store,
        indexer_protocol,
        catalog,
        events,
        extra_indexers,
        paths,
        observe_status=observe_status,
        observe_transfer=observe_transfer,
        clock=clock,
        indexer_slots=indexer_slots,
        extra_files=extra_files,
        remove_subtitles=remove_subtitles,
        seams=seams,
    )


def _wire(
    tmp_path: Path,
    engine: Engine,
    store: LibraryStore,
    indexer_protocol: str,
    catalog: str,
    events: EventBus | None = None,
    extra_indexers: Sequence[tuple[str, str]] = (),
    paths: Mapping[LibraryTarget, str] | None = None,
    *,
    observe_status: Callable[[str, Exception | None], None] | None = None,
    observe_transfer: Callable[[AcquisitionRecord, DownloadStatus | Exception], None] | None = None,
    clock: Callable[[], float] = monotonic,
    indexer_slots: IndexerSlots | None = None,
    extra_files: Callable[[], ExtraFileConfiguration] | None = None,
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None = None,
    seams: Seams | None = None,
) -> Pipeline:
    stated = Seams() if seams is None else seams
    writes = WriteCoordinator() if stated.writes is None else stated.writes
    channel = ScriptedPluginChannel()
    indexers = IndexerService(
        discover_indexers(
            (entry_point("pipeline", "tests.fake_pipeline_plugins:indexer_definition", "x"),)
        ),
        PluginInstanceStore(engine, kind=INDEXER_KIND),
        writes,
        status=stated.indexer_status,
        channel=channel,
    )
    downloads_dir = tmp_path / "downloads"
    clients = DownloadClientService(
        discover_download_clients(
            (
                entry_point(
                    "pipeline-client",
                    "tests.fake_pipeline_plugins:download_client_definition",
                    "x",
                ),
            )
        ),
        PluginInstanceStore(engine, kind=DOWNLOAD_CLIENT_KIND),
        writes,
        channel=channel,
    )
    # A second host over the same database reads the instances the first
    # configured rather than configuring them again.
    if not indexers.list():
        indexers.add(
            PluginInstance(
                None,
                "controlled",
                "Controlled",
                "example.pipeline.indexer",
                1,
                # A blank optional field is rejected by design, so an unset
                # catalog is an absent key rather than an empty one.
                {"endpoint": "http://controlled.invalid", "protocol": indexer_protocol}
                | ({"catalog": catalog} if catalog else {}),
            )
        )
        for key, extra_catalog in extra_indexers:
            indexers.add(
                PluginInstance(
                    None,
                    key,
                    key.title(),
                    "example.pipeline.indexer",
                    1,
                    {
                        "endpoint": f"http://{key}.invalid",
                        "protocol": indexer_protocol,
                        "catalog": extra_catalog,
                    },
                )
            )
    if not clients.list():
        clients.add(
            PluginInstance(
                None,
                "client",
                "Client",
                "example.pipeline.client",
                1,
                {"directory": str(downloads_dir)},
            )
        )
    library_root = tmp_path / "library"

    modules: dict[str, AcquirableModule] = {
        "movie": store.movie_module("movie"),
        "tv": store.tv_module("tv", stated.tv_naming),
    }
    formats = CustomFormatService(CustomFormatStore(engine), writes)
    profiles = QualityProfileService(
        QualityRegistry(), QualityProfileStore(engine), writes, formats
    )
    files = ItemFileService(ItemFileStore(engine), writes)
    details = LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes)
    tags = TagStore(engine)
    acquisitions = AcquisitionStore(engine)
    lifecycle = TransferLifecycle()
    item_files = ItemFileStore(engine)
    imports = ImportPlacement(
        module_for=modules.get,
        policy_for=profiles.policy,
        download_clients=clients,
        store=acquisitions,
        writes=writes,
        files=item_files,
        events=events,
        transfer_lifecycle=lifecycle,
        library_root=library_root,
        path_for=(lambda target: None) if paths is None else paths.get,
        target_exists=(lambda _target: True)
        if stated.target_exists is None
        else stated.target_exists,
        metadata_for=stated.metadata_for,
        block_release=stated.block_release,
        remove_file=stated.remove_file,
        observe_status=observe_status,
        observe_transfer=observe_transfer,
        extra_files=extra_files,
        remove_subtitles=remove_subtitles,
        # A test that states a reader reads in its own time.
        read_source=lambda path, /, *, timeout=None: (
            None if stated.read_source is None else stated.read_source(path)
        ),
        clock=stated.file_clock,
        journal=ImportJournalStore(engine),
    )
    removal = AcquisitionRemoval(
        download_clients=clients,
        events=events,
        files=item_files,
        store=acquisitions,
        transfer_lifecycle=lifecycle,
        writes=writes,
        imports=imports.units,
    )
    service = AcquisitionService(
        judging=ReleaseJudge(
            module_for=modules.get,
            policy_for=profiles.policy,
            indexers=indexers,
            store=acquisitions,
            files=item_files,
            tag_ids_for=tags.tag_ids,
            size_limits_for=stated.size_limits_for,
            metadata_for=stated.metadata_for,
            monitored_for=details.monitored_items,
            blocklist_for=stated.blocklist_for or (lambda _target: ()),
            indexer_slots=INDEXER_SLOTS if indexer_slots is None else indexer_slots,
            clock=clock,
            pack_rule=stated.pack_rule,
        ),
        file_facts=imports.file_facts,
        indexers=indexers,
        download_clients=clients,
        store=acquisitions,
        writes=writes,
        transfer_lifecycle=lifecycle,
        events=events,
        pause=stated.pause,
    )
    upgrades = UpgradeService(lambda: tuple(modules.values()), files, profiles, service, details)
    return Pipeline(
        service,
        store,
        clients,
        profiles,
        formats,
        files,
        details,
        upgrades,
        library_root,
        downloads_dir,
        indexers,
        tags,
        channel,
        modules,
        acquisitions,
        writes,
        imports,
        removal,
    )


@pytest.fixture
def pipeline(tmp_path: Path) -> Pipeline:
    return _build_pipeline(tmp_path)


def test_movie_acquisition_runs_search_decision_grab_import_rename(
    pipeline: Pipeline,
) -> None:
    service, library_root = pipeline.service, pipeline.library_root

    record = service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "grabbed"
    assert record.query == "Blade Runner 1982"
    assert record.release is not None
    assert record.release.title == "Blade.Runner.1982.1080p.BluRay.x264-GRP"
    assert record.indexer == "controlled"
    assert record.download_client == "client"
    # The decoy is better seeded, so acceptance without the claim check would
    # have grabbed it; its recorded rejection proves the decision discriminated.
    assert [rejection.title for rejection in record.rejections] == [
        "Blade.Runner.1990.1080p.BluRay.x264-DECOY"
    ]

    imported = pipeline.imports.import_completed(record.id)

    expected = library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    assert imported.state == "imported"
    assert imported.files == (str(expected),)
    assert expected.read_bytes().startswith(b"solarr controlled transfer payload")
    present = pipeline.files.get(record.target, "default")
    assert present is not None
    assert present.path == imported.files[0]
    assert present.quality == "bluray-1080p"
    assert present.release_title == "Blade.Runner.1982.1080p.BluRay.x264-GRP"
    assert present.acquisition_id == record.id
    # Dated by the import, for RSS sync's propers.
    assert present.added is not None

    assert pipeline.imports.import_completed(record.id) == imported


def test_acquisition_events_follow_durable_transitions_without_duplicate_import(
    tmp_path: Path,
) -> None:
    events = EventBus()
    grabbed: list[AcquisitionGrabbed] = []
    imported: list[ImportCompleted] = []
    pipeline = _build_pipeline(tmp_path, events=events)

    def capture_grab(event: AcquisitionGrabbed) -> None:
        assert pipeline.service.get(event.record.id) == event.record
        grabbed.append(event)

    def capture_import(event: ImportCompleted) -> None:
        present = pipeline.files.get(event.record.target, event.record.item_keys[0])
        assert present is not None
        assert present.path == event.record.files[0]
        imported.append(event)

    events.subscribe(AcquisitionGrabbed, capture_grab)
    events.subscribe(ImportCompleted, capture_import)

    before = datetime.now(UTC)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    completed = pipeline.imports.import_completed(record.id)
    repeated = pipeline.imports.import_completed(record.id)
    after = datetime.now(UTC)

    assert grabbed == [AcquisitionGrabbed(record)]
    assert [event.record for event in imported] == [completed]
    assert imported[0].is_upgrade is False
    assert Path(imported[0].source_path).name == "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    assert repeated == completed
    history = pipeline.service.history(record.id)
    assert [(transition.state, transition.message) for transition in history] == [
        ("grabbed", "transfer started"),
        ("imported", "import complete"),
    ]
    assert [transition.position for transition in history] == sorted(
        transition.position for transition in history
    )
    stamps = [transition.recorded for transition in history]
    assert all(stamp is not None and before <= stamp <= after for stamp in stamps)
    assert all(stamp is not None and stamp.tzinfo is not None for stamp in stamps)
    assert stamps == sorted(stamp for stamp in stamps if stamp is not None)
    assert pipeline.service.history() == history


def test_repeated_identical_download_status_does_not_repeat_history_or_events(
    tmp_path: Path,
) -> None:
    events = EventBus()
    updated: list[AcquisitionUpdated] = []
    events.subscribe(AcquisitionUpdated, updated.append)
    pipeline = _build_pipeline(tmp_path, events=events)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    instance = pipeline.clients.get("client").instance
    pipeline.clients.replace(
        PluginInstance(
            instance.id,
            instance.key,
            instance.name,
            instance.plugin_id,
            instance.config_schema_version,
            instance.configuration,
            enabled=False,
        )
    )

    first = pipeline.imports.import_completed(record.id)
    second = pipeline.imports.import_completed(record.id)

    assert first.state == "grabbed"
    assert "disabled" in first.message
    assert second == first
    assert [transition.state for transition in pipeline.service.history(record.id)] == [
        "grabbed",
        "grabbed",
    ]
    assert [event.record for event in updated] == [first]


def test_a_transfer_its_client_does_not_list_fails_only_after_a_grace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client may not list a live transfer for a while (qBittorrent
    loading after a restart, a SABnzbd job between queue and history).
    Upstream's ``StopTrackingMissing`` fails nothing; this waits, then fails it."""

    now = [1000.0]
    monkeypatch.setattr(solarr.imports.placement, "monotonic", lambda: now[0])
    pipeline = _build_pipeline(tmp_path)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    assert record.handle is not None
    transfer = pipeline.downloads / f"{record.handle}.transfer"
    listed = transfer.read_text()
    transfer.unlink()

    waiting = pipeline.imports.import_completed(record.id)
    assert waiting.state is AcquisitionState.GRABBED
    assert waiting.message == ("transfer is unknown; failing it if still unlisted in 15 minutes")
    # Listed again before the grace ends: the next disappearance waits anew.
    now[0] += MISSING_TRANSFER_GRACE - 1
    transfer.write_text(listed)
    stalled = pipeline.downloads / f"{record.handle}.stalled"
    stalled.write_text("no sources")
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.GRABBED
    transfer.unlink()
    now[0] += 2
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.GRABBED

    now[0] += MISSING_TRANSFER_GRACE
    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert failed.message == "transfer is unknown"
    assert pipeline.service.history(record.id)[-1].state == "failed"


def test_completed_transfer_without_video_fails_and_retains_download(tmp_path: Path) -> None:
    events = EventBus()
    grabbed: list[AcquisitionGrabbed] = []
    imported: list[ImportCompleted] = []
    events.subscribe(AcquisitionGrabbed, grabbed.append)
    events.subscribe(ImportCompleted, imported.append)
    pipeline = _build_pipeline(tmp_path, events=events)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    assert record.handle is not None
    payload = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    executable = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.exe"
    payload.rename(executable)
    (pipeline.downloads / f"{record.handle}.transfer").write_text(str(executable))

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state == "failed"
    assert failed.message == "completed transfer contains no video file"
    assert executable.is_file()
    assert grabbed == [AcquisitionGrabbed(record)]
    assert imported == []
    assert [item.state for item in pipeline.service.history(record.id)] == ["grabbed", "failed"]


def test_import_status_polls_report_each_outcome_by_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the monitor needs to log a client outage and recovery."""

    seen: list[tuple[str, str | None]] = []
    transfers: list[tuple[str, str]] = []
    pipeline = _build_pipeline(
        tmp_path,
        observe_status=lambda client, error: seen.append(
            (client, None if error is None else type(error).__name__)
        ),
        observe_transfer=lambda polled, observed: transfers.append(
            (
                polled.id,
                observed.state.value
                if isinstance(observed, DownloadStatus)
                else type(observed).__name__,
            )
        ),
    )
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    def refuse(*_args: object, **_kwargs: object) -> object:
        raise ActivationError("download client 'Client' status failed: URLError: refused")

    pipeline.channel.scripts[("client", "status")] = lambda call: refuse()
    still = pipeline.imports.import_completed(record.id)
    del pipeline.channel.scripts[("client", "status")]
    imported = pipeline.imports.import_completed(record.id)

    assert still.state == "grabbed"
    assert imported.state == "imported"
    assert seen == [("client", "ActivationError"), ("client", None)]
    # ADR-0064: the stall clock hears every poll of the transfer, by acquisition.
    assert transfers == [(record.id, "ActivationError"), (record.id, "completed")]


def test_transfer_held_answers_whether_the_entry_is_still_that_grabbed_transfer(
    tmp_path: Path,
) -> None:
    """ADR-0064: auto-fail acts only on the transfer the stall clock watched."""

    pipeline = _build_pipeline(tmp_path)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    assert record.download_client is not None and record.handle is not None

    with pipeline.removal.transfer_held(record.id, record.download_client, record.handle) as same:
        assert same
    with pipeline.removal.transfer_held(record.id, record.download_client, "another") as same:
        assert not same
    with pipeline.removal.transfer_held("404", record.download_client, record.handle) as same:
        assert not same
    pipeline.imports.import_completed(record.id)
    with pipeline.removal.transfer_held(record.id, record.download_client, record.handle) as same:
        assert not same


def test_a_movie_imports_under_the_root_folder_its_target_records(tmp_path: Path) -> None:
    """The target's own folder, not ``--library-root`` plus the layout.

    A movie added under a ``movies`` root folder is filed there; filing it
    under the process-level default would put it somewhere the target's own
    page does not name.
    """

    target = LibraryTarget("movie", "blade-runner")
    recorded = tmp_path / "library" / "movies" / "Blade Runner (1982)"
    pipeline = _build_pipeline(tmp_path, paths={target: str(recorded)})

    record = pipeline.service.start(target, ("default",))
    imported = pipeline.imports.import_completed(record.id)

    expected = recorded / "Blade Runner (1982).mkv"
    assert imported.files == (str(expected),)
    assert expected.read_bytes().startswith(b"solarr controlled transfer payload")
    assert not (pipeline.library_root / "Blade Runner (1982)").exists()
    present = pipeline.files.get(target, "default")
    assert present is not None
    assert present.path == str(expected)


def test_an_episode_imports_into_its_season_under_the_series_path(tmp_path: Path) -> None:
    """The layout keeps naming everything below the target's folder."""

    target = LibraryTarget("tv", "show-name")
    recorded = tmp_path / "library" / "shows" / "Show Name"
    pipeline = _build_pipeline(tmp_path, paths={target: str(recorded)})

    record = pipeline.service.start(target, ("s01e02",))
    assert record.state == "grabbed"
    assert record.query == "Show Name S01E02"
    imported = pipeline.imports.import_completed(record.id)

    expected = recorded / "Season 01" / "Show Name - S01E02.mkv"
    assert imported.files == (str(expected),)
    assert expected.is_file()


def test_an_import_replaces_a_destination_the_file_record_forgot(tmp_path: Path) -> None:
    """Forgetting a file record while the file stays on disk is recoverable.

    The host names the destination from canonical record data, so a file
    sitting there is the one this import supersedes rather than a collision.
    """

    target = LibraryTarget("movie", "blade-runner")
    pipeline = _build_pipeline(tmp_path)
    first = pipeline.service.start(target, ("default",))
    pipeline.imports.import_completed(first.id)
    destination = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    assert destination.is_file()
    superseded = destination.read_bytes()
    # The record is forgotten; the file is deliberately left where it is.
    pipeline.files.forget(target, "default")
    assert pipeline.files.get(target, "default") is None

    second = pipeline.service.start(target, ("default",))
    # Each transfer carries its own bytes, so the destination's content is
    # evidence the import placed this file rather than evidence a file with the
    # right name happened to be there already.
    replacement = (pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv").read_bytes()
    assert replacement != superseded
    imported = pipeline.imports.import_completed(second.id)

    assert imported.state == "imported"
    assert imported.files == (str(destination),)
    assert destination.read_bytes() == replacement
    present = pipeline.files.get(target, "default")
    assert present is not None
    assert present.path == str(destination)
    assert not list(destination.parent.glob("*.solarr-import"))


def test_an_import_of_the_file_already_at_the_destination_is_a_no_op(tmp_path: Path) -> None:
    """Importing what is already there states the same fact twice.

    The transfer and the destination are one file — a client that downloads
    straight into the library reaches this — so there is nothing to place and
    nothing to fail on.
    """

    target = LibraryTarget("movie", "blade-runner")
    pipeline = _build_pipeline(tmp_path)
    record = pipeline.service.start(target, ("default",))
    source = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    destination = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    destination.parent.mkdir(parents=True)
    destination.hardlink_to(source)

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state == "imported"
    assert imported.files == (str(destination),)
    assert destination.read_bytes() == source.read_bytes()
    assert not list(destination.parent.glob("*.solarr-import"))


def test_an_interrupted_transfer_cannot_truncate_the_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The staging step exists for this: a half-written file is never the library's.

    A copy that dies partway is the realistic failure — a full disk, a dropped
    remote mount — and the file a person already had has to survive it intact.
    """

    target = LibraryTarget("movie", "blade-runner")
    pipeline = _build_pipeline(tmp_path)
    first = pipeline.service.start(target, ("default",))
    pipeline.imports.import_completed(first.id)
    destination = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    kept = destination.read_bytes()

    def refuse_link(
        source: str | Path, staged: str | Path, *, follow_symlinks: bool = True
    ) -> None:
        del source, staged, follow_symlinks
        raise OSError("cross-device link")

    def half_written(source: str | Path, staged: str | Path) -> None:
        Path(staged).write_bytes(Path(source).read_bytes()[:4])
        raise OSError("no space left on device")

    # Forgotten so the profile has nothing to compare against and grabs again;
    # the file itself stays exactly where the first import put it.
    pipeline.files.forget(target, "default")
    second = pipeline.service.start(target, ("default",))
    # A hard link cannot be partial, so the copy fallback is the interruptible
    # path; the link is refused to force the import down it.
    monkeypatch.setattr("solarr.imports.placement.os.link", refuse_link)
    monkeypatch.setattr("solarr.imports.placement._copy_regular", half_written)
    held = pipeline.imports.import_completed(second.id)

    # A disk problem is not a verdict on the release: it is retried.
    assert held.state == "grabbed"
    assert "no space left on device" in held.message
    assert held.import_failures[0].unseen is False
    assert destination.read_bytes() == kept
    assert not list(destination.parent.glob("*.solarr-import"))


@pytest.mark.parametrize(
    ("code", "state"), [(errno.EACCES, "grabbed"), (errno.ENAMETOOLONG, "failed")]
)
def test_only_an_error_a_later_attempt_can_pass_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, state: str
) -> None:
    """Each attempt stages under a new name, which must not read as a new reason."""

    pipeline = _build_pipeline(tmp_path)
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    def refuse(source: str | Path, staged: str | Path, *, follow_symlinks: bool = True) -> None:
        del source, follow_symlinks
        raise OSError(code, os.strerror(code), str(staged))

    monkeypatch.setattr("solarr.imports.placement.os.link", refuse)
    monkeypatch.setattr("solarr.imports.placement._copy_regular", refuse)
    first = pipeline.imports.import_completed(record.id)

    assert (first.state, "solarr-import" in first.message) == (state, False)
    assert os.strerror(code) in first.message
    assert bool(first.import_failures) is (state == "grabbed")
    if state == "grabbed":
        assert pipeline.imports.import_completed(record.id) == first


def test_an_import_refuses_a_destination_recorded_for_another_target(tmp_path: Path) -> None:
    """Replacing a file only supersedes it when the record agrees it is ours.

    Nothing stops two targets from recording one path, and importing over
    another target's file would leave that target's record pointing at content
    it never acquired. The import fails and names the conflict instead.
    """

    movie = LibraryTarget("movie", "blade-runner")
    other = LibraryTarget("tv", "show-name")
    pipeline = _build_pipeline(tmp_path)
    destination = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"the other target's file")
    pipeline.files.record(ItemFile(None, other, "s01e02", str(destination), "bluray-1080p"))

    record = pipeline.service.start(movie, ("default",))
    failed = pipeline.imports.import_completed(record.id)

    assert failed.state == "failed"
    # Named by title, never by key; this fixture stores no metadata.
    # The clash names the other title as the library shows it.
    assert "already the recorded file of Show Name;" in failed.message
    assert "show-name" not in failed.message
    # Neither the file nor the record that claims it was touched.
    assert destination.read_bytes() == b"the other target's file"
    assert pipeline.files.get(movie, "default") is None
    kept = pipeline.files.get(other, "s01e02")
    assert kept is not None
    assert kept.path == str(destination)
    assert not list(destination.parent.glob("*.solarr-import"))


def test_an_indexer_that_fails_to_answer_does_not_fail_the_search(tmp_path: Path) -> None:
    """Dogfood session 2: one Prowlarr-fed tracker timing out turned every
    manual search into a 500. Upstream asks the others and moves on."""

    pipeline = _build_pipeline(tmp_path, extra_indexers=[("flaky", "broken")])

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "grabbed"
    assert record.indexer == "controlled"
    candidates = pipeline.service.candidates(LibraryTarget("movie", "blade-runner"), ("default",))
    assert {candidate.indexer for candidate in candidates} == {"controlled"}


def test_an_indexer_failure_is_logged_with_its_name_and_reason(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A refused key and a dead host need different fixes, so the
    warning carries the plugin's own reason, not just "did not answer"."""

    pipeline = _build_pipeline(tmp_path, extra_indexers=[("flaky", "refusing")])

    with caplog.at_level(logging.WARNING, logger="solarr.acquisition"):
        pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert [record.getMessage() for record in caplog.records] == [
        (
            "indexer 'Flaky' search failed: PermissionError: HTTP Error 401: Unauthorized"
            " token=(removed) for (url)"
            " (search 'Blade Runner 1982')"
        )
    ]


def test_the_debug_level_names_each_rejected_release_and_why(
    pipeline: Pipeline, caplog: pytest.LogCaptureFixture
) -> None:
    """Sonarr's "Release rejected for the following reasons"."""

    with caplog.at_level(logging.DEBUG, logger="solarr.acquisition"):
        record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    (rejection,) = record.rejections
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG] == [
        (
            f"release {rejection.title!r} from 'Controlled' rejected for the following reasons:"
            f" {rejection.reason}"
        )
    ]


def test_rejected_releases_are_not_narrated_at_info(
    pipeline: Pipeline, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="solarr.acquisition"):
        pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert not [r for r in caplog.records if "rejected" in r.getMessage()]


def test_automatic_calls_use_the_channel_for_indexers_and_clients(pipeline: Pipeline) -> None:
    calls: list[str] = []

    def observe(call: ScriptedCall) -> object:
        calls.append(call.method)
        return call.proceed()

    pipeline.channel.scripts[("*", "search")] = observe
    pipeline.channel.scripts[("*", "add")] = observe
    pipeline.service.run_automatic(
        LibraryTarget("movie", "blade-runner"),
        ("default",),
        operation_guard=lambda: 30.0,
    )
    assert calls == ["search", "add"]


def test_a_search_every_indexer_failed_names_the_indexers_that_did_not_answer(
    tmp_path: Path,
) -> None:
    pipeline = _build_pipeline(tmp_path, catalog="broken", extra_indexers=[("flaky", "broken")])

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "failed"
    assert record.message == "all eligible indexers unavailable: Controlled, Flaky"
    assert pipeline.service.candidates(LibraryTarget("movie", "blade-runner"), ("default",)) == ()


def test_acquisition_fails_without_a_client_for_the_release_protocol(
    tmp_path: Path,
) -> None:
    # The controlled client advertises "torrent" only, so a usenet release
    # must be recorded as unacquirable rather than handed to it.
    events = EventBus()
    grabbed: list[AcquisitionGrabbed] = []
    imported: list[ImportCompleted] = []
    events.subscribe(AcquisitionGrabbed, grabbed.append)
    events.subscribe(ImportCompleted, imported.append)
    built = _build_pipeline(tmp_path, indexer_protocol="usenet", events=events)
    service, store = built.service, built.store

    record = service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "failed"
    assert record.message == "no download client accepts protocol 'usenet'"
    assert record.release is not None
    with pytest.raises(ValueError, match="no active transfer"):
        built.imports.import_completed(record.id)
    assert grabbed == []
    assert imported == []
    store.close()


def test_a_client_declaring_its_protocol_in_any_case_takes_the_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Capabilities and the release protocol are compared case-folded,
    and a stored release written before that reads back case-folded."""

    definition = fake_pipeline_plugins.download_client_definition
    monkeypatch.setattr(
        fake_pipeline_plugins,
        "download_client_definition",
        replace(
            definition,
            manifest=replace(
                definition.manifest, capabilities=frozenset({"probe", "download", "Torrent"})
            ),
        ),
    )
    built = _build_pipeline(tmp_path)

    record = built.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "grabbed"
    engine = create_library_engine(tmp_path / "library.db")
    with engine.begin() as connection:
        connection.execute(update(AcquisitionRow).values(release_protocol="Torrent"))
    engine.dispose()
    stored = built.service.get(record.id).release
    assert stored is not None
    assert stored.protocol == "torrent"
    built.store.close()


def test_profile_rank_outranks_seeders_when_choosing_a_release(tmp_path: Path) -> None:
    built = _build_pipeline(tmp_path, catalog="qualities")

    record = built.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "grabbed"
    assert record.profile == "default"
    # The 720p candidate has thirteen times the seeders; policy still wins.
    assert record.quality == "webdl-1080p"
    assert record.release is not None
    assert record.release.title == "Blade.Runner.1982.1080p.WEB-DL.x264-GRP"
    # The CAM is outside the default profile and says so.
    assert [(item.title, item.reason) for item in record.rejections] == [
        (
            "Blade.Runner.1982.CAM.x264-GRP",
            "quality CAM is not allowed by profile 'Any'",
        )
    ]


def test_assigned_profile_narrows_the_acceptable_qualities(tmp_path: Path) -> None:
    built = _build_pipeline(tmp_path, catalog="qualities")
    target = LibraryTarget("movie", "blade-runner")
    built.profiles.add(
        QualityProfile(None, "broadcast", "Broadcast only", (QualityGroup(("hdtv-720p",)),))
    )
    built.profiles.assign(target, "broadcast")

    record = built.service.start(target, ("default",))

    assert record.profile == "broadcast"
    assert record.quality == "hdtv-720p"
    assert record.release is not None
    assert record.release.title == "Blade.Runner.1982.720p.HDTV.x264-GRP"
    assert {item.reason for item in record.rejections} == {
        "quality WEBDL-1080p is not allowed by profile 'Broadcast only'",
        "quality CAM is not allowed by profile 'Broadcast only'",
    }


def test_a_custom_format_score_decides_between_equally_ranked_releases(tmp_path: Path) -> None:
    built = _build_pipeline(tmp_path, catalog="codecs")
    target = LibraryTarget("movie", "blade-runner")
    built.formats.add(CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),)))
    built.profiles.add(
        QualityProfile(
            None,
            "web",
            "Web",
            (
                QualityGroup(("hdtv-720p",)),
                QualityGroup(("webdl-1080p",)),
                QualityGroup(("bluray-1080p",)),
            ),
            None,
            {"hevc": 500},
        )
    )
    built.profiles.assign(target, "web")

    record = built.service.start(target, ("default",))

    assert record.release is not None
    # Both releases are WEBDL-1080p and the same size; the x264 one has far
    # more seeders, so only the format score can explain this choice.
    assert record.release.title == "Blade.Runner.1982.1080p.WEB-DL.x265-GRP"
    assert record.format_score == 500
    assert record.matched_formats == ("hevc",)

    def context(title: str) -> ReleaseContext:
        parsed = parse(title)
        assert parsed is not None
        return ReleaseContext(parsed)

    policy = built.profiles.policy(target)
    scored = policy.assess(context("Blade.Runner.1982.720p.HDTV.x265-GRP"))
    plain = policy.assess(context("Blade.Runner.1982.720p.HDTV.x264-GRP"))
    better_quality = policy.assess(context("Blade.Runner.1982.1080p.BluRay.x264-GRP"))
    assert scored.grade is not None
    assert plain.grade is not None
    assert better_quality.grade is not None
    assert scored.grade.ordering > plain.grade.ordering
    assert better_quality.grade.ordering > scored.grade.ordering


def test_a_second_host_over_the_same_database_resumes_a_grabbed_transfer(
    tmp_path: Path,
) -> None:
    first = _build_pipeline(tmp_path)
    record = first.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    first.store.close()

    # Nothing of the first host survives but the database: the second re-expands
    # the target from the stored owner and key and finishes the import.
    second = _build_pipeline(tmp_path, seed=False)
    resumed = second.service.get(record.id)
    imported = second.imports.import_completed(record.id)
    second.store.close()

    assert resumed == record
    assert imported.state == "imported"
    assert imported.files == (
        str(tmp_path / "library" / "Blade Runner (1982)" / "Blade Runner (1982).mkv"),
    )


def test_the_queue_persists_the_release_rejections_and_score(tmp_path: Path) -> None:
    built = _build_pipeline(tmp_path, catalog="qualities")
    started = built.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    built.store.close()

    reopened = _build_pipeline(tmp_path, seed=False)
    listed = reopened.service.list()
    reopened.store.close()

    assert listed == (started,)
    assert listed[0].release is not None
    assert listed[0].quality == "webdl-1080p"
    assert [item.reason for item in listed[0].rejections] == [
        "quality CAM is not allowed by profile 'Any'"
    ]


def test_an_unknown_acquisition_id_is_a_lookup_failure(pipeline: Pipeline) -> None:
    for acquisition_id in ("404", "not-a-number"):
        with pytest.raises(LookupError, match="this download is no longer recorded"):
            pipeline.service.get(acquisition_id)
        with pytest.raises(LookupError, match="this download is no longer recorded"):
            pipeline.imports.import_completed(acquisition_id)


def _seed_one_piece(store: LibraryStore) -> LibraryTarget:
    series = LibraryTarget("tv", "one-piece")
    store.add_tv(
        TvRecord(
            series,
            "One Piece",
            (),
            (
                EpisodeRecord(MediaItem(series, "s11e74"), 11, 74),
                EpisodeRecord(MediaItem(series, "s23e19"), 23, 19, absolute_numbers=(1174,)),
            ),
            preferred_shape=InterpretationShape.ABSOLUTE_EPISODE,
        )
    )
    return series


def test_only_the_preferred_reading_can_satisfy_an_acquisition(tmp_path: Path) -> None:
    """`One Piece - 1174` also reads as S11E74, an episode the series really
    has — but the anime record prefers the absolute reading, so the release is
    evidence for S23E19 only (ADR-0023 Decision 3)."""

    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    series = _seed_one_piece(seeding)
    seeding.close()
    built = _build_pipeline(tmp_path, catalog="anime", seed=False)

    wrong = built.service.start(series, ("s11e74",))
    assert wrong.state == "failed"
    assert [item.reason for item in wrong.rejections] == [
        "the preferred reading covers S23E19, not the requested items"
    ]

    right = built.service.start(series, ("s23e19",))
    assert right.state == "grabbed"
    assert right.release is not None
    assert right.release.title == "[Group] One Piece - 1174 [1080p][x264]"


def test_a_second_search_will_not_regrab_what_is_already_present(pipeline: Pipeline) -> None:
    target = LibraryTarget("movie", "blade-runner")
    first = pipeline.service.start(target, ("default",))
    pipeline.imports.import_completed(first.id)

    again = pipeline.service.start(target, ("default",))

    assert again.state == "failed"
    assert again.message == ("2 releases found, none accepted")
    # The default profile ranks qualities above Bluray-1080p, so the file is
    # not at the cutoff; it is the same release, and sameness is not an upgrade.
    # This title's refusal first, the other title's last.
    assert [item.reason for item in again.rejections] == [
        "Bluray-1080p scoring 0 does not improve on the present Bluray-1080p scoring 0",
        "no claim covers this target",
    ]


def test_a_search_will_not_replace_a_better_file_the_profile_does_not_list(
    pipeline: Pipeline,
) -> None:
    """A 2160p file in a 1080p profile is a bar, as upstream compares it
    by profile order; before, a file the profile does not grade was ignored."""

    target = LibraryTarget("movie", "blade-runner")
    pipeline.profiles.add(
        QualityProfile(
            None,
            "hd",
            "HD",
            (QualityGroup(("webdl-1080p",)), QualityGroup(("bluray-1080p",))),
            cutoff="bluray-1080p",
        )
    )
    pipeline.profiles.assign(target, "hd")
    pipeline.files.record(ItemFile(None, target, "default", "/library/uhd.mkv", "bluray-2160p"))

    again = pipeline.service.start(target, ("default",))

    assert again.state == "failed"
    assert [item.reason for item in again.rejections] == [
        (
            "the present Bluray-2160p file is not allowed by the profile and does not rank "
            "below the 'HD' cutoff"
        ),
        "no claim covers this target",
    ]


def test_repeated_active_handle_reuses_one_canonical_acquisition(pipeline: Pipeline) -> None:
    target = LibraryTarget("movie", "blade-runner")

    first = pipeline.service.start(target, ("default",))
    repeated = pipeline.service.start(target, ("default",))

    assert repeated.id == first.id
    assert repeated.message == "reused active transfer"
    assert [record.id for record in pipeline.service.list()] == [first.id]


def test_transfer_identity_is_client_scoped_and_rejects_incompatible_ownership(
    pipeline: Pipeline,
) -> None:
    target = LibraryTarget("movie", "blade-runner")
    first = pipeline.service.start(target, ("default",))
    record, layout = pipeline.acquisitions.get(first.id)

    ordered, ordered_created = pipeline.acquisitions.resolve_or_add(
        replace(record, id="", item_keys=("a", "b"), handle="ordered-handle"), layout
    )
    reordered, created = pipeline.acquisitions.resolve_or_add(
        replace(record, id="", item_keys=("b", "a"), handle="ordered-handle"), layout
    )
    distinct_client, distinct_created = pipeline.acquisitions.resolve_or_add(
        replace(record, id="", download_client="another-client"), layout
    )

    assert created is False
    assert ordered_created is True
    assert reordered.id == ordered.id
    assert distinct_created is True
    assert distinct_client.id != first.id
    with pytest.raises(TransferOwnershipError):
        pipeline.acquisitions.resolve_or_add(
            replace(
                record,
                id="",
                target=LibraryTarget("movie", "another-target"),
            ),
            layout,
        )


def test_removed_acquisition_ids_are_never_reused(pipeline: Pipeline) -> None:
    first = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    record, layout = pipeline.acquisitions.get(first.id)
    pipeline.acquisitions.remove(first.id)

    replacement = pipeline.acquisitions.add(
        replace(record, id="", state=AcquisitionState.FAILED, handle=None), layout
    )

    assert int(replacement.id) > int(first.id)
    assert replacement.id != first.id


def test_legacy_duplicate_reconciliation_is_explicit_repeatable_and_preserves_aliases(
    pipeline: Pipeline,
) -> None:
    target = LibraryTarget("movie", "blade-runner")
    first = pipeline.service.start(target, ("default",))
    record, layout = pipeline.acquisitions.get(first.id)
    duplicate = pipeline.acquisitions.add(replace(record, id=""), layout)

    dry_run = pipeline.service.reconcile_duplicates()
    applied = pipeline.service.reconcile_duplicates(apply=True)
    repeated = pipeline.service.reconcile_duplicates(apply=True)

    assert (
        dry_run["groups"]
        == applied["groups"]
        == [
            {
                "client": first.download_client,
                "handle": first.handle,
                "canonical": first.id,
                "duplicates": [duplicate.id],
            }
        ]
    )
    assert repeated == {"applied": True, "groups": [], "conflicts": []}
    assert [entry.id for entry in pipeline.service.list()] == [first.id]
    alias = pipeline.service.get(duplicate.id)
    assert alias.superseded_by == first.id
    assert alias.superseded_reason == "duplicate active transfer reconciliation"
    with pytest.raises(RuntimeError, match="superseded by a newer attempt"):
        pipeline.service.retry(duplicate.id)


def test_legacy_reconciliation_reports_inconsistent_groups_without_changes(
    pipeline: Pipeline,
) -> None:
    first = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    record, layout = pipeline.acquisitions.get(first.id)
    conflicting = pipeline.acquisitions.add(
        replace(record, id="", format_score=record.format_score + 1), layout
    )

    report = pipeline.service.reconcile_duplicates(apply=True)

    assert report["groups"] == []
    assert report["conflicts"] == [
        {
            "client": first.download_client,
            "handle": first.handle,
            "canonical": first.id,
            "duplicates": [conflicting.id],
        }
    ]
    assert [entry.id for entry in pipeline.service.list()] == [first.id, conflicting.id]
    assert pipeline.service.get(conflicting.id).superseded_by is None


def test_the_cutoff_unmet_sweep_reports_every_item_that_wants_a_better_file(
    pipeline: Pipeline,
) -> None:
    movie = LibraryTarget("movie", "blade-runner")

    before = pipeline.upgrades.cutoff_unmet()
    record = pipeline.service.start(movie, ("default",))
    pipeline.imports.import_completed(record.id)
    after = pipeline.upgrades.cutoff_unmet()

    assert [(item.target.owner, item.item_key, item.reason) for item in before] == [
        ("movie", "default", "no file is present"),
        ("tv", "s01e02", "no file is present"),
    ]
    # The default profile ranks 2160p qualities above what was imported, so the
    # movie is still unmet — but for a different, named reason than before.
    assert [(item.item_key, item.reason) for item in after] == [
        ("default", "the present Bluray-1080p file is below the cutoff"),
        ("s01e02", "no file is present"),
    ]
    assert [item.item_key for item in pipeline.upgrades.cutoff_unmet(movie)] == ["default"]


def test_an_item_below_the_cutoff_stays_unmet_and_names_what_is_present(
    tmp_path: Path,
) -> None:
    built = _build_pipeline(tmp_path, catalog="qualities")
    movie = LibraryTarget("movie", "blade-runner")
    built.profiles.add(
        QualityProfile(
            None,
            "wide",
            "Wide",
            (QualityGroup(("webdl-1080p",)), QualityGroup(("bluray-1080p",))),
        )
    )
    built.profiles.assign(movie, "wide")
    record = built.service.start(movie, ("default",))
    built.imports.import_completed(record.id)

    unmet = built.upgrades.cutoff_unmet(movie)
    built.details.set_monitoring(movie, monitored=False)
    skipped = built.upgrades.run(movie)
    built.details.set_monitoring(movie, monitored=True)
    started = built.upgrades.run(movie)
    built.store.close()

    assert [(item.profile, item.reason) for item in unmet] == [
        ("wide", "the present WEBDL-1080p file is below the cutoff")
    ]
    assert unmet[0].present is not None
    assert unmet[0].present.quality == "webdl-1080p"
    assert skipped == ()
    assert [record.item_keys for record in started] == [("default",)]


def test_the_upgrade_loop_starts_one_acquisition_per_unmet_item(pipeline: Pipeline) -> None:
    started = pipeline.upgrades.run()

    assert [record.item_keys for record in started] == [("default",), ("s01e02",)]
    assert {record.state for record in started} == {"grabbed"}
    # Everything is now grabbed but nothing is imported, so the sweep has not
    # changed its mind about what is missing.
    assert len(pipeline.upgrades.cutoff_unmet()) == 2


def test_upgrade_run_honors_target_and_item_monitoring(pipeline: Pipeline) -> None:
    movie = LibraryTarget("movie", "blade-runner")
    series = LibraryTarget("tv", "show-name")
    pipeline.details.set_monitoring(series, monitored=False)

    assert [item.item_key for item in pipeline.upgrades.cutoff_unmet()] == [
        "default",
        "s01e02",
    ]
    assert pipeline.upgrades.run(series) == ()
    assert [record.item_keys for record in pipeline.upgrades.run()] == [("default",)]

    pipeline.details.set_monitoring(series, monitored=True, items={"s01e02": False})
    pipeline.details.set_monitoring(movie, monitored=False)
    assert pipeline.upgrades.run() == ()

    # An explicit search still works for an item omitted by the bulk sweep.
    assert pipeline.service.start(series, ("s01e02",)).state == "grabbed"
    pipeline.details.set_monitoring(series, items={"s01e02": True})
    assert [record.item_keys for record in pipeline.upgrades.run(series)] == [("s01e02",)]


def test_an_upgrade_imports_over_the_file_it_replaces(tmp_path: Path) -> None:
    """The canonical name is the same name, so an upgrade lands on top of it.

    Both files are ``Blade Runner (1982).mkv`` because naming comes from record
    data rather than the release: an upgrade that refused an existing
    destination could never complete.
    """

    built = _build_pipeline(tmp_path, catalog="qualities")
    movie = LibraryTarget("movie", "blade-runner")
    built.profiles.add(QualityProfile(None, "small", "Small", (QualityGroup(("hdtv-720p",)),)))
    built.profiles.assign(movie, "small")
    first = built.service.start(movie, ("default",))
    imported = built.imports.import_completed(first.id)
    destination = built.library_root / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    assert imported.files == (str(destination),)
    superseded = destination.read_bytes()

    # The same target, now wanted at a quality the catalog also offers.
    built.profiles.add(
        QualityProfile(
            None,
            "wide",
            "Wide",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("webdl-1080p",))),
        )
    )
    built.profiles.assign(movie, "wide")
    built.details.set_monitoring(movie, monitored=False)
    assert built.upgrades.run(movie) == ()
    built.details.set_monitoring(movie, monitored=True)
    started = [record for record in built.upgrades.run() if record.target == movie]
    assert [record.state for record in started] == ["grabbed"]
    upgraded = [built.imports.import_completed(record.id) for record in started]

    assert [record.state for record in upgraded] == ["imported"]
    assert upgraded[0].files == (str(destination),)
    # The name is the same, so only the bytes say the better file actually
    # landed: the two transfers carry different content by construction.
    upgrade_bytes = (built.downloads / "Blade.Runner.1982.1080p.WEB-DL.x264-GRP.mkv").read_bytes()
    assert upgrade_bytes != superseded
    assert destination.read_bytes() == upgrade_bytes
    present = built.files.get(movie, "default")
    assert present is not None
    assert present.quality == "webdl-1080p"
    assert present.path == str(destination)
    assert not list(destination.parent.glob("*.solarr-import"))
    built.store.close()


# -- manual search and grab (Phase 3.3) -----------------------------------


def test_manual_search_lists_every_release_with_the_verdict_the_profile_gave_it(
    tmp_path: Path,
) -> None:
    built = _build_pipeline(tmp_path, catalog="qualities")
    target = LibraryTarget("movie", "blade-runner")

    candidates = built.service.candidates(target, ("default",))

    assert [(item.release.title, item.accepted) for item in candidates] == [
        ("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", True),
        ("Blade.Runner.1982.720p.HDTV.x264-GRP", True),
        ("Blade.Runner.1982.CAM.x264-GRP", False),
    ]
    assert candidates[0].quality == "webdl-1080p"
    assert candidates[0].indexer == "controlled"
    assert candidates[2].reason == "quality CAM is not allowed by profile 'Any'"
    assert [item.grabbable for item in candidates] == [True, True, True]
    assert [item.category for item in candidates] == [None, None, RejectionCategory.QUALITY]
    assert built.service.list() == ()

    built.profiles.add(
        QualityProfile(None, "uhd", "UHD only", (QualityGroup(("bluray-2160p-remux",)),))
    )
    built.profiles.assign(target, "uhd")
    failed = built.service.start(target, ("default",))

    assert failed.state == "failed"
    assert failed.message == ("3 releases found, none accepted")
    assert failed.quality is None
    assert failed.release is None

    refused = next(
        item
        for item in built.service.candidates(target, ("default",))
        if item.release.title.endswith("720p.HDTV.x264-GRP")
    )
    assert refused.accepted is False
    assert refused.grabbable is True
    selected_quality = refused.quality
    assert selected_quality == "hdtv-720p"

    grabbed = built.service.grab(target, ("default",), refused.release, refused.indexer)
    assert grabbed.state == "grabbed"
    assert grabbed.quality == selected_quality
    assert grabbed.message == (
        "grabbed over the profile: quality HDTV-720p is not allowed by profile 'UHD only'"
    )
    assert built.imports.import_completed(grabbed.id).state == "imported"
    present = built.files.get(target, "default")
    assert present is not None
    assert present.quality == selected_quality


def test_manual_search_scores_a_refused_release_and_states_its_languages(tmp_path: Path) -> None:
    """A person overruling a refusal compares the same facts."""

    built = _build_pipeline(tmp_path, catalog="qualities")
    built.formats.add(CustomFormat(None, "cam", "Cam", (ReleaseTitleSpecification("CAM"),)))
    built.profiles.add(
        QualityProfile(
            None,
            "any",
            "Any",
            (QualityGroup(("webdl-1080p",)),),
            format_scores={"cam": 25},
        )
    )
    target = LibraryTarget("movie", "blade-runner")
    built.profiles.assign(target, "any")

    refused = built.service.candidates(target, ("default",))[-1]

    assert (refused.accepted, refused.format_score, refused.matched_formats) == (
        False,
        25,
        ("cam",),
    )
    # The name states no language, which is not a language.
    assert refused.languages == ()


def test_manual_search_puts_this_titles_refused_releases_before_other_titles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refused releases are not left in indexer order.

    This title's refusals come first, by the profile's rank, then seeders,
    then size, with a quality the profile disallows after every ranked one;
    releases that are not this title's come last, best seeded first, whatever
    order the indexer sent them in.
    """

    built = _build_pipeline(tmp_path)
    target = LibraryTarget("movie", "blade-runner")
    built.profiles.add(
        QualityProfile(
            None,
            "web",
            "Web",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("webdl-1080p",))),
        )
    )
    built.profiles.assign(target, "web")
    # Arrival order is the opposite of the expected one wherever a key decides.
    offered = (
        ("Another.Film.2001.720p.HDTV.x264-X", 3, 700),
        ("Other.Film.1990.1080p.BluRay.x264-X", 99, 700),
        ("Blade.Runner.1982.CAM.x264-GRP", 50, 700),
        ("Blade.Runner.1982.720p.HDTV.x264-GRP", 12, 700),
        ("Blade.Runner.1982.720p.HDTV.x264-BIG", 12, 900),
        ("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", 5, 700),
        ("Blade.Runner.1982.1080p.WEB-DL.x264-SEED", 30, 700),
        ("Blade.Runner.1982.1080p.BluRay.x264-GRP", 60, 700),
    )

    def search(call: ScriptedCall) -> object:
        return tuple(
            Release(
                title,
                f"https://indexer.test/{index}.torrent",
                seeders=seeders,
                size=size,
                protocol="torrent",
            )
            for index, (title, seeders, size) in enumerate(offered)
        )

    def minimum_seeders(call: ScriptedCall) -> object:
        return 20

    built.channel.scripts[("*", "search")] = search
    built.channel.scripts[("*", "minimum_seeders")] = minimum_seeders

    candidates = built.service.candidates(target, ("default",))

    assert [(item.release.title, item.accepted, item.grabbable) for item in candidates] == [
        ("Blade.Runner.1982.1080p.WEB-DL.x264-SEED", True, True),
        ("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", False, True),
        ("Blade.Runner.1982.720p.HDTV.x264-BIG", False, True),
        ("Blade.Runner.1982.720p.HDTV.x264-GRP", False, True),
        ("Blade.Runner.1982.1080p.BluRay.x264-GRP", False, True),
        ("Blade.Runner.1982.CAM.x264-GRP", False, True),
        ("Other.Film.1990.1080p.BluRay.x264-X", False, False),
        ("Another.Film.2001.720p.HDTV.x264-X", False, False),
    ]
    # The automatic search still takes the accepted head.
    grabbed = built.service.start(target, ("default",))
    assert grabbed.release is not None
    assert grabbed.release.title == "Blade.Runner.1982.1080p.WEB-DL.x264-SEED"


def test_manual_search_reports_unknown_targets_and_items(pipeline: Pipeline) -> None:
    target = LibraryTarget("movie", "blade-runner")
    decoy = next(
        item for item in pipeline.service.candidates(target, ("default",)) if not item.grabbable
    )
    with pytest.raises(ValueError, match="no claim covers this target"):
        pipeline.service.grab(target, ("default",), decoy.release, decoy.indexer)
    assert pipeline.service.list() == ()

    with pytest.raises(LookupError, match="no media module owns"):
        pipeline.service.candidates(LibraryTarget("book", "dune"), ("default",))
    with pytest.raises(LookupError, match="unknown item keys: nope"):
        pipeline.service.candidates(LibraryTarget("movie", "blade-runner"), ("nope",))
    with pytest.raises(ValueError, match="at least one item key"):
        pipeline.service.candidates(LibraryTarget("movie", "blade-runner"), ())


def test_indexer_tag_scope_is_shared_by_manual_and_automatic_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = _build_pipeline(tmp_path)
    target = LibraryTarget("movie", "blade-runner")
    private = pipeline.tags.add("Private")
    other = pipeline.tags.add("Other")
    current = pipeline.indexers.get("controlled").instance
    pipeline.indexers.replace(replace(current, tag_ids=(private.id,)))
    calls = 0

    def counted(call: ScriptedCall) -> object:
        nonlocal calls
        calls += 1
        return call.proceed()

    pipeline.channel.scripts[("*", "search")] = counted

    with pytest.raises(LookupError, match="no eligible indexers"):
        pipeline.service.candidates(target, ("default",))
    assert calls == 0
    failed = pipeline.service.start(target, ("default",))
    assert failed.message == "no eligible indexers for target tags"
    assert calls == 0

    pipeline.tags.replace(target, (private.id,))
    assert pipeline.service.candidates(target, ("default",))
    assert calls == 1
    restarted = _build_pipeline(tmp_path, seed=False)
    assert restarted.indexers.get("controlled").instance.tag_ids == (private.id,)
    assert restarted.tags.tag_ids(target) == (private.id,)
    restarted.channel.scripts[("*", "search")] = counted
    assert restarted.service.candidates(target, ("default",))
    assert calls == 2

    pipeline.indexers.replace(replace(current, tag_ids=(other.id,)))
    with pytest.raises(LookupError, match="no eligible indexers"):
        pipeline.service.candidates(target, ("default",))
    assert calls == 2


# -- queue actions (Phase 3.3) --------------------------------------------


def test_removing_a_queue_entry_cancels_its_transfer_and_keeps_its_history(
    pipeline: Pipeline,
) -> None:
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    payload = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    assert payload.is_file()

    removed = pipeline.removal.remove(record.id, delete_data=True)

    assert removed.record.id == record.id
    assert removed.deleted_data is True
    assert removed.detached == ""
    assert payload.exists() is False
    assert pipeline.service.list() == ()
    with pytest.raises(LookupError):
        pipeline.service.get(record.id)
    # What happened outlives the entry a person cleared.
    assert [item.state for item in pipeline.service.history(record.id)] == ["grabbed"]


def test_removing_a_queue_entry_keeps_the_data_unless_asked_to_delete_it(
    pipeline: Pipeline,
) -> None:
    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    payload = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"

    removed = pipeline.removal.remove(record.id)

    assert removed.deleted_data is False
    assert payload.is_file()


def test_a_queue_entry_is_removable_even_when_the_client_refuses(
    tmp_path: Path,
) -> None:
    built = _build_pipeline(tmp_path)
    record = built.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    # The configured client is gone; a queue a person cannot clear would be
    # worse than a cancellation that did not reach the transfer.
    built.clients.remove("client")
    payload = built.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"

    removed = built.removal.remove(record.id, delete_data=True)

    assert "client" in removed.detached
    # The request was to delete the data; nobody was there to do it, and the
    # answer says so rather than reporting the ask back as the outcome.
    assert removed.deleted_data is False
    assert payload.is_file()
    assert built.service.list() == ()


def test_removing_a_failed_entry_never_asks_a_client_to_cancel(tmp_path: Path) -> None:
    built = _build_pipeline(tmp_path, indexer_protocol="usenet")
    record = built.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    assert record.state == "failed"

    removed = built.removal.remove(record.id, delete_data=True)

    assert removed.detached == ""
    # A failed entry never had a transfer, so no data was deleted for it.
    assert removed.deleted_data is False
    assert built.service.list() == ()


def test_an_automatic_search_logs_its_outcome_with_counts(
    pipeline: Pipeline, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="solarr")

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "grabbed"
    # The release is named by the grab's own activity line, not twice.
    assert [
        entry.getMessage() for entry in caplog.records if entry.name == "solarr.acquisition"
    ] == [
        "automatic search for Blade Runner 1982: 2 releases from 1 of 1 indexer, 1 accepted; grabbed"
    ]


def test_a_quiet_automatic_search_logs_its_outcome_at_debug(
    pipeline: Pipeline, caplog: pytest.LogCaptureFixture
) -> None:
    """The scheduled sweep logs its pass in one line (ADR-0055)."""

    caplog.set_level(logging.DEBUG, logger="solarr")

    record = pipeline.service.start(
        LibraryTarget("movie", "blade-runner"), ("default",), quiet=True
    )

    assert record.state == "grabbed"
    outcomes = [
        entry for entry in caplog.records if entry.getMessage().startswith("automatic search for")
    ]
    assert [entry.levelno for entry in outcomes] == [logging.DEBUG]


def test_an_automatic_search_that_grabbed_nothing_logs_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path, catalog="broken", extra_indexers=[("flaky", "broken")])
    caplog.set_level(logging.INFO, logger="solarr")

    pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    outcomes = [
        entry
        for entry in caplog.records
        if entry.name == "solarr.acquisition" and entry.levelno == logging.INFO
    ]
    assert [entry.getMessage() for entry in outcomes] == [
        (
            "automatic search for Blade Runner 1982: 0 releases from 0 of 2 indexers, "
            "0 accepted; nothing grabbed: all eligible indexers unavailable: Controlled, Flaky"
        )
    ]


def test_a_search_outcome_never_logs_a_link_the_client_echoed(
    pipeline: Pipeline, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = "https://tracker.invalid/dl/5f1c2e9a?signature=aa11bb22"

    def refused(*_args: object, **_kwargs: object) -> None:
        raise ActivationError(f"client refused {link}")

    pipeline.channel.scripts[("client", "add")] = lambda call: refused()
    caplog.set_level(logging.INFO, logger="solarr")

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))

    assert record.state == "failed" and link not in record.message
    (outcome,) = [
        entry.getMessage()
        for entry in caplog.records
        if entry.name == "solarr.acquisition" and entry.levelno == logging.INFO
    ]
    assert link not in outcome
    assert outcome.endswith("client refused (url)")


@pytest.mark.parametrize("canonical_hit", [False, True])
def test_korean_alias_search_discovers_and_deduplicates_releases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, canonical_hit: bool
) -> None:
    built = _build_pipeline(tmp_path)
    target = LibraryTarget("tv", "show-name")
    built.store.replace_tv(
        replace(
            built.store.tv_record(target),
            title="My Bias, My Boss",
            aliases=(TitleAlias("최애의 사원"), TitleAlias("Another Name")),
        )
    )
    built = _build_pipeline(tmp_path, seed=False)
    queries: list[str] = []
    release = Release(
        "최애의 사원.S01E02.1080p.WEB-DL.x264-GRP",
        "https://indexer.test/korean.torrent",
        protocol="torrent",
    )

    def search(call: ScriptedCall) -> object:
        query = cast(IndexerQuery, call.arguments[0])
        queries.append(query.query)
        if query.query.startswith("My Bias") and not canonical_hit:
            return ()
        return (release,)

    built.channel.scripts[("*", "search")] = search
    candidates = built.service.candidates(target, ("s01e02",))
    assert len(candidates) == 1
    assert candidates[0].accepted
    assert queries == ["My Bias, My Boss S01E02", "최애의 사원 S01E02", "Another Name S01E02"]
    grabbed = built.service.start(target, ("s01e02",))
    assert grabbed.state == "grabbed"
    assert grabbed.release is not None
    assert grabbed.release.title == release.title


@pytest.mark.parametrize("accepted", [True, False])
def test_alias_search_shares_provider_budget_and_keeps_prior_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    accepted: bool,
) -> None:
    built = _build_pipeline(tmp_path)
    target = LibraryTarget("tv", "show-name")
    built.store.replace_tv(
        replace(
            built.store.tv_record(target),
            aliases=(TitleAlias("Other Name"),),
        )
    )
    clock = [0.0]
    built = _build_pipeline(tmp_path, seed=False, clock=lambda: clock[0])
    calls: list[str] = []

    def search(call: ScriptedCall) -> object:
        query = cast(IndexerQuery, call.arguments[0])
        calls.append(query.query)
        clock[0] = 31.0
        return (
            Release(
                ("Show.Name" if accepted else "Wrong.Show") + ".S01E02.1080p.WEB-DL.x264-GRP",
                "https://indexer.test/one.torrent",
                protocol="torrent",
            ),
        )

    built.channel.scripts[("*", "search")] = search
    candidates = built.service.candidates(target, ("s01e02",))
    assert calls == ["Show Name S01E02"]
    assert len(candidates) == 1
    assert candidates[0].accepted is accepted
    clock[0] = 0.0
    caplog.set_level(logging.INFO, logger="solarr.acquisition")
    record = built.service.start(target, ("s01e02",))
    assert record.state == ("grabbed" if accepted else "failed")
    assert "all eligible indexers unavailable" not in record.message
    outcomes = [entry.getMessage() for entry in caplog.records if entry.levelno == logging.INFO]
    assert any("from 1 of 1 indexer" in outcome for outcome in outcomes)
    # An unsent alias query is a spent budget, not a provider that did not answer.
    assert not any("did not answer" in entry.getMessage() for entry in caplog.records)


def test_automatic_alias_search_checks_cancellation_between_queries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _build_pipeline(tmp_path)
    target = LibraryTarget("tv", "show-name")
    built.store.replace_tv(
        replace(
            built.store.tv_record(target),
            aliases=(TitleAlias("최애의 사원"),),
        )
    )
    built = _build_pipeline(tmp_path, seed=False)
    calls: list[str] = []
    cancelled = False

    def search(call: ScriptedCall) -> object:
        query = cast(IndexerQuery, call.arguments[0])
        nonlocal cancelled
        calls.append(query.query)
        cancelled = True
        return ()

    def guard() -> float:
        if cancelled:
            raise RuntimeError("operation cancelled")
        return 30.0

    built.channel.scripts[("*", "search")] = search
    with pytest.raises(RuntimeError, match="operation cancelled"):
        built.service.run_automatic(target, ("s01e02",), operation_guard=guard)
    assert calls == ["Show Name S01E02"]
    assert built.service.list() == ()


def test_bilingual_release_title_still_claims_the_latin_named_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _build_pipeline(tmp_path)
    target = LibraryTarget("tv", "show-name")
    release = Release(
        "[Group] 進撃の巨人 Show Name - S01E02 [1080p WEB-DL]",
        "https://indexer.test/bilingual.torrent",
        protocol="torrent",
    )

    def search(call: ScriptedCall) -> object:
        return (release,)

    built.channel.scripts[("*", "search")] = search
    candidates = built.service.candidates(target, ("s01e02",))
    assert len(candidates) == 1
    assert candidates[0].accepted


def test_a_latin_sequel_suffix_never_lends_its_cjk_prefix_to_the_parent_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _build_pipeline(tmp_path)
    target = LibraryTarget("tv", "show-name")
    built.store.replace_tv(
        replace(
            built.store.tv_record(target),
            title="Mobile Suit Gundam",
            aliases=(TitleAlias("機動戦士ガンダム"),),
        )
    )
    built = _build_pipeline(tmp_path, seed=False)
    release = Release(
        "[Group] 機動戦士ガンダムSEED - S01E02 [1080p WEB-DL]",
        "https://indexer.test/seed.torrent",
        protocol="torrent",
    )

    def search(call: ScriptedCall) -> object:
        return (release,)

    built.channel.scripts[("*", "search")] = search
    candidates = built.service.candidates(target, ("s01e02",))
    assert candidates
    assert not any(candidate.accepted for candidate in candidates)


_FAN_OUT_INDEXERS = [(f"extra-{index}", "plain") for index in range(5)]


def _keyed_release(key: str, title: str = "Blade.Runner.1982.1080p.BluRay.x264-GRP") -> Release:
    return Release(title, f"https://indexer.test/{key}.torrent", protocol="torrent")


def test_automatic_search_asks_every_indexer_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Six indexers of half a second each cost one indexer's time, not
    the sum, as upstream's ReleaseSearchService.Dispatch awaits them together."""

    built = _build_pipeline(tmp_path, extra_indexers=_FAN_OUT_INDEXERS)
    asked: list[str] = []

    def search(call: ScriptedCall) -> object:
        key = call.generation.instance
        asked.append(key)
        sleep(0.5)
        # Refused by title, so the assessment ends without dispatching.
        return (_keyed_release(key, "Wrong.Film.1982.1080p.BluRay.x264-GRP"),)

    built.channel.scripts[("*", "search")] = search
    started = monotonic()
    record = built.service.run_automatic(
        LibraryTarget("movie", "blade-runner"), ("default",), operation_guard=lambda: 300.0
    ).record
    elapsed = monotonic() - started

    assert sorted(asked) == sorted(["controlled", *(key for key, _ in _FAN_OUT_INDEXERS)])
    assert record.release is None
    assert "unavailable" not in record.message
    assert elapsed < 3, f"indexers were asked one after another ({elapsed:.2f} s)"


def test_candidate_order_follows_the_indexers_not_who_answered_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _build_pipeline(tmp_path, extra_indexers=_FAN_OUT_INDEXERS)
    eligible = built.indexers.capable_keys(frozenset({"search"}))
    delays = dict(
        zip(eligible, Random(25).sample(range(len(eligible)), len(eligible)), strict=True)
    )

    def search(call: ScriptedCall) -> object:
        key = call.generation.instance
        # The first indexer answers last, the last one first, and so on.
        sleep(0.05 * delays[key])
        return (_keyed_release(key),)

    built.channel.scripts[("*", "search")] = search
    candidates = built.service.candidates(LibraryTarget("movie", "blade-runner"), ("default",))

    # Equal releases keep the indexers' own order for the tie-break.
    assert [candidate.indexer for candidate in candidates] == list(eligible)


def test_a_timed_out_indexer_is_unavailable_while_the_others_answers_are_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _build_pipeline(tmp_path, extra_indexers=_FAN_OUT_INDEXERS)
    judged: list[str] = []

    def search(call: ScriptedCall) -> object:
        key = call.generation.instance
        if key == "extra-2":
            raise TimeoutError("external call deadline exceeded")
        judged.append(key)
        return (_keyed_release(key, "Wrong.Film.1982.1080p.BluRay.x264-GRP"),)

    built.channel.scripts[("*", "search")] = search
    record = built.service.run_automatic(
        LibraryTarget("movie", "blade-runner"), ("default",), operation_guard=lambda: 300.0
    ).record

    assert record.message == ("5 releases found, none accepted; 1 of 6 indexers unavailable")
    assert len(record.rejections) == len(judged) == 5


def test_a_cancelled_operation_aborts_the_concurrent_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The operation's cancellation is no indexer fault: it ends the search
    instead of being counted as one indexer not answering. Calls already in
    flight finish within their budget; their answers are dropped and no
    indexer is asked again."""

    built = _build_pipeline(tmp_path, extra_indexers=_FAN_OUT_INDEXERS)
    cancelled = Event()
    asked: list[str] = []
    in_flight = Condition()
    running = 0

    def search(call: ScriptedCall) -> object:
        key = call.generation.instance
        nonlocal running
        with in_flight:
            asked.append(key)
            running += 1
        try:
            if key == "controlled":
                # Cancel once every indexer is mid-call, so some are in flight.
                with in_flight:
                    in_flight.notify_all()
                    in_flight.wait_for(lambda: running == 6, timeout=5.0)
                cancelled.set()
                return ()
            with in_flight:
                in_flight.notify_all()
            sleep(2.0)
            return (_keyed_release(key),)
        finally:
            with in_flight:
                running -= 1
                in_flight.notify_all()

    def guard() -> float:
        if cancelled.is_set():
            raise RuntimeError("operation cancelled")
        return 300.0

    built.channel.scripts[("*", "search")] = search
    started = monotonic()
    with pytest.raises(RuntimeError, match="operation cancelled"):
        built.service.run_automatic(
            LibraryTarget("movie", "blade-runner"), ("default",), operation_guard=guard
        )
    assert monotonic() - started < 1.9, "the search waited for slower indexers"

    with in_flight:
        assert in_flight.wait_for(lambda: running == 0, timeout=10.0)
    sleep(0.1)
    assert sorted(asked) == sorted(["controlled", *(key for key, _ in _FAN_OUT_INDEXERS)])
    assert built.service.list() == ()


def test_indexer_calls_share_one_slot_pool() -> None:
    """Every fan-out draws from one slot pool, so concurrent searches and RSS
    passes cannot start more interpreters together than the cap."""

    slots = IndexerSlots(2)
    lock = Lock()
    running = peak = 0

    def call(key: int) -> int:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        sleep(0.05)
        with lock:
            running -= 1
        return key

    results: list[list[int]] = []
    searches = [
        Thread(target=lambda: results.append(slots.fan_out(range(4), call))) for _ in range(2)
    ]
    for search in searches:
        search.start()
    for search in searches:
        search.join()

    assert results == [[0, 1, 2, 3], [0, 1, 2, 3]]
    assert peak == 2


class RecordingSlots(IndexerSlots):
    """A slot pool that records the keys of every fan-out drawing on it."""

    def __init__(self) -> None:
        super().__init__()
        self.fanned: list[tuple[object, ...]] = []

    @override
    def fan_out[K, R](
        self,
        keys: Sequence[K],
        call: Callable[[K], R],
        *,
        waiting: Callable[[], object] | None = None,
    ) -> list[R]:
        self.fanned.append(tuple(keys))
        return super().fan_out(keys, call, waiting=waiting)


def test_a_search_draws_on_the_slot_pool_it_was_given(tmp_path: Path) -> None:
    slots = RecordingSlots()
    built = _build_pipeline(tmp_path, indexer_slots=slots)

    built.service.candidates(LibraryTarget("movie", "blade-runner"), ("default",))

    assert slots.fanned == [("controlled",)]


def test_waiting_for_a_slot_ends_at_the_operation_guard() -> None:
    slots = IndexerSlots(1, poll=0.01)
    held = Event()
    release = Event()
    holder = Thread(
        target=lambda: slots.fan_out([0], lambda _: (held.set(), release.wait(10.0))),
        daemon=True,
    )
    holder.start()
    called: list[int] = []

    def deadline() -> float:
        raise RuntimeError("search deadline exceeded")

    try:
        assert held.wait(timeout=10.0)
        with pytest.raises(RuntimeError, match="search deadline exceeded"):
            slots.fan_out([1, 2], called.append, waiting=deadline)
    finally:
        release.set()
        holder.join(timeout=10.0)
    assert not holder.is_alive()
    assert called == []


def test_grab_candidate_enforces_ttl_and_keeps_valid_ids_reusable(tmp_path: Path) -> None:
    """Native grabs accept only unexpired server-held candidate IDs."""

    from solarr.acquisition.service import CANDIDATE_TTL_SECONDS

    now = [100.0]
    built = _build_pipeline(tmp_path)
    built.service._clock = lambda: now[0]
    target = LibraryTarget("movie", "blade-runner")

    listed = built.service.candidates(target, ("default",))
    chosen = next(entry for entry in listed if entry.grabbable)
    # Safe as a command-line argument, so it never starts with `-`.
    assert all(entry.id.isalnum() for entry in listed)

    with pytest.raises(LookupError, match="unknown or expired"):
        built.service.grab_candidate("missing-id")

    first = built.service.grab_candidate(chosen.id)
    assert first.release is not None
    assert first.release.download_url == chosen.release.download_url
    second = built.service.grab_candidate(chosen.id)
    assert second.release is not None
    assert second.release.download_url == chosen.release.download_url

    now[0] += CANDIDATE_TTL_SECONDS
    with pytest.raises(LookupError, match="unknown or expired"):
        built.service.grab_candidate(chosen.id)


def test_transfer_lifecycle_evicts_locks_after_use_reentrancy_and_timeout() -> None:
    """TransferLifecycle._locks must stay empty once holders exit."""

    from solarr.acquisition.contract import TransferLifecycle

    lifecycle = TransferLifecycle()
    with lifecycle.lock("client", "h1"):
        with lifecycle.lock("client", "h1"):
            assert len(lifecycle._locks) == 1
        assert len(lifecycle._locks) == 1
    assert lifecycle._locks == {}

    entered = Event()
    release = Event()

    def hold() -> None:
        with lifecycle.lock("client", "h2"):
            entered.set()
            release.wait(5.0)

    thread = Thread(target=hold, daemon=True)
    thread.start()
    try:
        assert entered.wait(30)
        with (
            pytest.raises(TimeoutError, match="active transfer is busy"),
            lifecycle.lock("client", "h2", timeout=0.05),
        ):
            pass
    finally:
        release.set()
        thread.join(5.0)
    assert not thread.is_alive()
    assert lifecycle._locks == {}
