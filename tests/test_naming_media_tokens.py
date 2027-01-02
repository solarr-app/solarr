"""The ``{MediaInfo ...}`` naming tokens (ADR-0050 Decision 10).

Each rendered case pins Sonarr or Radarr ``develop``'s ``AddMediaInfoTokens``
and ``GetLanguagesToken``. Names are read the way upstream reads them: from the
file being imported before the host write, and from the stored reading when a
recorded file is organized.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, cast, override

import pytest
from fastapi.testclient import TestClient

from solarr.host import WriteCoordinator
from solarr.library.media_analysis import MediaAnalysisService, MediaAnalysisSettings
from solarr.media import (
    TV_NAMING,
    EpisodeRecord,
    FileFacts,
    LibraryTarget,
    MediaItem,
    TvModule,
    TvRecord,
)
from solarr.media._naming import check_template, media_values, render_template, states_media
from solarr.media.info import (
    FFPROBE_ENVIRONMENT,
    MEDIA_INFO_REVISION,
    AudioTrack,
    MediaFacts,
    SubtitleTrack,
    UnreadableVideo,
    VideoTrack,
    read_probe,
)
from solarr.media.movie import MOVIE_FILE, MovieEdition, MovieModule, MovieRecord
from solarr.queue import AcquisitionState
from solarr.storage.database import create_library_engine
from solarr.storage.files import ItemFileStore
from solarr.storage.media_info import MediaInfoReading, MediaInfoStore
from solarr_parser import InterpretationShape

from .test_acquisition import Pipeline, Seams
from .test_file_organization_safety import HEADERS, TARGET, SafetyHost
from .test_pack_import import _PACK, _complete, _episodes, _grab, _pipeline, _season

_SHOW = LibraryTarget("tv", "black-clover")
_EPISODE = MediaItem(_SHOW, "s02e01")
_MOVIE = LibraryTarget("movie", "heist")

#: TRaSH's anime format, and the real name Sonarr gave a file with it.
_ANIME_FORMAT = (
    "{Series TitleYear} - S{season:00}E{episode:00} - {absolute:000} - {Episode CleanTitle} "
    "[{Custom Formats }{Quality Full}]{[MediaInfo VideoDynamicRangeType]}"
    "[{MediaInfo VideoBitDepth}bit]{[MediaInfo VideoCodec]}"
    "[{Mediainfo AudioCodec} { Mediainfo AudioChannels}]{MediaInfo AudioLanguages}"
    "{-Release Group}"
)
_SONARR_NAME = (
    "Black Clover (2017) - S02E01 - 171 - The Battle Begins "
    "[CR WEBDL-1080p][8bit][AVC][AAC 2.0][JA]-Erai-raws"
)
_ANIME_FILE = MediaFacts(
    "matroska",
    1420.0,
    VideoTrack("h264", bit_depth=8),
    (AudioTrack("aac", channels=2, channel_layout="stereo", language="jpn"),),
)


def _anime(file: FileFacts) -> str:
    record = TvRecord(
        _SHOW,
        "Black Clover",
        (),
        (EpisodeRecord(_EPISODE, 2, 1, absolute_numbers=(171,), title="The Battle Begins"),),
        preferred_shape=InterpretationShape.ABSOLUTE_EPISODE,
        year=2017,
    )
    module = TvModule("tv", (record,), {"anime_episode": _ANIME_FORMAT})
    return PurePosixPath(module.import_layout((_EPISODE,), file)).name


def _render(template: str, facts: MediaFacts | None, *, title: str = "") -> str:
    file = FileFacts("WEBDL-1080p", release_title=title, media=facts)
    return render_template(template, media_values(file, names_vvc=True))


def test_trashs_anime_format_names_a_file_as_sonarr_did() -> None:
    file = FileFacts(
        "WEBDL-1080p",
        release_title="Black.Clover.S02E01.1080p.WEB.AVC-Erai-raws",
        release_group="Erai-raws",
        custom_formats=("CR",),
        media=_ANIME_FILE,
    )

    assert _anime(file) == _SONARR_NAME


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("{MediaInfo Video}", "x265"),
        ("{MediaInfo VideoCodec}", "x265"),
        ("{MediaInfo VideoBitDepth}", "10"),
        ("{MediaInfo Audio}", "DTS-HD MA"),
        ("{MediaInfo AudioCodec}", "DTS-HD MA"),
        ("{MediaInfo AudioChannels}", "7.1"),
        ("{MediaInfo Simple}", "x265 DTS-HD MA"),
        ("{MediaInfo VideoDynamicRange}", "HDR"),
        ("{MediaInfo VideoDynamicRangeType}", "DV HDR10"),
        ("{MediaInfo AudioLanguages}", "[EN+JA]"),
        ("{MediaInfo AudioLanguagesAll}", "[EN+JA]"),
        ("{MediaInfo SubtitleLanguages}", "[DE+EN]"),
        ("{MediaInfo SubtitleLanguagesAll}", "[DE+EN]"),
        ("{MediaInfo Full}", "x265 DTS-HD MA[EN+JA] [DE+EN]"),
    ],
)
def test_each_token_says_what_upstream_says(token: str, expected: str) -> None:
    facts = MediaFacts(
        "matroska",
        7200.0,
        VideoTrack("hevc", "x265", bit_depth=10, hdr="dolby-vision-hdr10"),
        (
            AudioTrack(
                "dts", profile="DTS-HD MA", channels=8, channel_layout="7.1", language="eng"
            ),
            AudioTrack("dts", language="jpn"),
            # Upstream states nothing for a stream it cannot name, and one language once.
            AudioTrack("aac", language="und"),
            AudioTrack("aac", language=""),
            AudioTrack("aac", language="eng"),
        ),
        (SubtitleTrack("subrip", "ger"), SubtitleTrack("subrip", "eng")),
    )

    assert _render(token, facts) == expected


@pytest.mark.parametrize(
    ("template", "languages", "expected"),
    [
        # An English-only file says nothing, unless the All token asks.
        ("{MediaInfo AudioLanguages}", ("eng",), ""),
        ("{MediaInfo AudioLanguagesAll}", ("eng",), "[EN]"),
        # Bibliographic codes and upstream's Swiss German mapping.
        ("{MediaInfo AudioLanguages}", ("fre", "gsw"), "[FR+DE]"),
        # Upstream's other bibliographic codes, by either spelling.
        ("{MediaInfo AudioLanguages}", ("wel", "hye"), "[CY+HY]"),
        # A language no table knows stays as the file states it.
        ("{MediaInfo AudioLanguages}", ("xyz",), "[xyz]"),
        # The filter keeps its own order, and excludes with a leading dash.
        ("{MediaInfo AudioLanguages:JA+EN}", ("eng", "jpn", "fre"), "[JA+EN]"),
        ("{MediaInfo AudioLanguages:-EN}", ("eng", "jpn"), "[JA]"),
        # A trailing plus marks that something was left out.
        ("{MediaInfo AudioLanguages:JA+}", ("eng", "jpn"), "[JA+--]"),
        ("{MediaInfo AudioLanguages:JA+}", ("jpn",), "[JA]"),
        ("{MediaInfo AudioLanguages:DE}", ("eng", "jpn"), ""),
    ],
)
def test_the_language_tokens_follow_upstreams_rules(
    template: str, languages: tuple[str, ...], expected: str
) -> None:
    facts = MediaFacts(
        "matroska",
        1.0,
        VideoTrack("h264"),
        tuple(AudioTrack("aac", language=language) for language in languages),
    )

    assert _render(template, facts) == expected


def test_audio_only_container_language_feeds_mediainfo_audio_language_tokens() -> None:
    german = read_probe(
        {
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "tags": {"LANGUAGE": "German"}},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "tags": {"language": "und"},
                }
            ],
        }
    )
    english = read_probe(
        {
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "tags": {"LANGUAGE": "English"}},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "tags": {"language": "und"},
                }
            ],
        }
    )

    assert _render("{MediaInfo AudioLanguages}", german) == "[DE]"
    assert _render("{MediaInfo AudioLanguagesAll}", german) == "[DE]"
    assert _render("{MediaInfo AudioLanguages}", english) == ""
    assert _render("{MediaInfo AudioLanguagesAll}", english) == "[EN]"


def test_the_video_codec_follows_the_release_title_when_the_stream_does_not_say() -> None:
    facts = MediaFacts("matroska", 1.0, VideoTrack("h264"))

    assert _render("{MediaInfo VideoCodec}", facts, title="Show.S01E01.x264-GRP") == "x264"
    assert _render("{MediaInfo VideoCodec}", facts, title="Show.S01E01.AVC-GRP") == "AVC"
    assert _render("{MediaInfo VideoCodec}", facts, title="Show.S01E01-GRP") == "h264"


def test_an_unread_file_renders_nothing_the_way_upstream_does() -> None:
    assert _render("{MediaInfo VideoCodec}", None) == ""
    assert _render("A {[MediaInfo VideoCodec]} B", None) == "A B"
    # Literal text around a token is the template's own, as upstream's.
    assert _render("[{MediaInfo VideoBitDepth}bit]", None) == "[bit]"


def _movie(
    file: FileFacts, template: str = "{Movie Title} {MediaInfo 3D} {MediaInfo VideoCodec}"
) -> str:
    item = MediaItem(_MOVIE, "default")
    record = MovieRecord(_MOVIE, "Heist", (), 2010, (MovieEdition(item, is_default=True),))
    module = MovieModule("movie", (record,), {MOVIE_FILE: template})
    return PurePosixPath(module.import_layout((item,), file)).name


def test_only_a_movie_says_3d_and_only_a_series_names_vvc() -> None:
    stereo = MediaFacts("matroska", 1.0, VideoTrack("vvc", stereo=True))
    file = FileFacts("Bluray-1080p", release_title="Heist.2010", media=stereo)

    # Radarr's formatter has no VVC, so it names the stream's own codec.
    assert _movie(file) == "Heist 3D vvc"
    assert _render("{MediaInfo VideoCodec}", stereo) == "h266"


def test_a_probe_states_a_stereo_stream() -> None:
    document: dict[str, object] = {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "tags": {"stereo_mode": "left_right"}}
        ],
    }

    video = read_probe(document).video
    assert video is not None
    assert video.stereo is True


def test_only_the_language_tokens_take_a_filter() -> None:
    tokens = next(field for field in TV_NAMING.fields if field.key == "standard_episode").tokens

    check_template("{MediaInfo AudioLanguages:EN+JA}", tokens)
    with pytest.raises(ValueError, match="unsupported format"):
        check_template("{MediaInfo VideoCodec:EN}", tokens)


def test_a_name_that_says_nothing_of_the_file_needs_no_reading() -> None:
    def states(template: str) -> bool:
        return states_media(lambda file: _movie(file, template), FileFacts("Bluray-1080p"))

    assert states("{Movie Title} ({Release Year})") is False
    assert states("{Movie Title} {MediaInfo VideoCodec}") is True
    # Even a filter that would choose nothing from a particular file.
    assert states("{Movie Title} {MediaInfo AudioLanguages:DE}") is True
    assert states("{Movie Title} {MediaInfo 3D}") is True


# -- imports read the file, outside the host write -------------------------


class _ObservedWrites(WriteCoordinator):
    """Knows whether the host write is held, so a source read inside it can be refused."""

    def __init__(self) -> None:
        super().__init__()
        self.held = False

    @override
    def run[ResultT](self, operation: Callable[[], ResultT]) -> ResultT:
        def inside() -> ResultT:
            self.held = True
            try:
                return operation()
            finally:
                self.held = False

        return super().run(inside)


def _reading_pipeline(
    tmp_path: Path,
    read: Callable[[Path], MediaFacts | None],
    *,
    template: str | None = None,
    title: str = _PACK,
) -> tuple[Pipeline, list[Path]]:
    """A pipeline naming episodes by ``template``, recording each source it reads."""

    writes = _ObservedWrites()
    reads: list[Path] = []

    def reading(path: Path) -> MediaFacts | None:
        assert not writes.held, "ffprobe ran inside the host write"
        reads.append(path)
        return read(path)

    pipeline, _events = _pipeline(
        tmp_path,
        title,
        seams=Seams(
            read_source=reading,
            writes=writes,
            tv_naming=None if template is None else {"standard_episode": template},
        ),
    )
    return pipeline, reads


_PACK_TEMPLATE = "{Series Title} - S{season:00}E{episode:00} {MediaInfo VideoBitDepth}bit"


def test_each_video_of_a_pack_is_named_from_its_own_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def depth(path: Path) -> MediaFacts:
        return MediaFacts(
            "matroska", 1.0, VideoTrack("h264", bit_depth=10 if "S01E01" in path.name else 8)
        )

    pipeline, reads = _reading_pipeline(tmp_path, depth, template=_PACK_TEMPLATE)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.message == "import complete"
    assert len(reads) == 10
    season = _season(pipeline)
    assert (season / "Pack Show - S01E01 10bit.mkv").is_file()
    assert (season / "Pack Show - S01E02 8bit.mkv").is_file()


def test_a_single_file_import_reads_only_the_video_it_places(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, reads = _reading_pipeline(
        tmp_path,
        lambda _path: MediaFacts("matroska", 1.0, VideoTrack("h264", bit_depth=10)),
        template=_PACK_TEMPLATE,
        title="Pack.Show.S01E05.1080p.BluRay.x264-GRP",
    )
    record = _grab(pipeline, ("s01e05",))
    name = "Pack.Show.S01E05.1080p.BluRay.x264-GRP.mkv"
    _complete(pipeline, monkeypatch, {name: 4096}, "Pack.Show.S01E05")

    imported = pipeline.imports.import_completed(record.id)

    assert [path.name for path in reads] == [name]
    assert imported.files == (str(_season(pipeline) / "Pack Show - S01E05 10bit.mkv"),)


def test_a_file_is_read_whatever_its_name_says_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reading also tells whether it is a video at all (ADR-0070)."""

    pipeline, reads = _reading_pipeline(tmp_path, lambda _path: None)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.message == "import complete"
    assert len(reads) == 10


