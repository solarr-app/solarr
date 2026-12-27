"""Controlled indexer and download-client fakes for acquisition tests.

The indexer answers every query with one correct release and one better-seeded
decoy that cannot claim the requested items, so the decision step must reject
before it accepts. Its ``catalog`` configuration switches to a set of releases
that all claim the requested items at different qualities, with the worst one
best seeded, so quality policy has to be the thing choosing. The download client
writes real bytes to a configured directory so imports operate on actual files.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha1
from pathlib import Path
from typing import cast

from solarr_plugin_api import (
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    ConfigField,
    DownloadClientDefinition,
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadStatus,
    DownloadTelemetry,
    FeedRequest,
    IndexerDefinition,
    IndexerQuery,
    PluginManifest,
    ProbeResult,
    Release,
)

# suffix, size, seeders — ordered so seeders disagree with quality.
# Same quality rank, same size: only a custom-format score can separate these.
_CODEC_CATALOG = (
    ("1080p.WEB-DL.x264-GRP", 700, 90),
    ("1080p.WEB-DL.x265-GRP", 700, 5),
)

_QUALITY_CATALOG = (
    ("720p.HDTV.x264-GRP", 900, 91),
    ("1080p.WEB-DL.x264-GRP", 700, 7),
    ("CAM.x264-GRP", 100, 40),
)


class PipelineIndexer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._endpoint = configuration["endpoint"]
        self._protocol = configuration.get("protocol", "torrent")
        self._catalog = configuration.get("catalog", "")
        self._minimum_seeders = configuration.get("minimum_seeders", "0")

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "pipeline indexer ready")

    def minimum_seeders(self) -> int:
        # `raise` and `text` misbehave as a third-party plugin might.
        if self._minimum_seeders == "raise":
            raise RuntimeError("minimum unavailable")
        if self._minimum_seeders == "text":
            return cast(int, "1")
        return int(self._minimum_seeders)

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        dotted = query.query.replace(" ", ".")
        if self._catalog == "broken":
            # The live failure mode: a tracker that times out mid-search.
            raise TimeoutError("the indexer did not answer")
        if self._catalog == "refusing":
            # A refused key, echoing the request URL as HTTP libraries do.
            raise PermissionError(
                f"HTTP Error 401: Unauthorized token=session-9f8e for {self._endpoint}/api?apikey=k"
            )
        if self._catalog in ("qualities", "codecs"):
            catalog = _QUALITY_CATALOG if self._catalog == "qualities" else _CODEC_CATALOG
            return tuple(
                Release(
                    f"{dotted}.{suffix}",
                    f"{self._endpoint}/t/{suffix}.torrent",
                    size=size,
                    seeders=seeders,
                    protocol=self._protocol,
                )
                for suffix, size, seeders in catalog
            )
        catalog_name, _, stated = self._catalog.partition(":")
        if catalog_name in ("sizes", "packsizes", "evensizes"):
            # `sizes:<bytes>,<bytes>,...` — one WEB-DL 1080p release per size,
            # numbered in order; `packsizes:` offers season packs instead, and
            # `evensizes:` seeds every release equally, so size alone orders them.
            if catalog_name == "packsizes":
                dotted = re.sub(r"\.(S\d{2})E\d{2}$", r".\1", dotted)
            return tuple(
                Release(
                    f"{dotted}.1080p.WEB-DL.x264-SIZE{index}",
                    f"{self._endpoint}/t/size-{index}.torrent",
                    size=int(size) or None,
                    seeders=10 if catalog_name == "evensizes" else index,
                    protocol=self._protocol,
                )
                for index, size in enumerate(stated.split(","))
            )
        if catalog_name == "titles":
            # `titles:<title>|<title>|...` — these releases, whatever was asked,
            # equally seeded and sized, so only the decision can order them.
            return tuple(
                Release(
                    title,
                    f"{self._endpoint}/t/title-{index}.torrent",
                    size=700,
                    seeders=10,
                    protocol=self._protocol,
                )
                for index, title in enumerate(stated.split("|"))
            )
        if self._catalog == "anime":
            # One absolute-numbered release, however the query was phrased —
            # the ADR-0023 selection scenario.
            return (
                Release(
                    "[Group] One Piece - 1174 [1080p][x264]",
                    f"{self._endpoint}/t/one-piece-1174.torrent",
                    size=700,
                    seeders=50,
                    protocol=self._protocol,
                ),
            )
        decoy = dotted.replace("1982", "1990").replace("S01E02", "S05E09")
        return (
            Release(
                f"{decoy}.1080p.BluRay.x264-DECOY",
                f"{self._endpoint}/t/decoy.torrent",
                size=999,
                seeders=99,
                protocol=self._protocol,
            ),
            Release(
                f"{dotted}.1080p.BluRay.x264-GRP",
                f"{self._endpoint}/t/correct.torrent",
                size=555,
                seeders=5,
                protocol=self._protocol,
            ),
        )

    def search_with_timeout(self, query: IndexerQuery, _timeout: float) -> tuple[Release, ...]:
        return self.search(query)


class FeedPipelineIndexer:
    """An RSS-capable indexer whose recent releases are its ``feed`` titles.

    ``feed`` lists release titles separated by ``|``; ``broken`` refuses the
    read, echoing a credentialed URL as HTTP libraries do. It never answers a
    search, so a pass that searched instead of judging the feed grabs nothing.
    """

    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._endpoint = configuration["endpoint"]
        self._feed = configuration.get("feed", "")

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "feed indexer ready")

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        raise RuntimeError(f"feed indexer was searched for {query.query!r}")

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
        del timeout
        if self._feed == "broken":
            raise PermissionError(f"HTTP Error 401: Unauthorized for {self._endpoint}/api?apikey=k")
        titles = [title for title in self._feed.split("|") if title]
        return tuple(
            Release(
                title,
                f"{self._endpoint}/t/{index}.torrent",
                size=700,
                seeders=10,
                protocol="torrent",
            )
            for index, title in enumerate(titles[: request.limit])
        )


class PipelineDownloadClient:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._directory = Path(configuration["directory"])

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "pipeline download client ready")

    def add(self, request: DownloadRequest) -> DownloadHandle:
        identity = sha1(request.release.title.encode()).hexdigest()
        path = self._directory / f"{request.release.title}.mkv"
        self._directory.mkdir(parents=True, exist_ok=True)
        # A fresh file per transfer, with bytes no other transfer has: a real
        # client writes a new download rather than rewriting one in place, and
        # rewriting in place would edit an already-imported hard link under the
        # library — which would let an import that placed nothing still look
        # like it had worked.
        path.unlink(missing_ok=True)
        path.write_bytes(self._payload(request.release.title))
        # The transfer index lives beside the payload rather than in this
        # adapter, so it survives the host process the way a real client's own
        # state does.
        self._record(identity).write_text(str(path))
        return DownloadHandle(identity)

    def add_with_timeout(self, request: DownloadRequest, _timeout: float) -> DownloadHandle:
        return self.add(request)

    def status(self, handle: DownloadHandle) -> DownloadStatus:
        record = self._record(handle.id)
        if not record.is_file():
            return DownloadStatus(handle, DownloadState.FAILED, "transfer is unknown", missing=True)
        stalled = self._directory / f"{handle.id}.stalled"
        if stalled.is_file():
            # A test marks a transfer as having no sources, as a client would.
            return DownloadStatus(
                handle, DownloadState.DOWNLOADING, stalled.read_text(), stalled=True
            )
        # A test marks a transfer as still seeding, as a client would until its limit.
        seeding = (self._directory / f"{handle.id}.seeding").is_file()
        return DownloadStatus(
            handle,
            DownloadState.COMPLETED,
            "complete",
            # One file per line; an empty index is a job whose files are not visible.
            tuple(record.read_text().splitlines()),
            seed_goal_met=not seeding,
        )

    def inspect(self, handle: DownloadHandle) -> DownloadStatus:
        """The status, with the transfer's own and its files' names where a test states them."""

        names = self._directory / f"{handle.id}.names"
        name = self._directory / f"{handle.id}.named"
        return replace(
            self.status(handle),
            telemetry=DownloadTelemetry(
                name=name.read_text() if name.is_file() else None,
                file_names=tuple(names.read_text().splitlines()) if names.is_file() else (),
            ),
        )

    def transfers(self) -> tuple[DownloadStatus, ...]:
        """Every transfer this directory holds, which stands in for a category."""

        return tuple(
            self.status(DownloadHandle(record.stem))
            for record in sorted(self._directory.glob("*.transfer"))
        )

    def remove(self, handle: DownloadHandle, *, delete_data: bool) -> None:
        record = self._record(handle.id)
        if not record.is_file():
            return
        if delete_data:
            for path in record.read_text().splitlines():
                Path(path).unlink(missing_ok=True)
        record.unlink()

    def _record(self, identity: str) -> Path:
        return self._directory / f"{identity}.transfer"

    def _payload(self, title: str) -> bytes:
        """Bytes unique to this transfer, including a re-download of one title.

        The counter lives beside the payloads rather than on the adapter, for
        the reason the transfer index does: the adapter is rebuilt per call.
        """

        ledger = self._directory / "served.count"
        served = int(ledger.read_text()) + 1 if ledger.is_file() else 1
        ledger.write_text(str(served))
        return f"solarr controlled transfer payload {served} for {title}".encode()


indexer_definition = IndexerDefinition(
    PluginManifest(
        "example.pipeline.indexer",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search"}),
        (
            ConfigField("endpoint"),
            ConfigField("protocol", False),
            ConfigField("catalog", False),
            ConfigField("minimum_seeders", False),
            ConfigField("timeout", False, answer_timeout=True),
        ),
        kind=INDEXER_KIND,
    ),
    PipelineIndexer,
)

feed_indexer_definition = IndexerDefinition(
    PluginManifest(
        "example.pipeline.feed",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "rss"}),
        (
            ConfigField("endpoint"),
            ConfigField("feed", False),
            ConfigField("timeout", False, answer_timeout=True),
        ),
        kind=INDEXER_KIND,
    ),
    FeedPipelineIndexer,
)

download_client_definition = DownloadClientDefinition(
    PluginManifest(
        "example.pipeline.client",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "download", "torrent"}),
        (ConfigField("directory"),),
        kind=DOWNLOAD_CLIENT_KIND,
    ),
    PipelineDownloadClient,
)
