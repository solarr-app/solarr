"""Probed media facts (ADR-0070).

Upstream (Sonarr/Radarr ``develop``, MediaFiles/MediaInfo): ``VideoFileInfoReader``
reads ffprobe's streams, ``GetHdrFormat`` names the HDR format, and
``MediaInfoFormatter`` with ``MediaInfoResourceMapper`` shape the compat
``mediaInfo`` object.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import cast, override

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.compat.media_info import audio_codec, media_info_resource, video_codec
from solarr.files.records import ItemFile, ItemFilePart
from solarr.library.media_analysis import MediaAnalysisService, MediaAnalysisSettings
from solarr.media import LibraryTarget
from solarr.media.info import (
    FFPROBE_ENVIRONMENT,
    MEDIA_INFO_REVISION,
    PROBE_TIMEOUT,
    AudioTrack,
    FfprobeReader,
    MediaFacts,
    SubtitleTrack,
    UnreadableVideo,
    VideoTrack,
    find_ffprobe,
    hdr_format,
    needs_frame,
    primary_video,
    read_probe,
)
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.media_info import MediaInfoReading, MediaInfoStore
from solarr.system.scheduler import StopSignal

from .test_file_organization_safety import HEADERS
from .test_manual_import import SERIES, Host


def _stream(index: int, kind: str, **fields: object) -> dict[str, object]:
    return {"index": index, "codec_type": kind, **fields}


_DOCUMENT: dict[str, object] = {
    "format": {"format_name": "matroska,webm", "duration": "2700.5"},
    "streams": [
        # Cover art first, as muxers put it; upstream skips it.
        _stream(0, "video", codec_name="mjpeg", width=600, height=900),
        _stream(
            1,
            "video",
            codec_name="hevc",
            codec_tag_string="[0][0][0][0]",
            profile="Main 10",
            width=3840,
            height=2160,
            pix_fmt="yuv420p10le",
            r_frame_rate="24000/1001",
            field_order="progressive",
            color_primaries="bt2020",
            color_transfer="smpte2084",
            tags={"BPS": "15000000", "DURATION": "00:45:00.250000000"},
            side_data_list=[{"side_data_type": "Mastering display metadata"}],
        ),
        _stream(
            2,
            "audio",
            codec_name="eac3",
            profile="Dolby Digital Plus + Dolby Atmos",
            channels=6,
            channel_layout="5.1(side)",
            tags={"language": "eng", "BPS": "768000"},
        ),
        _stream(3, "audio", codec_name="aac", channels=2, channel_layout="stereo"),
        _stream(
            4,
            "subtitle",
            codec_name="subrip",
            tags={"language": "spa", "title": "Forced"},
            disposition={"forced": 1, "hearing_impaired": 0},
        ),
        # No language: upstream keeps no subtitle stream that states none.
        _stream(5, "subtitle", codec_name="hdmv_pgs_subtitle"),
    ],
}


def test_the_reader_keeps_what_upstreams_reader_keeps() -> None:
    facts = read_probe(_DOCUMENT)

    assert facts.container == "matroska,webm"
    assert facts.duration_seconds == pytest.approx(2700.25)
    assert facts.video == VideoTrack(
        "hevc",
        "[0][0][0][0]",
        "Main 10",
        3840,
        2160,
        10,
        24000 / 1001,
        15000000,
        "Progressive",
        "hdr10",
    )
    assert [(track.codec, track.language, track.bitrate) for track in facts.audio] == [
        ("eac3", "eng", 768000),
        ("aac", "", 0),
    ]
    assert [(track.language, track.title, track.forced) for track in facts.subtitles] == [
        ("spa", "Forced", True)
    ]
    assert MediaFacts.from_json(facts.to_json()) == facts


@pytest.mark.parametrize(
    "depth,primaries,transfer,side_data,expected",
    [
        (8, "bt2020", "smpte2084", [], "none"),
        (10, "bt709", "bt709", [], "none"),
        (10, "bt2020", "arib-std-b67", [], "hlg10"),
        (10, "bt2020", "smpte2084", [], "pq10"),
        (10, "bt2020", "smpte2084", ["Content light level metadata"], "hdr10"),
        (
            10,
            "bt2020",
            "smpte2084",
            ["HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"],
            "hdr10-plus",
        ),
        (10, "bt709", "bt709", ["DOVI configuration record"], "dolby-vision"),
    ],
)
def test_hdr_formats_follow_upstreams_rules(
    depth: int, primaries: str, transfer: str, side_data: list[str], expected: str
) -> None:
    entries = [{"side_data_type": name} for name in side_data]
    assert hdr_format(depth, primaries, transfer, entries) == expected


@pytest.mark.parametrize(
    "compatibility,plus,expected",
    [
        (1, False, "dolby-vision-hdr10"),
        (6, True, "dolby-vision-hdr10-plus"),
        (2, False, "dolby-vision-sdr"),
        (4, False, "dolby-vision-hlg"),
        (0, False, "dolby-vision"),
    ],
)
def test_dolby_vision_is_named_by_its_compatibility_id(
    compatibility: int, plus: bool, expected: str
) -> None:
    entries: list[dict[str, object]] = [
        {
            "side_data_type": "DOVI configuration record",
            "dv_bl_signal_compatibility_id": compatibility,
        }
    ]
    if plus:
        entries.append({"side_data_type": "HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"})
    assert hdr_format(10, "bt2020", "smpte2084", entries) == expected


def _cover(index: int, codec: str = "mjpeg") -> dict[str, object]:
    return _stream(index, "video", codec_name=codec, disposition={"attached_pic": 1})


@pytest.mark.parametrize("codec", ["mjpeg", "png", "bmp"])
def test_primary_video_ignores_lone_attached_pic_cover_art_stream(codec: str) -> None:
    document: dict[str, object] = {
        "streams": [_stream(0, "audio", codec_name="aac", duration="60"), _cover(1, codec)]
    }

    facts = read_probe(document)

    assert primary_video(document) is None
    assert facts.video is None
    assert facts.duration_seconds == 60


def test_primary_video_keeps_genuine_mjpeg_video_with_attached_pic_zero() -> None:
    footage = _stream(0, "video", codec_name="mjpeg", disposition={"attached_pic": 0})

    assert primary_video({"streams": [footage]}) == footage
    # A cover beside it does not send the choice to the codec fallback.
    assert primary_video({"streams": [footage, _cover(1, "png")]}) == footage


def test_a_frame_is_read_from_the_video_counted_among_all_video_streams() -> None:
    """``v:N`` in ffprobe counts cover art too."""

    footage = _stream(1, "video", codec_name="hevc", color_transfer="smpte2084")

    assert needs_frame({"streams": [_cover(0), footage]}) == 1


def _tagged(
    container: dict[str, object], *streams: dict[str, object]
) -> tuple[tuple[str, str], ...]:
    audio = [
        _stream(index, "audio", codec_name="opus", tags=tags) for index, tags in enumerate(streams)
    ]
    # Ogg and Opus files are both this container.
    return read_probe({"format": {"format_name": "ogg", "tags": container}, "streams": audio}).tags


def test_read_probe_extracts_bounded_audio_tags_and_from_stored_reads_legacy_revision_2() -> None:
    names = (
        "title", "artist", "album", "album_artist", "composer", "genre", "date",
        "disc", "track", "asin", "isbn", "publisher", "comment",
    )  # fmt: skip
    listed: dict[str, object] = {name: f"the {name}" for name in names}
    facts = read_probe(
        {
            "format": {"tags": listed | {"encoder": "Lavf", "major_brand": "M4A "}},
            "streams": [_stream(0, "audio", codec_name="aac")],
        }
    )

    assert facts.tags == tuple((name, f"the {name}") for name in names)
    assert MediaFacts.from_json(facts.to_json()) == facts
    assert MediaFacts.from_stored(facts.to_json()) == facts
    legacy = json.loads(facts.to_json())
    del legacy["tags"]
    stored = MediaFacts.from_stored(json.dumps(legacy))
    assert stored is not None and stored.tags == ()
    assert MEDIA_INFO_REVISION == 3


@pytest.mark.parametrize(
    "tags",
    [
        {"tracktotal": "40", "disctotal": "2"},
        {"TOTALTRACKS": "40", "TotalDiscs": "2"},
        {"track_total": "40", "disc_total": "2"},
    ],
)
def test_totals_are_read_by_the_probe(tags: dict[str, object]) -> None:
    assert _tagged(tags) == (("track_total", "40"), ("disc_total", "2"))


def test_tag_keys_match_in_any_case_and_the_container_wins_over_the_first_audio_stream() -> None:
    assert _tagged(
        {"ALBUM": "Container", "Title": " ", "ASIN": "B00X"},
        # Ogg and Opus tag the stream, not the container.
        {"album": "Stream", "title": "Chapter 1", "ARTIST": "Author"},
        {"genre": "Second stream"},
    ) == (("title", "Chapter 1"), ("artist", "Author"), ("album", "Container"), ("asin", "B00X"))


def test_an_ogg_file_with_cover_art_keeps_its_stream_tags() -> None:
    stream = _stream(0, "audio", codec_name="opus", tags={"title": "Chapter 1"})
    document: dict[str, object] = {
        "format": {"format_name": "ogg"},
        "streams": [stream, _cover(1)],
    }

    assert read_probe(document).tags == (("title", "Chapter 1"),)


@pytest.mark.parametrize(
    "container,video",
    [("matroska,webm", False), ("matroska,webm", True), ("ogg", True), ("mp3", False)],
)
def test_a_track_name_is_not_the_files_title_outside_an_ogg_audio_file(
    container: str, video: bool
) -> None:
    streams = [_stream(0, "audio", codec_name="dts", tags={"title": "DTS-HD MA 5.1"})]
    if video:
        streams.append(_stream(1, "video", codec_name="theora"))
    document: dict[str, object] = {"format": {"format_name": container}, "streams": streams}

    assert read_probe(document).tags == ()


def test_tag_values_from_an_untrusted_file_are_bounded_and_cleaned() -> None:
    tags = _tagged(
        {
            "title": "a\x00b\nc\x1b\ud800d\u2028e\u2029f",
            "artist": 7,
            "album": ["x"],
            "genre": "\x00\n",
            "comment": "  " + "long " * 100_000,
        }
    )

    assert dict(tags).keys() == {"title", "comment"}
    assert dict(tags)["title"] == "a b c  d e f"
    assert dict(tags)["comment"] == ("long " * 205)[:1024].rstrip()
    # Leading space does not count against the limit.
    assert _tagged({"title": " \n" * 100_000 + "Late"}) == (("title", "Late"),)


@pytest.mark.parametrize("given,allowed", [(None, 300.0), (10.0, 10.0), (900.0, 300.0)])
def test_a_reads_time_limit_never_exceeds_the_readers_own(
    monkeypatch: pytest.MonkeyPatch, given: float | None, allowed: float
) -> None:
    limits: list[float] = []
    now = [100.0]
    monkeypatch.setattr("solarr.media.info.monotonic", lambda: now[0])

    def run(_arguments: Sequence[str], timeout: float) -> str:
        limits.append(timeout)
        now[0] += 4
        return json.dumps(_DOCUMENT)

    reader = FfprobeReader("ffprobe", run=run)
    reader.read(Path("/m/file.mkv"), timeout=given)

    # One budget covers all of a file's probes: the frame read has what is left.
    assert limits == [allowed, allowed - 4]


@pytest.mark.parametrize("remaining", [0.0, -5.0])
def test_a_spent_time_limit_times_out_without_running_ffprobe(remaining: float) -> None:
    def run(_arguments: Sequence[str], _timeout: float) -> str:
        raise AssertionError("ffprobe ran")

    with pytest.raises(subprocess.TimeoutExpired):
        FfprobeReader("ffprobe", run=run).read(Path("/m/file.mkv"), timeout=remaining)


def test_an_import_read_passes_its_time_limit_on(tmp_path: Path) -> None:
    reader = _Reader()
    service, _store = _analysis(tmp_path, [], reader, [datetime.now(UTC)])

    service.read_source(tmp_path / "a.mkv")
    service.read_source(tmp_path / "b.mkv", timeout=12.5)

    assert reader.limits == [None, 12.5]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg and ffprobe")
@pytest.mark.parametrize("name", ["book.mp3", "book.m4b"])
def test_a_real_audio_file_with_cover_art_has_tags_and_no_video(tmp_path: Path, name: str) -> None:
    cover = tmp_path / "cover.jpg"
    book = tmp_path / name
    ffmpeg = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi"]
    subprocess.run(
        [*ffmpeg, "-i", "color=s=64x64", "-frames:v", "1", str(cover)], check=True, timeout=60
    )
    subprocess.run(
        [
            *ffmpeg, "-i", "anullsrc=r=22050:cl=mono:d=0.2", "-i", str(cover),
            "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic",
            "-metadata", "album_artist=Author", "-metadata", "track=3/40", str(book),
        ],
        check=True,
        timeout=60,
    )  # fmt: skip

    facts = FfprobeReader(shutil.which("ffprobe") or "ffprobe").read(book)

    assert facts.video is None
    assert facts.audio
    assert dict(facts.tags) == {"album_artist": "Author", "track": "3/40"}


def test_the_reader_probes_deeper_and_reads_a_frame_as_upstream() -> None:
    calls: list[Sequence[str]] = []
    shallow: dict[str, object] = {
        "format": {},
        "streams": [_stream(0, "audio", codec_name="aac")],
    }

    def run(arguments: Sequence[str], _timeout: float) -> str:
        calls.append(arguments)
        if "-show_frames" in arguments:
            return '{"frames": [{"side_data_list": []}]}'
        return json.dumps(shallow if "50000000" in arguments else _DOCUMENT)

    FfprobeReader("ffprobe", run=run).read(Path("/m/file.mkv"))

    probes = [call[call.index("-probesize") + 1] for call in calls if "-probesize" in call]
    assert probes == ["50000000", "150000000"]
    assert "-show_frames" in calls[2]
    # The frame read addresses the primary video among the video streams.
    assert "v:1" in calls[2]


def test_a_failed_probe_raises_a_value_error() -> None:
    def run(_arguments: Sequence[str], _timeout: float) -> str:
        return "not json"

    with pytest.raises(ValueError, match="no JSON"):
        FfprobeReader("ffprobe", run=run).read(Path("/m/file.mkv"))


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("file.mkv: Invalid data found when processing input", UnreadableVideo),
        ("file.mkv: Input/output error", ValueError),
        ("file.mkv: Permission denied", ValueError),
    ],
)
def test_only_invalid_data_says_the_file_is_no_video(
    tmp_path: Path, said: str, kind: type[Exception]
) -> None:
    video = tmp_path / "file.mkv"
    video.write_bytes(b"zeros")

    def run(_arguments: Sequence[str], _timeout: float) -> str:
        raise ValueError(said)

    with pytest.raises(ValueError, match="file.mkv") as raised:
        FfprobeReader("ffprobe", run=run).read(video)

    assert type(raised.value) is kind


def test_a_file_the_host_cannot_read_either_is_not_called_invalid(tmp_path: Path) -> None:
    """ffprobe can say that of a header the disk failed to give it."""

    def run(_arguments: Sequence[str], _timeout: float) -> str:
        raise ValueError("gone.mkv: Invalid data found when processing input")

    with pytest.raises(FileNotFoundError):
        FfprobeReader("ffprobe", run=run).read(tmp_path / "gone.mkv")


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="needs ffprobe")
def test_ffprobe_finds_no_video_in_a_file_of_zeros(tmp_path: Path) -> None:
    video = tmp_path / "zeros.mkv"
    video.write_bytes(b"\0" * 100_000)

    with pytest.raises(UnreadableVideo):
        FfprobeReader(shutil.which("ffprobe") or "ffprobe").read(video)


# -- the compat formatter --------------------------------------------------------


def _facts(codec: str = "h264", codec_tag: str = "") -> MediaFacts:
    return MediaFacts(
        "matroska,webm",
        3725.9,
        VideoTrack(codec, codec_tag, width=1920, height=1080, fps=25.0),
        (
            AudioTrack(
                "dts", profile="DTS-HD MA", channels=8, channel_layout="7.1", language="eng"
            ),
            AudioTrack("ac3", channels=2, channel_layout="stereo"),
        ),
    )


def test_media_info_answers_upstreams_resource_on_each_surface() -> None:
    sonarr = media_info_resource(_facts(), "Show.S01E01.1080p.BluRay.x264-GRP", surface="sonarr")
    radarr = media_info_resource(_facts(), "", surface="radarr")

    assert sonarr == {
        "audioBitrate": 0,
        "audioChannels": 7.1,
        "audioCodec": "DTS-HD MA",
        "audioLanguages": "eng/und",
        "audioStreamCount": 2,
        "videoBitDepth": 8,
        "videoBitrate": 0,
        "videoCodec": "x264",
        "videoFps": 25,
        "videoDynamicRange": "",
        "videoDynamicRangeType": "",
        "resolution": "1920x1080",
        "runTime": "1:02:05",
        "scanType": "Progressive",
        "subtitles": "",
    }
    # Radarr leaves out a stream that states no language; with no scene name
    # an H.264 file is the last token.
    assert (radarr["audioLanguages"], radarr["videoCodec"]) == ("eng", "h264")


def test_run_times_differ_past_a_day_as_the_surfaces_do() -> None:
    long = MediaFacts("mp4", 25 * 3600 + 61, None)

    assert media_info_resource(long, "", surface="sonarr")["runTime"] == "1:01:01"
    assert media_info_resource(long, "", surface="radarr")["runTime"] == "25:01:01"
    assert media_info_resource(MediaFacts("mp4", 61, None), "", surface="sonarr")["runTime"] == (
        "1:01"
    )


@pytest.mark.parametrize(
    "track,expected",
    [
        (AudioTrack("truehd", profile="Dolby TrueHD + Dolby Atmos"), "TrueHD Atmos"),
        (AudioTrack("eac3", codec_tag="ec+3"), "EAC3 Atmos"),
        (AudioTrack("aac", profile="HE-AAC"), "HE-AAC"),
        (AudioTrack("pcm_s16le"), "PCM"),
        (AudioTrack("dts", profile="DTS:X"), "DTS-X"),
        (AudioTrack("alac"), "alac"),
    ],
)
def test_audio_codecs_are_named_as_upstream(track: AudioTrack, expected: str) -> None:
    assert audio_codec(track) == expected


def test_video_codecs_are_named_as_upstream() -> None:
    assert video_codec(_facts(codec="hevc"), "Movie.2160p.HEVC-GRP", names_vvc=True) == "HEVC"
    assert video_codec(_facts(codec="hevc", codec_tag="x265"), "", names_vvc=True) == "x265"
    assert video_codec(_facts(codec="mpeg4", codec_tag="XVID"), "", names_vvc=True) == "XviD"
    assert video_codec(_facts(codec="vvc"), "", names_vvc=True) == "h266"
    assert video_codec(_facts(codec="vvc"), "", names_vvc=False) == "vvc"
    assert video_codec(_facts(codec="rawvideo"), "", names_vvc=True) == ""


# -- analysis and storage --------------------------------------------------------


class _Settings:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


class _Reader:
    def __init__(self) -> None:
        self.read_paths: list[Path] = []
        self.fail = False
        self.limits: list[float | None] = []

    def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
        self.limits.append(timeout)
        self.read_paths.append(path)
        if self.fail:
            raise ValueError("moov atom not found")
        return MediaFacts("mp4", 60.0, None)


_RUNNING = StopSignal(Event())


def _analysis(
    tmp_path: Path, managed: list[str], reader: _Reader, now: list[datetime]
) -> tuple[MediaAnalysisService, MediaInfoStore]:
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        lambda: managed,
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: "ffprobe",
        reader=lambda _ffprobe: reader,
        clock=lambda: now[0],
    )
    return service, store


def test_a_file_is_read_once_until_it_changes(tmp_path: Path) -> None:
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"one")
    reader = _Reader()
    now = [datetime(2026, 10, 25, tzinfo=UTC)]
    service, store = _analysis(tmp_path, [str(video)], reader, now)

    first = service.analyse(str(video))
    second = service.analyse(str(video))
    video.write_bytes(b"changed")
    os.utime(video, ns=(1, 1))
    third = service.analyse(str(video))

    assert (first, second, third) == (
        True,
        None,
        True,
    )
    reading = service.facts([str(video)])[str(video)]
    assert reading.size == len(b"changed") and reading.error is None
    assert MediaFacts.from_json(reading.facts_json or "").container == "mp4"
    assert len(store.all()) == 1


def test_a_failed_read_waits_a_day_and_unmanaged_readings_are_forgotten(tmp_path: Path) -> None:
    video = tmp_path / "Broken.mkv"
    video.write_bytes(b"broken")
    reader = _Reader()
    reader.fail = True
    now = [datetime(2026, 10, 25, tzinfo=UTC)]
    managed = [str(video)]
    service, store = _analysis(tmp_path, managed, reader, now)

    assert service.analyse(str(video)) is False
    now[0] += timedelta(hours=23)
    assert service.analyse(str(video)) is None
    now[0] += timedelta(hours=1)
    reader.fail = False
    assert service.analyse(str(video)) is True

    managed.clear()
    assert service.run_scheduled(_RUNNING) == "queued 0 files for a check, forgot 1 unmanaged"
    assert store.all() == {}


def test_without_ffprobe_nothing_is_read(tmp_path: Path) -> None:
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"one")
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        lambda: [str(video)],
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: None,
    )

    assert service.run_scheduled(_RUNNING) == "ffprobe was not found; no file was analysed"
    assert service.analyse(str(video)) is None
    assert store.all() == {}


def test_the_setting_is_on_until_saved_off() -> None:
    settings = MediaAnalysisSettings(_Settings())

    assert settings.enabled() is True
    assert settings.set_enabled(False) is False
    assert settings.enabled() is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg and ffprobe")
def test_a_real_file_is_read_through_ffprobe(tmp_path: Path) -> None:
    subtitle = tmp_path / "s.srt"
    subtitle.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    video = tmp_path / "t.mkv"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1",
            "-f", "lavfi", "-i", "sine=duration=1",
            "-i", str(subtitle),
            "-map", "0", "-map", "1", "-map", "2",
            "-c:v", "mpeg4", "-c:a", "ac3", "-ac", "6", "-c:s", "srt",
            "-metadata:s:a:0", "language=jpn", "-metadata:s:s:0", "language=eng",
            str(video),
        ],
        check=True,
    )  # fmt: skip

    facts = FfprobeReader(shutil.which("ffprobe") or "ffprobe").read(video)

    assert facts.video is not None
    assert (facts.video.codec, facts.video.width, facts.video.fps) == ("mpeg4", 320, 25.0)
    assert [(track.codec, track.channels, track.language) for track in facts.audio] == [
        ("ac3", 6, "jpn")
    ]
    assert [track.language for track in facts.subtitles] == ["eng"]
    assert facts.duration_seconds == pytest.approx(1.0, abs=0.1)


def test_a_reading_round_trips_through_the_store(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    reading = MediaInfoReading(
        "/m/a.mkv", 10, 20, 1, datetime(2026, 10, 25, tzinfo=UTC), '{"x": 1}', None
    )

    store.save(reading)

    assert store.get_many(["/m/a.mkv", "/m/b.mkv"]) == {"/m/a.mkv": reading}
    assert store.forget(["/m/a.mkv"]) == 1


# -- the host: native read, compat mediaInfo, setting and health -----------------


def test_a_titles_files_answer_their_facts_natively_and_on_the_compat_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No ffprobe: the health check warns and nothing is read by the host.
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(tmp_path / "missing-ffprobe"))
    reviewed = Host(tmp_path)
    source = reviewed.write("Heat.1995/Heat.1995.1080p.BluRay.x264-GRP.mkv", b"heat")
    facts = MediaFacts(
        "matroska,webm",
        10260.0,
        VideoTrack("h264", width=1920, height=800, bit_depth=8, fps=23.976),
        (AudioTrack("dts", profile="DTS-HD MA", channels=6, channel_layout="5.1", language="eng"),),
        (SubtitleTrack("subrip", "spa", forced=True),),
        (("title", "Heat"),),
    )
    with reviewed.start() as client:
        body = {
            "key": "heat",
            "title": "Heat",
            "year": 1995,
            "editions": [{"key": "default", "is_default": True}],
        }
        assert client.post("/api/v1/movies", headers=HEADERS, json=body).status_code == 200
        imported = client.post(
            "/api/v1/manual-import",
            headers=HEADERS,
            json={
                "folder": str(reviewed.source),
                "files": [
                    {
                        "path": source.relative_to(reviewed.source).as_posix(),
                        "target": "movie/heat",
                        "item_keys": ["default"],
                    }
                ],
            },
        )
        assert imported.status_code == 200, imported.text
        [result] = imported.json()["results"]
        before = client.get("/api/v1/library/movie/heat/media", headers=HEADERS).json()

        class _Fixed:
            def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
                assert path.name == "Heat (1995).mkv"
                return facts

        runtime = cast(Runtime, cast(FastAPI, client.app).state.runtime)
        assert runtime.media_analysis.analyse(result["destination"], _Fixed()) is True
        native = client.get("/api/v1/library/movie/heat/media", headers=HEADERS)
        movies = client.get("/radarr/api/v3/movie", headers=HEADERS)
        setting = client.get("/api/v1/settings/media-analysis", headers=HEADERS)
        turned_off = client.put(
            "/api/v1/settings/media-analysis", headers=HEADERS, json={"enabled": False}
        )
        missing = client.get("/api/v1/library/movie/nothing/media", headers=HEADERS)

    assert before == [
        {
            "item": "default",
            "path": result["destination"],
            # No ffprobe on this host: no reading is coming, so nothing to wait for.
            "state": "off",
            "analysed": None,
            "media": None,
            "error": None,
            "parts": [
                {
                    "path": result["destination"],
                    "state": "off",
                    "analysed": None,
                    "media": None,
                    "error": None,
                }
            ],
        }
    ]
    assert native.status_code == 200, native.text
    [row] = native.json()
    # No ffprobe on this host: what was read is answered unchecked, as ``off``.
    assert row["state"] == "off"
    assert row["analysed"] is not None and row["error"] is None
    assert row["media"]["video"]["width"] == 1920
    # Tags are stored for the host's own use; the native document has none.
    assert "tags" not in row["media"] and "tags" not in row["parts"][0]["media"]
    assert row["media"]["subtitles"] == [
        {
            "codec": "subrip",
            "language": "spa",
            "title": "",
            "forced": True,
            "hearing_impaired": False,
        }
    ]
    assert movies.status_code == 200, movies.text
    [movie] = movies.json()
    assert movie["movieFile"]["mediaInfo"] == {
        "audioBitrate": 0,
        "audioChannels": 5.1,
        "audioCodec": "DTS-HD MA",
        "audioLanguages": "eng",
        "audioStreamCount": 1,
        "videoBitDepth": 8,
        "videoBitrate": 0,
        "videoCodec": "x264",
        "videoFps": 23.976,
        "videoDynamicRange": "",
        "videoDynamicRangeType": "",
        "resolution": "1920x800",
        "runTime": "2:51:00",
        "scanType": "Progressive",
        "subtitles": "spa",
    }
    assert setting.json() == {"enabled": True, "ffprobe": None}
    assert turned_off.json() == {"enabled": False, "ffprobe": None}
    assert missing.status_code == 404


def test_a_missing_ffprobe_is_a_health_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(tmp_path / "missing-ffprobe"))
    with Host(tmp_path).start() as client:
        started = client.post("/api/v1/diagnostics/health", headers=HEADERS)
        assert started.status_code in (200, 202), started.text
        report = client.get("/api/v1/diagnostics/health", headers=HEADERS).json()
        client.put("/api/v1/settings/media-analysis", headers=HEADERS, json={"enabled": False})
        off = client.get("/api/v1/diagnostics/health", headers=HEADERS).json()

    checks = {check["id"]: check for check in report["checks"]}
    assert (checks["host:file-analysis"]["status"], checks["host:file-analysis"]["guidance"]) == (
        "warning",
        "host-ffprobe",
    )
    assert {check["id"]: check for check in off["checks"]}["host:file-analysis"][
        "status"
    ] == "disabled"


def test_scheduled_pass_only_queues_and_worker_reads(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    reader = _Reader()
    service, store = _analysis(tmp_path, [str(video)], reader, [datetime.now(UTC)])
    assert service.run_scheduled(_RUNNING) == "queued 1 file for a check"
    # Still waiting: a second pass does not queue it twice.
    assert service.run_scheduled(_RUNNING) == "queued 0 files for a check"
    assert reader.read_paths == []
    service.start()
    try:
        deadline = monotonic() + 30
        while not store.all() and monotonic() < deadline:
            sleep(0.01)
        assert str(video) in store.all()
        assert reader.read_paths == [video]
        # Checked again each pass by the worker, which finds it current.
        assert service.run_scheduled(_RUNNING) == "queued 1 file for a check"
        while service.run_scheduled(_RUNNING) == "queued 0 files for a check":
            sleep(0.01)
        assert reader.read_paths == [video]
    finally:
        service.shutdown()


@pytest.mark.parametrize("extension", ["img", "ISO", "vob", "m3u", "strm"])
def test_disc_and_stream_files_are_not_probed(tmp_path: Path, extension: str) -> None:
    video = tmp_path / f"movie.{extension}"
    video.write_bytes(b"data")
    reader = _Reader()
    service, store = _analysis(tmp_path, [str(video)], reader, [datetime.now(UTC)])
    assert service.analyse(str(video)) is None
    assert service.run_scheduled(_RUNNING) == "queued 0 files for a check"
    assert service.states([str(video)]) == {str(video): ("skipped", None)}
    assert reader.read_paths == [] and store.all() == {}


def test_bare_configured_ffprobe_is_resolved_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "my-ffprobe"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert find_ffprobe({FFPROBE_ENVIRONMENT: "my-ffprobe"}) == str(executable)


def test_bit_depth_uses_raw_sample_fallback() -> None:
    facts = read_probe({"streams": [_stream(0, "video", bits_per_raw_sample="12")]})
    assert facts.video is not None and facts.video.bit_depth == 12


def test_shutdown_cancels_active_probe_without_storing_a_failure(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    started = Path(str(video) + ".started")
    executable = tmp_path / "ffprobe"
    executable.write_text(
        f"#!{sys.executable}\nimport pathlib,sys,time\n"
        "pathlib.Path(sys.argv[-1] + '.started').touch()\ntime.sleep(60)\n"
    )
    executable.chmod(0o755)
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        lambda: [str(video)],
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: str(executable),
    )
    service.start()
    try:
        service.submit([str(video)])
        deadline = monotonic() + 30
        while not started.exists() and monotonic() < deadline:
            sleep(0.01)
        assert started.exists()
        before = monotonic()
        service.shutdown()
        assert monotonic() - before < 2
        assert store.all() == {}
    finally:
        service.shutdown()


def test_sonarr_file_media_info_and_corrupt_reading_are_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(tmp_path / "missing"))
    host = Host(tmp_path)
    source = host.write("Show.Name.S01E01.mkv", b"episode")
    with host.start() as client:
        assert client.post("/api/v1/series", headers=HEADERS, json=SERIES).status_code == 200
        response = client.post(
            "/api/v1/manual-import",
            headers=HEADERS,
            json={
                "folder": str(host.source),
                "files": [{"path": source.name, "target": "tv/show", "item_keys": ["s01e01"]}],
            },
        )
        assert response.status_code == 200, response.text
        destination = response.json()["results"][0]["destination"]
        runtime = cast(Runtime, cast(FastAPI, client.app).state.runtime)

        class Fixed:
            def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
                return _facts()

        runtime.media_analysis.analyse(destination, Fixed())
        statements: list[str] = []

        def capture(*args: object) -> None:
            if isinstance(args[2], str):
                statements.append(args[2])

        event.listen(Engine, "before_cursor_execute", capture)
        try:
            series = client.get("/sonarr/api/v3/series", headers=HEADERS).json()
            client.get("/sonarr/api/v3/series/" + str(series[0]["id"]), headers=HEADERS)
            client.get(
                "/sonarr/api/v3/episode", headers=HEADERS, params={"seriesId": series[0]["id"]}
            )
        finally:
            event.remove(Engine, "before_cursor_execute", capture)
        assert not any("media_info" in statement for statement in statements)
        episodes = client.get(
            "/sonarr/api/v3/episode",
            headers=HEADERS,
            params={"seriesId": series[0]["id"], "includeEpisodeFile": "true"},
        )
        assert episodes.status_code == 200, episodes.text
        [file] = [row["episodeFile"] for row in episodes.json() if row.get("hasFile")]
        assert file["mediaInfo"]["audioLanguages"] == "eng/und"
        store = MediaInfoStore(create_library_engine(host.database))
        row = store.get_many([destination])[destination]
        from dataclasses import replace

        store.save(replace(row, facts_json="{broken"))
        assert (
            client.get("/api/v1/library/tv/show/media", headers=HEADERS).json()[0]["media"] is None
        )
        response = client.get(
            "/sonarr/api/v3/episode",
            headers=HEADERS,
            params={"seriesId": series[0]["id"], "includeEpisodeFile": "true"},
        )
        assert response.status_code == 200
        [file] = [row["episodeFile"] for row in response.json() if row.get("hasFile")]
        assert file["mediaInfo"] == {}


@pytest.mark.parametrize(
    "text",
    [
        "{broken",
        '{"container":"mkv","duration_seconds":60,"video":{"codec":7}}',
        '{"container":"mkv","duration_seconds":60,"audio":[{"codec":"aac","channels":"six"}]}',
        '{"container":"mkv","duration_seconds":NaN}',
        '{"container":"mkv","duration_seconds":60,"video":null,"tags":[["title",7]]}',
        '{"container":"mkv","duration_seconds":60,"video":null,"tags":[["title"]]}',
        '{"container":"mkv","duration_seconds":60,"video":null,"tags":7}',
    ],
)
def test_corrupt_stored_facts_are_ignored(text: str) -> None:
    assert MediaFacts.from_stored(text) is None


def test_native_reading_is_pending_after_same_path_replacement(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    service, _store = _analysis(tmp_path, [str(video)], _Reader(), [datetime.now(UTC)])
    assert service.analyse(str(video)) is True
    assert service.states([str(video)])[str(video)][0] == "analysed"
    video.write_bytes(b"other")
    os.utime(video, ns=(1, 1))
    assert service.states([str(video)]) == {str(video): ("pending", None)}
    assert service.analyse(str(video)) is True
    assert service.states([str(video)])[str(video)][0] == "analysed"


def test_each_file_states_whether_a_reading_can_still_come(tmp_path: Path) -> None:
    # Only ``pending`` invites a reader to look again; a file that is gone,
    # unreadable or never probed would otherwise be waited on forever.
    good, bad = tmp_path / "good.mkv", tmp_path / "bad.mkv"
    good.write_bytes(b"good")
    bad.write_bytes(b"bad")
    gone = tmp_path / "gone.mkv"
    reader = _Reader()
    service, _store = _analysis(tmp_path, [], reader, [datetime.now(UTC)])
    assert service.analyse(str(good)) is True
    reader.fail = True
    assert service.analyse(str(bad)) is False
    waiting = tmp_path / "waiting.mkv"
    waiting.write_bytes(b"waiting")

    states = service.states([str(good), str(bad), str(gone), str(waiting)])

    assert {path: state for path, (state, _reading) in states.items()} == {
        str(good): "analysed",
        str(bad): "failed",
        str(gone): "missing",
        str(waiting): "pending",
    }
    service.settings.set_enabled(False)
    assert service.states([str(waiting)]) == {str(waiting): ("off", None)}
    # Nothing is stat-ed while no reading can come: what is stored is answered.
    off = service.states([str(good), str(gone)])
    assert off[str(good)][0] == "off" and off[str(good)][1] is not None
    assert off[str(gone)] == ("off", None)


def test_damaged_stored_facts_are_read_again(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    reader = _Reader()
    service, store = _analysis(tmp_path, [str(video)], reader, [datetime.now(UTC)])
    assert service.analyse(str(video)) is True
    store.save(replace(store.all()[str(video)], facts_json="{not json"))

    assert service.states([str(video)]) == {str(video): ("pending", None)}
    assert service.analyse(str(video)) is True
    assert service.states([str(video)])[str(video)][0] == "analysed"
    assert len(reader.read_paths) == 2


def test_an_import_queues_its_file_once(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    service, _store = _analysis(tmp_path, [str(video)], _Reader(), [datetime.now(UTC)])

    # An import announces both the acquisition and each item's file.
    service.submit([str(video)])
    service.submit([str(video)])

    assert service.run_scheduled(_RUNNING) == "queued 0 files for a check"


def test_the_pass_index_carries_no_facts(tmp_path: Path) -> None:
    video = tmp_path / "movie.mkv"
    video.write_bytes(b"movie")
    service, store = _analysis(tmp_path, [str(video)], _Reader(), [datetime.now(UTC)])
    assert service.analyse(str(video)) is True

    [indexed] = store.index().values()

    assert indexed.facts_json is None
    assert indexed == replace(store.all()[str(video)], facts_json=None)


def test_pruning_does_not_see_readings_newer_than_managed_snapshot(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    reading = MediaInfoReading("/new/movie.mkv", 1, 1, 1, datetime.now(UTC), None, "failed")

    def managed() -> list[str]:
        # An import commits after the managed list was taken, before all()
        # would have run in the original order.
        store.save(reading)
        return []

    service = MediaAnalysisService(
        store,
        managed,
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: "ffprobe",
    )
    assert service.run_scheduled(_RUNNING) == "queued 0 files for a check"
    assert store.all() == {reading.path: reading}


def test_media_analysis_pruning_and_callbacks_cover_every_part_path(tmp_path: Path) -> None:
    # Imports and record changes queue files only on a host that runs its tasks.
    app = create_app(tmp_path / "host.db", "api-secret", scheduled_tasks=True)
    target = LibraryTarget("movie", "film")
    parts = (ItemFilePart("/media/1.mkv"), ItemFilePart("/media/2.mkv", position=1))
    store = MediaInfoStore(create_library_engine(tmp_path / "host.db"))
    submitted: list[tuple[str, ...]] = []
    changed = Event()

    def submit(paths: Iterable[str]) -> None:
        submitted.append(tuple(paths))
        changed.set()

    with TestClient(app):
        runtime = app.state.runtime
        analysis = runtime.media_analysis
        analysis.submit = submit
        runtime.item_files.record(
            ItemFile(None, target, "default", "/media/1.mkv", "bluray-1080p", parts=parts)
        )
        assert changed.wait(5)
        for path in ("/media/1.mkv", "/media/2.mkv", "/media/gone.mkv"):
            store.save(
                MediaInfoReading(
                    path, 1, 1, MEDIA_INFO_REVISION, datetime.now(UTC), None, "unreadable"
                )
            )
        analysis.run_scheduled(_RUNNING)

    assert submitted == [("/media/1.mkv", "/media/2.mkv")]
    assert set(store.all()) == {"/media/1.mkv", "/media/2.mkv"}


def _mp4_box(box_type: bytes, payload: bytes) -> bytes:
    import struct

    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def _mp4_full_box(box_type: bytes, version_flags: int, payload: bytes) -> bytes:
    import struct

    return _mp4_box(box_type, struct.pack(">I", version_flags) + payload)


def _iter_mp4_boxes(data: bytes) -> list[tuple[bytes, int, int, bytes]]:
    import struct

    boxes: list[tuple[bytes, int, int, bytes]] = []
    offset = 0
    while offset < len(data):
        size, box_type = struct.unpack_from(">I4s", data, offset)
        header = 8
        if size == 1:
            size = struct.unpack_from(">Q", data, offset + 8)[0]
            header = 16
        elif size == 0:
            size = len(data) - offset
        boxes.append((box_type, offset, size, data[offset + header : offset + size]))
        offset += size
    return boxes


def _append_itunes_freeform_atom(path: Path, name: str, value: str) -> None:
    import struct

    raw = path.read_bytes()
    top = _iter_mp4_boxes(raw)
    names = [box_name for box_name, _, _, _ in top]
    assert names.index(b"moov") > names.index(b"mdat"), "expected moov after mdat"
    freeform = _mp4_box(
        b"----",
        _mp4_full_box(b"mean", 0, b"com.apple.iTunes")
        + _mp4_full_box(b"name", 0, name.encode("utf-8"))
        + _mp4_full_box(b"data", 1, struct.pack(">I", 0) + value.encode("utf-8")),
    )

    def patch_ilst(ilst_payload: bytes) -> bytes:
        return _mp4_box(b"ilst", ilst_payload + freeform)

    def patch_meta(meta_payload: bytes) -> bytes:
        header = meta_payload[:4]
        children = _iter_mp4_boxes(meta_payload[4:])
        patched: list[bytes] = []
        found = False
        for btype, _off, _sz, body in children:
            if btype == b"ilst":
                patched.append(patch_ilst(body))
                found = True
            else:
                patched.append(_mp4_box(btype, body))
        if not found:
            patched.append(patch_ilst(b""))
        return _mp4_box(b"meta", header + b"".join(patched))

    def patch_udta(udta_payload: bytes) -> bytes:
        children = _iter_mp4_boxes(udta_payload)
        patched: list[bytes] = []
        found = False
        for btype, _off, _sz, body in children:
            if btype == b"meta":
                patched.append(patch_meta(body))
                found = True
            else:
                patched.append(_mp4_box(btype, body))
        if not found:
            hdlr = _mp4_full_box(
                b"hdlr", 0, struct.pack(">I4s", 0, b"mdir") + b"\x00" * 12 + b"\x00"
            )
            patched.append(patch_meta(struct.pack(">I", 0) + hdlr))
        return _mp4_box(b"udta", b"".join(patched))

    def patch_moov(moov_payload: bytes) -> bytes:
        children = _iter_mp4_boxes(moov_payload)
        patched: list[bytes] = []
        found = False
        for btype, _off, _sz, body in children:
            if btype == b"udta":
                patched.append(patch_udta(body))
                found = True
            else:
                patched.append(_mp4_box(btype, body))
        if not found:
            patched.append(patch_udta(b""))
        return _mp4_box(b"moov", b"".join(patched))

    rebuilt = b"".join(
        patch_moov(body) if btype == b"moov" else _mp4_box(btype, body)
        for btype, _off, _sz, body in top
    )
    path.write_bytes(rebuilt)


def _append_itunes_asin_atom(path: Path, asin: str) -> None:
    _append_itunes_freeform_atom(path, "ASIN", asin)


def test_read_probe_extracts_chapters_and_normalizes_m4b_asin_aliases() -> None:
    calls: list[Sequence[str]] = []

    def run(arguments: Sequence[str], _timeout: float) -> str:
        calls.append(arguments)
        return json.dumps(
            {
                "format": {
                    "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                    "duration": "120.0",
                    "tags": {"audible_asin": "B00AUDIBLE"},
                },
                "streams": [
                    _stream(0, "audio", codec_name="aac", channels=1, channel_layout="mono")
                ],
                "chapters": [{"id": 0}, {"id": 1}, {"id": 2}],
            }
        )

    facts = FfprobeReader("ffprobe", run=run).read(Path("/books/dune.m4b"))

    assert "-show_chapters" in calls[0]
    assert facts.chapters == 3
    assert dict(facts.tags)["asin"] == "B00AUDIBLE"
    assert MEDIA_INFO_REVISION == 3
    assert MediaFacts.from_json(facts.to_json()) == facts
    assert MediaFacts.from_stored(facts.to_json()) == facts

    cdek = read_probe(
        {
            "format": {"tags": {"CDEK": "B00CDEK123"}},
            "streams": [_stream(0, "audio", codec_name="aac")],
        }
    )
    assert dict(cdek.tags)["asin"] == "B00CDEK123"
    assert cdek.chapters == 0

    direct = read_probe(
        {
            "format": {"tags": {"ASIN": "B00DIRECT1"}},
            "streams": [_stream(0, "audio", codec_name="aac")],
        }
    )
    assert dict(direct.tags)["asin"] == "B00DIRECT1"

    canonical_over_alias = read_probe(
        {
            "format": {
                "tags": {
                    "audible_asin": "B00ALIAS11",
                    "cdek": "B00CDEK222",
                    "ASIN": "B00CANON33",
                }
            },
            "streams": [_stream(0, "audio", codec_name="aac")],
        }
    )
    assert dict(canonical_over_alias.tags)["asin"] == "B00CANON33"

    legacy = json.loads(facts.to_json())
    del legacy["chapters"]
    restored = MediaFacts.from_stored(json.dumps(legacy))
    assert restored is not None
    assert restored.chapters == 0


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)
def test_ffprobe_reads_real_m4b_with_itunes_freeform_asin_atom_and_chapters(
    tmp_path: Path,
) -> None:
    metadata = tmp_path / "chapters.txt"
    metadata.write_text(
        ";FFMETADATA1\n"
        "[CHAPTER]\n"
        "TIMEBASE=1/1000\n"
        "START=0\n"
        "END=100\n"
        "title=Chapter 1\n"
        "[CHAPTER]\n"
        "TIMEBASE=1/1000\n"
        "START=100\n"
        "END=200\n"
        "title=Chapter 2\n",
        encoding="utf-8",
    )
    book = tmp_path / "book.m4b"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=22050:cl=mono:d=0.2",
            "-i",
            str(metadata),
            "-map",
            "0:a",
            "-map_metadata",
            "1",
            "-map_chapters",
            "1",
            "-c:a",
            "aac",
            str(book),
        ],
        check=True,
        timeout=60,
    )
    _append_itunes_asin_atom(book, "B002V02KPU")

    facts = FfprobeReader(shutil.which("ffprobe") or "ffprobe").read(book)

    assert facts.video is None
    assert facts.audio
    assert facts.chapters >= 1
    assert dict(facts.tags)["asin"] == "B002V02KPU"


def test_silent_ffprobe_failure_retries_with_warning_verbosity_to_capture_reason(
    tmp_path: Path,
) -> None:
    """FFmpeg builds that log codec failures only at warning level still surface why."""

    book = tmp_path / "book.m4b"
    book.write_bytes(b"xhe-aac")
    calls_log = tmp_path / "calls.log"
    executable = tmp_path / "ffprobe"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        f"log = pathlib.Path({str(calls_log)!r})\n"
        "verbosity = sys.argv[sys.argv.index('-v') + 1] if '-v' in sys.argv else ''\n"
        "with log.open('a', encoding='utf-8') as f:\n"
        "    f.write(verbosity + '\\n')\n"
        "if verbosity == 'warning':\n"
        "    sys.stderr.write(\n"
        "        '[aac @ 0x1] Audio object type 42 is not implemented.\\n'\n"
        "        '[mov,mp4,m4a @ 0x2] Failed to open codec in avformat_find_stream_info\\n'\n"
        "    )\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)

    with pytest.raises(ValueError) as raised:
        FfprobeReader(str(executable)).read(book)

    assert type(raised.value) is ValueError
    assert "Audio object type 42 is not implemented" in str(raised.value)
    assert "Failed to open codec in avformat_find_stream_info" in str(raised.value)
    assert calls_log.read_text(encoding="utf-8").splitlines() == ["error", "warning"]


def test_ffprobe_with_error_stderr_does_not_retry_at_warning_verbosity(tmp_path: Path) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"data")
    calls_log = tmp_path / "calls.log"
    executable = tmp_path / "ffprobe"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        f"log = pathlib.Path({str(calls_log)!r})\n"
        "verbosity = sys.argv[sys.argv.index('-v') + 1] if '-v' in sys.argv else ''\n"
        "with log.open('a', encoding='utf-8') as f:\n"
        "    f.write(verbosity + '\\n')\n"
        "sys.stderr.write('book.m4b: Permission denied\\n')\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)

    with pytest.raises(ValueError, match="Permission denied"):
        FfprobeReader(str(executable)).read(book)

    assert calls_log.read_text(encoding="utf-8").splitlines() == ["error"]


def test_read_source_backs_off_repeated_failures_until_file_or_ffprobe_changes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"xhe-aac")
    probe_bin = tmp_path / "ffprobe"
    probe_bin.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    probe_bin.chmod(0o755)
    probe_path = [str(probe_bin)]
    now = [datetime(2026, 10, 25, tzinfo=UTC)]

    class _FailingReader:
        def __init__(self) -> None:
            self.calls: list[Path] = []
            self.error: Exception | None = ValueError("Audio object type 42 is not implemented")

        def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
            del timeout
            self.calls.append(path)
            if self.error is not None:
                raise self.error
            return MediaFacts("mp4", 60.0, None)

    reader = _FailingReader()
    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        list,
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: probe_path[0],
        reader=lambda _ffprobe: reader,
        clock=lambda: now[0],
    )

    with caplog.at_level(logging.WARNING):
        # First failure probes once and logs a warning.
        assert service.read_source(book) is None
        assert len(reader.calls) == 1
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "Audio object type 42 is not implemented" in warnings[0].getMessage()

        # Repeating every minute while unchanged skips probing and warning.
        for _ in range(4):
            now[0] += timedelta(minutes=1)
            assert service.read_source(book) is None
        assert len(reader.calls) == 1
        assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1

        # Once the initial backoff expires, it probes again; an identical
        # failure backs off longer without spamming warnings.
        now[0] += timedelta(minutes=2)
        assert service.read_source(book) is None
        assert len(reader.calls) == 2
        assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1

        # Still backed off 10 minutes later (delay grew past the initial 5 minutes).
        now[0] += timedelta(minutes=10)
        assert service.read_source(book) is None
        assert len(reader.calls) == 2

        # Replacing the file invalidates the backoff immediately.
        book.write_bytes(b"replaced-file-bytes")
        os.utime(book, ns=(2_000_000_000, 2_000_000_000))
        assert service.read_source(book) is None
        assert len(reader.calls) == 3

        # Upgrading ffprobe in place (new binary size/mtime) invalidates immediately.
        probe_bin.write_text("#!/bin/sh\n# ffmpeg 7.1\nexit 0\n", encoding="utf-8")
        os.utime(probe_bin, ns=(3_000_000_000, 3_000_000_000))
        reader.error = None
        recovered = service.read_source(book)
        assert recovered == MediaFacts("mp4", 60.0, None)
        assert len(reader.calls) == 4


def test_read_source_short_timeout_failure_is_not_backed_off(tmp_path: Path) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"audio")
    now = [datetime(2026, 10, 25, tzinfo=UTC)]
    attempts = 0

    class _TimeoutOnceReader:
        def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise subprocess.TimeoutExpired(["ffprobe", str(path)], timeout or 0.5)
            return MediaFacts("mp4", 60.0, None)

    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        list,
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: "ffprobe",
        reader=lambda _ffprobe: _TimeoutOnceReader(),
        clock=lambda: now[0],
    )

    assert service.read_source(book, timeout=0.5) is None
    assert service.read_source(book, timeout=300.0) == MediaFacts("mp4", 60.0, None)
    assert attempts == 2


def test_read_source_full_timeout_backs_off_and_ctime_change_invalidates(tmp_path: Path) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"same-size")
    original_mtime = book.stat().st_mtime_ns
    now = [datetime(2026, 10, 25, tzinfo=UTC)]
    attempts = 0

    class _AlwaysTimeoutReader:
        def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
            nonlocal attempts
            attempts += 1
            raise subprocess.TimeoutExpired(["ffprobe", str(path)], timeout or PROBE_TIMEOUT)

    database = tmp_path / "library.db"
    migrate(database)
    store = MediaInfoStore(create_library_engine(database))
    service = MediaAnalysisService(
        store,
        list,
        lambda _target, _items: (),
        MediaAnalysisSettings(_Settings()),
        ffprobe=lambda: "ffprobe",
        reader=lambda _ffprobe: _AlwaysTimeoutReader(),
        clock=lambda: now[0],
    )

    assert service.read_source(book, timeout=PROBE_TIMEOUT) is None
    assert service.read_source(book, timeout=PROBE_TIMEOUT) is None
    assert attempts == 1

    # Same-size replacement with restored mtime still updates ctime and retries immediately.
    replacement = tmp_path / "book.m4b.new"
    replacement.write_bytes(b"SAME-SIZE")
    os.utime(replacement, ns=(original_mtime, original_mtime))
    replacement.replace(book)
    assert service.read_source(book, timeout=PROBE_TIMEOUT) is None
    assert attempts == 2


@pytest.mark.parametrize(
    ("lines", "expected_kind"),
    [
        (
            [
                "book.m4b: Invalid data found when processing input",
                "book.m4b: Permission denied",
                "book.m4b: Invalid data found when processing input",
            ],
            UnreadableVideo,
        ),
        (
            [
                "book.m4b: Permission denied",
                "book.m4b: Invalid data found when processing input",
                "book.m4b: Permission denied",
            ],
            ValueError,
        ),
    ],
)
def test_ffprobe_stderr_classification_uses_original_final_line(
    tmp_path: Path, lines: list[str], expected_kind: type[Exception]
) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"data")
    executable = tmp_path / "ffprobe"
    payload = "\n".join(lines) + "\n"
    executable.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stderr.write({payload!r})\nsys.exit(1)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)

    with pytest.raises(ValueError) as raised:
        FfprobeReader(str(executable)).read(book)

    assert type(raised.value) is expected_kind


def test_warning_retry_never_promotes_to_unreadable_video(tmp_path: Path) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"data")
    executable = tmp_path / "ffprobe"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "verbosity = sys.argv[sys.argv.index('-v') + 1] if '-v' in sys.argv else ''\n"
        "if verbosity == 'warning':\n"
        "    sys.stderr.write('book.m4b: Invalid data found when processing input\\n')\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)

    with pytest.raises(ValueError, match="Invalid data found when processing input") as raised:
        FfprobeReader(str(executable)).read(book)

    assert type(raised.value) is ValueError


@pytest.mark.parametrize(
    ("container_tags", "expected_tag", "expected_track"),
    [
        ({"LANGUAGE": "English"}, "English", "eng"),
        ({"language": "German"}, "German", "deu"),
        ({"LANGUAGE": "French"}, "French", "fra"),
        ({"LANGUAGE": "en"}, "en", "eng"),
        ({"LANGUAGE": "de"}, "de", "deu"),
        ({"LANGUAGE": "en-US"}, "en-US", "eng"),
        ({"LANGUAGE": "en_US"}, "en_US", "eng"),
        ({"LANGUAGE": "pt-BR"}, "pt-BR", "por"),
        ({"LANGUAGE": "ger"}, "ger", "deu"),
        ({"LANGUAGE": "fre"}, "fre", "fra"),
        ({"LANGUAGE": "deu"}, "deu", "deu"),
        ({"TLAN": "Spanish"}, "Spanish", "spa"),
        ({"lang": "Japanese"}, "Japanese", "jpn"),
        ({"lang": "French", "LANGUAGE": "English"}, "English", "eng"),
    ],
)
@pytest.mark.parametrize("stream_language", ["", "und", "UND"])
def test_audio_only_und_or_empty_stream_falls_back_to_container_language(
    container_tags: dict[str, object],
    expected_tag: str,
    expected_track: str,
    stream_language: str,
) -> None:
    stream_tags = {"language": stream_language} if stream_language else {}
    facts = read_probe(
        {
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "tags": container_tags},
            "streams": [
                _stream(0, "audio", codec_name="aac", tags=stream_tags),
                _cover(1, "mjpeg"),
            ],
        }
    )

    assert facts.video is None
    assert dict(facts.tags)["language"] == expected_tag
    assert facts.audio[0].language == expected_track


@pytest.mark.parametrize("unknown_tag", ["Klingon", "und", "unknown", "original", "xx"])
@pytest.mark.parametrize("stream_language", ["", "und"])
def test_unknown_container_language_is_preserved_in_tags_without_mislabelling_stream(
    unknown_tag: str, stream_language: str
) -> None:
    stream_tags = {"language": stream_language} if stream_language else {}
    facts = read_probe(
        {
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "tags": {"LANGUAGE": unknown_tag}},
            "streams": [_stream(0, "audio", codec_name="aac", tags=stream_tags)],
        }
    )

    assert dict(facts.tags)["language"] == unknown_tag
    assert facts.audio[0].language == stream_language


def test_explicit_stream_language_takes_precedence_over_container_language() -> None:
    facts = read_probe(
        {
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "tags": {"LANGUAGE": "German"}},
            "streams": [
                _stream(0, "audio", codec_name="aac", tags={"language": "eng"}),
                _stream(1, "audio", codec_name="aac", tags={"language": "und"}),
            ],
        }
    )

    assert dict(facts.tags)["language"] == "German"
    assert [track.language for track in facts.audio] == ["eng", "deu"]


def test_video_file_audio_streams_never_inherit_container_language() -> None:
    facts = read_probe(
        {
            "format": {"format_name": "matroska,webm", "tags": {"LANGUAGE": "English"}},
            "streams": [
                _stream(0, "video", codec_name="h264", width=1920, height=1080),
                _stream(1, "audio", codec_name="aac", tags={"language": "und"}),
                _stream(2, "audio", codec_name="aac"),
                _stream(3, "audio", codec_name="aac", tags={"language": "jpn"}),
            ],
        }
    )

    assert facts.video is not None
    assert dict(facts.tags)["language"] == "English"
    assert [track.language for track in facts.audio] == ["und", "", "jpn"]


def test_revision_2_audio_reading_is_served_and_reanalysed_at_revision_3(tmp_path: Path) -> None:
    book = tmp_path / "book.m4b"
    book.write_bytes(b"m4b")
    status = os.stat(book)
    old_facts = MediaFacts(
        "mov,mp4,m4a,3gp,3g2,mj2", 60.0, None, (AudioTrack("aac", language="und"),)
    )
    new_facts = MediaFacts(
        "mov,mp4,m4a,3gp,3g2,mj2",
        60.0,
        None,
        (AudioTrack("aac", language="eng"),),
        tags=(("language", "English"),),
    )

    class _FixedReader(_Reader):
        @override
        def read(self, path: Path, *, timeout: float | None = None) -> MediaFacts:
            self.limits.append(timeout)
            self.read_paths.append(path)
            return new_facts

    reader = _FixedReader()
    service, store = _analysis(tmp_path, [str(book)], reader, [datetime.now(UTC)])
    store.save(
        MediaInfoReading(
            str(book),
            status.st_size,
            status.st_mtime_ns,
            2,
            datetime.now(UTC),
            old_facts.to_json(),
            None,
        )
    )

    # Prior revision-2 reading remains available until re-analysis runs.
    assert service.stored_facts(str(book)) == old_facts
    assert service.analyse(str(book)) is True
    assert reader.read_paths == [book]
    stored = store.all()[str(book)]
    assert stored.revision == MEDIA_INFO_REVISION == 3
    assert service.stored_facts(str(book)) == new_facts


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)
def test_ffprobe_reads_real_m4b_container_language_when_audio_stream_is_und(
    tmp_path: Path,
) -> None:
    book = tmp_path / "book.m4b"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=22050:cl=mono:d=0.2",
            "-map",
            "0:a",
            "-c:a",
            "aac",
            "-metadata:s:a:0",
            "language=und",
            str(book),
        ],
        check=True,
        timeout=60,
    )
    _append_itunes_freeform_atom(book, "LANGUAGE", "English")

    facts = FfprobeReader(shutil.which("ffprobe") or "ffprobe").read(book)

    assert facts.video is None
    assert dict(facts.tags)["language"] == "English"
    assert [track.language for track in facts.audio] == ["eng"]