def test_a_file_with_no_reading_still_imports_with_its_tokens_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _reads = _reading_pipeline(
        tmp_path,
        lambda _path: None,
        template="{Series Title} - S{season:00}E{episode:00} {MediaInfo VideoCodec}",
    )
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.message == "import complete"
    assert (_season(pipeline) / "Pack Show - S01E01.mkv").is_file()


def test_a_slow_pack_stops_reading_when_the_budget_is_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, reads = _reading_pipeline(tmp_path, lambda _path: None, template=_PACK_TEMPLATE)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    monkeypatch.setattr("solarr.imports.placement.SOURCE_READ_BUDGET", 0.0)

    imported = pipeline.imports.import_completed(record.id)

    assert reads == []
    assert imported.message == "import complete"


def test_a_shutdown_mid_read_leaves_the_transfer_grabbed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stopped(_path: Path) -> MediaFacts | None:
        raise InterruptedError("file analysis stopped")

    pipeline, _reads = _reading_pipeline(tmp_path, stopped, template=_PACK_TEMPLATE)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    with pytest.raises(InterruptedError):
        pipeline.imports.import_completed(record.id)

    assert pipeline.service.get(record.id).state is AcquisitionState.GRABBED
    assert not _season(pipeline).exists()


def test_a_pack_with_one_readable_video_names_only_that_video_from_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def one(path: Path) -> MediaFacts | None:
        return (
            MediaFacts("matroska", 1.0, VideoTrack("h264", bit_depth=10))
            if "S01E03" in path.name
            else None
        )

    pipeline, _reads = _reading_pipeline(tmp_path, one, template=_PACK_TEMPLATE)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    pipeline.imports.import_completed(record.id)

    season = _season(pipeline)
    assert (season / "Pack Show - S01E03 10bit.mkv").is_file()
    assert (season / "Pack Show - S01E02 bit.mkv").is_file()


# -- the service's source read ---------------------------------------------


class _Readings:
    def __init__(self) -> None:
        self.stored: dict[str, MediaInfoReading] = {}

    def get_many(self, paths: Iterable[str]) -> dict[str, MediaInfoReading]:
        return {path: self.stored[path] for path in paths if path in self.stored}

    def index(self) -> dict[str, MediaInfoReading]:
        return self.stored

    def save(self, reading: MediaInfoReading) -> None:
        self.stored[reading.path] = reading

    def forget(self, paths: Iterable[str]) -> int:
        return len(tuple(paths)) * 0


class _Settings:
    def __init__(self, enabled: bool = True) -> None:
        self.value = "true" if enabled else "false"

    def get(self, key: str) -> str | None:
        return self.value if key else None

    def set(self, key: str, value: str) -> None:
        self.value = value if key else self.value


class _Reader:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.reads = 0

    def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
        assert path.suffix == ".mkv"
        self.reads += 1
        if self.error is not None:
            raise self.error
        return _ANIME_FILE


def _analysis(
    reader: _Reader, *, enabled: bool = True, ffprobe: str | None = "ffprobe"
) -> tuple[MediaAnalysisService, _Readings]:
    readings = _Readings()
    return (
        MediaAnalysisService(
            readings,
            lambda: (),
            lambda _target, _keys: (),
            MediaAnalysisSettings(_Settings(enabled)),
            ffprobe=lambda: ffprobe,
            reader=lambda _executable: reader,
        ),
        readings,
    )


def test_a_source_read_answers_the_facts_and_stores_nothing(tmp_path: Path) -> None:
    reader = _Reader()
    service, readings = _analysis(reader)

    assert service.read_source(tmp_path / "a.mkv") == _ANIME_FILE
    assert readings.stored == {}


@pytest.mark.parametrize(
    ("reader", "enabled", "ffprobe", "name", "reads"),
    [
        (_Reader(), False, "ffprobe", "a.mkv", 0),
        (_Reader(), True, None, "a.mkv", 0),
        (_Reader(), True, "ffprobe", "a.iso", 0),
        (_Reader(ValueError("bad file")), True, "ffprobe", "a.mkv", 1),
    ],
    ids=["analysis off", "no ffprobe", "disc image", "unreadable"],
)
def test_a_source_read_answers_nothing_when_no_reading_can_come(
    tmp_path: Path, reader: _Reader, enabled: bool, ffprobe: str | None, name: str, reads: int
) -> None:
    reader.reads = 0
    service, _readings = _analysis(reader, enabled=enabled, ffprobe=ffprobe)

    assert service.read_source(tmp_path / name) is None
    assert reader.reads == reads


def _stored(path: Path, facts: MediaFacts) -> MediaInfoReading:
    status = os.stat(path)
    return MediaInfoReading(
        str(path),
        status.st_size,
        status.st_mtime_ns,
        MEDIA_INFO_REVISION,
        datetime.now(UTC),
        facts.to_json(),
        None,
    )


def test_a_source_that_is_no_video_is_not_merely_unread(tmp_path: Path) -> None:
    service, _readings = _analysis(_Reader(UnreadableVideo("Invalid data")))

    with pytest.raises(UnreadableVideo):
        service.read_source(tmp_path / "a.mkv")


def test_a_shutdown_is_not_an_unreadable_file(tmp_path: Path) -> None:
    service, _readings = _analysis(_Reader(InterruptedError("file analysis stopped")))

    with pytest.raises(InterruptedError):
        service.read_source(tmp_path / "a.mkv")


def test_an_older_reading_is_served_while_the_file_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "a.mkv"
    path.write_bytes(b"video")
    reader = _Reader()
    service, readings = _analysis(reader)
    older = json.loads(_ANIME_FILE.to_json())
    del older["video"]["stereo"]
    readings.save(replace(_stored(path, _ANIME_FILE), revision=1, facts_json=json.dumps(older)))

    assert service.stored_facts(str(path)) == _ANIME_FILE
    assert service.states((str(path),))[str(path)][0] == "analysed"
    assert service.awaits_reading(str(path)) is False

    assert service.analyse(str(path)) is True
    assert reader.reads == 1
    assert readings.stored[str(path)].revision == MEDIA_INFO_REVISION


def test_stored_facts_describe_the_file_on_disk_or_nothing(tmp_path: Path) -> None:
    path = tmp_path / "a.mkv"
    path.write_bytes(b"video")
    service, readings = _analysis(_Reader())

    assert service.stored_facts(str(path)) is None
    assert service.awaits_reading(str(path)) is True

    readings.save(_stored(path, _ANIME_FILE))
    assert service.stored_facts(str(path)) == _ANIME_FILE
    assert service.awaits_reading(str(path)) is False

    path.write_bytes(b"a replaced video")
    assert service.stored_facts(str(path)) is None
    assert service.awaits_reading(str(path)) is True


# -- through the host: a stand-in ffprobe, the API, the stored reading -----


def _fake_ffprobe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, codec: str = "h264") -> None:
    script = tmp_path / "fake-ffprobe"
    script.write_text(
        "#!/bin/sh\n"
        "cat <<'JSON'\n"
        + json.dumps(
            {
                "format": {"format_name": "matroska"},
                "streams": [
                    {
                        "index": 0,
                        "codec_type": "video",
                        "codec_name": codec,
                        "pix_fmt": "yuv420p10le",
                    },
                    {
                        "index": 1,
                        "codec_type": "audio",
                        "codec_name": "aac",
                        "channels": 2,
                        "channel_layout": "stereo",
                        "tags": {"language": "jpn"},
                    },
                ],
            }
        )
        + "\nJSON\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(script))


def _organize_host(tmp_path: Path) -> SafetyHost:
    return SafetyHost.create(tmp_path)


def _record(host: SafetyHost, quality: str = "bluray-1080p") -> None:
    engine = create_library_engine(host.database)
    try:
        files = ItemFileStore(engine)
        for existing in files.list(TARGET):
            files.record(replace(existing, quality=quality))
    finally:
        engine.dispose()


def _save_naming(client: TestClient, template: str) -> None:
    saved = client.put(
        "/api/v1/naming/tv", headers=HEADERS, json={"values": {"standard_episode": template}}
    )
    assert saved.status_code == 200, saved.text


def _preview_entry(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": TARGET.owner, "key": TARGET.key}},
    )
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json()["entries"][0])


def _analyse(host: SafetyHost) -> None:
    engine = create_library_engine(host.database)
    try:
        status = host.source.stat()
        MediaInfoStore(engine).save(
            MediaInfoReading(
                str(host.source),
                status.st_size,
                status.st_mtime_ns,
                MEDIA_INFO_REVISION,
                datetime.now(UTC),
                MediaFacts("matroska", 1.0, VideoTrack("h264", bit_depth=10)).to_json(),
                None,
            )
        )
    finally:
        engine.dispose()


_ORGANIZE_TEMPLATE = "{Series Title} - S{season:00}E{episode:00} {MediaInfo VideoBitDepth}bit"


def test_organize_names_a_file_from_its_stored_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_ffprobe(tmp_path, monkeypatch)
    host = _organize_host(tmp_path)
    with host.start() as client:
        host.seed(client)
        _record(host)
        _save_naming(client, _ORGANIZE_TEMPLATE)
        _analyse(host)

        entry = _preview_entry(client)

    assert entry["status"] == "ready", entry
    assert entry["destination"].endswith(" 10bit.mkv")


def test_organize_waits_for_a_reading_rather_than_strip_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_ffprobe(tmp_path, monkeypatch)
    host = _organize_host(tmp_path)
    with host.start() as client:
        host.seed(client)
        _record(host)
        _save_naming(client, _ORGANIZE_TEMPLATE)

        entry = _preview_entry(client)

    assert entry["status"] == "blocked", entry
    assert "file analysis has not read this file" in entry["message"]


def test_organize_with_no_ffprobe_renders_empty_as_upstream_rather_than_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(tmp_path / "no-such-ffprobe"))
    host = _organize_host(tmp_path)
    with host.start() as client:
        host.seed(client)
        _record(host)
        _save_naming(client, "{Series Title} - S{season:00}E{episode:00} {MediaInfo VideoCodec}")

        entry = _preview_entry(client)

    assert entry["status"] == "ready", entry
    assert entry["destination"].endswith("Show Name - S01E01E02.mkv")


def test_organize_with_no_media_tokens_is_never_blocked_by_a_pending_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_ffprobe(tmp_path, monkeypatch)
    host = _organize_host(tmp_path)
    with host.start() as client:
        host.seed(client)
        _record(host)

        entry = _preview_entry(client)

    assert entry["status"] == "ready", entry
